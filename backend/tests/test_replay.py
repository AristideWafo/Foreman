"""Modèle rejoué : choix par hash, déterminisme, erreur typée, scénario S1."""

import copy
import hashlib
import json
import traceback
from pathlib import Path
from uuid import uuid4

import pytest

from foreman.bootstrap.provider import agent_loop
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import ProposePlanArguments, TurnRequest, TurnService
from foreman.infra.file_catalog import catalog_dir_from_env, load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore
from foreman.integrations.anthropic.wire import to_wire
from foreman.integrations.strands.replay import RecordingInvalid, RecordingNotFound, ReplayModel
from support import NoReads, make_planner, model_reply, recorded_reply


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def write_recording(tmp_path: Path, exchanges: str, version: str = "1") -> Path:
    path = tmp_path / "rec.yaml"
    path.write_text(f"version: {version}\nexchanges:\n{exchanges}", encoding="utf-8")
    return path


def replay(*recordings: Path, base: Path | None = None) -> ReplayModel:
    return ReplayModel(*recordings, to_wire=to_wire, base=base)


def exchange(when: str, text: str) -> str:
    return f"  - when: {{{when}}}\n    reply: {{text: {json.dumps(text)}}}\n"


async def test_the_default_entry_replays_the_s01_plan() -> None:
    reply = await recorded_reply("Crée Safe Eat")
    assert [c.name for c in reply.tool_calls] == ["propose_plan"]
    plan = ProposePlanArguments.model_validate(reply.tool_calls[0].arguments)
    assert [
        (s.tool, (s.params or {}).get("path", (s.params or {}).get("playbook"))) for s in plan.steps
    ] == [
        ("gitlab.create_group", "safe-eat"),
        ("gitlab.create_group", "backend"),
        ("gitlab.create_group", "frontend"),
        ("gitlab.create_project", "safe-eat-api"),
        ("gitlab.create_project", "safe-eat-web"),
        ("server.apply_playbook", "bootstrap_project"),
        ("server.apply_playbook", "deploy_compose"),
        ("server.healthcheck", None),
    ]
    assert plan.environment == "staging"
    assert plan.skills == [
        "gitlab-project-creation",
        "go-backend-standard",
        "docker-staging-deploy",
    ]


async def test_replay_is_deterministic_and_stateless() -> None:
    model = ReplayModel.from_dir(catalog_dir_from_env(), to_wire=to_wire)
    first = await model_reply(model, "a")
    second = await model_reply(model, "autre message", "b")
    assert first == second
    pristine = copy.deepcopy(second)
    first.tool_calls[0].arguments["steps"][0]["tool"] = "pirate"  # type: ignore[index]
    # Un appelant ne peut pas altérer les réponses suivantes.
    assert (await model_reply(model, "a")) == pristine


async def test_the_reply_is_chosen_on_the_sha256_of_the_last_message_only(tmp_path: Path) -> None:
    path = write_recording(
        tmp_path,
        exchange(f"last_user_sha256: {sha('bonjour')}", "salut")
        + exchange(f"last_user_sha256: {sha('merci')}", "de rien"),
    )
    model = replay(path)
    assert (await model_reply(model, "merci", "bonjour")).text == "salut"
    assert (await model_reply(model, "bonjour", "merci")).text == "de rien"


async def test_no_regex_and_no_near_match_selects_an_entry(tmp_path: Path) -> None:
    path = write_recording(tmp_path, exchange(f"last_user_sha256: {sha('bonjour')}", "salut"))
    model = replay(path)
    for message in ("Bonjour", "bonjour ", "bon.*", ".*", ""):
        with pytest.raises(RecordingNotFound):
            await model_reply(model, message)
    with pytest.raises(RecordingNotFound):
        await model_reply(model)


async def test_a_specific_entry_wins_over_the_default(tmp_path: Path) -> None:
    path = write_recording(
        tmp_path,
        exchange("default: true", "par défaut")
        + exchange(f"last_user_sha256: {sha('x')}", "précis"),
    )
    model = replay(path)
    assert (await model_reply(model, "x")).text == "précis"
    assert (await model_reply(model, "y")).text == "par défaut"


