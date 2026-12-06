"""Événements du flux d'un projet : contrat figé v1 (voir docs/plans/semaine-1.md et semaine-2.md).

Règle d'évolution : un ajout (nouveau `type`, nouveau champ optionnel) garde `v: 1` ;
tout autre changement passe à `v: 2`. Le front ignore les types qu'il ne connaît pas.

Les clients IGNORENT les champs inconnus et ne valident pas `additionalProperties` (le schéma publié
le déclare faux pour les modèles émis par le serveur : c'est de la rigueur côté émission, pas une
consigne de validation côté client) ; sans cela, aucun ajout ne serait réellement additif.

Sémantique de `seq` : strictement croissant, contigu à partir de 1, par projet, livré dans l'ordre.
Une carte (`card`) remplace la précédente de même `card_id`. Sortes de cartes (`kind`) :
`plan`, `execution`, `clarification` (S3), `approval` (S4), `diagnostic` (échec sans code connu)
et `permission` (lecture du chat refusée pour droit manquant), ajouts additifs.

Ordre et portée (Semaine 2) :
- après l'approbation, la carte plan est RÉÉMISE (`status: dev_approved`, `approvable: false`)
  AVANT la carte d'exécution ;
- la carte d'exécution est émise AVANT tout `execution_step` ou `execution_log` de même `card_id` ;
- `execution_step.card_id` et `execution_log.card_id` désignent la carte d'EXÉCUTION
  (jamais la carte plan) ;
  un `execution_step` ou un `execution_log` dont la carte est inconnue est ignoré ;
- les lignes de journal (`execution_log`) sont déjà filtrées par la Tool Gateway ;
- un échec d'étape émet `execution_diagnostic` (code normalisé, attendu/observé, sonde) : ajout.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from foreman.core.identity import Role

StepStatus = Literal["pending", "running", "succeeded", "failed", "compensated", "skipped"]
ToolClass = Literal["read", "write_registry", "write_foreign", "destructive", "control"]
Reversibility = Literal["reversible", "compensable", "irreversible", "not_applicable"]
# Tous les états de la spec dès maintenant : en ajouter plus tard casserait un client strict.
ExecutionState = Literal[
    "running",
    "awaiting_permission",
    "awaiting_remediation",
    "succeeded",
    "partial",
    "failed_compensated",
    "blocked",
    "degraded",
]
# Les six états de la spec, en un seul vocabulaire (carte plan ET `PlanView`) : en ajouter un
# plus tard casserait un client strict.
PlanStatus = Literal[
    "proposed", "dev_approved", "admin_approved", "invalidated", "expired", "executed"
]
# Clé d'un dictionnaire libre : sans `_` ni majuscule (`__proto__` piégerait un `Object.assign`).
Requirement = Literal[
    "plan_approved",
    "admin_approved",
    "remediation_approved_by_admin",
    "adoption_approved_by_admin",
    "command_approved",
]
SlugKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,49}$")]
# Seuls http et https, avec un hôte, sans espace ni contrôle : jamais de lien `javascript:`.
Url = Annotated[str, Field(max_length=500, pattern=r"^https?://[^\s\x00-\x1f\x7f]+$")]
Sha256 = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _EventBase(_Model):
    v: Literal[1] = 1
    seq: Annotated[
        int,
        Field(ge=1, description="Strictement croissant, contigu à partir de 1, par projet"),
    ]
    project_id: UUID
    turn_id: UUID
    at: Annotated[AwareDatetime, Field(description="Horodatage avec fuseau (UTC)")]


class MessageAuthor(_Model):
    id: UUID
    name: Annotated[str, Field(max_length=100)]


class MessageData(_Model):
    role: Literal["user", "assistant"]
    text: Annotated[str, Field(max_length=8000)]
    # Auteur d'un message utilisateur ; absent pour l'assistant et l'historique antérieur.
    author: MessageAuthor | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_author(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        out: dict[str, object] = handler(self)
        if out.get("author") is None:
            out.pop("author", None)  # forme d'avant : pas de clé plutôt que null
        return out


class PreviewField(_Model):
    label: Annotated[str, Field(max_length=40)]
    value: Annotated[str, Field(max_length=4100)]


class CardStep(_Model):
    step: Annotated[int, Field(ge=1, description="Indice de l'étape dans la carte")]
    title: Annotated[str, Field(max_length=200)]
    status: StepStatus
    tool: Annotated[str | None, Field(max_length=100)] = None
    tool_class: ToolClass | None = None
    reversibility: Reversibility | None = None
    # Texte exact écrit chez le fournisseur (description masquée) : relu avant approbation.
    preview: list[PreviewField] | None = None


class SkillRef(_Model):
    name: Annotated[str, Field(max_length=100)]
    version: Annotated[int, Field(ge=1)]
    sha256: Sha256


class _OptionalStep(_Model):
    # Indice de l'étape d'origine ; absent pour l'historique antérieur (clé omise, jamais null).
    step: Annotated[int, Field(ge=1)] | None = None

    @model_serializer(mode="wrap")
    def _omit_absent_step(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        out: dict[str, object] = handler(self)
        if out.get("step") is None:
            out.pop("step", None)
        return out


class ExpectedResource(_OptionalStep):
    provider: Annotated[str, Field(max_length=50)]
    resource_type: Annotated[str, Field(max_length=50)]
    name: Annotated[str, Field(max_length=200)]


InvalidationReason = Literal["admin_rejected", "catalog_changed", "project_changed", "expired"]
PlanChangeKind = Literal["policy", "referential", "skill", "tool", "registry"]


class PlanChange(_Model):
    """Élément du catalogue ou du projet qui a changé : un nom, jamais une valeur."""

    kind: PlanChangeKind
    name: Annotated[str, Field(max_length=100)]


class Invalidation(_Model):
    reason: InvalidationReason
    changes: Annotated[list[PlanChange], Field(max_length=20)] = []


class PlanCardData(_Model):
    card_id: Annotated[str, Field(max_length=64)]
    # Sans valeur par défaut : le discriminant doit être requis dans le schéma publié.
    kind: Literal["plan"]
    title: Annotated[str, Field(max_length=200)]
    summary: Annotated[str, Field(max_length=500)]
    steps: Annotated[list[CardStep], Field(max_length=20)]
    # Champs ajoutés par la Semaine 2 (tous facultatifs : additif en v1).
    plan_id: UUID | None = None
    plan_hash: Sha256 | None = None
    status: PlanStatus | None = None
    environment: Annotated[str | None, Field(max_length=50)] = None
    autonomy_level: Annotated[int | None, Field(ge=1, le=4)] = None
    stack: Annotated[
        dict[SlugKey, Annotated[str, Field(max_length=100)]] | None, Field(max_length=10)
    ] = None
    skills: Annotated[list[SkillRef] | None, Field(max_length=10)] = None
    expected_resources: Annotated[list[ExpectedResource] | None, Field(max_length=50)] = None
    approvable: Annotated[
        bool | None, Field(description="Décidé par le serveur d'après la matrice de droits")
    ] = None
    admin_approval_required: Annotated[
        bool | None, Field(description="Vrai si l'environnement exige l'approbation d'un admin")
    ] = None
    # Ajout S12 (additif en v1) : pourquoi le plan est invalidé ou expiré.
    invalidation: Invalidation | None = None


class Budget(_Model):
    tool_calls_used: Annotated[int, Field(ge=0)]
    tool_calls_max: Annotated[int, Field(ge=0)]
    elapsed_s: Annotated[int, Field(ge=0)]
    max_minutes: Annotated[int, Field(ge=0)]


class ResourceRef(_OptionalStep):
    provider: Annotated[str, Field(max_length=50)]
    resource_type: Annotated[str, Field(max_length=50)]
    name: Annotated[str, Field(max_length=200)]
    url: Url | None = None
    reused: Annotated[
        bool | None, Field(description="Vrai si la ressource existait déjà (rejeu), non créée")
    ] = None


class Link(_Model):
    label: Annotated[str, Field(max_length=100)]
    url: Url


class ExecutionResult(_Model):
    summary: Annotated[str, Field(max_length=500)]
    links: Annotated[list[Link], Field(max_length=10)] = []


class ExecutionCardData(_Model):
    """Carte d'exécution : réémise entière (remplacement par `card_id`) à chaque changement."""

    card_id: Annotated[str, Field(max_length=64)]
    kind: Literal["execution"]
    execution_id: UUID
    plan_card_id: Annotated[str, Field(max_length=64)]
    state: ExecutionState
    autonomy_level: Annotated[int, Field(ge=1, le=4)]
    steps: Annotated[list[CardStep], Field(max_length=20)]
    budget: Budget
    resources: Annotated[list[ResourceRef], Field(max_length=50)] = []
    result: ExecutionResult | None = None


