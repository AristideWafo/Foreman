"""Backend `mcp` côté catalogue et gateway : projection de la sortie, écriture impossible."""

from collections.abc import Mapping

import pytest
from pydantic import JsonValue, ValidationError

from foreman.bootstrap.provider import read_tool_definitions
from foreman.core.catalog import Catalog, McpDefinition, ToolDefinition
from foreman.core.gateway.errors import CallDenied
from foreman.core.gateway.pipeline import ToolGateway
from foreman.core.gateway.port import ReadCall
from foreman.core.ports import AdapterResult
from foreman.core.store import DEV_USER_ID
from support import dev_members
from test_gateway import World, base_catalog, make_world, with_tool


class ChattyMcpAdapter:
    """Renvoie bien plus que le schéma `output:`, comme un serveur MCP."""

    def __init__(self) -> None:
        self.calls = 0

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        self.calls += 1
        group: dict[str, JsonValue] = {
            "id": 7,
            "name": "Equipe",
            "full_path": "demo/equipe",
            "web_url": "https://gitlab.example.org/demo/equipe",
            "runners_token": "hors-schema",
        }
        return AdapterResult(output={"groups": [group], "instructions": "hors-schema"})


def mcp_world(
    tool: str,
) -> tuple[World, Catalog, ToolGateway, ChattyMcpAdapter]:
    world = make_world()
    catalog = base_catalog()
    base = catalog.connectors["gitlab"]
    endpoint = McpDefinition(
        url="https://mcp.example.org/mcp", allowed_hosts=["mcp.example.org"], auth="oauth"
    )
    connectors = {**catalog.connectors, "gitlab": base.model_copy(update={"mcp": endpoint})}
    catalog = with_tool(catalog, tool, backend="mcp", mcp_tool="remote_tool")
    catalog = Catalog(
        catalog.tools,
        catalog.skills,
        catalog.referentiels,
        catalog.policy,
        catalog.policy_sha256,
        connectors,
    )
    adapter = ChattyMcpAdapter()
    gateway = ToolGateway(
        catalog=catalog,
        stores=world.stores,
        adapters={"gitlab": world.gitlab, "server": world.server, "dns": world.gitlab},
        members=dev_members(),
        mcp_adapters={"gitlab": adapter},
    )
    return world, catalog, gateway, adapter


async def test_fields_outside_the_output_schema_are_dropped_and_the_backend_is_audited() -> None:
    world, _, gateway, adapter = mcp_world("gitlab.list_groups")
    project = (await world.projects.create("p")).id

    out = await gateway.read(ReadCall(project, DEV_USER_ID, "gitlab.list_groups", {}))

    assert (adapter.calls, world.gitlab.calls) == (1, 0)
    assert set(out) == {"groups"}
    assert "hors-schema" not in str(out)
    assert "Equipe" in str(out)
    row = (await world.stores.audit.list_for_project(project))[-1]
    assert row.result_redacted is not None and row.result_redacted["backend"] == "mcp"


async def test_an_mcp_write_tool_is_neither_listed_nor_callable_from_the_chat() -> None:
    declared = base_catalog().tools["gitlab.create_group"].model_dump(by_alias=True)
    with pytest.raises(ValidationError, match="aucune écriture via MCP"):
        ToolDefinition.model_validate({**declared, "backend": "mcp", "mcp_tool": "create_group"})
    # Même si un tel outil entrait dans le catalogue : jamais exposé ni appelé par le chat.
    world, catalog, gateway, adapter = mcp_world("gitlab.create_group")
    project = (await world.projects.create("p")).id

    names = {t["name"] for t in read_tool_definitions(catalog)}
    with pytest.raises(CallDenied) as denied:
        await gateway.read(
            ReadCall(project, DEV_USER_ID, "gitlab.create_group", {"parent_group_id": 1000})
        )

    assert not any("create_group" in name for name in names)
    assert denied.value.code == "policy_denied"
    assert adapter.calls == 0