async def test_a_missing_recording_is_a_typed_error_that_never_reaches_the_events(
    tmp_path: Path,
) -> None:
    model = replay(write_recording(tmp_path, exchange(f"last_user_sha256: {sha('connu')}", "ok")))
    log = InMemoryEventLog()
    loop = agent_loop(model, load_catalog(environment="staging"))
    service = TurnService(loop, log, make_planner(), InMemoryProjectStore(), NoReads())
    project_id = uuid4()
    request = TurnRequest(user_id=DEV_USER_ID, project_id=project_id, message="inconnu-secret-xyz")
    await service.run(request, service.begin(project_id))
    events = [e.model_dump(mode="json") for e in await log.read_after(project_id, 0)]
    assert [e["type"] for e in events] == ["message", "turn_status", "error", "turn_status"]
    assert events[2]["data"]["code"] == "internal_error"
    assert "RecordingNotFound" not in json.dumps(events[2:])


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("version: 2\nexchanges:\n" + exchange("default: true", "x"), id="version"),
        pytest.param("version: 1\nexchanges: []\n", id="empty"),
        pytest.param(
            "version: 1\nexchanges:\n" + exchange("default: false", "x"), id="no-selector"
        ),
        pytest.param(
            "version: 1\nexchanges:\n"
            + exchange(f"last_user_sha256: {sha('a')}, default: true", "x"),
            id="two-selectors",
        ),
        pytest.param(
            "version: 1\nexchanges:\n" + exchange("last_user_sha256: abc", "x"), id="short-hash"
        ),
        pytest.param(
            "version: 1\nexchanges:\n"
            + exchange("default: true", "x")
            + exchange("default: true", "y"),
            id="two-defaults",
        ),
        pytest.param(
            "version: 1\nexchanges:\n"
            + exchange(f"last_user_sha256: {sha('a')}", "x")
            + exchange(f"last_user_sha256: {sha('a')}", "y"),
            id="duplicate-hash",
        ),
        pytest.param(
            "version: 1\nexchanges: !!python/object/apply:os.getcwd []\n", id="unsafe-yaml"
        ),
        pytest.param("version: 1\nsurprise: 1\nexchanges: []\n", id="unknown-key"),
    ],
)
def test_an_invalid_recording_stops_the_startup(tmp_path: Path, content: str) -> None:
    path = tmp_path / "rec.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(RecordingInvalid):
        replay(path)


def test_an_absent_recording_file_stops_the_startup(tmp_path: Path) -> None:
    with pytest.raises(RecordingInvalid):
        replay(tmp_path / "absent.yaml")


async def test_an_entry_with_default_false_is_selected_by_its_hash(tmp_path: Path) -> None:
    path = write_recording(
        tmp_path,
        exchange(f"last_user_sha256: {sha('x')}, default: false", "précis")
        + exchange("default: true", "par défaut"),
    )
    model = replay(path)
    assert (await model_reply(model, "x")).text == "précis"


def test_a_symlinked_or_foreign_recording_is_refused(tmp_path: Path) -> None:
    real = write_recording(tmp_path, exchange("default: true", "x"))
    link = tmp_path / "link.yaml"
    link.symlink_to(real)
    with pytest.raises(RecordingInvalid):
        replay(link)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(RecordingInvalid):
        replay(real, base=outside)


def test_an_invalid_recording_never_leaks_its_content(tmp_path: Path) -> None:
    secret = "jeton-glpat-ne-doit-pas-sortir"  # noqa: S105
    path = tmp_path / "rec.yaml"
    path.write_text(f"version: {secret}\nexchanges: []\n", encoding="utf-8")
    with pytest.raises(RecordingInvalid) as excinfo:
        replay(path)
    assert secret not in "".join(traceback.format_exception(excinfo.value))
