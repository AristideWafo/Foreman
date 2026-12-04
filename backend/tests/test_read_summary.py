"""Régression (éval live, P2-1) : le modèle annonçait « 9 groupes en échec » puis « 14 » pour 15
lectures. Les comptes d'une ronde sont calculés par le code et envoyés avec les résultats."""

import json
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

from foreman.bootstrap.provider import agent_loop
from foreman.core.gateway.errors import CallFailed
from foreman.core.ports import ToolCall
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import MAX_READS_PER_ROUND, TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore
from support import ModelReply, ProviderModel, make_planner, stream_events


class InventoryModel(ProviderModel):
    """Une ronde de lectures au-delà de la limite, puis du texte ; garde les messages reçus."""

    def __init__(self) -> None:
        self.seen: list[Any] = []

    async def stream(self, messages: Any, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        self.seen = list(messages)
        names = ["gitlab.get_project", *["gitlab.list_groups"] * MAX_READS_PER_ROUND]
        calls = tuple(ToolCall(n, {}, f"c{i}") for i, n in enumerate(names))
        reply = ModelReply("Bilan.") if len(messages) > 1 else ModelReply("", calls)
        for event in stream_events(reply):
            yield event


class GetProjectFailsGateway:
    async def read(self, call: Any) -> dict[str, Any]:
        if call.tool == "gitlab.get_project":
            raise CallFailed("adapter_error")
        return {"groups": []}

    async def refuse_read(self, call: Any, code: str) -> None:
        return None


async def test_the_model_receives_counts_computed_by_the_code_with_the_results() -> None:
    model, project_id = InventoryModel(), uuid4()
    service = TurnService(
        agent_loop(model, load_catalog(environment="staging")),
        InMemoryEventLog(), make_planner(), InMemoryProjectStore(),
        GetProjectFailsGateway(),  # type: ignore[arg-type]
    )  # fmt: skip
    await service.run(TurnRequest(DEV_USER_ID, project_id, "inventaire"), service.begin(project_id))

    blocks = model.seen[-1]["content"]
    assert "toolResult" in blocks[0]
    summary = json.loads(blocks[-1]["text"])  # bloc texte après les toolResult
    assert summary["bilan_lectures"] == {
        "demandees": MAX_READS_PER_ROUND + 1,
        "lues": MAX_READS_PER_ROUND - 1,
        "en_erreur": 1,
        "non_interrogees": 1,
    }
