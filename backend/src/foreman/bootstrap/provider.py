"""Composition de la boucle d'agent : rejeu en CI et en EVAL, vrai LLM partout ailleurs.

Le rejeu est FORCÉ en CI (variable `CI`) et pour le profil EVAL : aucun appel réseau ni payant.
Ailleurs, le rejeu n'est jamais consulté : sans clé ni modèle en base, la vraie boucle lève
`LlmNotConfigured` et le tour échoue avec `llm_not_configured` (pas de repli silencieux).
"""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import httpx2

from foreman.core.catalog import Catalog, ToolDefinition
from foreman.core.llm import LlmSettings
from foreman.core.ports import AgentLoop, ToolCall
from foreman.core.secrets import SecretStore
from foreman.core.turn import MAX_READS_PER_ROUND
from foreman.core.turn_budget import MAX_TOOL_ROUNDS
from foreman.infra.llm_settings import SecretLlmSettings
from foreman.integrations.anthropic.wire import (
    SYSTEM_PROMPT,
    TOOLS,
    WRITE_TOOLS_HEADING,
    decode_arguments,
    from_wire,
    to_wire,
)
from foreman.integrations.strands.loop import (
    AnthropicModels,
    ConfiguredModels,
    ModelFactory,
    ModelSource,
    StrandsAgentLoop,
)
from foreman.integrations.strands.replay import ReplayModel


def _available(catalog: Catalog) -> list[ToolDefinition]:
    """Outils des connecteurs `available` (les « bientôt disponibles » restent cachés du modèle)."""
    live = {n for n, c in catalog.connectors.items() if c.availability == "available"}
    return [t for t in catalog.tools.values() if t.connector in live]


def read_tool_definitions(catalog: Catalog) -> list[dict[str, Any]]:
    """Seuls les outils `read` deviennent des outils du modèle ; la gateway valide les paramètres
    (`strict: false`), les écritures ne passent que par `propose_plan`."""
    return [
        {
            "name": to_wire(t.name),
            "description": t.description or t.name,
            "strict": False,
            "input_schema": t.input,
        }
        for t in _available(catalog)
        if t.tool_class == "read"
    ]


def build_prompt(catalog: Catalog) -> str:
    """Prompt système + écritures possibles (nom, paramètres, requis*) lues du catalogue."""
    lines = []
    for t in _available(catalog):
        if t.tool_class == "read":
            continue
        props = t.input.get("properties")
        required = t.input.get("required")
        names = sorted(props) if isinstance(props, dict) else []
        req = set(required) if isinstance(required, list) else set()
        lines.append(f"- {t.name}({', '.join(n + '*' if n in req else n for n in names)})")
    limits = (
        f"Limites : au plus {MAX_READS_PER_ROUND} appels de lecture par réponse et "
        f"{MAX_TOOL_ROUNDS} réponses de lecture par tour ; une lecture au-delà est refusée "
        "(limit_reached) et n'a rien lu. Dis-le plutôt que de deviner ce qu'elle aurait renvoyé."
    )
    return SYSTEM_PROMPT + "\n" + limits + "\n\n" + WRITE_TOOLS_HEADING + "\n" + "\n".join(lines)


class AnthropicWireCodec:
    """Noms `to_wire`/`from_wire` et décodage de `propose_plan`."""

    def to_wire(self, name: str) -> str:
        return to_wire(name)

    def decode(self, wire_name: str, raw: Mapping[str, object]) -> ToolCall:
        name = from_wire(wire_name)
        return ToolCall(name, decode_arguments(name, raw))


def agent_loop(source: ModelSource, catalog: Catalog) -> StrandsAgentLoop:
    """Outils (`propose_plan`, `ask_user`, lectures) et prompt montrés au modèle ; seules les
    lectures sont exécutables par la boucle."""
    tools: list[dict[str, Any]] = [*TOOLS, *read_tool_definitions(catalog)]
    return StrandsAgentLoop(
        source,
        AnthropicWireCodec(),
        reads=[t.name for t in _available(catalog) if t.tool_class == "read"],
        tools=tools,
        prompt=build_prompt(catalog),
    )


def anthropic_models(http_client: httpx2.AsyncClient | None = None) -> AnthropicModels:
    """Fabrique réelle, avec le mode strict des outils déclarés tels dans `TOOLS`."""
    strict = [t["name"] for t in TOOLS if t.get("strict")]
    return AnthropicModels(strict_tools=strict, http_client=http_client)


def strands_loop(
    settings: LlmSettings, catalog: Catalog, models: ModelFactory | None = None
) -> StrandsAgentLoop:
    return agent_loop(ConfiguredModels(settings, models or anthropic_models()), catalog)


def replay_loop(catalog: Catalog, catalog_dir: Path) -> StrandsAgentLoop:
    """La même boucle sur le modèle rejoué (`catalog/recordings`) : aucun réseau, aucun coût."""
    return agent_loop(ReplayModel.from_dir(catalog_dir, to_wire=to_wire), catalog)


def choose_loop(
    replay: AgentLoop,
    secrets: SecretStore,
    *,
    force_replay: bool,
    catalog: Catalog,
    settings: LlmSettings | None = None,
) -> AgentLoop:
    """`force_replay` : profil EVAL. La variable `CI` force aussi le rejeu."""
    if force_replay or os.environ.get("CI"):
        return replay
    return strands_loop(settings or SecretLlmSettings(secrets), catalog)
