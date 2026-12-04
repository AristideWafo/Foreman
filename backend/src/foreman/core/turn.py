"""Service de tour partagé par toutes les surfaces.

Deux outils existent : `propose_plan` (validé puis haché par le `Planner`) et `ask_user` (classe
`control`, hors gateway : aucune écriture externe). Un autre nom est refusé (`unknown_tool`).
"""

import asyncio
import json
import logging
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Annotated, Final, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from foreman.core.aliasing import Aliases
from foreman.core.catalog import TOOL_NAME_PATTERN
from foreman.core.clarification import (
    ASK_USER,
    AskUserArguments,
    ClarificationRefused,
    ClarificationRules,
    accepts,
    answer_text,
    card_of,
    round_of,
    with_status,
)
from foreman.core.events import (
    ERROR_MESSAGES,
    AnyEvent,
    ClarificationQuestion,
    ErrorData,
    EventData,
    MessageAuthor,
    MessageData,
    PermissionCardData,
    ReadErrorCode,
    ToolCallData,
    TurnStatusData,
)
from foreman.core.gateway.port import Gateway
from foreman.core.gateway.redact import PRE_MASK_CHARS, mask_text
from foreman.core.llm import LlmNotConfigured
from foreman.core.planning import Draft, DraftStep, InvalidPlan, Planner
from foreman.core.ports import (
    AgentLoop,
    AgentTurn,
    ConversationMessage,
    EventLog,
    ProjectStore,
    ToolCall,
)
from foreman.core.pricing import ModelPrice
from foreman.core.turn_budget import TurnLimit, TurnMeter

logger = logging.getLogger(__name__)

FailureCode = Literal[
    "internal_error",
    "unknown_tool",
    "invalid_plan",
    "invalid_ask_user",
    "budget_exceeded",
    "llm_not_configured",
]

PROPOSE_PLAN = "propose_plan"
DEFAULT_PROVIDER_TIMEOUT_S = 60.0
REFUSAL_TEXT: Final = "Je ne peux pas traiter cette demande."
# Un inventaire lit un groupe par appel (18 groupes vus en éval live) ; annoncé au modèle dans le
# prompt système. Le coût reste borné par les budgets du tour (`TurnMeter`).
MAX_READS_PER_ROUND = 20
MAX_HISTORY_MESSAGES = 20
MAX_HISTORY_BYTES = 16 * 1024


@dataclass(frozen=True, slots=True)
class QuestionAnswer:
    """Réponse à une question : appliquée au début du tour qu'elle relance."""

    question_id: str
    value: str


@dataclass(frozen=True, slots=True)
class TurnRequest:
    user_id: UUID
    project_id: UUID
    message: str
    answer: QuestionAnswer | None = None
    user_name: str | None = None  # nom affiché de l'auteur du message


@dataclass(frozen=True, slots=True)
class QuestionOutcome:
    question_id: str
    status: Literal["answered", "deferred"]
    # Réponse : tour réservé, à jouer par la surface (`TurnService.run`). Report : `None`.
    turn: tuple[TurnRequest, UUID] | None = None


class TurnInProgress(Exception):
    """Un tour est déjà en cours pour ce projet."""


class QuestionRefused(Exception):
    """Réponse refusée ; `reason` est un code fermé, sans écho de la saisie."""

    def __init__(
        self, reason: Literal["not_found", "question_closed", "invalid_value", "turn_in_progress"]
    ) -> None:
        super().__init__(reason)
        self.reason = reason


class _PlanStepArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(max_length=200)]
    # Facultatifs : le planning (semaine 2, P7) les exige ; la carte de ce tour n'en dépend pas.
    tool: Annotated[str, Field(pattern=TOOL_NAME_PATTERN)] | None = None
    params: dict[str, JsonValue] | None = None


class ProposePlanArguments(BaseModel):
    """Arguments validés de l'outil `propose_plan` (le modèle n'est jamais cru sur parole)."""

    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(max_length=200)]
    summary: Annotated[str, Field(max_length=500)]
    steps: Annotated[list[_PlanStepArgs], Field(min_length=1, max_length=20)]
    skills: list[Annotated[str, Field(max_length=64)]] | None = Field(default=None, max_length=10)
    # Facultatif ici ; le planning refuse un plan sans environnement (`invalid_plan`).
    environment: Annotated[str, Field(max_length=32)] | None = None
    stack: (
        dict[
            Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*$")],
            Annotated[str, Field(max_length=100)],
        ]
        | None
    ) = Field(default=None, max_length=10)


