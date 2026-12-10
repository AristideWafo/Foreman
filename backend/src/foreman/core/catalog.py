"""Catalogue : outils, Skills, référentiels et matrice de la gateway.

Ce module est pur (aucune lecture de fichier) : il valide des octets déjà lus. Le catalogue est
une donnée de confiance écrite par des humains, mais il est validé comme une entrée : un fichier
invalide fait échouer le démarrage, il n'est jamais corrigé silencieusement. Tout YAML passe par
`yaml.safe_load` (jamais `yaml.load`) : un tag `!!python/object` est rejeté.
"""

import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, Literal, get_args
from urllib.parse import urlsplit

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    ValidationError,
    field_validator,
    model_validator,
)

from foreman.core.events import Requirement, Sha256

TOOL_NAME_PATTERN: Final = r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$"
REGISTRY_MARKING: Final = "managed-by=foreman"
DRAFT_ALLOWED_ENVIRONMENTS: Final = frozenset({"staging"})
SKILL_SECTIONS: Final = ("# Objectif", "# Instructions", "# Règles", "# Résultat attendu")
MAX_CATALOG_FILE_BYTES: Final = 64 * 1024
MAX_PRODUCTION_LEVEL: Final = 3  # la production n'est jamais pleinement autonome (niveau 4)


ToolClass = Literal["read", "write_registry", "write_foreign", "destructive", "control"]
Reversibility = Literal[
    "reversible", "compensable", "irreversible", "per_playbook", "not_applicable"
]
ScopeKind = Literal["create", "update", "read"]
Decision = Literal["allow", "allow_if"]
Backend = Literal["rest", "mcp"]
OUTPUT_TYPES: Final = frozenset({"string", "integer", "number", "boolean"})


@dataclass(frozen=True, slots=True)
class McpWrite:
    """Une écriture MCP permise : l'outil distant et la liste EXACTE des paramètres d'entrée."""

    mcp_tool: str
    inputs: frozenset[str]
    # Champs écrits tels quels chez le fournisseur : soumis à `gateway/free_text.py`.
    free_text: frozenset[str] = frozenset()


# Liste FERMÉE des écritures MCP (figée par test) : toute autre écriture `backend: mcp` est refusée
# au chargement. Aucun paramètre ne désigne une ressource existante : ces outils créent seulement.
MCP_WRITES: Final[Mapping[str, McpWrite]] = {
    "gitlab.create_project": McpWrite(
        "save_project",
        frozenset({"parent_group_id", "name", "path", "boilerplate"}),
        free_text=frozenset({"name"}),
    ),
    # Ticket et merge request : toujours une CRÉATION (aucun iid n'est jamais envoyé) dans un projet
    # d'un groupe du référentiel `gitlab-groups` (`scope.py`, prédicat `project_path`).
    "gitlab.create_issue": McpWrite(
        "save_work_item",
        frozenset({"project_path", "title", "description"}),
        free_text=frozenset({"title", "description"}),
    ),
    "gitlab.create_merge_request": McpWrite(
        "save_merge_request",
        frozenset({"project_path", "title", "source_branch", "target_branch", "description"}),
        free_text=frozenset({"title", "description"}),
    ),
}
# Liste FERMÉE des lectures MCP (figée par test). La classe `read` d'un YAML ne prouve rien : un
# outil distant qui écrit, déclaré `read`, serait appelable depuis le chat sans approbation.
MCP_READS: Final[Mapping[str, str]] = {
    "gitlab.get_project": "get_project",
    "gitlab.list_commits": "list_commits",
    "gitlab.get_commit": "get_commit",
    "gitlab.list_tags": "list_tags",
    "gitlab.list_releases": "list_releases",
    "gitlab.list_milestones": "list_milestones",
    "gitlab.list_repository_tree": "list_repository_tree",
    "gitlab.list_project_members": "list_project_members",
    "gitlab.list_pipeline_schedules": "list_pipeline_schedules",
    "gitlab.get_pipeline": "get_pipeline",
    "gitlab.get_job": "get_job",
    "gitlab.get_merge_request": "get_merge_request",
    "gitlab.get_work_item": "get_work_item",
    "gitlab.list_branches": "list_branches",
    "gitlab.list_groups": "list_groups",
    "gitlab.list_issues": "list_work_items",
    "gitlab.list_merge_requests": "list_merge_requests",
    "gitlab.list_pipelines": "list_pipelines",
    "gitlab.list_projects": "list_projects",
    "gitlab.read_file": "get_repository_file",
}
Purpose = Literal["resume", "rollback_own", "remediation"]
SkillStatus = Literal["draft", "published"]

