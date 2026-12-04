"""Défauts de `strands.Agent` neutralisés par la boucle (ADR 0006, spike `strands-boucle.md`).

Déjà figé par `test_turn_contract` (non répété) : écriture ou plan mêlé à une lecture (arrêt sans
rappel du modèle), cinq rondes et budgets, droit manquant, délai, fuites d'un tour ordinaire.
"""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from pydantic import SecretStr
from strands.models import Model

from foreman.bootstrap.provider import anthropic_models, strands_loop
from foreman.core.llm import LLM_KEY_ID, LLM_KEY_KIND, LLM_MODEL_ID, LLM_MODEL_KIND
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import REFUSAL_TEXT, TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore
from foreman.infra.llm_settings import SecretLlmSettings
from foreman.infra.secrets import InMemorySecretStore, Keyring
from foreman.integrations.anthropic.models import model_prices
from foreman.integrations.strands.loop import ModelFactory
from support import make_planner

API_KEY = "sk-ant-api03-cle-de-test-0123456789abcdef"
MARKER = "contenu-confidentiel"


async def configured_store() -> InMemorySecretStore:
    store = InMemorySecretStore(Keyring.of(os.urandom(32)))
    await store.put(LLM_KEY_ID, LLM_KEY_KIND, SecretStr(API_KEY), created_by="test")
    await store.put(LLM_MODEL_ID, LLM_MODEL_KIND, SecretStr("claude-opus-5-5"), created_by="test")
    return store


class OneModel:
    def __init__(self, model: Model) -> None:
        self.model = model

    @asynccontextmanager
    async def open(self, api_key: str, model_id: str) -> AsyncIterator[Model]:
        yield self.model


def read_call(raw_input: str = "{}", stop: str = "tool_use") -> list[dict[str, Any]]:
    use = {"toolUseId": "toolu_1", "name": "gitlab__list_groups"}
    return [
        {"contentBlockStart": {"start": {"toolUse": use}}},
        {"contentBlockDelta": {"delta": {"toolUse": {"input": raw_input}}}},
        {"contentBlockStop": {}},
        {"messageStop": {"stopReason": stop}},
    ]


