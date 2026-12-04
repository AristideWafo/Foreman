"""Réponses enregistrées de l'API Messages : rejouées dans la boucle, sans réseau."""

import json
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest

from foreman.bootstrap.provider import strands_loop
from foreman.core.ports import ToolCall
from foreman.core.pricing import ModelPrice, Usage
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore
from foreman.infra.llm_recording import RecordingRefused, build_recording, load_recording
from foreman.infra.llm_settings import SecretLlmSettings
from foreman.integrations.anthropic.wire import from_wire
from support import ModelReply, NoReads, ProviderModel, make_planner, stream_events
from test_llm_strands import API_KEY, OneModel, configured_store

REAL_DIR = Path(__file__).parents[2] / "catalog" / "recordings" / "real"


class RecordedMessage(ProviderModel):
    """Rend un `Message` brut enregistré au format de flux (arguments au format de l'API)."""

    def __init__(self, message: dict[str, Any]) -> None:
        self.message = message

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        blocks, u = self.message["content"], self.message["usage"]
        reply = ModelReply(
            "".join(b["text"] for b in blocks if b["type"] == "text"),
            tuple(
                ToolCall(from_wire(b["name"]), b["input"], b["id"])
                for b in blocks
                if b["type"] == "tool_use"
            ),
            Usage("m", u["input_tokens"], u["output_tokens"]),
        )
        for event in stream_events(reply):
            yield event


async def test_s1_passes_through_the_loop_on_a_recorded_response() -> None:
    recording = load_recording(REAL_DIR / "s01-synthetic.json")  # synthétique : voir "synthetic"
    store = await configured_store()
    loop = strands_loop(
        SecretLlmSettings(store),
        load_catalog(environment="staging"),
        models=OneModel(RecordedMessage(recording["message"])),
    )
    prices = {"claude-opus-5-5": ModelPrice(input_usd=Decimal(2), output_usd=Decimal(10))}
    log, project_id = InMemoryEventLog(), uuid4()
    service = TurnService(
        loop, log, make_planner(), InMemoryProjectStore(), NoReads(), prices=prices
    )

    await service.run(
        TurnRequest(DEV_USER_ID, project_id, "Crée Safe Eat"), service.begin(project_id)
    )

    events = [e.model_dump(mode="json") for e in await log.read_after(project_id, 0)]
    assert [e["type"] for e in events] == [
        "message",
        "turn_status",
        "message",
        "card",
        "turn_status",
    ]
    assert len(events[3]["data"]["steps"]) == 8 and events[3]["data"]["status"] == "proposed"
    assert events[4]["data"] == {"status": "completed"}


def test_a_recording_with_a_secret_pattern_is_refused(tmp_path: Path) -> None:
    leaking = {"version": 1, "message": {"content": [{"type": "text", "text": f"clé {API_KEY}"}]}}
    path = tmp_path / "fuite.json"
    path.write_text(json.dumps(leaking), encoding="utf-8")
    with pytest.raises(RecordingRefused) as refused:
        load_recording(path)
    assert API_KEY not in str(refused.value)
    # À l'écriture, le motif est masqué avant le contrôle : l'enregistrement produit est propre.
    message = {"usage": {"input_tokens": 1}, "content": [{"type": "text", "text": API_KEY}]}
    built = build_recording("m", message, last_user_sha256="0" * 64)
    assert API_KEY not in json.dumps(built)


def test_committed_recordings_are_clean() -> None:
    for path in REAL_DIR.glob("*.json"):
        load_recording(path)