_NAME_RE: Final = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_PLACEHOLDER_RE: Final = re.compile(r"\{([^{}]*)\}")
_TEMPLATE_RE: Final = re.compile(r"(\{input\.[a-z_]+\}|[^{}])+")
_KEY_VARIABLES: Final = frozenset({"project_id", "execution_id", "step_seq"})
# Liste blanche des mots-clés JSON Schema : tout le reste (patternProperties, unevaluated*,
# dependentSchemas, not, if/then/else, $ref, prefixItems...) est refusé, donc ne peut pas contourner
# la fermeture des objets.
_ALLOWED_KEYWORDS: Final = frozenset(
    {
        "type", "enum", "const", "properties", "required", "additionalProperties", "items",
        "minItems", "maxItems", "uniqueItems", "minLength", "maxLength", "pattern", "format",
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
        "minProperties", "maxProperties", "allOf", "anyOf", "oneOf", "description", "title",
        "default", "examples",
    }
)  # fmt: skip
_COMBINATORS: Final = ("allOf", "anyOf", "oneOf")
# Règles connues du code, avec la classe (et l'environnement) qu'elles visent : une règle hors de
# cette table, ou détournée vers une autre classe, est refusée au chargement.
RULE_BINDINGS: Final[Mapping[str, tuple[str, str | None]]] = {
    "R1-lecture": ("read", None),
    "R2-controle": ("control", None),
    "R3-niveau4-reprise-et-rollback": ("write_registry", "staging"),
    "R4-remediation-reversible": ("write_registry", None),
    "R5-remediation-autre": ("write_registry", None),
    "R6-ecriture-staging": ("write_registry", "staging"),
    "R7-ecriture-production": ("write_registry", "production"),
    "R8-irreversible": ("write_registry", None),
    "R9-hors-registre": ("write_foreign", None),
    "R10-destructif": ("destructive", None),
}


