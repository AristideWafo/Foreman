"""Filet de la refonte de la boucle (#371) : le `TurnService` vu de l'extérieur.

Les assertions ne portent que sur des contrats publics : flux d'événements, audit, appels reçus par
l'adaptateur (derrière la vraie gateway), requêtes reçues par un faux modèle Strands et journaux.
Quand la boucle deviendra un `strands.Agent`, seul `Bench.__init__` change, pas les assertions.

Déjà couvert ailleurs, non répété : plan sans lecture, plan invalide, outil inconnu, verrou de tour
(`test_turn`) ; refus du planning (`test_planning`) ; budgets de jetons, coût et durée d'une réponse
(`test_turn_budget`) ; `ask_user` invalide et message libre (`test_free_message`) ; masquage et
enveloppe non fiable (`test_llm_strands`).

Non figé ici : le bilan `bilan_lectures` (`test_read_summary`), que le chemin Strands actuel
n'envoie pas au modèle.
"""

import asyncio
import copy
import json
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from typing import Any

import pytest
from pydantic import JsonValue
from strands.models import Model

from foreman.bootstrap.provider import build_prompt, read_tool_definitions
from foreman.bootstrap.provider_switch import strands_provider
from foreman.core.gateway.pipeline import ToolGateway
from foreman.core.planning import Planner
from foreman.core.ports import AdapterError, AdapterResult, PermissionMissing
from foreman.core.store import DEV_USER_ID, AuditEntry
from foreman.core.turn import TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore, in_memory_stores
from foreman.infra.llm_settings import SecretLlmSettings
from foreman.integrations.anthropic.models import model_prices
from foreman.integrations.dns.simulated import SimulatedDns
from foreman.integrations.gitlab.simulated import SimulatedGitLab
from foreman.integrations.server.simulated import SimulatedServer
from support import dev_members
from test_llm_strands import configured_store

LIST_GROUPS = "gitlab.list_groups"
LIST_PROJECTS = "gitlab.list_projects"
READ = (LIST_GROUPS, {})
OTHER_READ = (LIST_PROJECTS, {"group_id": 1000})
PLAN = (
    "propose_plan",
    {
        "title": "Plan",
        "summary": "Résumé",
        "environment": "staging",
        "skills": [],
        "stack_json": "{}",
        "steps": [
            {
                "title": "Lister",
                "tool": "dns.list_records",
                "params_json": '{"environment": "staging"}',
            }
        ],
    },
)
ASK = (
    "ask_user",
    {"questions": [{"field": "environment", "prompt": "Lequel ?", "suggestions": []}]},
)

Reply = list[dict[str, Any]]


def reply(
    text: str = "", *calls: tuple[str, Mapping[str, Any]], tokens: tuple[int, int] = (10, 5)
) -> Reply:
    """Une réponse du modèle, au format de flux Strands."""
    events: Reply = [{"messageStart": {"role": "assistant"}}]
    if text:
        events += [
            {"contentBlockStart": {"start": {}}},
            {"contentBlockDelta": {"delta": {"text": text}}},
            {"contentBlockStop": {}},
        ]
    for index, (name, arguments) in enumerate(calls):
        use = {"toolUseId": f"toolu_{index}", "name": name.replace(".", "__")}
        events += [
            {"contentBlockStart": {"start": {"toolUse": use}}},
            {"contentBlockDelta": {"delta": {"toolUse": {"input": json.dumps(arguments)}}}},
            {"contentBlockStop": {}},
        ]
    usage = {"inputTokens": tokens[0], "outputTokens": tokens[1], "totalTokens": sum(tokens)}
    return [
        *events,
        {"messageStop": {"stopReason": "tool_use" if calls else "end_turn"}},
        {"metadata": {"usage": usage, "metrics": {"latencyMs": 0}}},
    ]


