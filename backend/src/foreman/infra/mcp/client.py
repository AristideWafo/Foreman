"""`McpToolAdapter` : le port `ToolAdapter` sur un serveur MCP en HTTP streamable.

Appelé par la gateway seule. Le serveur est non fiable : seuls les outils déclarés en YAML sont
appelés (`tools/list` ne sert qu'à vérifier leur présence et à signaler la dérive), chaque requête
HTTP est limitée aux hôtes de la liste blanche, chaque réponse est bornée, et rien de ce qu'il
renvoie n'entre dans une erreur ou un journal. Le jeton est posé sur la requête par le transport :
le SDK ne le voit pas. La projection de la sortie sur `output:` est faite par la gateway.

shortcut: une session par appel (pas de connexion réutilisée) ; à revoir si la latence mesurée
d'un serveur réel le demande. La liste blanche porte sur les noms d'hôtes, pas sur les adresses
résolues.
"""

import json
import logging
from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Any, Final

import anyio
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import JsonValue

from foreman.core.catalog import McpDefinition, ToolDefinition
from foreman.core.ports import (
    AccessTokens,
    AdapterDiagnostic,
    AdapterError,
    AdapterResult,
    PermissionMissing,
)

log = logging.getLogger(__name__)
# Le SDK journalise des corps de réponse et des traces (données du serveur) : on le fait taire.
logging.getLogger("mcp").setLevel(logging.CRITICAL)

MAX_RESPONSE_BYTES: Final = 256 * 1024
MAX_LIST_PAGES: Final = 5
ATTEMPTS: Final = 2  # une nouvelle tentative, sur délai dépassé seulement (lectures)
# Part du `timeout_s` de l'outil par tentative : les deux tiennent sous le délai de la gateway.
ATTEMPT_SHARE: Final = 0.45


def _error(message: str, code: str = "adapter_error") -> AdapterError:
    return AdapterError(f"mcp : {message}", AdapterDiagnostic(code=code))


class _BoundedStream(httpx2.AsyncByteStream):
    """Coupe le corps au-delà de `MAX_RESPONSE_BYTES` et le signale à la garde."""

    def __init__(self, inner: httpx2.AsyncByteStream, guard: "_GuardedTransport") -> None:
        self._inner = inner
        self._guard = guard

    async def __aiter__(self) -> AsyncIterator[bytes]:
        total = 0
        async for chunk in self._inner:
            total += len(chunk)
            if total > MAX_RESPONSE_BYTES:
                self._guard.oversized = True
                return
            yield chunk

    async def aclose(self) -> None:
        await self._inner.aclose()


class _GuardedTransport(httpx2.AsyncBaseTransport):
    """Chaque requête (redirections comprises) : https et hôte permis, sinon rien ne part ; le
    jeton n'est posé qu'ensuite. Retient ce qui permet de classer l'échec."""

    def __init__(
        self, inner: httpx2.AsyncBaseTransport, allowed_hosts: frozenset[str], token: str
    ) -> None:
        self._inner = inner
        self._allowed = allowed_hosts
        self._token = token
        self.denied = False  # 401 ou 403
        self.oversized = False

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.scheme != "https" or request.url.host not in self._allowed:
            log.warning("mcp : requête vers un hôte hors liste blanche refusée")
            return httpx2.Response(421)
        request.headers["Authorization"] = f"Bearer {self._token}"
        request.headers["Accept-Encoding"] = "identity"  # la borne porte sur les octets lus
        response = await self._inner.handle_async_request(request)
        if response.status_code in (401, 403):
            self.denied = True
        stream = response.stream
        encoding = response.headers.get("content-encoding", "identity")
        if encoding != "identity" or not isinstance(stream, httpx2.AsyncByteStream):
            await response.aclose()
            return httpx2.Response(502)
        return httpx2.Response(
            response.status_code,
            headers=response.headers,
            stream=_BoundedStream(stream, self),
            extensions=response.extensions,
        )

    async def aclose(self) -> None:
        await self._inner.aclose()