class CatalogError(Exception):
    """Le catalogue est invalide. Le message nomme la source et la règle, jamais une valeur."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=False)


def sha256_ref(raw: bytes) -> str:
    """Empreinte au format du contrat (`events.Sha256`) : `sha256:<64 hex>`."""
    return "sha256:" + hashlib.sha256(raw).hexdigest()


# --- Lecture sûre ------------------------------------------------------------------------------


def check_text_bytes(raw: bytes, source: str) -> str:
    """Texte UTF-8 en LF, sans BOM : sinon le hash dépendrait du poste de travail."""
    if len(raw) > MAX_CATALOG_FILE_BYTES:
        raise CatalogError(f"{source}: fichier trop volumineux")
    if raw.startswith(b"\xef\xbb\xbf"):
        raise CatalogError(f"{source}: BOM UTF-8 interdit")
    if b"\r" in raw:
        raise CatalogError(f"{source}: fins de ligne CRLF interdites (LF attendu)")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CatalogError(f"{source}: encodage UTF-8 attendu") from None


def parse_yaml_mapping(raw: bytes, source: str) -> dict[str, Any]:
    """Décode du YAML avec `safe_load` et exige un objet à la racine."""
    text = check_text_bytes(raw, source)
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        # `from None` : la cause YAML cite un extrait du fichier, qui ne doit sortir nulle part.
        raise CatalogError(f"{source}: YAML invalide ou non sûr") from None
    if not isinstance(loaded, dict) or not all(isinstance(k, str) for k in loaded):
        raise CatalogError(f"{source}: un objet YAML est attendu à la racine")
    return loaded


def _validate[M: BaseModel](model: type[M], data: Mapping[str, Any], source: str) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or '<racine>'}: {e['msg']}" for e in exc.errors()
        )
        # `from None` : la cause pydantic porte les valeurs invalides.
        raise CatalogError(f"{source}: {problems}") from None


# --- Outils ------------------------------------------------------------------------------------


def schema_problems(schema: object, path: str = "input") -> list[str]:
    """Défauts de fermeture d'un schéma d'entrée, à TOUS les niveaux.

    Chaque sous-schéma est un objet (pas de schéma booléen), n'utilise que des mots-clés de la
    liste blanche, déclare un `type` (ou `enum`/`const`), ferme ses objets par
    `additionalProperties: false` et déclare les `items` de ses tableaux.
    """
    if not isinstance(schema, dict):
        return [f"{path}: un schéma objet est attendu (pas de schéma booléen)"]
    problems: list[str] = []
    unknown = sorted(set(schema) - _ALLOWED_KEYWORDS)
    if unknown:
        problems.append(f"{path}: mots-clés non pris en charge : {unknown}")
    kind = schema.get("type")
    if isinstance(kind, str):
        types = [kind]
    elif isinstance(kind, list) and all(isinstance(t, str) for t in kind):
        types = list(kind)
    else:
        types = []
        if kind is not None:
            problems.append(f"{path}: type invalide")
    if kind is None and not any(k in schema for k in ("enum", "const", *_COMBINATORS)):
        problems.append(f"{path}: type, enum, const ou combinaison explicite requis")
    if ("properties" in schema or "required" in schema) and "object" not in types:
        problems.append(f"{path}: properties ou required exigent type object")
    if "object" in types and schema.get("additionalProperties") is not False:
        problems.append(f"{path}: additionalProperties doit valoir false")
    if "array" in types and not isinstance(schema.get("items"), dict):
        problems.append(f"{path}: un tableau déclare ses items")
    properties = schema.get("properties")
    if isinstance(properties, dict):
        for name, child in properties.items():
            problems.extend(schema_problems(child, f"{path}.{name}"))
    elif properties is not None:
        problems.append(f"{path}: properties doit être un objet")
    if "items" in schema:
        problems.extend(schema_problems(schema["items"], f"{path}[]"))
    for key in _COMBINATORS:
        branches = schema.get(key)
        if isinstance(branches, list):
            for i, child in enumerate(branches):
                problems.extend(schema_problems(child, f"{path}.{key}[{i}]"))
        elif branches is not None:
            problems.append(f"{path}: {key} doit être une liste")
    return problems


def output_shape_ok(shape: object) -> bool:
    """Forme abrégée de `output:` : un type, `{enum: [...]}`, `[forme]` ou `{champ: forme}`."""
    if isinstance(shape, str):
        return shape in OUTPUT_TYPES
    if isinstance(shape, list):
        return len(shape) == 1 and output_shape_ok(shape[0])
    if not isinstance(shape, dict) or not shape:
        return False
    if set(shape) == {"enum"}:
        return isinstance(shape["enum"], list)
    return all(output_shape_ok(child) for child in shape.values())


class Idempotency(_Strict):
    key: Annotated[str, Field(min_length=1, max_length=300)]
    strategy: Literal["lookup_then_create"] | None = None
    on_conflict: Literal["return_previous_result"] | None = None

    @model_validator(mode="after")
    def _exactly_one_policy(self) -> "Idempotency":
        if (self.strategy is None) == (self.on_conflict is None):
            raise ValueError("exactement un de strategy et on_conflict est requis")
        return self


class RegistryEntry(_Strict):
    resource_type: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
    external_id: Annotated[
        str, Field(min_length=1)
    ]  # un champ, ou un gabarit "{input.x}/{input.y}"
    marking: Annotated[str, Field(min_length=1)]

    def identify(self, params: Mapping[str, Any], output: Mapping[str, Any] | None = None) -> Any:
        """Valeur brute de l'identifiant (sortie puis paramètres), ou `None` si un champ manque.

        Un gabarit n'utilise que des paramètres d'entrée : il est composé en texte.
        """
        if "{" not in self.external_id:
            return (output or {}).get(self.external_id, params.get(self.external_id))
        parts = [
            params.get(name[len("input.") :]) for name in _PLACEHOLDER_RE.findall(self.external_id)
        ]
        if any(isinstance(v, bool) or not isinstance(v, int | str) or v == "" for v in parts):
            return None
        return _PLACEHOLDER_RE.sub(
            lambda m: str(params[m.group(1)[len("input.") :]]), self.external_id
        )

    @field_validator("marking")
    @classmethod
    def _marking_names_foreman(cls, value: str) -> str:
        if REGISTRY_MARKING not in value:
            raise ValueError(f"le marquage doit contenir {REGISTRY_MARKING}")
        return value


class Scope(_Strict):
    kind: ScopeKind
    target: str | None = None
    parent: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> "Scope":
        if self.kind == "create" and (self.parent is None or self.target is not None):
            raise ValueError("create exige parent (et pas target)")
        if self.kind == "update" and (self.target is None or self.parent is not None):
            raise ValueError("update exige target (et pas parent)")
        if self.kind == "read" and (self.target is not None or self.parent is not None):
            raise ValueError("read n'a ni target ni parent")
        return self


class PlaybookDefinition(_Strict):
    """Réversibilité et portée d'UN playbook, lues par la gateway avant la matrice."""

    reversibility: Literal["reversible", "compensable", "irreversible"]
    scope: Scope


