"""Frontière d'envoi au modèle : masquage, choix de la boucle, écritures jamais exposées."""

import os
from collections.abc import Sequence
from uuid import uuid4

import pytest

from foreman.bootstrap.provider import build_prompt, choose_loop, read_tool_definitions
from foreman.core.events import ERROR_MESSAGES
from foreman.core.ports import AgentLoop, AgentOutcome, AgentTurn, ConversationMessage
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore
from foreman.infra.secrets import InMemorySecretStore, Keyring
from foreman.integrations.anthropic.models import load_connector
from support import ModelReply, NoReads, loop_for, make_planner
from test_llm_strands import API_KEY, configured_store

PASSWORD = "hunter2-tres-secret"  # noqa: S105


class SpyProvider:
    def __init__(self) -> None:
        self.seen: list[str] = []

    async def complete(self, messages: Sequence[ConversationMessage]) -> ModelReply:
        self.seen.extend(m.text for m in messages)
        return ModelReply(text="ok")


class NamedLoop:
    def __init__(self) -> None:
        self.turns = 0

    async def run(self, turn: AgentTurn) -> AgentOutcome:
        self.turns += 1
        return AgentOutcome(text="rejeu")


async def run_turn(loop: AgentLoop, message: str) -> list[dict[str, object]]:
    log, project_id = InMemoryEventLog(), uuid4()
    service = TurnService(loop, log, make_planner(), InMemoryProjectStore(), NoReads())
    await service.run(TurnRequest(DEV_USER_ID, project_id, message), service.begin(project_id))
    return [e.model_dump(mode="json") for e in await log.read_after(project_id, 0)]


async def test_the_model_only_sees_masked_history() -> None:
    spy = SpyProvider()
    await run_turn(loop_for(spy), f"voici password={PASSWORD} et la clé {API_KEY}")
    sent = " ".join(spy.seen)
    assert PASSWORD not in sent and API_KEY not in sent and "[masqué]" in sent


async def test_ci_and_eval_force_the_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    replay, store = NamedLoop(), await configured_store()
    catalog = load_catalog(environment="staging")
    monkeypatch.setenv("CI", "true")
    assert choose_loop(replay, store, force_replay=False, catalog=catalog) is replay
    monkeypatch.delenv("CI")
    assert choose_loop(replay, store, force_replay=True, catalog=catalog) is replay
    assert choose_loop(replay, store, force_replay=False, catalog=catalog) is not replay


async def test_without_a_configured_model_the_turn_fails_visibly_instead_of_replaying(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Régression (éval live) : sans clé en base, hors CI/EVAL, le rejeu servait le même plan
    « Safe Eat » à toute demande, sans avertissement."""
    monkeypatch.delenv("CI", raising=False)
    replay = NamedLoop()
    empty = InMemorySecretStore(Keyring.of(os.urandom(32)))
    catalog = load_catalog(environment="staging")
    loop = choose_loop(replay, empty, force_replay=False, catalog=catalog)
    events = await run_turn(loop, "Crée Safe Eat")
    assert [e["type"] for e in events[2:]] == ["error", "turn_status"]
    assert events[2]["data"] == {
        "code": "llm_not_configured",
        "message": ERROR_MESSAGES["llm_not_configured"],
    }
    assert replay.turns == 0


def test_the_declared_model_list_has_prices() -> None:
    models = load_connector().models
    assert models and all(m.input_usd > 0 and m.output_usd > 0 for m in models)


def test_writes_are_described_in_the_prompt_and_never_offered_as_tools() -> None:
    catalog = load_catalog(environment="staging")
    names = {t["name"] for t in read_tool_definitions(catalog)}
    assert "gitlab__list_groups" in names and not any("create_" in n for n in names)
    assert "gitlab.create_project(" in build_prompt(catalog)
