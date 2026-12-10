"""Backend `mcp` côté catalogue et gateway : projection de la sortie, écriture fermée."""

from collections.abc import Mapping

import pytest
from pydantic import JsonValue, ValidationError

from foreman.bootstrap.provider import read_tool_definitions
from foreman.core.catalog import MCP_READS, MCP_WRITES, McpWrite, ToolDefinition
from foreman.core.gateway.errors import CallDenied
from foreman.core.gateway.port import ReadCall
from foreman.core.ports import AdapterResult
from foreman.core.store import DEV_USER_ID
from test_gateway import BACKEND, make_world, real_catalog


class ChattyMcpAdapter:
    """Renvoie bien plus que le schéma `output:`, comme un serveur MCP."""

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        group: dict[str, JsonValue] = {
            "id": 7,
            "name": "Equipe",
            "fullPath": "demo/equipe",
            "webUrl": "https://gitlab.example.org/demo/equipe",
            "runners_token": "hors-schema",
        }
        return AdapterResult(output={"nodes": [group], "instructions": "hors-schema"})


async def test_fields_outside_the_output_schema_are_dropped_and_the_backend_is_audited() -> None:
    world = make_world(gitlab=ChattyMcpAdapter())
    project = (await world.projects.create("p")).id

    out = await world.gateway.read(ReadCall(project, DEV_USER_ID, "gitlab.list_groups", {}))

    assert set(out) == {"nodes"} and "Equipe" in str(out)
    assert "hors-schema" not in str(out)
    row = (await world.stores.audit.list_for_project(project))[-1]
    assert row.result_redacted is not None and row.result_redacted["backend"] == "mcp"


async def test_the_mcp_writes_are_frozen_closed_and_never_reachable_from_the_chat() -> None:
    # Table figée : l'élargir se voit dans ce test, donc en relecture.
    assert dict(MCP_WRITES) == {
        "gitlab.create_project": McpWrite(
            "save_project",
            frozenset({"parent_group_id", "name", "path", "boilerplate"}),
            free_text=frozenset({"name"}),
        ),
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
    declared = real_catalog().tools["gitlab.create_project"].model_dump(by_alias=True)
    ToolDefinition.model_validate(declared)
    properties = declared["input"]["properties"]
    for change in (
        {"tool": "gitlab.update_project"},
        {"mcp_tool": "delete_project"},
        # Un champ désignant un projet EXISTANT transformerait la création en modification.
        {
            "input": {
                **declared["input"],
                "properties": {**properties, "project_id": {"type": "integer"}},
            }
        },
        {"reversibility": "compensable"},
    ):
        with pytest.raises(ValidationError, match="MCP"):
            ToolDefinition.model_validate({**declared, **change})

    world = make_world(real_catalog())
    project = (await world.projects.create("p")).id
    assert not any("create_" in str(t["name"]) for t in read_tool_definitions(world.catalog))
    with pytest.raises(CallDenied) as denied:
        call = ReadCall(project, DEV_USER_ID, "gitlab.create_project", {"parent_group_id": BACKEND})
        await world.gateway.read(call)
    assert denied.value.code == "policy_denied" and world.gitlab.calls == 0


def test_a_remote_write_cannot_be_declared_as_a_read() -> None:
    reads = [
        t for t in real_catalog().tools.values() if t.backend == "mcp" and t.tool_class == "read"
    ]
    # Table figée sur les outils réels : ni plus, ni moins.
    assert {t.tool: t.mcp_tool for t in reads} == dict(MCP_READS)
    declared = real_catalog().tools["gitlab.list_pipelines"].model_dump(by_alias=True)
    for change in ({"mcp_tool": "delete_pipeline"}, {"tool": "gitlab.get_artifact_file"}):
        with pytest.raises(ValidationError, match="MCP_READS"):
            ToolDefinition.model_validate({**declared, **change})