class ToolDefinition(_Strict):
    """Définition d'un outil. La classe et la réversibilité viennent d'ici, jamais du modèle.

    Un outil `per_playbook` déclare `playbooks` (une entrée par valeur du paramètre `playbook`) ;
    la réversibilité et la portée effectives sont celles du playbook appelé
    (`effective_reversibility`, `effective_scope`). La gateway doit aussi imposer que
    `params.environment` soit celui du plan : le schéma seul ne le garantit pas.
    """

    tool: Annotated[str, Field(pattern=TOOL_NAME_PATTERN)]
    version: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    tool_class: Annotated[ToolClass, Field(alias="class")]
    reversibility: Reversibility
    connector: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
    backend: Backend = "rest"
    # Nom de l'outil sur le serveur MCP : choisi ici, jamais repris de `tools/list`.
    mcp_tool: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.\-]{1,128}$")] | None = None
    input: dict[str, JsonValue]
    output: dict[str, JsonValue]
    idempotency: Idempotency | None = None
    registry: RegistryEntry | None = None
    scope: Scope | None = None
    playbooks: dict[str, PlaybookDefinition] | None = None
    redact: list[str] = Field(default_factory=list)
    timeout_s: Annotated[int, Field(gt=0, le=900)]
    description: Annotated[str, Field(max_length=300)] | None = None  # destinée au modèle

    @property
    def name(self) -> str:
        return self.tool

    @model_validator(mode="after")
    def _consistent(self) -> "ToolDefinition":
        if not self.tool.startswith(f"{self.connector}."):
            raise ValueError("le nom de l'outil doit commencer par son connecteur")
        problems = self._input_problems()
        if problems:
            raise ValueError("; ".join(problems))
        self._check_backend()
        properties = self.input.get("properties")
        names = set(properties) if isinstance(properties, dict) else set()
        self._check_class(names)
        self._check_scopes(names)
        if self.registry is not None:
            external_id = self.registry.external_id
            if "{" in external_id:
                wanted = _PLACEHOLDER_RE.findall(external_id)
                known = all(w[len("input.") :] in names for w in wanted)
                if not (_TEMPLATE_RE.fullmatch(external_id) and known):
                    raise ValueError("registry.external_id: gabarit limité aux champs {input.x}")
            elif external_id not in names | set(self.output):
                raise ValueError("registry.external_id doit être un champ de input ou de output")
        if self.idempotency is not None:
            self._check_key(self.idempotency.key, names)
        return self

    def _check_backend(self) -> None:
        if (self.backend == "mcp") != (self.mcp_tool is not None):
            raise ValueError("mcp_tool est requis avec backend mcp, et seulement avec lui")
        if self.backend != "mcp":
            return
        if self.tool_class != "read":
            self._check_mcp_write()
        elif MCP_READS.get(self.tool) != self.mcp_tool:
            raise ValueError("lecture MCP absente de la table fermée MCP_READS")
        # La gateway projette la sortie MCP sur `output:` : une forme inconnue écarterait tout.
        if not output_shape_ok(self.output):
            raise ValueError("output: forme non reconnue (obligatoire avec backend mcp)")

    def _check_mcp_write(self) -> None:
        allowed = MCP_WRITES.get(self.tool)
        properties = self.input.get("properties")
        if (
            allowed is None
            or allowed.mcp_tool != self.mcp_tool
            or not isinstance(properties, dict)
            or set(properties) != allowed.inputs
        ):
            raise ValueError("écriture MCP absente de la table fermée MCP_WRITES")
        if (
            self.tool_class != "write_registry"
            or self.reversibility != "irreversible"
            or self.idempotency is None
            or self.idempotency.strategy != "lookup_then_create"
            or self.scope is None
            or self.scope.kind != "create"
        ):
            raise ValueError(
                "écriture MCP : write_registry, irreversible, lookup_then_create et portée create"
            )

    def _check_class(self, names: set[str]) -> None:
        is_write = self.tool_class in ("write_registry", "write_foreign", "destructive")
        if self.tool_class in ("read", "control") and self.reversibility != "not_applicable":
            raise ValueError("un outil de lecture ou de contrôle est not_applicable")
        if self.tool_class == "write_registry" and self.reversibility == "not_applicable":
            raise ValueError("un outil d'écriture déclare sa réversibilité")
        if is_write and self.idempotency is None:
            raise ValueError("un outil d'écriture déclare son idempotence")
        if self.tool_class == "write_registry" and self.registry is None:
            raise ValueError("un outil write_registry déclare son entrée de registre")
        if self.reversibility == "per_playbook":
            self._check_playbooks()
        elif self.playbooks is not None:
            raise ValueError("playbooks n'est admis que pour per_playbook")

    def _check_playbooks(self) -> None:
        properties = self.input.get("properties")
        playbook = properties.get("playbook") if isinstance(properties, dict) else None
        allowed = playbook.get("enum") if isinstance(playbook, dict) else None
        if not self.playbooks or not isinstance(allowed, list):
            raise ValueError("per_playbook exige playbooks et un enum input.playbook")
        if set(self.playbooks) != set(allowed):
            raise ValueError("playbooks doit couvrir exactement l'enum input.playbook")
        if self.scope is not None:
            raise ValueError("per_playbook : la portée est déclarée par playbook")
        if self.tool_class != "write_registry":
            raise ValueError("per_playbook concerne un outil write_registry")

    def _check_scopes(self, names: set[str]) -> None:
        scopes = [d.scope for d in (self.playbooks or {}).values()]
        if self.scope is not None:
            scopes.append(self.scope)
        elif self.playbooks is None:
            raise ValueError("la portée (scope) est obligatoire")
        for scope in scopes:
            for ref in (scope.parent, scope.target):
                if ref is not None and ref not in names:
                    raise ValueError("scope fait référence à un paramètre inconnu")
            if self.tool_class == "write_registry" and scope.kind == "read":
                raise ValueError("un outil d'écriture n'a pas une portée read")
            if self.tool_class in ("read", "control") and scope.kind != "read":
                raise ValueError("un outil de lecture ou de contrôle a une portée read")

    def effective_reversibility(self, params: Mapping[str, Any]) -> Reversibility:
        """Réversibilité de l'appel : celle du playbook pour un outil `per_playbook`."""
        if self.playbooks is None:
            return self.reversibility
        return self._playbook(params).reversibility

    def effective_scope(self, params: Mapping[str, Any]) -> Scope:
        if self.playbooks is None:
            if self.scope is None:  # exclu par le chargeur
                raise ValueError("portée absente")
            return self.scope
        return self._playbook(params).scope

    def _playbook(self, params: Mapping[str, Any]) -> PlaybookDefinition:
        definition = (self.playbooks or {}).get(str(params.get("playbook")))
        if definition is None:
            raise ValueError("playbook inconnu")
        return definition

    def _input_problems(self) -> list[str]:
        try:
            Draft202012Validator.check_schema(self.input)
        except SchemaError:
            return ["input: schéma JSON invalide"]
        problems = schema_problems(self.input)
        if self.input.get("type") != "object":
            problems.append("input: la racine doit être de type object")
        return problems

    @staticmethod
    def _check_key(key: str, input_names: set[str]) -> None:
        for placeholder in _PLACEHOLDER_RE.findall(key):
            if placeholder in _KEY_VARIABLES:
                continue
            if placeholder.startswith("input.") and placeholder[len("input.") :] in input_names:
                continue
            raise ValueError("idempotency.key: variable inconnue")


