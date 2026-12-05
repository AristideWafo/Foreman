"""Client HTTP GitLab : base fixe gitlab.com, jeton OAuth demandé à CHAQUE appel (`AccessTokens`).

Le jeton ne sort qu'en en-tête `Authorization` : ni exception, ni journal, ni URL. Erreurs à message
fixe et code fermé (`AdapterDiagnostic.code`) ; le corps d'une réponse d'erreur n'est jamais repris.
Aucune redirection suivie (un jeton ne suit pas une redirection), délai 10 s, corps borné à 256 Kio.
"""

import json
from collections.abc import Mapping
from typing import Final

import httpx2
from pydantic import JsonValue

from foreman.core.oauth import AccessTokens, OAuthError
from foreman.core.ports import AdapterDiagnostic, AdapterError, PermissionMissing

BASE_URL: Final = "https://gitlab.com/api/v4"
TIMEOUT_S: Final = 10.0
MAX_BODY_BYTES: Final = 256 * 1024
TOKEN_NAME: Final = "main"  # noqa: S105 - nom du jeton, pas une valeur

# Code fermé -> message fixe.
_MESSAGES: Final = {
    "not_found": "gitlab : ressource introuvable",
    "rate_limited": "gitlab : trop de requêtes",
    "gitlab_error": "gitlab : erreur du service",
    "bad_response": "gitlab : réponse invalide",
    "unavailable": "gitlab : service injoignable",
    "storage": "gitlab : jeton illisible",
    "unsupported": "gitlab : outil non fourni par ce connecteur",
}


def gitlab_error(code: str) -> AdapterError:
    return AdapterError(_MESSAGES[code], AdapterDiagnostic(code=code))


class GitLabClient:
    def __init__(
        self,
        tokens: AccessTokens,
        *,
        token_info_url: str,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._tokens = tokens
        self._token_info_url = token_info_url
        self._transport = transport

    async def get(
        self, path: str, params: Mapping[str, str | int] | None = None
    ) -> tuple[JsonValue, int | None]:
        """GET JSON sous `/api/v4` ; renvoie (corps, page suivante)."""
        return await self._request("GET", BASE_URL + path, params, None)

    async def post(self, path: str, body: Mapping[str, JsonValue]) -> JsonValue:
        """POST JSON sous `/api/v4` ; 200/201 attendus."""
        data, _ = await self._request("POST", BASE_URL + path, None, body)
        return data

    async def token_info(self) -> JsonValue:
        """Description du jeton courant (`/oauth/token/info`, hors `/api/v4`)."""
        data, _ = await self._request("GET", self._token_info_url, None, None)
        return data

    async def _request(
        self,
        method: str,
        url: str,
        params: Mapping[str, str | int] | None,
        body_in: Mapping[str, JsonValue] | None,
    ) -> tuple[JsonValue, int | None]:
        token = await self._token()
        body = bytearray()
        try:
            async with (
                httpx2.AsyncClient(
                    transport=self._transport, follow_redirects=False, timeout=TIMEOUT_S
                ) as http,
                http.stream(
                    method,
                    url,
                    params=dict(params) if params else None,
                    json=None if body_in is None else dict(body_in),
                    headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                ) as response,
            ):
                status = response.status_code
                if status in (401, 403):
                    raise PermissionMissing("gitlab", TOKEN_NAME)
                if status == 404:
                    raise gitlab_error("not_found")
                if status == 429:
                    raise gitlab_error("rate_limited")
                if status not in (200, 201):
                    raise gitlab_error("gitlab_error")
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BODY_BYTES:
                        raise gitlab_error("bad_response")
                next_page = response.headers.get("x-next-page", "")
        except AdapterError:  # PermissionMissing comprise
            raise
        except Exception:  # httpx2 peut citer l'URL : rien de l'exception d'origine ne remonte
            raise gitlab_error("unavailable") from None
        try:
            data: JsonValue = json.loads(bytes(body))
        except ValueError:
            raise gitlab_error("bad_response") from None
        return data, int(next_page) if next_page.isdigit() else None

    async def _token(self) -> str:
        try:
            return (await self._tokens.bearer()).get_secret_value()
        except OAuthError as exc:
            if exc.code in ("not_connected", "reauth_required", "client_missing"):
                raise PermissionMissing("gitlab", TOKEN_NAME) from None
            unreadable = exc.code in ("storage", "unreadable")
            raise gitlab_error("storage" if unreadable else "unavailable") from None