QuestionStatus = Literal["open", "answered", "deferred"]


class ClarificationQuestion(_Model):
    id: Annotated[str, Field(min_length=1, max_length=64)]
    field: Annotated[str, Field(min_length=1, max_length=50, description="Champ du plan visé")]
    prompt: Annotated[str, Field(min_length=1, max_length=300)]
    options: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=100)]],
        Field(max_length=10, description="Choix proposés ; vide = réponse libre"),
    ] = []
    suggestions: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=100)]],
        Field(max_length=10, description="Pistes pour un champ libre ; absentes si vides"),
    ] = []
    status: QuestionStatus
    answer: Annotated[str | None, Field(max_length=500)] = None

    @model_serializer(mode="wrap")
    def _omit_empty_suggestions(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        out: dict[str, object] = handler(self)
        if not out.get("suggestions"):
            out.pop("suggestions", None)  # forme d'avant : pas de clé plutôt que []
        return out


class ClarificationCardData(_Model):
    """Carte de clarification : réémise entière (remplacement par `card_id`) à chaque réponse."""

    card_id: Annotated[str, Field(max_length=64)]
    kind: Literal["clarification"]
    questions: Annotated[list[ClarificationQuestion], Field(max_length=5)]


class UserRef(_Model):
    name: Annotated[str, Field(min_length=1, max_length=100)]


class ApprovalCardData(_Model):
    """Demande d'approbation administrateur : réémise entière à chaque changement de `status`."""

    card_id: Annotated[str, Field(max_length=64)]
    kind: Literal["approval"]
    plan_id: UUID
    plan_hash: Sha256
    plan_card_id: Annotated[str, Field(max_length=64)]
    environment: Annotated[str, Field(max_length=50)]
    rule_id: Annotated[str, Field(max_length=50)]
    missing: Annotated[list[Requirement], Field(max_length=10)]
    approver_roles: Annotated[list[Role], Field(max_length=3)]
    requested_by: UserRef
    status: Literal["pending", "approved", "rejected", "expired", "invalidated"]
    decided_by: UserRef | None = None


class DiagnosticCardData(_Model):
    """Carte « diagnostic requis » (ADR 0002, couche 5) : échec sans code connu, l'humain décide.

    Ne porte jamais le log brut (le flux est lu par tous les membres) : seulement l'extrait masqué.
    Le log brut se lit par une route réservée aux administrateurs de l'équipe (`raw_log_available`).
    """

    card_id: Annotated[str, Field(max_length=100)]
    kind: Literal["diagnostic"]
    execution_id: UUID
    step: Annotated[int, Field(ge=1)]
    tool: Annotated[str, Field(max_length=100)]
    extract: Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=5)] = []
    raw_log_available: bool = False