def parse_tool(raw: bytes, source: str) -> ToolDefinition:
    data = parse_yaml_mapping(raw, source)
    if "class" not in data or "reversibility" not in data:
        raise CatalogError(f"{source}: class et reversibility sont obligatoires")
    return _validate(ToolDefinition, data, source)


# --- Connecteurs -------------------------------------------------------------------------------

_CONNECTOR_NAME_RE: Final = re.compile(r"^[a-z][a-z0-9_]*$")
# Une sonde : un GET ou HEAD, ou la lecture MCP nommée (`MCP get_...`, `MCP list_...`).
_PROBE_CALL_RE: Final = re.compile(r"^((GET|HEAD) /[^\s]*|MCP (get|list)_[a-z_]+)$")


class PermissionHelp(_Strict):
    """Un droit RÉEL à cocher à la création du jeton, avec son explication (aide à l'écran)."""

    name: str = Field(min_length=1, max_length=80)
    explanation: str = Field(min_length=1, max_length=300)


class ConnectorHelp(_Strict):
    """Aide « Comment configurer ? » : étapes ordonnées, page de création, sources citées."""

    steps: list[str] = Field(min_length=1, max_length=12)
    url: str | None = Field(default=None, pattern=r"^https://\S+$", max_length=300)
    sources: list[str] = Field(default_factory=list, max_length=10)
    note: str | None = Field(default=None, max_length=500)


class TokenDeclaration(_Strict):
    """Un jeton du connecteur (`read`, `write`...) : ses scopes déclarés et son périmètre.

    Les scopes sont des noms (jamais une valeur de jeton). Un scope réel non confirmé reste marqué
    « à vérifier » dans le YAML, il n'est pas inventé.
    """

    scopes: list[str] = Field(min_length=1, max_length=20)
    boundary: str | None = Field(default=None, max_length=200)
    label: str = Field(min_length=1, max_length=120)  # libellé explicite affiché à l'écran
    permissions: list["PermissionHelp"] = Field(default_factory=list, max_length=20)


EXPECTS_RE: Final = re.compile(r"\s*([A-Za-z_][\w.]{0,63})\s*(>=|<=|==|>|<)\s*(-?\d{1,15})\s*")


class ProbeDefinition(_Strict):
    """Une sonde déclarée : un appel en LECTURE SEULE (GET, HEAD ou outil MCP de lecture) qui
    prouve un droit.

    `expects` (ex. « access_level >= 40 ») est évalué par la gateway sur les valeurs que la sonde
    observe (`ProbeOutcome.observed`) : valeur absente ou hors condition = droit manquant.
    """

    name: str = Field(pattern=_CONNECTOR_NAME_RE.pattern, max_length=64)
    token: str
    call: str = Field(max_length=300)
    expects: str | None = Field(default=None, max_length=200)

    @field_validator("expects")
    @classmethod
    def _expects_form(cls, value: str | None) -> str | None:
        if value is not None and not EXPECTS_RE.fullmatch(value):
            raise ValueError("expects: forme « champ >= entier » (>=, <=, ==, >, <)")
        return value

    @field_validator("call")
    @classmethod
    def _read_only(cls, value: str) -> str:
        if not _PROBE_CALL_RE.fullmatch(value):
            raise ValueError("call: une sonde est un GET, un HEAD ou une lecture MCP")
        return value


