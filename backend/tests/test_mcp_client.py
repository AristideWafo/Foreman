"""Client MCP : hôtes en liste blanche, 401 sans fuite de jeton, outil hors YAML refusé."""

import json
import logging

import httpx2
import pytest
from pydantic import JsonValue, SecretStr, ValidationError

from foreman.core.catalog import McpDefinition
from foreman.core.ports import AdapterError, PermissionMissing
from foreman.infra.mcp.client import McpToolAdapter
from test_gateway import base_catalog

TOKEN = "jeton-opaque-" + "Z" * 24  # forme volontairement inconnue du masquage
HOST = "mcp.example.org"
SERVER = McpDefinition(url=f"https://{HOST}/mcp", allowed_hosts=[HOST], auth="api_token")


class FixedTokens:
    async def bearer(self) -> SecretStr:
        return SecretStr(TOKEN)


class FakeMcpServer(httpx2.AsyncBaseTransport):
    """Serveur MCP en mémoire (HTTP streamable, réponses JSON). Offre `remote_list` (déclaré) et
    `delete_everything` (hors YAML). `status` force une réponse HTTP, `redirect` une redirection."""

    def __init__(self, status: int | None = None, redirect: str | None = None) -> None:
        self.status, self.redirect = status, redirect
        self.requests: list[httpx2.Request] = []
        self.called: list[str] = []

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.redirect is not None:
            return httpx2.Response(307, headers={"location": self.redirect})
        if self.status is not None:
            return httpx2.Response(self.status, text=f"refusé : {TOKEN}")
        if request.method != "POST":
            return httpx2.Response(405)
        message = json.loads(await request.aread())
        if "id" not in message:
            return httpx2.Response(202)
        reply: dict[str, JsonValue] = {"jsonrpc": "2.0", "id": message["id"]}
        match message["method"]:
            case "initialize":
                reply["result"] = {
                    "protocolVersion": message["params"]["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fake", "version": "1"},
                }
            case "tools/list":
                reply["result"] = {
                    "tools": [
                        {"name": n, "inputSchema": {"type": "object"}}
                        for n in ("remote_list", "delete_everything")
                    ]
                }
            case "tools/call":
                self.called.append(message["params"]["name"])
                reply["result"] = {"content": [], "structuredContent": {"groups": []}}
            case _:
                reply["error"] = {"code": -32601, "message": "inconnu"}
        return httpx2.Response(200, json=reply)


def adapter(server: FakeMcpServer, endpoint: McpDefinition = SERVER) -> McpToolAdapter:
    tool = (
        base_catalog()
        .tools["gitlab.list_groups"]
        .model_copy(update={"backend": "mcp", "mcp_tool": "remote_list"})
    )
    return McpToolAdapter("gitlab", endpoint, [tool], FixedTokens(), transport=server)


async def test_a_host_outside_the_allowlist_is_never_contacted() -> None:
    with pytest.raises(ValidationError, match="allowed_hosts"):
        McpDefinition(url="https://evil.example/mcp", allowed_hosts=[HOST], auth="oauth")

    redirecting = FakeMcpServer(redirect="https://evil.example/mcp")
    with pytest.raises(AdapterError):
        await adapter(redirecting).execute("gitlab.list_groups", {}, "")
    assert {r.url.host for r in redirecting.requests} == {HOST}

    # Même si une URL hors liste échappait au catalogue : rien ne part.
    bypassed = McpDefinition.model_construct(
        url="https://evil.example/mcp", allowed_hosts=[HOST], auth="oauth"
    )
    untouched = FakeMcpServer()
    with pytest.raises(AdapterError):
        await adapter(untouched, bypassed).execute("gitlab.list_groups", {}, "")
    assert untouched.requests == []


@pytest.mark.parametrize("status", [401, 403])
async def test_a_rejected_token_is_a_missing_permission_and_is_never_logged(
    status: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeMcpServer(status=status)

    with pytest.raises(PermissionMissing) as missing:
        await adapter(server).execute("gitlab.list_groups", {}, "")

    assert server.requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in caplog.text
    assert TOKEN not in str(missing.value)


async def test_only_yaml_tools_are_called_and_drift_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeMcpServer()
    client = adapter(server)

    with pytest.raises(AdapterError):
        await client.execute("gitlab.delete_everything", {}, "")
    assert server.requests == []

    result = await client.execute("gitlab.list_groups", {}, "")

    assert result.output == {"groups": []}
    assert server.called == ["remote_list"]
    assert "dérive de tools/list" in caplog.text
    assert TOKEN not in caplog.text