def mask_for_model(text: str) -> str:
    """Masque les secrets avant l'envoi au modèle (ADR 0002). `mask_text` borne chaque appel à
    `PRE_MASK_CHARS` : le texte est traité par tranches, sans rien tronquer.

    shortcut: un secret à cheval sur deux tranches (plus de 2000 caractères d'un seul tenant)
    n'est pas reconnu ; à revoir si les messages peuvent porter des blocs de clé entiers.
    """
    return "".join(
        mask_text(text[i : i + PRE_MASK_CHARS]) for i in range(0, len(text), PRE_MASK_CHARS)
    )


def bounded_history(messages: Sequence[ConversationMessage]) -> list[ConversationMessage]:
    """Les derniers messages, au plus `MAX_HISTORY_MESSAGES` et `MAX_HISTORY_BYTES` (UTF-8).

    Le plus récent est toujours conservé : le modèle (et le replay) répondent à lui.
    """
    kept: list[ConversationMessage] = []
    size = 0
    for message in reversed(messages):
        size += len(message.text.encode("utf-8"))
        if kept and (len(kept) >= MAX_HISTORY_MESSAGES or size > MAX_HISTORY_BYTES):
            break
        kept.append(message)
    kept.reverse()
    return kept


# Liste d'autorisation (ADR 0002, couche 3) : seuls ces champs d'un diagnostic partent au modèle.
# Un champ ajouté plus tard au modèle de données reste côté serveur tant qu'il n'est pas ici.
MODEL_DIAGNOSTIC_FIELDS: Final = ("code", "expected", "observed", "probe", "extract")


def allowed_fields(values: Mapping[str, object]) -> dict[str, object]:
    return {name: values[name] for name in MODEL_DIAGNOSTIC_FIELDS if name in values}


def _aliased(value: object, aliases: Aliases) -> object:
    if isinstance(value, str):
        return aliases.apply(value)
    if isinstance(value, list):
        return [_aliased(item, aliases) for item in value]
    return value


def model_view(events: Sequence[AnyEvent]) -> tuple[list[ConversationMessage], Aliases]:
    """Ce que le modèle lit du flux : messages masqués et diagnostics typés, hôtes et valeurs
    internes remplacés par des alias stables ; les alias servent à `restore` (réponse)."""
    aliases = Aliases()
    history: list[ConversationMessage] = []
    for e in events:
        if e.type == "message":
            text = aliases.apply(mask_for_model(e.data.text))
            history.append(ConversationMessage(e.data.role, text))
        elif e.type == "execution_diagnostic":
            fields = allowed_fields(e.data.diagnostic.model_dump(exclude_none=True))
            result: dict[str, object] = {"tool": e.data.tool, "step": e.data.step}
            result |= {name: _aliased(value, aliases) for name, value in fields.items()}
            text = json.dumps({"tool_result": result}, ensure_ascii=False)
            history.append(ConversationMessage("user", text))
    return bounded_history(history), aliases


def _deferred_note(
    questions: Sequence[ClarificationQuestion], aliases: Aliases
) -> ConversationMessage:
    """Contexte serveur : les questions laissées sans réponse par le message libre qui suit."""
    note = {
        "questions_sans_reponse": [
            {"field": q.field, "prompt": q.prompt, "options": q.options} for q in questions
        ],
        "consigne": (
            "Le message suivant n'a pas répondu par la carte. S'il répond à ces questions, "
            "utilise sa réponse ; sinon repose-les avec ask_user ou réponds en texte."
        ),
    }
    text = json.dumps({"contexte_serveur": note}, ensure_ascii=False)
    return ConversationMessage("user", aliases.apply(mask_for_model(text)))


def model_history(events: Sequence[AnyEvent]) -> list[ConversationMessage]:
    return model_view(events)[0]