# https obligatoire : ces URL reçoivent le code, le secret client et les jetons. Ni identifiants
# dans l'URL, ni fragment.
HttpsUrl = Annotated[str, Field(pattern=r"^https://[^\s/?#@]+(/[^\s#]*)?$", max_length=300)]


class OAuthDeclaration(_Strict):
    """Bloc `oauth:` d'un connecteur : ressource à découvrir (RFC 9728), scopes demandés et hôtes
    permis. Les points d'accès viennent de la découverte, jamais d'une saisie."""

    resource: HttpsUrl
    scopes: list[str] = Field(min_length=1, max_length=20)
    allowed_hosts: list[Annotated[str, Field(pattern=r"^[a-z0-9.\-]{1,253}$")]] = Field(
        min_length=1, max_length=10
    )

    @model_validator(mode="after")
    def _hosts_allowed(self) -> "OAuthDeclaration":
        if urlsplit(self.resource).netloc not in self.allowed_hosts:
            raise ValueError("resource : hôte absent de allowed_hosts")
        return self


class McpDefinition(_Strict):
    """Serveur MCP (HTTP streamable) d'un connecteur : URL, hôtes permis et authentification."""

    url: str = Field(pattern=r"^https://\S+$", max_length=300)
    allowed_hosts: list[Annotated[str, Field(pattern=r"^[a-z0-9.\-]{1,253}$")]] = Field(
        min_length=1, max_length=10
    )
    auth: Literal["oauth", "api_token"]

    @model_validator(mode="after")
    def _url_is_allowed(self) -> "McpDefinition":
        parts = urlsplit(self.url)
        if parts.username is not None or parts.password is not None or parts.fragment:
            raise ValueError("url: ni identifiants ni ancre")
        if parts.hostname not in self.allowed_hosts:
            raise ValueError("url: hôte absent de allowed_hosts")
        return self


class ConnectorDefinition(_Strict):
    """`integrations/<c>/connector.yaml` : le modèle déclaratif d'un connecteur."""

    connector: str = Field(pattern=_CONNECTOR_NAME_RE.pattern, max_length=64)
    version: int = Field(ge=1)
    availability: Literal["available", "soon"] = "available"  # « soon » : simulé, non configurable
    help: ConnectorHelp | None = None
    auth: Literal["token", "oauth"] = "token"
    oauth: OAuthDeclaration | None = None
    mcp: McpDefinition | None = None  # requis dès qu'un outil du connecteur est en `backend: mcp`
    tokens: dict[str, TokenDeclaration] = Field(min_length=1)
    tools_enabled_when: dict[str, list[str]] = Field(default_factory=dict)
    probes: list[ProbeDefinition] = Field(min_length=1, max_length=50)
    strip_from_results: list[str] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _coherent(self) -> "ConnectorDefinition":
        if (self.auth == "oauth") != (self.oauth is not None):
            raise ValueError("oauth: bloc requis avec auth: oauth, interdit sinon")
        names = [p.name for p in self.probes]
        if len(set(names)) != len(names):
            raise ValueError("probes: nom en double")
        if any(p.token not in self.tokens for p in self.probes):
            raise ValueError("probes: jeton non déclaré")
        for tool, needed in self.tools_enabled_when.items():
            if not tool.startswith(f"{self.connector}.") or any(
                t not in self.tokens for t in needed
            ):
                raise ValueError("tools_enabled_when: outil ou jeton inconnu")
        return self


def parse_connector(raw: bytes, source: str) -> ConnectorDefinition:
    return _validate(ConnectorDefinition, parse_yaml_mapping(raw, source), source)


# --- Skills ------------------------------------------------------------------------------------


class SkillDocument(_Strict):
    """Un `SKILL.md`. `sha256` couvre les octets exacts du fichier : un octet change le hash."""

    name: Annotated[str, Field(pattern=_NAME_RE.pattern)]
    version: Annotated[int, Field(ge=1, strict=True)]
    status: SkillStatus
    description: Annotated[str, Field(min_length=1, max_length=500)]
    tools: list[Annotated[str, Field(pattern=TOOL_NAME_PATTERN)]]
    body: Annotated[str, Field(min_length=1)]
    sha256: Sha256

    @field_validator("body")
    @classmethod
    def _has_sections(cls, value: str) -> str:
        lines = {line.strip() for line in value.splitlines()}
        missing = [s for s in SKILL_SECTIONS if s not in lines]
        if missing:
            raise ValueError(f"sections manquantes : {', '.join(missing)}")
        return value


