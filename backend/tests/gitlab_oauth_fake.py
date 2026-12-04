"""Faux gitlab.com pour OAuth (aucun réseau) : code lié au challenge S256 et à usage unique,
rafraîchissement avec rotation, `token/info`, révocation. Les routes `/api/v4` exigent un jeton
d'accès valide puis sont déléguées à `api`."""

import asyncio
import base64
import hashlib
import json
import os
from itertools import count
from urllib.parse import parse_qsl, urlsplit

import httpx2
from pydantic import SecretStr

from foreman.core.connector_state import CONNECTOR_OAUTH_KIND, connector_secret_id
from foreman.core.secrets import SecretStore
from foreman.infra.file_catalog import catalog_dir_from_env, load_catalog
from foreman.infra.oauth import OAuthClient
from foreman.infra.secrets import InMemorySecretStore, Keyring

CLIENT_ID = "app-id"
CLIENT_SECRET = "app-secret-ZqXkWvJm"  # noqa: S105 - valeur factice
REDIRECT_URI = "https://foreman.test/api/admin/integrations/gitlab/oauth/callback"
TOKEN_ID = connector_secret_id("gitlab", "main")
NOW = 1_000_000.0


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> float:
        return self.now


class RecordingConnectors:
    """Faux `ConnectorStore` : seul `mark_reauth` est appelé par le client OAuth."""

    def __init__(self) -> None:
        self.reauth: list[str] = []

    async def mark_reauth(self, connector: str) -> None:
        self.reauth.append(connector)


class FakeGitLabOAuthServer(httpx2.AsyncBaseTransport):
    def __init__(self, api: httpx2.AsyncBaseTransport | None = None) -> None:
        self.api = api
        self.access: set[str] = set()
        self.refresh: set[str] = set()
        self.codes: dict[str, str] = {}  # code -> challenge S256
        self.token_posts: list[dict[str, str]] = []
        self.revoked: list[str] = []
        self.revocation_started = asyncio.Event()
        self.revocation_open = asyncio.Event()  # fermé par un test pour retenir la révocation
        self.revocation_open.set()
        self.issued: list[str] = []  # tout ce qui ne doit apparaître dans aucun journal
        self._numbers = count(1)

    def issue(self) -> tuple[str, str]:
        n = next(self._numbers)
        access, refresh = f"access-{n}-QwErTyUiOp", f"refresh-{n}-AsDfGhJkL"
        self.access.add(access)
        self.refresh.add(refresh)
        self.issued += [access, refresh]
        return access, refresh

    def authorize(self, authorize_url: str) -> tuple[str, str]:
        """L'utilisateur accepte sur la page du fournisseur : renvoie (code, state)."""
        query = dict(parse_qsl(urlsplit(authorize_url).query))
        assert query["code_challenge_method"] == "S256" and query["scope"] == "api"
        assert query["client_id"] == CLIENT_ID and query["redirect_uri"] == REDIRECT_URI
        code = f"code-{next(self._numbers)}-ZxCvBnM"
        self.codes[code] = query["code_challenge"]
        self.issued.append(code)
        return code, query["state"]

    async def handle_async_request(self, request: httpx2.Request) -> httpx2.Response:
        await asyncio.sleep(0)  # point de suspension : la concurrence est réelle
        path = request.url.path
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ")
        if path == "/oauth/token":
            return self._token(dict(parse_qsl(request.content.decode())))
        if path == "/oauth/revoke":
            self.revocation_started.set()
            await self.revocation_open.wait()
            token = dict(parse_qsl(request.content.decode()))["token"]
            self.revoked.append(token)
            self.access.discard(token)
            self.refresh.discard(token)
            return httpx2.Response(200, json={})
        if bearer not in self.access:
            return httpx2.Response(401, json={"error": "invalid_token"})
        if path == "/oauth/token/info":
            return httpx2.Response(200, json={"resource_owner_id": 5, "scope": ["api"]})
        if self.api is not None:
            return await self.api.handle_async_request(request)
        return httpx2.Response(200, json=[])

    def _token(self, form: dict[str, str]) -> httpx2.Response:
        self.token_posts.append(form)
        if (form.get("client_id"), form.get("client_secret")) != (CLIENT_ID, CLIENT_SECRET):
            return httpx2.Response(401, json={"error": "invalid_client"})
        if form["grant_type"] == "refresh_token":
            valid = form["refresh_token"] in self.refresh
            self.refresh.discard(form["refresh_token"])  # rotation : l'ancien meurt
        else:
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            expected = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            valid = self.codes.pop(form["code"], None) == expected
        if not valid:
            body = {"error": "invalid_grant", "error_description": json.dumps(form)}
            return httpx2.Response(400, json=body)
        access, refresh = self.issue()
        return httpx2.Response(
            200, json={"access_token": access, "refresh_token": refresh, "expires_in": 7200}
        )


async def oauth_world(
    server: FakeGitLabOAuthServer,
    *,
    connected_for_s: float | None = None,
    store: SecretStore | None = None,  # défaut : mémoire
) -> tuple[OAuthClient, SecretStore, RecordingConnectors, Clock]:
    """Application saisie ; `connected_for_s` : jetons enregistrés expirant dans ce délai."""
    catalog = load_catalog(catalog_dir_from_env(), environment="staging")
    declaration = catalog.connectors["gitlab"].oauth
    assert declaration is not None
    if store is None:
        store = InMemorySecretStore(Keyring.of(os.urandom(32)))
    connectors, clock = RecordingConnectors(), Clock()
    client = OAuthClient(
        "gitlab",
        declaration,
        store,
        redirect_uri=REDIRECT_URI,
        connectors=connectors,  # type: ignore[arg-type]
        transport=server,
        clock=clock,
    )
    await client.set_client(CLIENT_ID, SecretStr(CLIENT_SECRET), created_by="test")
    if connected_for_s is not None:
        access, refresh = server.issue()
        bundle = {
            "access_token": access,
            "refresh_token": refresh,
            "expires_at": clock.now + connected_for_s,
            "scope": "api",
        }
        await store.put(
            TOKEN_ID, CONNECTOR_OAUTH_KIND, SecretStr(json.dumps(bundle)), created_by="test"
        )
    return client, store, connectors, clock
