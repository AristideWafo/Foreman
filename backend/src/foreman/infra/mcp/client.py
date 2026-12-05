"""`McpConnection` : un serveur MCP en HTTP streamable, appelé par les adaptateurs de la gateway.

Le serveur est non fiable : seuls les outils nommés par le code et le YAML sont appelés
(`tools/list` ne sert qu'à vérifier leur présence et à signaler la dérive), chaque requête HTTP est
limitée aux hôtes de la liste blanche, chaque réponse est bornée, et rien de ce qu'il renvoie
n'entre dans une erreur ou un journal. Le jeton est posé sur la requête par le transport : le SDK
ne le voit pas. La projection de la sortie sur `output:` est faite par la gateway.

Aucun réessai, sauf un après 401 avec un jeton rafraîchi ; un second 401 demande la reconnexion.
Une limite de débit (429) remonte telle quelle (`RateLimited`).

shortcut: une session par travail (pas de connexion réutilisée) et `tools/list` lu une fois par
processus ; à revoir si la latence mesurée le demande. La liste blanche porte sur les noms d'hôtes,
pas sur les adresses résolues.
"""

import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from typing import Any, Final, Protocol

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from pydantic import JsonValue, SecretStr

from foreman.core.catalog import McpDefinition
from foreman.core.oauth import AccessTokens, OAuthError
from foreman.core.ports import AdapterDiagnostic, AdapterError, PermissionMissing, RateLimited

log = logging.getLogger(__name__)
# Le SDK journalise des corps de réponse et des traces (données du serveur) : on le fait taire.
logging.getLogger("mcp").setLevel(logging.CRITICAL)

MAX_RESPONSE_BYTES: Final = 256 * 1024
MAX_LIST_PAGES: Final = 5
# L'autorisation manque : un administrateur doit (re)connecter.
_NOT_AUTHORIZED: Final = frozenset({"not_connected", "reauth_required", "client_missing"})
# Ligne montrée à l'humain dans l'extrait de diagnostic d'une étape (texte fixe).
RATE_LIMIT_LINE: Final = (
    "erreur : le service limite le débit (HTTP 429) ; attendez quelques minutes avant de relancer"
)


class McpCall(Protocol):
    async def __call__(
        self, name: str, params: Mapping[str, JsonValue], *, write: bool = False
    ) -> JsonValue:
        """Résultat d'UN outil : le JSON rendu, ou son texte brut s'il n'est pas du JSON."""
        ...


def mcp_error(message: str, code: str = "adapter_error") -> AdapterError:
    return AdapterError(f"mcp : {message}", AdapterDiagnostic(code=code))


class _Unauthorized(Exception):
    """401 avant tout effet : le travail peut être rejoué avec un jeton rafraîchi."""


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
        self.refused: int | None = None  # 401, 403 ou 429
        self.oversized = False

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.scheme != "https" or request.url.host not in self._allowed:
            log.warning("mcp : requête vers un hôte hors liste blanche refusée")
            return httpx2.Response(421)
        request.headers["Authorization"] = f"Bearer {self._token}"
        request.headers["Accept-Encoding"] = "identity"  # la borne porte sur les octets lus
        response = await self._inner.handle_async_request(request)
        if response.status_code in (401, 403, 429):
            self.refused = response.status_code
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