class _SkillFrontMatter(_Strict):
    name: str
    version: Annotated[int, Field(strict=True)]
    status: SkillStatus
    description: str
    tools: list[str]


def parse_skill(raw: bytes, source: str, expected_name: str | None = None) -> SkillDocument:
    text = check_text_bytes(raw, source)
    opening = "---\n"
    if not text.startswith(opening):
        raise CatalogError(f"{source}: front matter manquant")
    end = text.find("\n---\n", len(opening) - 1)
    if end == -1:
        raise CatalogError(f"{source}: front matter non terminé")
    front_raw = text[len(opening) : end + 1]
    body = text[end + len("\n---\n") :]
    front = parse_yaml_mapping(front_raw.encode("utf-8"), f"{source} (front matter)")
    meta = _validate(_SkillFrontMatter, front, source)
    if expected_name is not None and meta.name != expected_name:
        raise CatalogError(f"{source}: le nom du Skill doit être celui de son dossier")
    return _validate(
        SkillDocument,
        {**meta.model_dump(), "body": body, "sha256": sha256_ref(raw)},
        source,
    )


# --- Référentiels ------------------------------------------------------------------------------


class Referentiel(_Strict):
    """Faits d'infrastructure (YAML). Le contenu est libre, le hash le trace."""

    name: Annotated[str, Field(pattern=_NAME_RE.pattern)]
    sha256: Sha256
    data: dict[str, JsonValue] = Field(min_length=1)


def parse_referentiel(raw: bytes, name: str, source: str) -> Referentiel:
    data = parse_yaml_mapping(raw, source)
    return _validate(Referentiel, {"name": name, "sha256": sha256_ref(raw), "data": data}, source)


# --- Matrice -----------------------------------------------------------------------------------


def _as_list(value: object) -> object:
    return value if value is None or isinstance(value, list) else [value]


class RuleMatch(_Strict):
    tool_class: Annotated[ToolClass, Field(alias="class")]
    env: list[str] | None = None
    purpose: list[Purpose] | None = None
    reversibility: list[Reversibility] | None = None

    @field_validator("env", "purpose", "reversibility", mode="before")
    @classmethod
    def _wrap(cls, value: object) -> object:
        return _as_list(value)


class Rule(_Strict):
    id: str
    match: RuleMatch
    roles: list[str] | None = None
    min_level: Annotated[int, Field(ge=1, le=4)] | None = None
    requires: list[Requirement] = Field(default_factory=list)
    decision: Decision
    never_autonomous: bool = False

    @field_validator("id")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in RULE_BINDINGS:
            raise ValueError("règle de matrice inconnue")
        return value

    @model_validator(mode="after")
    def _requires_follow_decision(self) -> "Rule":
        if self.decision == "allow" and self.requires:
            raise ValueError("allow n'a pas de requires (utiliser allow_if)")
        if self.decision == "allow_if" and not self.requires:
            raise ValueError("allow_if exige au moins un requires")
        tool_class = self.match.tool_class
        if tool_class in ("write_registry", "write_foreign", "destructive"):
            if self.decision != "allow_if":
                raise ValueError("une écriture n'est jamais allow : allow_if avec exigences")
            if tool_class == "write_registry" and "plan_approved" not in self.requires:
                raise ValueError("une écriture dans le registre exige plan_approved")
        if self.never_autonomous and (
            self.decision != "allow_if" or "admin_approved" not in self.requires
        ):
            raise ValueError("never_autonomous exige allow_if avec admin_approved")
        if tool_class == "destructive" and (
            "admin_approved" not in self.requires or not self.never_autonomous
        ):
            raise ValueError("une règle destructive exige admin_approved et never_autonomous")
        bound_class, bound_env = RULE_BINDINGS[self.id]
        if tool_class != bound_class:
            raise ValueError(f"la règle {self.id} porte sur la classe {bound_class}")
        if bound_env is not None and self.match.env != [bound_env]:
            raise ValueError(f"la règle {self.id} porte sur l'environnement {bound_env}")
        return self


class EnvironmentAutonomy(_Strict):
    max_level: Annotated[int, Field(ge=1, le=4)]
    admin_approval_required: bool


class Approvers(_Strict):
    """Rôles autorisés à donner chaque approbation : le front lit cette liste."""

    developer: Annotated[list[str], Field(min_length=1)]
    admin: Annotated[list[str], Field(min_length=1)]


class Autonomy(_Strict):
    org_ceiling: Annotated[int, Field(ge=1, le=4)]
    environments: dict[str, EnvironmentAutonomy] = Field(min_length=1)


