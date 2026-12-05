"""Découverte du serveur d'autorisation (RFC 9728 puis 8414) et enregistrement d'un client public
(RFC 7591).

Tout ce que le fournisseur publie est non fiable : https et hôtes de la liste blanche seulement,
aucune redirection suivie, corps et durée bornés, émetteur vérifié, PKCE S256 exigé. Un refus est
journalisé avec un motif fixe, sans aucune valeur reçue.
"""

import asyncio
import json
import logging
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlsplit

import httpx2

from foreman.core.catalog import OAuthDeclaration
from foreman.core.oauth import OAuthError

log = logging.getLogger(__name__)

TIMEOUT_S: Final = 10.0  # durée totale d'un appel, sous le délai de détention du verrou
MAX_BODY_BYTES: Final = 64 * 1024
MAX_URL: Final = 300
MAX_CLIENT_ID: Final = 256
CLIENT_NAME: Final = "Foreman"

Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Endpoints:
    issuer: str
    authorize_url: str
    token_url: str
    registration_url: str
    revoke_url: str | None


def json_object(raw: str | bytes) -> Json | None:
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def allowed_url(url: object, allowed_hosts: Collection[str]) -> bool:
    """https, hôte exactement dans la liste (ni port, ni identifiants), ni requête ni ancre."""
    if not isinstance(url, str) or len(url) > MAX_URL:
        return False
    if not (url.isascii() and url.isprintable()) or any(c in url for c in " \\?#"):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme == "https" and parts.netloc in allowed_hosts


async def send(
    method: str,
    url: str,
    *,
    transport: httpx2.AsyncBaseTransport | None,
    timeout_s: float = TIMEOUT_S,
    form: Mapping[str, str] | None = None,
    payload: Mapping[str, object] | None = None,
) -> tuple[int, bytes]:
    """Un appel borné, sans redirection. Tout échec devient `unavailable`, sans la cause."""
    body = bytearray()
    complete = False
    try:
        async with (
            asyncio.timeout(timeout_s),
            httpx2.AsyncClient(
                transport=transport, follow_redirects=False, timeout=timeout_s
            ) as http,
            http.stream(
                method,
                url,
                data=None if form is None else dict(form),
                json=None if payload is None else dict(payload),
                headers={"Accept": "application/json"},
            ) as response,
        ):
            status = response.status_code
            async for chunk in response.aiter_bytes():
                body += chunk
                if len(body) > MAX_BODY_BYTES:
                    raise OAuthError("unavailable")
            complete = True
    except OAuthError:
        raise
    except Exception:  # TimeoutError compris ; httpx2 peut citer la requête
        # Une réponse entière n'est pas perdue pour un échec à la fermeture.
        if not complete:
            raise OAuthError("unavailable") from None
    return status, bytes(body)


def _refused(reason: str) -> OAuthError:
    log.warning("oauth_metadata_refused reason=%s", reason)  # `reason` : texte fixe du code
    return OAuthError("metadata_refused")


async def _document(url: str, transport: httpx2.AsyncBaseTransport | None) -> Json:
    status, body = await send("GET", url, transport=transport)
    if status == 429 or status >= 500:
        raise OAuthError("unavailable")
    data = json_object(body) if status == 200 else None
    if data is None:  # redirection comprise
        raise _refused("document_unreadable")
    return data


def _well_known(url: str, name: str) -> str:
    """`/.well-known/<name>` inséré entre l'hôte et le chemin (RFC 8414 §3.1, RFC 9728 §3.1)."""
    parts = urlsplit(url)
    return f"https://{parts.netloc}/.well-known/{name}{parts.path.rstrip('/')}"


async def discover(
    declaration: OAuthDeclaration, transport: httpx2.AsyncBaseTransport | None
) -> Endpoints:
    hosts = declaration.allowed_hosts
    resource = await _document(
        _well_known(declaration.resource, "oauth-protected-resource"), transport
    )
    if resource.get("resource") != declaration.resource:
        raise _refused("resource_mismatch")
    servers = resource.get("authorization_servers")
    issuer = servers[0] if isinstance(servers, list) and servers else None
    if not isinstance(issuer, str) or not allowed_url(issuer, hosts):
        raise _refused("authorization_server_not_allowed")
    server = await _document(_well_known(issuer, "oauth-authorization-server"), transport)
    if server.get("issuer") != issuer:
        raise _refused("issuer_mismatch")
    methods = server.get("code_challenge_methods_supported")
    if not isinstance(methods, list) or "S256" not in methods:
        raise _refused("pkce_s256_missing")

    def endpoint(key: str) -> str:
        url = server.get(key)
        if not isinstance(url, str) or not allowed_url(url, hosts):
            raise _refused("endpoint_not_allowed")
        return url

    authorize, token = endpoint("authorization_endpoint"), endpoint("token_endpoint")
    revoke = endpoint("revocation_endpoint") if "revocation_endpoint" in server else None
    if "registration_endpoint" not in server:
        log.warning("oauth_registration_not_offered")
        raise OAuthError("registration_disabled")
    return Endpoints(issuer, authorize, token, endpoint("registration_endpoint"), revoke)


async def register_client(
    registration_url: str,
    redirect_uri: str,
    scopes: Collection[str],
    transport: httpx2.AsyncBaseTransport | None,
) -> str:
    """Enregistre un client PUBLIC et rend son `client_id`. Aucun secret n'est demandé ni gardé."""
    status, body = await send(
        "POST",
        registration_url,
        transport=transport,
        payload={
            "client_name": CLIENT_NAME,
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": " ".join(scopes),
        },
    )
    if status not in (200, 201):
        log.warning("oauth_registration_refused status=%d", status)
        if status == 429:
            raise OAuthError("registration_throttled")
        if status >= 500:
            raise OAuthError("unavailable")
        # 400 (RFC 7591 §3.2.2) : la demande est refusée, ce n'est pas un réglage d'administrateur.
        disabled = status in (401, 403, 404)
        raise OAuthError("registration_disabled" if disabled else "registration_refused")
    data = json_object(body) or {}
    client_id = data.get("client_id")
    if not (
        isinstance(client_id, str)
        and 0 < len(client_id) <= MAX_CLIENT_ID
        and client_id.isascii()
        and client_id.isprintable()
        and data.get("token_endpoint_auth_method") in (None, "none")
    ):
        log.warning("oauth_registration_unusable")
        raise OAuthError("registration_refused")
    return client_id