class PermissionCardData(_Model):
    """Carte « droit manquant » : une lecture du chat a été refusée faute de droit sur le jeton.

    Les champs viennent du catalogue (déclaration du jeton), jamais d'un texte d'adapter.
    """

    card_id: Annotated[str, Field(max_length=64)]
    kind: Literal["permission"]
    connector: Annotated[str, Field(max_length=50)]
    tool: Annotated[str, Field(max_length=100)]
    token: Annotated[str, Field(max_length=50)]
    label: Annotated[str, Field(max_length=120)]
    scopes: Annotated[list[Annotated[str, Field(max_length=50)]], Field(max_length=20)]
    boundary: Annotated[str | None, Field(max_length=200)] = None


CardData = Annotated[
    PlanCardData
    | ExecutionCardData
    | ClarificationCardData
    | ApprovalCardData
    | DiagnosticCardData
    | PermissionCardData,
    Field(discriminator="kind"),
]


class ExecutionStepData(_Model):
    card_id: Annotated[str, Field(max_length=64)]
    step: Annotated[int, Field(ge=1, description="Indice de l'étape dans la carte")]
    status: StepStatus


class ExecutionLogData(_Model):
    """Lignes de journal d'une étape, déjà filtrées par la gateway (secrets masqués)."""

    card_id: Annotated[str, Field(max_length=64)]
    step: Annotated[int, Field(ge=1)]
    lines: Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=50)]