class ExecutionBudget(_Strict):
    max_tool_calls: Annotated[int, Field(gt=0)]
    max_minutes: Annotated[int, Field(gt=0)]
    max_retries_per_step: Annotated[int, Field(ge=0)]
    max_model_cost_eur: Annotated[float, Field(ge=0)]


class TurnBudget(_Strict):
    max_model_calls: Annotated[int, Field(gt=0)]
    max_tokens: Annotated[int, Field(gt=0)]
    max_cost_eur: Annotated[float, Field(ge=0)]
    max_seconds: Annotated[int, Field(gt=0)]


class Budgets(_Strict):
    per_execution: ExecutionBudget
    per_turn: TurnBudget


class PolicyMatrix(_Strict):
    """Matrice de la gateway. Ici : chargement et validation, l'évaluation est ailleurs."""

    version: Literal[1]
    default: Literal["deny"]
    roles: Annotated[list[str], Field(min_length=1)]
    approvers: Approvers
    autonomy: Autonomy
    classes: dict[str, str]
    budgets: Budgets
    rules: Annotated[list[Rule], Field(min_length=1)]

    @model_validator(mode="after")
    def _consistent(self) -> "PolicyMatrix":
        ids = [rule.id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("identifiant de règle en double")
        if set(self.classes) != set(get_args(ToolClass)):
            raise ValueError("classes : les cinq classes d'outils sont attendues")
        if not set(self.approvers.developer + self.approvers.admin) <= set(self.roles):
            raise ValueError("approvers : rôle inconnu")
        production = self.autonomy.environments.get("production")
        if production is not None and production.max_level > MAX_PRODUCTION_LEVEL:
            raise ValueError("production : max_level supérieur à 3 refusé")
        for rule in self.rules:
            unknown_env = set(rule.match.env or []) - set(self.autonomy.environments)
            if unknown_env:
                raise ValueError("règle sur un environnement absent de autonomy.environments")
            if rule.roles is not None and not set(rule.roles) <= set(self.roles):
                raise ValueError("règle avec un rôle inconnu")
        return self


def parse_policy(raw: bytes, source: str) -> PolicyMatrix:
    return _validate(PolicyMatrix, parse_yaml_mapping(raw, source), source)


# --- Assemblage --------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Catalog:
    tools: Mapping[str, ToolDefinition]
    skills: Mapping[str, SkillDocument]
    referentiels: Mapping[str, Referentiel]
    policy: PolicyMatrix
    policy_sha256: str
    connectors: Mapping[str, ConnectorDefinition] = field(default_factory=dict)


def build_catalog(
    *,
    tools: Iterable[ToolDefinition],
    skills: Iterable[SkillDocument],
    referentiels: Iterable[Referentiel],
    policy: PolicyMatrix,
    policy_sha256: str,
    environment: str,
    connectors: Iterable[ConnectorDefinition] = (),
) -> Catalog:
    """Assemble le catalogue et applique les règles transverses.

    Un Skill `draft` n'est utilisable qu'en staging ; un Skill ne cite que des outils connus.
    """
    tool_map: dict[str, ToolDefinition] = {}
    for tool in tools:
        if tool.tool in tool_map:
            raise CatalogError(f"outil en double : {tool.tool}")
        tool_map[tool.tool] = tool
    skill_map: dict[str, SkillDocument] = {}
    for skill in skills:
        if skill.name in skill_map:
            raise CatalogError(f"Skill en double : {skill.name}")
        if skill.status == "draft" and environment not in DRAFT_ALLOWED_ENVIRONMENTS:
            raise CatalogError(f"Skill {skill.name} en brouillon : refusé hors staging")
        unknown = [t for t in skill.tools if t not in tool_map]
        if unknown:
            raise CatalogError(f"Skill {skill.name} cite des outils inconnus : {unknown}")
        skill_map[skill.name] = skill
    ref_map: dict[str, Referentiel] = {}
    for ref in referentiels:
        if ref.name in ref_map:
            raise CatalogError(f"référentiel en double : {ref.name}")
        ref_map[ref.name] = ref
    connector_map: dict[str, ConnectorDefinition] = {}
    for connector in connectors:
        if connector.connector in connector_map:
            raise CatalogError(f"connecteur en double : {connector.connector}")
        unknown = [t for t in connector.tools_enabled_when if t not in tool_map]
        if unknown:
            raise CatalogError(f"connecteur {connector.connector} cite des outils inconnus")
        connector_map[connector.connector] = connector
    for tool in tool_map.values():
        declared = connector_map.get(tool.connector)
        if tool.backend == "mcp" and (declared is None or declared.mcp is None):
            raise CatalogError(f"outil {tool.tool} : backend mcp sans bloc mcp du connecteur")
    return Catalog(tool_map, skill_map, ref_map, policy, policy_sha256, connector_map)
