"""Aides communes aux tests : un planificateur réel sur le catalogue du dépôt et la mémoire."""

import json
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from pydantic import JsonValue
from strands.models import Model

from foreman.bootstrap.provider import agent_loop, replay_loop
from foreman.core.catalog import Catalog
from foreman.core.identity import Member, Principal
from foreman.core.planning import Planner
from foreman.core.ports import AgentLoop, ConversationMessage, ToolCall
from foreman.core.pricing import Usage
from foreman.core.store import DEV_USER_ID
from foreman.infra.file_catalog import catalog_dir_from_env, load_catalog
from foreman.infra.in_memory import InMemoryMemberStore, in_memory_stores
from foreman.integrations.anthropic.wire import from_wire, to_wire
from foreman.integrations.strands.replay import ReplayModel


def mechanics_catalog(path: Path | None = None) -> Catalog:
    """Le catalogue du dépôt, `create_project` rendu `compensable` : le moteur, la gateway et les
    plans s'éprouvent sans l'accord admin que R8 impose à l'irréversible (testé à part)."""
    catalog = load_catalog(path, environment="staging")
    tool = catalog.tools["gitlab.create_project"].model_copy(
        update={"reversibility": "compensable"}
    )
    return replace(catalog, tools={**catalog.tools, tool.tool: tool})


def repository(path: str, name: JsonValue = None, parent: JsonValue = 1001) -> dict[str, JsonValue]:
    """Paramètres d'un `gitlab.create_project` dans un groupe du référentiel."""
    return {
        "parent_group_id": parent,
        "name": path if name is None else name,
        "path": path,
        "boilerplate": "go-api",
    }


def make_planner() -> Planner:
    """À appeler dans un test (le dossier du catalogue vient de la fixture `catalog_dir_env`)."""
    catalog = load_catalog(environment="staging")
    return Planner(catalog, (s := in_memory_stores()[1]).plans, s.registry)


def user(*texts: str) -> list[ConversationMessage]:
    """Un historique de messages utilisateur (le dernier est celui du tour)."""
    return [ConversationMessage("user", text) for text in texts]


DEV_PRINCIPAL = Principal(user_id=DEV_USER_ID, name="dev", role="developer")

# Seuls team_admin et org_admin valident un plan (#248) : les tests valident avec cet admin.
# Limite : `dev_members()` garde `dev` développeur ; ce principal ne sert qu'aux appels de service.
ADMIN_PRINCIPAL = Principal(user_id=DEV_USER_ID, name="dev", role="team_admin")


def dev_members() -> InMemoryMemberStore:
    """Droits du mode `none` : `dev` est développeur (la gateway relit ce rôle)."""
    return InMemoryMemberStore([Member("dev", "developer", DEV_USER_ID)])


class NoReads:
    """Gateway des tests qui n'attendent aucune lecture : en demander une est un échec."""

    async def read(self, call: object) -> dict[str, JsonValue]:
        raise AssertionError("lecture inattendue")


@dataclass(frozen=True, slots=True)
class ModelReply:
    """La réponse scriptée d'un faux modèle."""

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None  # absent : aucun coût


class ScriptedProvider(Protocol):
    async def complete(self, messages: Sequence[ConversationMessage]) -> ModelReply: ...


class ProviderModel(Model):
    """Faux `Model` Strands sur un faux « fournisseur » : il reçoit les textes de l'historique et
    sa réponse repart au format de flux. Aussi sa propre `ModelSource`."""

    def __init__(self, provider: ScriptedProvider) -> None:
        self.provider = provider
        self.model_id: str | None = None

    @asynccontextmanager
    async def open(self) -> AsyncIterator[tuple[Model, str | None]]:
        yield self, "modele-test"

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def stream(self, messages: Any, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        history = [
            ConversationMessage(m["role"], "".join(b.get("text", "") for b in m["content"]))
            for m in messages
        ]
        reply = await self.provider.complete(history)
        for event in stream_events(reply, rounds=len(messages)):
            yield event


def stream_events(reply: ModelReply, rounds: int = 0) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [{"messageStart": {"role": "assistant"}}]
    if reply.text:
        events += [{"contentBlockDelta": {"delta": {"text": reply.text}}}, {"contentBlockStop": {}}]
    for i, call in enumerate(reply.tool_calls):
        use = {"toolUseId": call.id or f"call_{rounds}_{i}", "name": to_wire(call.name)}
        encoded = json.dumps(call.arguments)
        events += [
            {"contentBlockStart": {"start": {"toolUse": use}}},
            {"contentBlockDelta": {"delta": {"toolUse": {"input": encoded}}}},
            {"contentBlockStop": {}},
        ]
    events.append({"messageStop": {"stopReason": "tool_use" if reply.tool_calls else "end_turn"}})
    if (u := reply.usage) is not None:
        usage: Mapping[str, int] = {"inputTokens": u.input_tokens, "outputTokens": u.output_tokens}
        events.append({"metadata": {"usage": usage}})
    return events


def loop_for(provider: ScriptedProvider) -> AgentLoop:
    """La vraie boucle (prompt, outils, gardes) sur un faux modèle."""
    return agent_loop(ProviderModel(provider), load_catalog(environment="staging"))


def replayed_loop() -> AgentLoop:
    """La boucle du rejeu (CI, EVAL), comme `configure` la compose."""
    return replay_loop(load_catalog(environment="staging"), catalog_dir_from_env())


async def model_reply(model: Model, *texts: str) -> ModelReply:
    """La réponse d'un `Model` à des messages utilisateur, relue au format du catalogue."""
    messages: Any = [{"role": "user", "content": [{"text": t}]} for t in texts]
    text, calls = "", []
    async for event in model.stream(messages):
        if use := event.get("contentBlockStart", {}).get("start", {}).get("toolUse"):
            calls.append([use["toolUseId"], from_wire(use["name"]), ""])
        delta = event.get("contentBlockDelta", {}).get("delta", {})
        text += delta.get("text", "")
        if "toolUse" in delta:
            calls[-1][2] += delta["toolUse"]["input"]
    return ModelReply(text, tuple(ToolCall(n, json.loads(a), i) for i, n, a in calls))


async def recorded_reply(*texts: str) -> ModelReply:
    return await model_reply(ReplayModel.from_dir(catalog_dir_from_env(), to_wire=to_wire), *texts)