DiagnosticCode = Literal[
    "port_in_use",
    "permission_missing",
    "image_not_found",
    "foreign_resource",
    "timeout",
    "invalid_output",
    "adapter_error",
    "unknown",  # aucun code connu : le modèle ne devine pas, l'humain décide (ADR 0002, couche 5)
]
DiagnosticValue = Annotated[str, Field(max_length=100)] | int | bool


class ToolDiagnostic(_Model):
    """Diagnostic typé d'un outil en échec (ADR 0002, couche 1) : le modèle raisonne sur ces champs,
    jamais sur du texte libre. `expected` / `observed` : états comparables (valeurs courtes,
    masquées par la gateway). `probe` : résultat de la sonde de vérification après action."""

    code: DiagnosticCode
    expected: DiagnosticValue | None = None
    observed: DiagnosticValue | None = None
    probe: Literal["ok", "failed", "not_run"] = "not_run"
    # Couche 2 : lignes ciblées de l'échec, masquées, sans hôte, bornées (5 x 200 caractères).
    extract: Annotated[list[Annotated[str, Field(max_length=200)]], Field(max_length=5)] | None = (
        None
    )


class ExecutionDiagnosticData(_Model):
    """Échec d'une étape : diagnostic typé, transmis au modèle à son prochain tour."""

    card_id: Annotated[str, Field(max_length=64)]
    step: Annotated[int, Field(ge=1)]
    tool: Annotated[str, Field(max_length=100)]
    diagnostic: ToolDiagnostic


# Codes de la gateway (`DenialCode`, `FailureCode`, recopiés : `gateway.errors` importe ce module)
# et `limit_reached` du tour. Un test vérifie que la liste couvre ceux de la gateway.
ReadErrorCode = Literal[
    "unknown_context",
    "unknown_tool",
    "invalid_params",
    "policy_denied",
    "approval_required",
    "plan_not_approved",
    "plan_hash_mismatch",
    "call_differs_from_step",
    "environment_mismatch",
    "scope_violation",
    "budget_exceeded",
    "stale_lease",
    "step_not_ready",
    "call_in_progress",
    "permission_missing",
    "timeout",
    "foreign_resource",
    "rate_limited",
    "adapter_error",
    "adapter_defect",
    "invalid_output",
    "storage_unavailable",
    "internal_error",
    "limit_reached",
]