class Replies(Model):
    """Les réponses dans l'ordre ; `None` : le modèle se tait."""

    def __init__(self, *replies: list[dict[str, Any]] | None) -> None:
        self.replies = list(replies)
        self.calls = 0

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def stream(self, *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
        self.calls += 1
        reply = self.replies.pop(0)
        if reply is None:
            await asyncio.Event().wait()
        for event in reply or []:
            yield event


class Reads:
    """Gateway qui compte les lectures ; `error` : défaut inattendu."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    async def read(self, call: Any) -> dict[str, Any]:
        self.calls += 1
        if self.error:
            raise self.error
        return {"groups": []}


async def play(
    models: ModelFactory, gateway: Reads, **options: Any
) -> list[tuple[str, dict[str, Any]]]:
    store = await configured_store()
    loop = strands_loop(
        SecretLlmSettings(store), load_catalog(environment="staging"), models=models
    )
    log, project_id = InMemoryEventLog(), uuid4()
    service = TurnService(
        loop,
        log,
        make_planner(),
        InMemoryProjectStore(),
        gateway,  # type: ignore[arg-type]
        prices=model_prices(),
        **options,
    )
    turn = service.run(TurnRequest(DEV_USER_ID, project_id, "liste"), service.begin(project_id))
    await asyncio.wait_for(turn, timeout=5)
    events = await log.read_after(project_id, 0)
    return [(e.type, e.data.model_dump(mode="json", exclude_none=True)) for e in events[2:]]


FAILED = [("error", "internal_error"), ("turn_status", "failed")]


def codes(events: list[tuple[str, dict[str, Any]]]) -> list[tuple[str, str]]:
    return [(kind, data.get("code") or data.get("status", "")) for kind, data in events]


@pytest.mark.parametrize(
    "reply",
    [
        read_call(f'{{"search": "{MARKER}'),  # JSON tronqué : Strands exécuterait avec `{}`
        read_call(f'["{MARKER}"]'),
        read_call(stop="max_tokens"),
        [{"messageStop": {"stopReason": "tool_use"}}],  # Strands rappellerait le modèle
    ],
    ids=["invalid-json", "not-an-object", "max-tokens", "tool-use-without-call"],
)
async def test_an_unreliable_reply_runs_nothing_is_not_retried_and_logs_no_content(
    reply: list[dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    model, gateway = Replies(reply), Reads()
    events = await play(OneModel(model), gateway)

    assert codes(events) == FAILED
    assert (model.calls, gateway.calls) == (1, 0)
    assert MARKER not in caplog.text
    # Même au niveau ERROR, rien de Strands ne sort (arguments, noms d'outils, exceptions).
    assert not logging.getLogger("strands.tools.executors._executor").isEnabledFor(logging.CRITICAL)


@pytest.mark.parametrize("stop", ["refusal", "content_filtered", "guardrail_intervened"])
async def test_a_refused_reply_completes_with_a_fixed_text_and_runs_nothing(
    stop: str,
) -> None:
    refused = [{"contentBlockDelta": {"delta": {"text": MARKER}}}, *read_call(stop=stop)]
    gateway = Reads()
    events = await play(OneModel(Replies(refused)), gateway)

    assert events[0] == ("message", {"role": "assistant", "text": REFUSAL_TEXT})
    assert codes(events[1:]) == [("turn_status", "completed")]
    assert gateway.calls == 0 and MARKER not in json.dumps(events)


async def test_an_unexpected_read_defect_reaches_neither_the_model_nor_the_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Strands enverrait « Error: <message> » au modèle et le rappellerait."""
    caplog.set_level(logging.DEBUG)
    model, gateway = Replies(read_call()), Reads(RuntimeError(MARKER))
    events = await play(OneModel(model), gateway)

    assert codes(events) == FAILED
    assert (model.calls, gateway.calls) == (1, 1)
    assert MARKER not in caplog.text


async def test_a_deadline_on_the_second_call_is_still_a_duration_stop() -> None:
    """À partir du 2e appel, Strands emballe l'exception dans `EventLoopException`."""
    now = [0.0]

    class LateReads(Reads):
        async def read(self, call: Any) -> dict[str, Any]:
            now[0] = 119.95  # il reste 50 ms au tour
            return await super().read(call)

    events = await play(OneModel(Replies(read_call(), None)), LateReads(), clock=lambda: now[0])

    assert codes(events)[1:] == [
        ("message", ""),
        ("error", "budget_exceeded"),
        ("turn_status", "failed"),
    ]


class Throttled(httpx2.AsyncBaseTransport):
    """Refuse (429) en répétant la clé reçue, comme le ferait un serveur bavard."""

    def __init__(self) -> None:
        self.requests: list[httpx2.Request] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        echoed = request.headers.get("x-api-key", "")
        return httpx2.Response(429, json={"type": "error", "error": {"message": f"clé {echoed}"}})


async def test_the_real_model_is_requested_once_and_its_error_never_leaks(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Ni les 6 tentatives de Strands ni les réessais du SDK Anthropic."""
    caplog.set_level(logging.DEBUG)
    transport = Throttled()
    async with httpx2.AsyncClient(transport=transport) as http:
        events = await play(anthropic_models(http_client=http), Reads())

    assert codes(events) == FAILED
    assert len(transport.requests) == 1
    body = json.loads(transport.requests[0].content)
    assert body["output_config"] == {"effort": "medium"} and body["tool_choice"] == {"type": "auto"}
    strict = {t["name"] for t in body["tools"] if t.get("strict")}
    assert strict == {"propose_plan", "ask_user"}
    assert API_KEY not in json.dumps(events) + caplog.text