class ScriptedModel(Model):
    """Faux modèle Strands : rejoue les réponses dans l'ordre (la dernière se répète) et garde une
    copie de chaque requête. Une réponse qui est une exception est levée."""

    def __init__(self, *replies: Reply | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[dict[str, Any]] = []

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def stream(
        self,
        messages: Any,
        tool_specs: Any = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        self.requests.append({"messages": copy.deepcopy(messages), "tools": tool_specs})
        scripted = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(scripted, Exception):
            raise scripted
        for event in scripted:
            yield event


class StalledModel(ScriptedModel):
    """Commence à répondre puis se tait."""

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        yield {"messageStart": {"role": "assistant"}}
        yield {"contentBlockDelta": {"delta": {"text": "début de réponse"}}}
        await asyncio.Event().wait()


class OneModel:
    def __init__(self, model: Model) -> None:
        self.model = model

    @asynccontextmanager
    async def open(self, api_key: str, model_id: str) -> AsyncIterator[Model]:
        yield self.model


class RecordingAdapter:
    """GitLab simulé qui note les appels reçus et leur recouvrement ; pannes et contenu au choix."""

    def __init__(
        self,
        gitlab: SimulatedGitLab,
        failures: Mapping[str, Exception] | None = None,
        output: dict[str, JsonValue] | None = None,
    ) -> None:
        self.gitlab = gitlab
        self.failures = failures or {}
        self.output = output
        self.calls: list[tuple[str, dict[str, JsonValue]]] = []
        self.running = 0
        self.overlap = False

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        self.calls.append((tool, dict(params)))
        self.running += 1
        self.overlap = self.overlap or self.running > 1
        try:
            await asyncio.sleep(0)
            if tool in self.failures:
                raise self.failures[tool]
            if self.output is not None:
                return AdapterResult(output=self.output)
            return await self.gitlab.execute(tool, params, idempotency_key)
        finally:
            self.running -= 1


class HangingAdapter:
    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        await asyncio.Event().wait()
        raise AssertionError("inatteignable")


class ManualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class LateModel(ScriptedModel):
    """Répond quand il ne reste presque plus de temps au tour (horloge avancée à la main)."""

    def __init__(self, clock: ManualClock, at: float, *replies: Reply) -> None:
        super().__init__(*replies)
        self.clock, self.at = clock, at

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        self.clock.now = self.at
        async for event in super().stream(*args, **kwargs):
            yield event


class Bench:
    """SEUL endroit qui connaît la construction du `TurnService`."""

    def __init__(
        self,
        model: ScriptedModel,
        *,
        failures: Mapping[str, Exception] | None = None,
        output: dict[str, JsonValue] | None = None,
        gitlab: Any = None,
        limits: Mapping[str, Any] | None = None,
        **service_options: Any,
    ) -> None:
        catalog = load_catalog(environment="staging")
        budgets = catalog.policy.budgets
        per_turn = budgets.per_turn.model_copy(update=dict(limits or {}))
        policy = catalog.policy.model_copy(
            update={"budgets": budgets.model_copy(update={"per_turn": per_turn})}
        )
        catalog = replace(catalog, policy=policy)
        self.model = model
        self.projects = InMemoryProjectStore()
        _, self.stores = in_memory_stores(projects=self.projects)
        self.log = InMemoryEventLog()
        simulated = SimulatedGitLab.from_referentiel(catalog.referentiels["gitlab-groups"].data)
        self.adapter = RecordingAdapter(simulated, failures, output)
        gateway = ToolGateway(
            catalog=catalog,
            stores=self.stores,
            adapters={
                "gitlab": gitlab or self.adapter,
                "dns": SimulatedDns.from_referentiel(catalog.referentiels["infra-staging"].data),
                "server": SimulatedServer(),
            },
            members=dev_members(),
        )
        self._build = lambda settings: TurnService(
            strands_provider(
                settings,
                read_tool_definitions(catalog),
                build_prompt(catalog),
                models=OneModel(model),  # type: ignore[arg-type]
            ),
            self.log,
            Planner(catalog, self.stores.plans, self.stores.registry),
            self.projects,
            gateway,
            prices=model_prices(),
            **service_options,
        )

    async def play(self, message: str = "liste mes groupes") -> list[dict[str, Any]]:
        service = self._build(SecretLlmSettings(await configured_store()))
        self.project_id = (await self.projects.create("p")).id
        turn = service.run(
            TurnRequest(DEV_USER_ID, self.project_id, message), service.begin(self.project_id)
        )
        await asyncio.wait_for(turn, timeout=5)
        service.begin(self.project_id)  # quelle que soit l'issue, le projet est libéré
        events = await self.log.read_after(self.project_id, 0)
        assert [e.seq for e in events] == list(range(1, len(events) + 1))
        return [e.model_dump(mode="json") for e in events]

    async def audit(self) -> list[AuditEntry]:
        return list(await self.stores.audit.list_for_project(self.project_id))


def shape(events: Sequence[Mapping[str, Any]]) -> list[str]:
    """Après le message utilisateur et `running` : une étiquette courte par événement, en ordre."""
    assert [e["type"] for e in events[:2]] == ["message", "turn_status"]
    assert events[1]["data"] == {"status": "running"}
    labels = []
    for e in events[2:]:
        data = e["data"]
        match e["type"]:
            case "tool_call":
                labels.append(f"{data['tool']}:{data.get('code', data['outcome'])}")
            case "card":
                labels.append(f"card:{data['kind']}")
            case "error":
                labels.append(f"error:{data['code']}")
            case "turn_status":
                labels.append(data["status"])
            case other:
                labels.append(other)
    return labels


def tool_results(request: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [b["toolResult"] for b in request["messages"][-1]["content"] if "toolResult" in b]


async def test_reads_run_in_order_one_by_one_are_audited_and_only_the_final_text_is_shown() -> None:
    bench = Bench(
        ScriptedModel(reply("Je regarde.", READ, OTHER_READ), reply("Voilà.")),
    )
    events = await bench.play()

    assert shape(events) == [f"{LIST_GROUPS}:ok", f"{LIST_PROJECTS}:ok", "message", "completed"]
    assert events[2]["data"] == {"tool": LIST_GROUPS, "outcome": "ok"}  # ni paramètres ni contenu
    assert events[4]["data"] == {"role": "assistant", "text": "Voilà."}  # pas « Je regarde. »
    assert len({e["turn_id"] for e in events}) == 1
    assert [tool for tool, _ in bench.adapter.calls] == [LIST_GROUPS, LIST_PROJECTS]
    assert not bench.adapter.overlap
    rows = sorted(await bench.audit(), key=lambda r: str(r.tool))
    assert [(r.tool, r.decision, r.rule_id) for r in rows] == [
        (LIST_GROUPS, "executed", "R1-lecture"),
        (LIST_PROJECTS, "executed", "R1-lecture"),
    ]
    assert {(r.actor_kind, r.actor) for r in rows} == {("user", str(DEV_USER_ID))}
    assert all(set(r.result_redacted or {}) == {"bytes"} for r in rows)
    first, second = bench.model.requests
    assert [(r["toolUseId"], r["status"]) for r in tool_results(second)] == [
        ("toolu_0", "success"),
        ("toolu_1", "success"),
    ]
    offered = {t["name"] for t in first["tools"]}
    assert {"propose_plan", "ask_user", "gitlab__list_groups"} <= offered
    assert not any("create_" in name for name in offered)


@pytest.mark.parametrize(
    "calls",
    [
        [("gitlab.create_group", {"parent_group_id": 1000, "name": "X", "path": "x"})],
        [READ, PLAN],  # lecture mêlée à un plan : ni lecture ni carte
    ],
    ids=["write", "read-and-plan"],
)
async def test_a_write_or_a_mixed_reply_executes_nothing(
    calls: list[tuple[str, Mapping[str, Any]]],
) -> None:
    bench = Bench(ScriptedModel(reply("", *calls), reply("Suite.")))
    events = await bench.play()

    assert shape(events) == ["error:unknown_tool", "failed"]
    assert bench.adapter.calls == [] and await bench.audit() == []
    assert len(bench.model.requests) == 1


@pytest.mark.parametrize(
    ("call", "card"), [(PLAN, "card:plan"), (ASK, "card:clarification")], ids=["plan", "ask_user"]
)
async def test_a_plan_or_a_question_after_a_read_ends_the_turn_without_calling_the_model_again(
    call: tuple[str, Mapping[str, Any]], card: str
) -> None:
    bench = Bench(ScriptedModel(reply("", READ), reply("Voici.", call), reply("En trop.")))
    events = await bench.play()

    assert shape(events) == [f"{LIST_GROUPS}:ok", "message", card, "completed"]
    assert len(bench.model.requests) == 2
    assert [tool for tool, _ in bench.adapter.calls] == [LIST_GROUPS]
    assert [r.tool for r in await bench.audit()] == [LIST_GROUPS]  # rien d'autre n'est exécuté
    data = events[4]["data"]
    if data["kind"] == "plan":
        assert data["status"] == "proposed" and data["plan_hash"].startswith("sha256:")
    else:
        stored = await bench.projects.get_open_questions(bench.project_id)
        assert [(q.field, q.status) for q in stored] == [("environment", "open")]


async def test_a_missing_right_finishes_the_round_then_stops_on_a_permission_card() -> None:
    bench = Bench(
        ScriptedModel(reply("Je regarde.", READ, OTHER_READ), reply("En trop.")),
        failures={LIST_GROUPS: PermissionMissing("gitlab", "read_api")},
    )
    events = await bench.play()

    assert shape(events) == [
        f"{LIST_GROUPS}:permission_missing",
        f"{LIST_PROJECTS}:ok",
        "card:permission",
        "completed",
    ]
    assert events[4]["data"]["tool"] == LIST_GROUPS
    assert len(bench.model.requests) == 1
    rows = {r.tool: (r.decision, r.result_redacted or {}) for r in await bench.audit()}
    assert rows[LIST_GROUPS] == ("error", {"code": "permission_missing"})
    assert rows[LIST_PROJECTS][0] == "executed"


@pytest.mark.parametrize(
    ("limits", "tokens", "reads", "model_calls", "used"),
    [
        ({}, (10, 5), 5, 6, "appels d'outils 5 sur 5"),
        ({"max_model_calls": 2}, (10, 5), 2, 2, "appels au modèle 2 sur 2"),
        ({"max_tokens": 100}, (60, 0), 1, 2, "jetons 120 sur 100"),  # cumul des deux réponses
    ],
    ids=["five-rounds", "model-calls", "tokens"],
)
async def test_a_read_loop_stops_at_its_limit_and_runs_nothing_more(
    limits: dict[str, Any], tokens: tuple[int, int], reads: int, model_calls: int, used: str
) -> None:
    bench = Bench(ScriptedModel(reply("", READ, tokens=tokens)), limits=limits)
    events = await bench.play()

    expected = [f"{LIST_GROUPS}:ok"] * reads + ["message", "error:budget_exceeded", "failed"]
    assert shape(events) == expected
    assert events[-3]["data"]["text"] == (
        f"Budget du tour dépassé ({used}). L'agent s'arrête sans autre action."
    )
    assert len(bench.model.requests) == model_calls
    assert len(bench.adapter.calls) == reads == len(await bench.audit())


async def test_a_read_that_outlives_the_turn_deadline_stops_on_the_duration_budget() -> None:
    clock = ManualClock()
    model = LateModel(clock, 59.95, reply("", READ))
    bench = Bench(model, gitlab=HangingAdapter(), limits={"max_seconds": 60}, clock=clock)
    events = await bench.play()

    assert shape(events) == ["message", "error:budget_exceeded", "failed"]
    assert len(model.requests) == 1


async def test_a_stream_that_stalls_fails_the_turn_and_shows_no_partial_text() -> None:
    bench = Bench(StalledModel(), provider_timeout_s=0.1)
    events = await bench.play()

    assert shape(events) == ["error:internal_error", "failed"]
    assert "début de réponse" not in json.dumps(events, ensure_ascii=False)


async def test_nothing_read_sent_or_raised_leaks_into_events_logs_or_the_model(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    host, password = "db.acme.corp", "hunter2-tres-secret"
    token = "glpat-" + "z" * 20
    content, detail = "contenu-lu-confidentiel", "detail-interne-de-panne"
    bench = Bench(
        ScriptedModel(
            reply("", (LIST_GROUPS, {"search": "host-1"}), OTHER_READ),
            reply("", READ),
            RuntimeError(f"{detail} {token}"),
        ),
        failures={LIST_PROJECTS: AdapterError(f"{detail} {token}")},
        output={"groups": [{"name": f"{content} {token}"}]},
    )
    events = await bench.play(f"cherche {host} password={password}")

    assert shape(events) == [
        f"{LIST_GROUPS}:ok",
        f"{LIST_PROJECTS}:adapter_error",
        f"{LIST_GROUPS}:ok",
        "error:internal_error",
        "failed",
    ]
    # L'alias du modèle est rétabli avant la gateway.
    assert bench.adapter.calls[0] == (LIST_GROUPS, {"search": host})
    sent = json.dumps(bench.model.requests, ensure_ascii=False)
    for secret in (host, password, token, detail):
        assert secret not in sent
    assert content in sent and "untrusted_data" in sent
    shown = json.dumps(events[1:], ensure_ascii=False)  # le 1er événement est la saisie elle-même
    audited = repr(await bench.audit())
    for secret in (host, password, token, content, detail):
        assert secret not in shown and secret not in caplog.text
    for secret in (password, token, content, detail):
        assert secret not in audited


async def test_aliases_in_the_final_text_are_restored_for_the_user() -> None:
    bench = Bench(ScriptedModel(reply("J'ai vu host-1.")))
    events = await bench.play("état de db.acme.corp ?")

    assert events[2]["data"]["text"] == "J'ai vu db.acme.corp."
