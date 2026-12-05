"""Boucle d'agent d'un tour sur un `strands.Agent` neuf (port `AgentLoop`, ADR 0006).

La gateway reste le seul chemin : les seuls outils donnés à Strands sont les lectures, écrits à la
main, qui appellent `Gateway.read`. Une réponse qui demande autre chose (écriture, `propose_plan`,
`ask_user`, nom inconnu) arrête la boucle et rien n'est exécuté : le `TurnService` la traite.

Strands ne parle jamais au vrai modèle : `_GuardedModel` s'intercale. Il lit la réponse en entier,
sous délai, la valide et ne rend à Strands qu'un flux reconstruit (arguments JSON valides, texte
masqué). Défauts du SDK coupés (spike `docs/spikes/strands-boucle.md`) : journaux, tentatives,
concurrence, console, fenêtre glissante, comptage de jetons. Aucune exception de Strands ou du SDK
du modèle ne sort (elle citerait la requête) : elle devient `ProviderFailed`, sans cause.

Strands ne transmet pas `strict: true` des outils : `_StrictAnthropicModel` le remet.
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Collection, Iterator, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Final, Protocol, cast, get_args

import anthropic
import httpx2
from pydantic import JsonValue
from strands import Agent
from strands.agent.conversation_manager import NullConversationManager
from strands.hooks import AfterToolsEvent, BeforeModelCallEvent, BeforeToolsEvent
from strands.models import Model
from strands.models.anthropic import AnthropicModel
from strands.tools.executors import SequentialToolExecutor
from strands.tools.tools import PythonAgentTool
from strands.types.exceptions import EventLoopException

from foreman.core.events import PermissionCardData, ReadErrorCode
from foreman.core.gateway.errors import CallDenied, CallFailed
from foreman.core.gateway.port import ReadCall
from foreman.core.llm import LlmNotConfigured, LlmSettings, ProviderFailed
from foreman.core.planning import canonical_json
from foreman.core.ports import AgentOutcome, AgentTurn, ToolCall
from foreman.core.pricing import Usage
from foreman.core.turn import MAX_READS_PER_ROUND, mask_for_model
from foreman.core.turn_budget import MAX_TOOL_ROUNDS, UnpricedModel

log = logging.getLogger(__name__)
# Strands journalise requêtes, arguments bruts, noms d'outils et messages d'exception, jusqu'au
# niveau ERROR : ses journaux sont coupés en entier.
logging.getLogger("strands").setLevel(logging.CRITICAL + 1)

DEFAULT_EFFORT: Final = "medium"
DEFAULT_MAX_TOKENS: Final = 8192
_ANSWERED: Final = frozenset({"end_turn", "tool_use", "stop_sequence"})
_REFUSED: Final = frozenset({"refusal", "content_filtered", "guardrail_intervened"})
# Texte du message fabriqué par Strands à l'arrêt : jamais publié.
_STOP: Final = "arrêt"


class ModelFactory(Protocol):
    """Ouvre un modèle Strands pour UN appel (clé en clair seulement le temps de l'appel)."""

    def open(self, api_key: str, model_id: str) -> AbstractAsyncContextManager[Model]: ...


class ModelSource(Protocol):
    """Modèle d'UN appel et son identifiant (`None` : rejeu, aucun coût)."""

    def open(self) -> AbstractAsyncContextManager[tuple[Model, str | None]]: ...


class WireCodec(Protocol):
    """Noms d'outils au format de l'API et arguments décodés (fournis par la composition)."""

    def to_wire(self, name: str) -> str: ...

    def decode(self, wire_name: str, raw: Mapping[str, object]) -> ToolCall: ...


class _StrictAnthropicModel(AnthropicModel):
    """`AnthropicModel` qui remet `strict: true`, absent des `ToolSpec` de Strands."""

    def __init__(self, strict_tools: frozenset[str], **config: Any) -> None:
        super().__init__(**config)
        self._strict_tools = strict_tools

    def format_request(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        request = super().format_request(*args, **kwargs)
        for tool in request["tools"]:
            if tool["name"] in self._strict_tools:
                tool["strict"] = True
        return request


class AnthropicModels:
    """Fabrique réelle : `AnthropicModel` de Strands, sur un client fermé après l'appel, sans
    réessai du SDK (chaque requête payante passe par le budget du tour)."""

    def __init__(
        self,
        *,
        strict_tools: Collection[str],
        effort: str = DEFAULT_EFFORT,
        max_tokens: int = DEFAULT_MAX_TOKENS,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        self._strict_tools = frozenset(strict_tools)
        self._effort = effort
        self._max_tokens = max_tokens
        self._http_client = http_client

    @asynccontextmanager
    async def open(self, api_key: str, model_id: str) -> AsyncIterator[Model]:
        client = anthropic.AsyncAnthropic(
            api_key=api_key, max_retries=0, http_client=self._http_client
        )
        try:
            yield _StrictAnthropicModel(
                self._strict_tools,
                client=client,
                model_id=model_id,
                max_tokens=self._max_tokens,
                params={"output_config": {"effort": self._effort}},
            )
        finally:
            if self._http_client is None:
                await client.close()


class ConfiguredModels:
    """`ModelSource` réelle : clé et modèle relus à CHAQUE appel, jamais gardés en attribut."""

    def __init__(self, settings: LlmSettings, factory: ModelFactory) -> None:
        self._settings = settings
        self._factory = factory

    @asynccontextmanager
    async def open(self) -> AsyncIterator[tuple[Model, str | None]]:
        key = await self._settings.api_key()
        model_id = await self._settings.model()
        if key is None or not model_id:
            raise LlmNotConfigured
        async with self._factory.open(key.get_secret_value(), model_id) as model:
            del key
            yield model, model_id


def _tool_specs(tools: Sequence[Mapping[str, Any]]) -> list[Any]:
    """Définitions au format de l'API (`name`, `description`, `input_schema`) -> `ToolSpec`."""
    return [
        {
            "name": t["name"],
            "description": t.get("description") or t["name"],
            "inputSchema": {"json": t["input_schema"]},
        }
        for t in tools
    ]


class _Reply:
    """Agrège les événements de `Model.stream` (texte, blocs `toolUse`, arrêt, usage)."""

    def __init__(self) -> None:
        self.text: list[str] = []
        self.tools: list[tuple[str, str, list[str]]] = []  # (id, nom au format API, json partiel)
        self.stop: str | None = None
        self.usage: Mapping[str, Any] | None = None

    def add(self, event: Mapping[str, Any]) -> None:
        if (start := event.get("contentBlockStart")) is not None:
            use = start.get("start", {}).get("toolUse")
            if use is not None:
                self.tools.append((use.get("toolUseId", ""), use.get("name", ""), []))
        elif (delta := event.get("contentBlockDelta")) is not None:
            d = delta.get("delta", {})
            if "text" in d:
                self.text.append(d["text"])
            elif "toolUse" in d and self.tools:
                self.tools[-1][2].append(d["toolUse"].get("input", ""))
        elif (stop := event.get("messageStop")) is not None:
            self.stop = stop.get("stopReason")
        elif (meta := event.get("metadata")) is not None:
            self.usage = meta.get("usage")

    def arguments(self) -> list[tuple[str, str, dict[str, object]]]:
        """Les appels, arguments décodés. Un appel incomplet ou un JSON invalide fait échouer la
        réponse ENTIÈRE : Strands, lui, remplacerait les arguments par `{}` et exécuterait."""
        calls = []
        for call_id, name, parts in self.tools:
            raw_input = "".join(parts)
            try:
                raw = json.loads(raw_input) if raw_input.strip() else {}
            except ValueError:
                raise ProviderFailed from None
            if not call_id or not name or not isinstance(raw, dict):
                raise ProviderFailed
            calls.append((call_id, name, raw))
        return calls


def _replayed(
    text: str,
    calls: Sequence[tuple[str, str, Mapping[str, object]]],
    usage: Mapping[str, Any] | None,
) -> Iterator[Any]:
    """Le seul flux que Strands voit : reconstruit à partir de la réponse validée."""
    yield {"messageStart": {"role": "assistant"}}
    if text:
        yield {"contentBlockStart": {"start": {}}}
        yield {"contentBlockDelta": {"delta": {"text": text}}}
        yield {"contentBlockStop": {}}
    for call_id, name, arguments in calls:
        yield {"contentBlockStart": {"start": {"toolUse": {"toolUseId": call_id, "name": name}}}}
        encoded = json.dumps(arguments, ensure_ascii=False)
        yield {"contentBlockDelta": {"delta": {"toolUse": {"input": encoded}}}}
        yield {"contentBlockStop": {}}
    yield {"messageStop": {"stopReason": "tool_use" if calls else "end_turn"}}
    if usage is not None:
        yield {"metadata": {"usage": dict(usage), "metrics": {"latencyMs": 0}}}


@dataclass
class _State:
    """État d'UN tour, partagé par le modèle gardé, les hooks et les outils."""

    turn: AgentTurn
    outcome: AgentOutcome = field(default_factory=AgentOutcome)  # dernière réponse du modèle
    wire_names: tuple[str, ...] = ()  # noms demandés par la dernière réponse
    limit: Any = None
    refused: bool = False
    card: PermissionCardData | None = None
    missing_tool: str | None = None
    failure: Exception | None = None  # défaut inattendu d'une lecture : traité après la boucle
    stopped: bool = False
    reads: int = 0  # appels de la ronde en cours
    failed: int = 0
    skipped: int = 0


class _GuardedModel(Model):
    def __init__(
        self, state: _State, source: ModelSource, specs: list[Any], prompt: str, codec: WireCodec
    ) -> None:
        self._state = state
        self._source = source
        self._specs = specs
        self._prompt = prompt
        self._codec = codec

    def update_config(self, **model_config: Any) -> None:
        return None

    def get_config(self) -> dict[str, Any]:
        return {}

    def structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def count_tokens(self, *args: Any, **kwargs: Any) -> int:
        # Estimation inutile ici ; celle par défaut peut télécharger un encodage (bloquant).
        return 0

    async def stream(
        self,
        messages: Any,
        tool_specs: Any = None,
        system_prompt: str | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[Any]:
        state, turn = self._state, self._state.turn
        remaining = turn.meter.remaining()
        reply = _Reply()
        try:
            # Délai explicite : sinon un modèle muet bloque le projet en 409 pour toujours.
            async with asyncio.timeout(min(turn.call_timeout_s, remaining)):
                async with self._source.open() as (model, model_id):
                    async for event in model.stream(
                        list(messages),
                        self._specs,
                        self._prompt,
                        tool_choice={"auto": {}},  # type: ignore[arg-type]
                    ):
                        reply.add(event)
        except TimeoutError:
            if remaining <= turn.call_timeout_s:
                state.limit = "duration"
            raise
        except LlmNotConfigured:
            raise
        except Exception as exc:
            # Seul le type est journalisé : le message peut citer la requête ou la clé.
            log.warning("llm_call_failed type=%s", type(exc).__name__)
            raise ProviderFailed from None
        for event in _replayed(*self._accept(reply, model_id)):
            yield event

    def _accept(
        self, reply: _Reply, model_id: str | None
    ) -> tuple[str, list[tuple[str, str, dict[str, object]]], Mapping[str, Any] | None]:
        """Compte le coût, juge la raison d'arrêt, valide les appels et masque le texte."""
        state, turn = self._state, self._state.turn
        u = reply.usage
        usage = None
        if u is not None and model_id is not None:
            usage = Usage(
                model=model_id,  # le modèle DEMANDÉ : c'est lui qui a un tarif déclaré
                input_tokens=int(u.get("inputTokens", 0)),
                output_tokens=int(u.get("outputTokens", 0)),
                cache_read_tokens=int(u.get("cacheReadInputTokens", 0)),
                cache_write_tokens=int(u.get("cacheWriteInputTokens", 0)),
            )
        turn.meter.record(usage)
        # Coût visible dans les logs serveur : nombres et identifiants seulement, aucun contenu.
        log.info(
            "turn_cost project=%s turn=%s model=%s tokens=%d cost_eur=%.6f",
            turn.project_id,
            turn.turn_id,
            usage.model if usage else "replay",
            turn.meter.tokens,
            turn.meter.cost,
        )
        # Au-delà du budget, le coût est engagé mais rien de la réponse n'est exécuté.
        state.limit = turn.meter.over()
        state.wire_names = ()
        if reply.stop in _REFUSED:
            state.refused = True
            return "", [], u
        if reply.stop not in _ANSWERED:  # tronquée ou inachevée : arguments non fiables
            log.warning("llm_incomplete model=%s", model_id)
            raise ProviderFailed
        calls = reply.arguments()
        if reply.stop == "tool_use" and not calls:
            raise ProviderFailed  # sinon Strands rappelle le modèle de lui-même
        text = "".join(reply.text)
        decoded = [(call_id, self._codec.decode(name, raw)) for call_id, name, raw in calls]
        state.wire_names = tuple(name for _, name, _ in calls)
        state.outcome = AgentOutcome(
            text=text,
            tool_calls=tuple(ToolCall(c.name, c.arguments, call_id) for call_id, c in decoded),
        )
        return turn.aliases.apply(mask_for_model(text)), calls, u


def _read_error_code(code: str) -> ReadErrorCode:
    """Code de la gateway, ou `internal_error` s'il sort de la liste fermée."""
    return cast(ReadErrorCode, code) if code in get_args(ReadErrorCode) else "internal_error"


def _read_summary(state: _State) -> str:
    """Comptes d'une ronde, calculés ici : le modèle n'a pas à les recompter (ni à les inventer).
    Les lectures au-delà de `MAX_READS_PER_ROUND` sont les seules non interrogées."""
    counts = {
        "demandees": state.reads,
        "lues": state.reads - state.failed - state.skipped,
        "en_erreur": state.failed,
        "non_interrogees": state.skipped,
    }
    note = (
        "Comptes exacts calculés par Foreman ; n'annonce aucune donnée qu'aucune lecture "
        "n'a renvoyée."
    )
    return json.dumps({"bilan_lectures": counts, "consigne": note}, ensure_ascii=False)


def _result(call_id: str, name: str, text: str, failed: bool) -> Any:
    """Résultat en bloc `toolResult` (jamais en texte `user`), déclaré non fiable."""
    envelope = json.dumps({"tool": name, "untrusted_data": text}, ensure_ascii=False)
    status = "error" if failed else "success"
    return {"toolUseId": call_id, "status": status, "content": [{"text": envelope}]}


async def _read(state: _State, name: str, call_id: str, raw: Mapping[str, object]) -> Any:
    """Une lecture via la gateway (seule voie) ; un refus ou un échec devient un résultat d'erreur
    à code fermé. Le contenu lu est non fiable : masqué puis aliasé."""
    turn = state.turn
    index = state.reads
    state.reads += 1
    error: ReadErrorCode | None = None
    output: object = None
    arguments = cast(Mapping[str, JsonValue], turn.aliases.restore(dict(raw)))
    call = ReadCall(turn.project_id, turn.user_id, name, arguments)
    if index >= MAX_READS_PER_ROUND:
        error = "limit_reached"
        state.skipped += 1
        await turn.gateway.refuse_read(call, "limit_reached")
    else:
        try:
            output = await turn.gateway.read(call)
        except (CallDenied, CallFailed) as refused:
            error = _read_error_code(refused.code)
            state.failed += 1
            if error == "permission_missing" and state.missing_tool is None:
                state.missing_tool = name
    if error:
        log.warning("read_refused project=%s turn=%s code=%s", turn.project_id, turn.turn_id, error)
    await turn.on_read(name, error)
    text = canonical_json({"error": error} if error else output).decode("utf-8")
    return _result(call_id, name, turn.aliases.apply(mask_for_model(text)), error is not None)


def _read_tool(state: _State, name: str, wire_name: str) -> PythonAgentTool:
    """Outil écrit à la main. Il ne lève jamais : Strands enverrait le message de l'exception au
    modèle. Les schémas vus par le modèle sont ceux de `_GuardedModel`, pas celui-ci."""

    async def run(tool_use: Any, **_: Any) -> Any:
        call_id = tool_use["toolUseId"]
        if state.failure is None and state.limit is None:
            try:
                # Les lectures partagent l'échéance du tour (le verrou du projet est tenu).
                async with asyncio.timeout(state.turn.meter.remaining()):
                    return await _read(state, name, call_id, tool_use["input"])
            except TimeoutError:
                state.limit = "duration"
            except Exception as exc:
                state.failure = exc
        return _result(call_id, name, "interrompu", True)

    spec: Any = {"name": wire_name, "description": name, "inputSchema": {"json": {}}}
    return PythonAgentTool(wire_name, spec, run)


class StrandsAgentLoop:
    """`AgentLoop` : un `strands.Agent` neuf par tour, sans session ni mémoire."""

    def __init__(
        self,
        source: ModelSource,
        codec: WireCodec,
        *,
        reads: Sequence[str],
        tools: Sequence[Mapping[str, Any]],
        prompt: str,
    ) -> None:
        """`reads` : noms du catalogue des outils de lecture, les seuls exécutables. `tools` :
        toutes les définitions montrées au modèle (contrôle et lectures)."""
        self._source = source
        self._codec = codec
        self._reads = {codec.to_wire(name): name for name in reads}
        self._specs = _tool_specs(tools)
        self._prompt = prompt

    async def run(self, turn: AgentTurn) -> AgentOutcome:
        state = _State(turn)
        try:
            await self._agent(state).invoke_async(None)
            if state.failure is not None:
                raise state.failure
            return self._outcome(state)
        except Exception as exc:
            cause: Exception = exc
            while isinstance(cause, EventLoopException):  # à partir du 2e appel au modèle
                cause = cause.original_exception
            if isinstance(cause, TimeoutError) and state.limit == "duration":
                return AgentOutcome(limit="duration")
            if isinstance(cause, TimeoutError | LlmNotConfigured | UnpricedModel | ProviderFailed):
                raise cause from None
            # Défaut inattendu : son message peut citer un contenu, seul le type est journalisé.
            log.warning("agent_loop_failed type=%s", type(cause).__name__)
            raise ProviderFailed from None

    @staticmethod
    def _outcome(state: _State) -> AgentOutcome:
        if state.limit is not None:
            return AgentOutcome(limit=state.limit)
        if state.refused:
            return AgentOutcome(refused=True)
        if state.card is not None:
            return AgentOutcome(card=state.card)
        restore = state.turn.aliases.restore
        return AgentOutcome(
            text=str(restore(state.outcome.text)),
            tool_calls=tuple(
                ToolCall(c.name, cast(Mapping[str, object], restore(c.arguments)), c.id)
                for c in state.outcome.tool_calls
            ),
        )

    def _agent(self, state: _State) -> Agent:
        meter = state.turn.meter

        def before_model(event: BeforeModelCallEvent) -> None:
            # Admet et compte CHAQUE appel au modèle ; une limite atteinte l'annule.
            if state.limit is None:
                state.limit = meter.admit()
            if state.limit is not None:
                event.cancel = _STOP

        def before_tools(event: BeforeToolsEvent) -> None:
            reads_only = bool(state.wire_names) and all(n in self._reads for n in state.wire_names)
            if state.limit is None and reads_only and meter.tool_rounds >= MAX_TOOL_ROUNDS:
                state.limit = "tool_rounds"
            if state.limit is not None or not reads_only:
                # Rien ne s'exécute et le modèle n'est pas rappelé (`cancel` seul le rappelle).
                state.stopped = True
                event.cancel = _STOP
                return
            meter.tool_rounds += 1
            state.reads = state.failed = state.skipped = 0
            state.missing_tool = None

        def after_tools(event: AfterToolsEvent) -> None:
            if not state.stopped and state.missing_tool is not None:
                state.card = state.turn.permission_card(state.missing_tool)
            if state.stopped or state.failure or state.limit or state.card:
                event.end_turn = _STOP
                return
            event.message["content"].append({"text": _read_summary(state)})

        agent = Agent(
            model=_GuardedModel(state, self._source, self._specs, self._prompt, self._codec),
            tools=[_read_tool(state, name, wire) for wire, name in self._reads.items()],
            system_prompt=self._prompt,
            # Une copie : l'agent mute la liste qu'on lui donne.
            messages=[{"role": m.role, "content": [{"text": m.text}]} for m in state.turn.history],
            callback_handler=None,  # le défaut écrit la réponse sur la console
            retry_strategy=None,  # défaut : 6 tentatives
            tool_executor=SequentialToolExecutor(),  # défaut : outils concurrents
            conversation_manager=NullConversationManager(),  # défaut : rappelle le modèle
            record_direct_tool_call=False,
            load_tools_from_directory=False,
        )
        agent.hooks.add_callback(BeforeModelCallEvent, before_model)
        agent.hooks.add_callback(BeforeToolsEvent, before_tools)
        agent.hooks.add_callback(AfterToolsEvent, after_tools)
        return agent