class McpToolAdapter:
    """Les outils `backend: mcp` d'UN connecteur. `transport` n'est fourni que par les tests."""

    def __init__(
        self,
        connector: str,
        server: McpDefinition,
        tools: Iterable[ToolDefinition],
        tokens: AccessTokens,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._connector = connector
        self._server = server
        self._tools = {t.tool: t for t in tools if t.connector == connector and t.backend == "mcp"}
        self._tokens = tokens
        self._transport = transport
        self._drift: tuple[int, tuple[str, ...]] = (0, ())

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        definition = self._tools.get(tool)
        if definition is None or definition.mcp_tool is None:
            raise _error("outil non déclaré")
        token = await self._bearer()
        for _ in range(ATTEMPTS):
            try:
                with anyio.fail_after(definition.timeout_s * ATTEMPT_SHARE):
                    return await self._call(definition.mcp_tool, params, token)
            except TimeoutError:
                log.warning("mcp : délai dépassé (%s)", tool)
        raise TimeoutError  # code `timeout` de la gateway

    async def _bearer(self) -> str:
        try:
            return (await self._tokens.bearer()).get_secret_value()
        except AdapterError:  # PermissionMissing comprise
            raise
        except Exception as exc:
            log.warning("mcp : jeton indisponible (%s)", type(exc).__name__)
        raise _error("jeton indisponible")

    async def _call(self, name: str, params: Mapping[str, JsonValue], token: str) -> AdapterResult:
        guard = _GuardedTransport(
            self._transport or httpx2.AsyncHTTPTransport(),
            frozenset(self._server.allowed_hosts),
            token,
        )
        result: Any = None
        failed = False
        try:
            async with (
                httpx2.AsyncClient(transport=guard, trust_env=False, timeout=None) as http,
                Client(
                    streamable_http_client(self._server.url, http_client=http), cache=None
                ) as client,
            ):
                if name in await self._listed(client):
                    result = await client.call_tool(name, dict(params))
        except TimeoutError:
            raise
        except Exception as exc:  # l'exception peut citer le serveur : seul le type est gardé
            log.warning("mcp : échec de l'appel (%s)", type(exc).__name__)
            failed = True
        # Levées HORS des `except` : aucune exception d'origine (ni requête) ne reste attachée.
        if guard.denied and (failed or result is None):
            raise PermissionMissing(self._connector, "main")
        if guard.oversized:
            raise _error("réponse trop grande", "invalid_output")
        if failed:
            raise _error("échec du serveur")
        if result is None:
            raise _error("outil absent du serveur")
        if result.is_error:
            raise _error("l'outil a échoué")
        return AdapterResult(output=_output(result))

    async def _listed(self, client: Client) -> set[str]:
        """Noms offerts par le serveur ; la dérive par rapport au YAML est journalisée (nombre
        d'outils en trop, noms déclarés absents : rien de ce que le serveur écrit)."""
        names: set[str] = set()
        cursor: str | None = None
        for _ in range(MAX_LIST_PAGES):
            page = await client.list_tools(cursor=cursor)
            names.update(t.name for t in page.tools)
            cursor = page.next_cursor
            if cursor is None:
                break
        declared = {t.mcp_tool for t in self._tools.values() if t.mcp_tool is not None}
        drift = (len(names - declared), tuple(sorted(declared - names)))
        if drift != self._drift:
            self._drift = drift
            log.warning(
                "mcp : dérive de tools/list (%s) : %d outil(s) hors YAML ignoré(s), absents : %s",
                self._connector,
                drift[0],
                ", ".join(drift[1]) or "aucun",
            )
        return names


def _output(result: Any) -> dict[str, JsonValue]:
    """`structuredContent`, à défaut un objet JSON dans le premier bloc de texte."""
    data = result.structured_content
    if data is None:
        text = next((b.text for b in result.content if b.type == "text"), "")
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            data = None
    if not isinstance(data, dict):
        raise _error("réponse inutilisable", "invalid_output")
    return data