class McpConnection:
    """Le serveur MCP d'UN connecteur. `tools` : les seuls noms appelables, choisis par le code et
    le YAML. `transport` n'est fourni que par les tests."""

    def __init__(
        self,
        connector: str,
        server: McpDefinition,
        tools: Iterable[str],
        tokens: AccessTokens,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._connector = connector
        self._server = server
        self._tools = frozenset(tools)
        self._tokens = tokens
        self._transport = transport
        self._listed: frozenset[str] | None = None

    async def run[T](self, work: Callable[[McpCall], Awaitable[T]]) -> T:
        """`work` dans UNE session. Rejoué une seule fois après un 401, jamais après une écriture
        aboutie. Le délai total est celui de l'appelant (`timeout_s` de l'outil, sonde)."""
        token = await self._bearer()
        try:
            return await self._session(work, token)
        except _Unauthorized:
            token = await self._bearer(rejected=token)
        try:
            return await self._session(work, token)
        except _Unauthorized:
            await self._reject(token)
        raise PermissionMissing(self._connector, "main")

    async def _bearer(self, rejected: SecretStr | None = None) -> SecretStr:
        try:
            return await self._tokens.bearer(rejected=rejected)
        except OAuthError as exc:
            if exc.code in _NOT_AUTHORIZED:
                raise PermissionMissing(self._connector, "main") from None
            log.warning("mcp : jeton indisponible (%s)", exc.code)
        raise mcp_error("jeton indisponible")

    async def _reject(self, token: SecretStr) -> None:
        try:
            await self._tokens.reject(token)
        except OAuthError as exc:  # l'appel échoue de toute façon : on le dit au journal
            log.warning("mcp : refus du jeton non enregistré (%s)", exc.code)

    async def _session[T](self, work: Callable[[McpCall], Awaitable[T]], token: SecretStr) -> T:
        guard = _GuardedTransport(
            self._transport or httpx2.AsyncHTTPTransport(),
            frozenset(self._server.allowed_hosts),
            token.get_secret_value(),
        )
        done: list[T] = []
        raised: AdapterError | None = None
        written = False
        try:
            async with (
                httpx2.AsyncClient(transport=guard, trust_env=False, timeout=None) as http,
                Client(
                    streamable_http_client(self._server.url, http_client=http), cache=None
                ) as client,
            ):
                listed = await self._list(client)

                async def call(
                    name: str, params: Mapping[str, JsonValue], *, write: bool = False
                ) -> JsonValue:
                    nonlocal written
                    if name not in self._tools:
                        raise mcp_error("outil non déclaré")
                    if name not in listed:
                        raise mcp_error("outil absent du serveur")
                    result: Any = await client.call_tool(name, dict(params))
                    if result.is_error:
                        raise mcp_error("l'outil a échoué")
                    written = written or write
                    return _data(result)

                # Rattrapée DANS la session : le SDK pourrait l'envelopper en la traversant.
                try:
                    done.append(await work(call))
                except AdapterError as exc:
                    raised = exc
        except TimeoutError:
            raise
        except Exception as exc:  # l'exception peut citer le serveur : seul le type est gardé
            log.warning("mcp : échec de l'appel (%s)", type(exc).__name__)
        # Levées HORS des `except` : aucune exception d'origine (ni requête) ne reste attachée.
        if done:
            return done[0]
        if guard.refused == 401 and not written:
            raise _Unauthorized
        if guard.refused in (401, 403):
            raise PermissionMissing(self._connector, "main")
        if guard.refused == 429:
            raise RateLimited(
                "mcp : trop de requêtes",
                AdapterDiagnostic(code="adapter_error", logs=(RATE_LIMIT_LINE,)),
            )
        if guard.oversized:
            raise mcp_error("réponse trop grande", "invalid_output")
        raise raised or mcp_error("échec du serveur")

    async def _list(self, client: Client) -> frozenset[str]:
        """Noms offerts par le serveur, lus une fois ; la dérive est journalisée (nombre d'outils
        en trop, noms attendus absents : rien de ce que le serveur écrit)."""
        if self._listed is not None:
            return self._listed
        names: set[str] = set()
        cursor: str | None = None
        for _ in range(MAX_LIST_PAGES):
            page = await client.list_tools(cursor=cursor)
            names.update(t.name for t in page.tools)
            cursor = page.next_cursor
            if cursor is None:
                break
        missing = sorted(self._tools - names)
        extra = len(names - self._tools)
        if extra or missing:
            log.warning(
                "mcp : dérive de tools/list (%s) : %d outil(s) non utilisés ignoré(s), "
                "absents : %s",
                self._connector,
                extra,
                ", ".join(missing) or "aucun",
            )
        if not missing:
            self._listed = frozenset(names)
        return frozenset(names)


def _data(result: Any) -> JsonValue:
    """`structuredContent`, à défaut le premier bloc de texte (décodé s'il est du JSON)."""
    if result.structured_content:
        return result.structured_content  # type: ignore[no-any-return]
    text = next((b.text for b in result.content if b.type == "text"), "")
    try:
        return json.loads(text)  # type: ignore[no-any-return]
    except (ValueError, RecursionError):
        return str(text)