class TurnService:
    """Point d'entrée unique de la logique d'agent (web, CLI et webhooks l'appellent).

    Un seul tour à la fois par projet : `begin` réserve le projet de façon synchrone (aucun
    `await`), donc deux appels concurrents ne peuvent pas tous deux réussir.
    """

    def __init__(
        self,
        loop: AgentLoop,
        events: EventLog,
        planner: Planner,
        projects: ProjectStore,
        gateway: Gateway,
        provider_timeout_s: float = DEFAULT_PROVIDER_TIMEOUT_S,
        prices: Mapping[str, ModelPrice] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._loop = loop
        self._events = events
        self._planner = planner
        self._projects = projects
        self._gateway = gateway
        self._rules = ClarificationRules.from_catalog(planner.catalog)
        self._provider_timeout_s = provider_timeout_s
        self._prices = prices or {}
        self._clock = clock
        self._active: dict[UUID, UUID] = {}

    def begin(self, project_id: UUID) -> UUID:
        """Réserve le projet et renvoie l'identifiant du tour. Lève `TurnInProgress`."""
        if project_id in self._active:
            raise TurnInProgress
        turn_id = uuid4()
        self._active[project_id] = turn_id
        return turn_id

    def release(self, project_id: UUID, turn_id: UUID) -> None:
        if self._active.get(project_id) == turn_id:
            del self._active[project_id]

    async def run(self, request: TurnRequest, turn_id: UUID) -> None:
        """Joue le tour réservé par `begin`. Ne lève jamais : un échec devient un événement."""
        try:
            await self._run(request, turn_id)
        except Exception:
            logger.exception("turn_crashed project=%s turn=%s", request.project_id, turn_id)
            try:
                await self._fail(request.project_id, turn_id, "internal_error")
            except Exception:
                logger.exception("turn_failure_not_recorded turn=%s", turn_id)
        finally:
            self.release(request.project_id, turn_id)

    async def resolve_question(
        self,
        user_id: UUID,
        project_id: UUID,
        question_id: str,
        decision: Literal["answer", "defer"],
        value: str | None,
        user_name: str | None = None,
    ) -> QuestionOutcome:
        """Répond à une question ou la reporte. Lève `QuestionRefused`, sans rien écrire.

        Réponse : le message utilisateur du tour est canonique, produit ici à partir de la valeur
        choisie ; le tour est réservé et rendu à la surface, qui le joue. Une valeur hors options
        est refusée. Report : exécuté ici, sans tour de modèle.
        """
        question = self._find(await self._projects.get_open_questions(project_id), question_id)
        if question.status != "open":
            raise QuestionRefused("question_closed")
        if decision == "answer" and (value is None or not accepts(question, value)):
            raise QuestionRefused("invalid_value")
        try:
            turn_id = self.begin(project_id)
        except TurnInProgress:
            raise QuestionRefused("turn_in_progress") from None
        handed_over = False
        try:
            # Relu sous la réservation : deux réponses simultanées ne passent pas toutes deux.
            questions = await self._projects.get_open_questions(project_id)
            if self._find(questions, question_id).status != "open":
                raise QuestionRefused("question_closed")
            if decision == "defer" or value is None:
                updated = with_status(questions, question_id, "deferred")
                await self._projects.set_open_questions(project_id, updated)
                await self._emit(project_id, turn_id, card_of(round_of(question_id), updated))
                return QuestionOutcome(question_id, "deferred")
            request = TurnRequest(
                user_id=user_id,
                project_id=project_id,
                message=answer_text(question.field, value),
                answer=QuestionAnswer(question_id, value),
                user_name=user_name,
            )
            handed_over = True  # la surface joue le tour ; `run` libère la réservation
            return QuestionOutcome(question_id, "answered", (request, turn_id))
        finally:
            if not handed_over:
                self.release(project_id, turn_id)

    @staticmethod
    def _find(
        questions: Sequence[ClarificationQuestion], question_id: str
    ) -> ClarificationQuestion:
        for question in questions:
            if question.id == question_id:
                return question
        raise QuestionRefused("not_found")

    async def _emit(self, project_id: UUID, turn_id: UUID, data: EventData) -> None:
        await self._events.append(project_id, turn_id, data)

    async def _fail(self, project_id: UUID, turn_id: UUID, code: FailureCode) -> None:
        await self._emit(project_id, turn_id, ErrorData(code=code, message=ERROR_MESSAGES[code]))
        await self._emit(project_id, turn_id, TurnStatusData(status="failed"))

    async def _stop(
        self, project_id: UUID, turn_id: UUID, meter: TurnMeter, limit: TurnLimit
    ) -> None:
        """Arrêt propre sur dépassement : résumé, erreur `budget_exceeded`, tour en échec."""
        logger.warning(
            "turn_budget_exceeded project=%s turn=%s limit=%s", project_id, turn_id, limit
        )
        await self._emit(
            project_id, turn_id, MessageData(role="assistant", text=meter.summary(limit))
        )
        await self._fail(project_id, turn_id, "budget_exceeded")

    async def _history(self, project_id: UUID) -> tuple[list[ConversationMessage], Aliases]:
        return model_view(await self._events.read_after(project_id, 0))

    async def _run(self, request: TurnRequest, turn_id: UUID) -> None:
        project_id = request.project_id
        author = (
            MessageAuthor(id=request.user_id, name=request.user_name) if request.user_name else None
        )
        await self._emit(
            project_id, turn_id, MessageData(role="user", text=request.message, author=author)
        )
        await self._emit(project_id, turn_id, TurnStatusData(status="running"))
        if request.answer is not None:
            questions = await self._projects.get_open_questions(project_id)
            answer = request.answer
            updated = with_status(questions, answer.question_id, "answered", answer.value)
            await self._projects.set_open_questions(project_id, updated)
            await self._emit(project_id, turn_id, card_of(round_of(answer.question_id), updated))
            superseded: list[ClarificationQuestion] = []
        else:
            superseded = await self._defer_open_questions(project_id, turn_id)
        limits = self._planner.catalog.policy.budgets.per_turn
        meter = TurnMeter(limits, self._prices, self._clock)
        try:
            # Délai explicite : un journal muet ne bloque pas le projet en 409 pour toujours.
            async with asyncio.timeout(min(self._provider_timeout_s, meter.remaining())):
                history, aliases = await self._history(project_id)
            if superseded:
                # Avant le dernier message : le modèle (et le replay) répondent à lui.
                history.insert(len(history) - 1, _deferred_note(superseded, aliases))
            outcome = await self._loop.run(
                AgentTurn(
                    project_id=project_id,
                    user_id=request.user_id,
                    turn_id=turn_id,
                    history=history,
                    aliases=aliases,
                    gateway=self._gateway,
                    meter=meter,
                    call_timeout_s=self._provider_timeout_s,
                    on_read=partial(self._read_done, project_id, turn_id),
                    permission_card=partial(self._permission_card, turn_id),
                )
            )
        except LlmNotConfigured:
            logger.warning("llm_not_configured project=%s turn=%s", project_id, turn_id)
            await self._fail(project_id, turn_id, "llm_not_configured")
            return
        except Exception:
            logger.exception("provider_failed project=%s turn=%s", project_id, turn_id)
            await self._fail(project_id, turn_id, "internal_error")
            return
        if outcome.limit is not None:
            await self._stop(project_id, turn_id, meter, outcome.limit)
            return
        if outcome.refused:
            # Refus ou filtrage : texte fixe (jamais celui du modèle), rien exécuté.
            logger.warning("llm_refused project=%s turn=%s", project_id, turn_id)
            await self._emit(project_id, turn_id, MessageData(role="assistant", text=REFUSAL_TEXT))
            await self._emit(project_id, turn_id, TurnStatusData(status="completed"))
            return
        if outcome.card is not None:
            # Droit manquant : on s'arrête sur une carte, le modèle n'est pas rappelé.
            await self._emit(project_id, turn_id, outcome.card)
            await self._emit(project_id, turn_id, TurnStatusData(status="completed"))
            return
        if (
            outcome.text.strip()
        ):  # pas de bulle vide : un échec s'explique par son événement `error`
            await self._emit(project_id, turn_id, MessageData(role="assistant", text=outcome.text))
        for call in outcome.tool_calls:
            failure = await self._apply(request.user_id, project_id, turn_id, call)
            if failure is not None:
                await self._fail(project_id, turn_id, failure)
                return
        await self._emit(project_id, turn_id, TurnStatusData(status="completed"))

    async def _defer_open_questions(
        self, project_id: UUID, turn_id: UUID
    ) -> list[ClarificationQuestion]:
        """Un message libre passe outre les questions ouvertes : elles sont reportées (sinon une
        question requise bloquerait tout plan) et rendues au modèle, qui reste seul juge."""
        questions = await self._projects.get_open_questions(project_id)
        pending = [q for q in questions if q.status == "open"]
        if not pending:
            return []
        updated = list(questions)
        for question in pending:
            updated = with_status(updated, question.id, "deferred")
        await self._projects.set_open_questions(project_id, updated)
        for round_ in sorted({round_of(q.id) for q in pending}):
            await self._emit(project_id, turn_id, card_of(round_, updated))
        return pending

    async def _read_done(
        self, project_id: UUID, turn_id: UUID, tool: str, code: ReadErrorCode | None
    ) -> None:
        """Trace d'une lecture dans le flux : ni paramètres ni contenu."""
        data = ToolCallData(tool=tool, outcome="error" if code else "ok", code=code)
        await self._emit(project_id, turn_id, data)

    def _permission_card(self, turn_id: UUID, tool: str) -> PermissionCardData | None:
        """Carte « droit manquant » tirée du catalogue (confiance), jamais d'un texte d'adapter."""
        catalog = self._planner.catalog
        try:
            connector = catalog.tools[tool].connector
            token = catalog.connectors[connector].tools_enabled_when[tool][0]
            declared = catalog.connectors[connector].tokens[token]
        except (KeyError, IndexError):
            return None
        return PermissionCardData(
            card_id=f"permission-{turn_id}",
            kind="permission",
            connector=connector,
            tool=tool,
            token=token,
            label=declared.label,
            scopes=declared.scopes,
            boundary=declared.boundary,
        )

    async def _apply(
        self, user_id: UUID, project_id: UUID, turn_id: UUID, call: ToolCall
    ) -> FailureCode | None:
        """Code d'erreur ou `None`. Seuls `propose_plan` et `ask_user` existent."""
        if call.name == ASK_USER:
            return await self._ask_user(project_id, turn_id, call)
        if call.name != PROPOSE_PLAN:
            logger.warning("unknown_tool project=%s turn=%s", project_id, turn_id)
            return "unknown_tool"
        try:
            # Tant qu'une question requise est ouverte, on ne planifie pas.
            if self._rules.blocking(await self._projects.get_open_questions(project_id)):
                raise InvalidPlan
            arguments = ProposePlanArguments.model_validate(call.arguments)
            draft = Draft(
                title=arguments.title,
                summary=arguments.summary,
                steps=[DraftStep(s.title, s.tool, s.params or {}) for s in arguments.steps],
                environment=arguments.environment,
                stack=arguments.stack,
                skills=arguments.skills,
            )
            # Valide, hache et persiste : un plan refusé n'écrit rien et n'émet aucune carte.
            record, content = await self._planner.propose(project_id, draft, user_id)
        except (ValidationError, InvalidPlan):
            logger.warning("invalid_plan project=%s turn=%s", project_id, turn_id)
            return "invalid_plan"
        await self._emit(project_id, turn_id, self._planner.card(record, content))
        return None

    async def _ask_user(
        self, project_id: UUID, turn_id: UUID, call: ToolCall
    ) -> FailureCode | None:
        """Classe `control` : aucune écriture externe. Questions persistées avant la carte."""
        try:
            arguments = AskUserArguments.model_validate(call.arguments)
            existing = await self._projects.get_open_questions(project_id)
            round_, new = self._rules.ask(arguments, existing)
        except (ValidationError, ClarificationRefused):
            logger.warning("invalid_ask_user project=%s turn=%s", project_id, turn_id)
            return "invalid_ask_user"
        await self._projects.set_open_questions(project_id, [*existing, *new])
        await self._emit(project_id, turn_id, card_of(round_, new))
        return None
