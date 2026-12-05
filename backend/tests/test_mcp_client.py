"""Client MCP : hôtes en liste blanche, refus sans fuite de jeton, outil non déclaré refusé."""

import logging

import httpx2
import pytest
from pydantic import JsonValue, SecretStr, ValidationError

from foreman.core.catalog import McpDefinition
from foreman.core.ports import AdapterError, PermissionMissing
from foreman.infra.mcp.client import McpCall, McpConnection
from mcp_fake import FakeGitLabMcpServer

TOKEN = "jeton-opaque-" + "Z" * 24  # forme volontairement inconnue du masquage
HOST = "mcp.example.org"
SERVER = McpDefinition(url=f"https://{HOST}/mcp", allowed_hosts=[HOST], auth="api_token")


class FixedTokens:
    """Faux `AccessTokens` : toujours le même jeton."""

    async def bearer(self, *, rejected: SecretStr | None = None) -> SecretStr:
        return SecretStr(TOKEN)

    async def reject(self, token: SecretStr) -> None:
        return None


async def call(
    server: httpx2.AsyncBaseTransport, name: str = "list_groups", endpoint: McpDefinition = SERVER
) -> JsonValue:
    connection = McpConnection("gitlab", endpoint, ["list_groups"], FixedTokens(), transport=server)

    async def work(session: McpCall) -> JsonValue:
        return await session(name, {})

    return await connection.run(work)


async def test_a_host_outside_the_allowlist_is_never_contacted() -> None:
    with pytest.raises(ValidationError, match="allowed_hosts"):
        McpDefinition(url="https://evil.example/mcp", allowed_hosts=[HOST], auth="oauth")

    redirecting = FakeGitLabMcpServer(redirect="https://evil.example/mcp")
    with pytest.raises(AdapterError):
        await call(redirecting)
    assert {r.url.host for r in redirecting.requests} == {HOST}

    # Même si une URL hors liste échappait au catalogue : rien ne part.
    bypassed = McpDefinition.model_construct(
        url="https://evil.example/mcp", allowed_hosts=[HOST], auth="oauth"
    )
    untouched = FakeGitLabMcpServer()
    with pytest.raises(AdapterError):
        await call(untouched, endpoint=bypassed)
    assert untouched.requests == []


async def test_a_forbidden_token_is_a_missing_permission_and_is_never_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeGitLabMcpServer(status=403)  # le faux recopie le jeton dans le corps

    with pytest.raises(PermissionMissing) as missing:
        await call(server)

    assert server.requests[0].headers["authorization"] == f"Bearer {TOKEN}"
    assert TOKEN not in caplog.text and TOKEN not in str(missing.value)


async def test_only_declared_tools_are_called_and_drift_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    server = FakeGitLabMcpServer({"list_groups": lambda _: {"nodes": []}})

    with pytest.raises(AdapterError):
        await call(server, "delete_project")  # même offert par le serveur
    assert server.calls == []

    assert await call(server) == {"nodes": []}
    assert [name for name, _ in server.calls] == ["list_groups"]
    assert "dérive de tools/list" in caplog.text and TOKEN not in caplog.text