class ToolCallData(_Model):
    """Une lecture a eu lieu : le nom de l'outil et l'issue, jamais paramètres ni contenu lu."""

    tool: Annotated[str, Field(max_length=100)]
    outcome: Literal["ok", "error"]
    code: Annotated[
        ReadErrorCode | None, Field(description="Cause fermée d'une lecture en erreur")
    ] = None

    @model_serializer(mode="wrap")
    def _omit_absent_code(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        out: dict[str, object] = handler(self)
        if out.get("code") is None:
            out.pop("code", None)  # lecture réussie : forme d'avant, sans clé
        return out


class TurnStatusData(_Model):
    status: Literal["running", "completed", "failed"]


ERROR_MESSAGES = {
    "internal_error": "Une erreur est survenue. Réessayez.",
    "unknown_tool": "L'agent a demandé une action qui n'existe pas.",
    "invalid_plan": "Le plan proposé par l'agent est invalide.",
    "invalid_ask_user": "L'agent a posé une question invalide. Reformulez votre demande.",
    "budget_exceeded": "Le budget de ce tour est atteint : l'agent s'est arrêté.",
    "llm_not_configured": (
        "Aucun modèle configuré : un administrateur doit renseigner la clé et le modèle LLM."
    ),
}


class ErrorData(_Model):
    code: Literal[
        "internal_error",
        "unknown_tool",
        "invalid_plan",
        "invalid_ask_user",
        "budget_exceeded",
        "llm_not_configured",
    ]
    message: Annotated[str, Field(description="Texte fixe dérivé de `code`, jamais une exception")]

    @model_validator(mode="after")
    def _message_is_the_fixed_text(self) -> "ErrorData":
        if self.message != ERROR_MESSAGES[self.code]:
            raise ValueError("message non conforme au code")
        return self


class MessageEvent(_EventBase):
    type: Literal["message"] = "message"
    data: MessageData


class CardEvent(_EventBase):
    type: Literal["card"] = "card"
    data: CardData


class ExecutionStepEvent(_EventBase):
    type: Literal["execution_step"] = "execution_step"
    data: ExecutionStepData


class ExecutionLogEvent(_EventBase):
    type: Literal["execution_log"] = "execution_log"
    data: ExecutionLogData


class ExecutionDiagnosticEvent(_EventBase):
    type: Literal["execution_diagnostic"] = "execution_diagnostic"
    data: ExecutionDiagnosticData


class ToolCallEvent(_EventBase):
    type: Literal["tool_call"] = "tool_call"
    data: ToolCallData


class TurnStatusEvent(_EventBase):
    type: Literal["turn_status"] = "turn_status"
    data: TurnStatusData


class ErrorEvent(_EventBase):
    type: Literal["error"] = "error"
    data: ErrorData


Event = Annotated[
    MessageEvent
    | CardEvent
    | ExecutionStepEvent
    | ExecutionLogEvent
    | ExecutionDiagnosticEvent
    | ToolCallEvent
    | TurnStatusEvent
    | ErrorEvent,
    Field(discriminator="type"),
]


EventData = (
    MessageData
    | PlanCardData
    | ExecutionCardData
    | ClarificationCardData
    | ApprovalCardData
    | DiagnosticCardData
    | PermissionCardData
    | ExecutionStepData
    | ExecutionLogData
    | ExecutionDiagnosticData
    | ToolCallData
    | TurnStatusData
    | ErrorData
)
AnyEvent = (
    MessageEvent
    | CardEvent
    | ExecutionStepEvent
    | ExecutionLogEvent
    | ExecutionDiagnosticEvent
    | ToolCallEvent
    | TurnStatusEvent
    | ErrorEvent
)


def make_event(seq: int, project_id: UUID, turn_id: UUID, data: EventData) -> AnyEvent:
    """Enveloppe `data` : le type de l'événement se déduit de la charge utile."""
    at = datetime.now(UTC)
    match data:
        case MessageData():
            return MessageEvent(seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data)
        case (
            PlanCardData()
            | ExecutionCardData()
            | ClarificationCardData()
            | ApprovalCardData()
            | DiagnosticCardData()
            | PermissionCardData()
        ):
            return CardEvent(seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data)
        case ExecutionLogData():
            return ExecutionLogEvent(
                seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data
            )
        case ExecutionStepData():
            return ExecutionStepEvent(
                seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data
            )
        case ExecutionDiagnosticData():
            return ExecutionDiagnosticEvent(
                seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data
            )
        case ToolCallData():
            return ToolCallEvent(seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data)
        case TurnStatusData():
            return TurnStatusEvent(
                seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data
            )
        case ErrorData():
            return ErrorEvent(seq=seq, project_id=project_id, turn_id=turn_id, at=at, data=data)
