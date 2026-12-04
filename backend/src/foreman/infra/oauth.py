"""OAuth 2.0 générique : code d'autorisation, PKCE S256 (RFC 6749 et 7636), rotation, révocation.

URL et scopes viennent du bloc `oauth:` du `connector.yaml`. Jetons, secret client et états en
attente vivent chiffrés dans le `SecretStore`. Aucune redirection suivie, délai et corps bornés.
Rien de secret ne sort : ni journal, ni exception (codes fermés seulement).
"""

import asyncio
import base64
import hashlib
import json
import logging
import secrets as random
import time
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator, Mapping
from contextlib import asynccontextmanager, contextmanager
from typing import Any, Final
from urllib.parse import urlencode
from uuid import UUID

import httpx2
from pydantic import SecretStr

from foreman.core.catalog import OAuthDeclaration
from foreman.core.connector_state import (
    CONNECTOR_OAUTH_KIND,
    ConnectorStore,
    connector_secret_id,
)
from foreman.core.oauth import OAuthError, Record
from foreman.core.secrets import SecretError, SecretStore
from foreman.core.store import StoreError

log = logging.getLogger(__name__)

CLIENT_KIND: Final = "oauth_client"
STATE_KIND: Final = "oauth_state"
TOKEN_NAME: Final = "main"  # noqa: S105 - nom du jeton, pas une valeur
STATE_TTL_S: Final = 600.0
REFRESH_MARGIN_S: Final = 120.0
TIMEOUT_S: Final = 10.0  # durée totale d'un appel, sous le délai de détention du verrou
MAX_BODY_BYTES: Final = 64 * 1024
# Réponses RFC 6749 §5.2 qui ne se corrigent qu'en reconnectant (secret d'application renouvelé
# compris).
_DEAD_GRANT: Final = frozenset({"invalid_grant", "invalid_client", "unauthorized_client"})

Json = dict[str, Any]


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


async def _to_completion[T](work: Coroutine[Any, Any, T]) -> T:
    """Mène `work` à son terme avant de rendre la main : une annulation de l'appelant (délai de
    détention du verrou compris) n'est relevée qu'ensuite, donc jamais verrou relâché en cours."""
    task = asyncio.create_task(work)
    interrupted: asyncio.CancelledError | None = None
    while not task.done():
        try:
            await asyncio.wait({task})
        except asyncio.CancelledError as exc:
            interrupted = exc
    if interrupted is not None:
        if not task.cancelled():
            task.exception()  # lue : l'annulation prime
        raise interrupted
    return task.result()


def _retrieve(task: "asyncio.Task[SecretStr]") -> None:
    """Échec lu même si tous les appelants ont été annulés."""
    if not task.cancelled():
        task.exception()


def _object(raw: str | bytes) -> Json | None:
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@contextmanager
def _closed() -> Iterator[None]:
    """Panne du magasin (secrets, statut) : code fermé, sans la cause."""
    try:
        yield
    except (StoreError, SecretError):
        raise OAuthError("storage") from None


class OAuthClient:
    """`AccessTokens` et `OAuthConnector` d'un connecteur : un seul jeton, `main`."""

    def __init__(
        self,
        connector: str,
        declaration: OAuthDeclaration,
        secrets: SecretStore,
        *,
        redirect_uri: str,
        connectors: ConnectorStore | None = None,  # absent en mémoire : rien à marquer
        transport: httpx2.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.redirect_uri = redirect_uri
        self._connector = connector
        self._declaration = declaration
        self._secrets = secrets
        self._connectors = connectors
        self._transport = transport
        self._clock = clock
        self._token_id = connector_secret_id(connector, TOKEN_NAME)
        self._client_id = connector_secret_id(connector, "oauth_client")
        self._refreshing: asyncio.Task[SecretStr] | None = None

    async def bearer(self) -> SecretStr:
        bundle = await self._bundle()
        if self._fresh(bundle):
            return SecretStr(bundle["access_token"])
        # Un seul rafraîchissement à la fois par processus (une seule connexion de verrou).
        # Le fournisseur invalide l'ancien jeton de rafraîchissement dès sa réponse : une
        # annulation de l'appelant ne doit pas interrompre l'échange avant l'écriture.
        task = self._refreshing
        if task is None or task.done():
            task = self._refreshing = asyncio.create_task(self._refresh())
            task.add_done_callback(_retrieve)
        return await asyncio.shield(task)

    async def set_client(
        self,
        client_id: str,
        client_secret: SecretStr,
        *,
        created_by: str,
        record: Record | None = None,
    ) -> None:
        value = {"client_id": client_id, "client_secret": client_secret.get_secret_value()}
        async with self._locked() as hold:
            hold.reschedule(None)
            await _to_completion(self._replace_client(value, created_by, record))

    async def client_configured(self) -> bool:
        with _closed():
            return await self._secrets.exists(self._client_id)

    async def authorize_url(self, *, session_hash: str, user_id: UUID) -> str:
        client = await self._client()
        state, verifier = random.token_urlsafe(32), random.token_urlsafe(64)
        pending = {
            "session_hash": session_hash,
            "user_id": str(user_id),
            "connector": self._connector,
            "code_verifier": verifier,
            "exp": self._clock() + STATE_TTL_S,
        }
        # shortcut: les états abandonnés ne sont pas purgés (inutilisables après 10 min) ; à
        # ajouter si la table `secrets` grossit.
        await self._put(f"oauth_state.{_digest(state)}", STATE_KIND, pending, str(user_id))
        query = {
            "client_id": client["client_id"],
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": " ".join(self._declaration.scopes),
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
        }
        return f"{self._declaration.authorize_url}?{urlencode(query)}"

    async def connect(
        self,
        *,
        state: str,
        code: str | None,
        session_hash: str,
        user_id: UUID,
        record: Record | None = None,
    ) -> None:
        pending = await self._consume(state)
        expected = (session_hash, str(user_id), self._connector)
        found = tuple(pending.get(k) for k in ("session_hash", "user_id", "connector"))
        if found != expected:
            raise OAuthError("session_mismatch")
        if not pending["exp"] > self._clock():
            raise OAuthError("state_expired")
        if not code:
            raise OAuthError("denied")
        client = await self._client()
        status, body = await self._post(
            self._declaration.token_url,
            {
                **client,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": pending["code_verifier"],
            },
        )
        bundle = self._parse_bundle(status, body)
        if bundle is None:
            log.warning("oauth_exchange_failed connector=%s", self._connector)
            raise OAuthError("exchange_failed")
        try:
            async with self._locked() as hold:  # un rafraîchissement ne doit pas les écraser
                if (await self._client())["client_id"] != client["client_id"]:
                    raise OAuthError("exchange_failed")  # application remplacée entre-temps
                hold.reschedule(None)
                await _to_completion(self._store_connection(bundle, str(user_id), record))
        except Exception:  # pas de jeton actif chez le fournisseur sans connexion enregistrée
            await self._revoke(bundle)
            raise

    async def disconnect(self, *, record: Record | None = None) -> None:
        bundle: Json | None = None
        try:
            async with self._locked() as hold:
                try:
                    bundle = await self._bundle()
                except OAuthError:  # absent ou illisible : on supprime quand même
                    bundle = None
                hold.reschedule(None)
                await _to_completion(self._drop_connection(record))
        finally:  # même si le statut n'a pas pu être écrit ; hors verrou (appels lents)
            if bundle is not None:
                await self._revoke(bundle)

    # --- Interne -------------------------------------------------------------------------------

    def _fresh(self, bundle: Json) -> bool:
        return bool(bundle["expires_at"] - self._clock() >= REFRESH_MARGIN_S)

    async def _refresh(self) -> SecretStr:
        async with self._locked() as hold:
            bundle = await self._bundle()  # relu : un autre appelant a pu rafraîchir
            if self._fresh(bundle):
                return SecretStr(bundle["access_token"])
            try:
                client = await self._client()
            except OAuthError as exc:
                if exc.code != "client_missing":
                    raise
                hold.reschedule(None)
                await _to_completion(self._revoked_by_provider())
                raise OAuthError("reauth_required") from None
            # Pas d'échange sans le temps de le finir : le jeton actuel reste utilisable.
            deadline = hold.when()
            if deadline is not None and deadline - asyncio.get_running_loop().time() < TIMEOUT_S:
                raise OAuthError("unavailable")
            # Dès l'appel, plus d'échéance (appel et écritures sont bornés par eux-mêmes).
            hold.reschedule(None)
            return await _to_completion(self._rotate(client, bundle["refresh_token"]))

    async def _rotate(self, client: Mapping[str, str], refresh_token: str) -> SecretStr:
        """Échange et écriture, indissociables : appelé sous verrou par `_to_completion`."""
        status, body = await self._post(
            self._declaration.token_url,
            {
                **client,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "redirect_uri": self.redirect_uri,
            },
        )
        if status in (400, 401) and (_object(body) or {}).get("error") in _DEAD_GRANT:
            await self._revoked_by_provider()
            raise OAuthError("reauth_required")
        renewed = self._parse_bundle(status, body)
        if renewed is None:
            log.warning("oauth_refresh_failed connector=%s", self._connector)
            raise OAuthError("unavailable")
        await self._put(self._token_id, CONNECTOR_OAUTH_KIND, renewed, "system")
        return SecretStr(renewed["access_token"])

    async def _store_connection(self, bundle: Json, created_by: str, record: Record | None) -> None:
        await self._put(self._token_id, CONNECTOR_OAUTH_KIND, bundle, created_by)
        if record is None:
            return
        try:
            await record()
        except BaseException:  # pas de jeton actif sans trace d'audit
            with _closed():
                await self._secrets.delete(self._token_id)
            raise

    async def _drop_connection(self, record: Record | None) -> None:
        with _closed():
            await self._secrets.delete(self._token_id)
        if record is not None:
            await record()

    async def _replace_client(self, value: Json, created_by: str, record: Record | None) -> None:
        with _closed():
            try:
                previous = await self._secrets.get(self._client_id, CLIENT_KIND)
            except SecretError:  # illisible : la ressaisie doit rester possible
                previous = None
        await self._put(self._client_id, CLIENT_KIND, value, created_by)
        if record is not None:
            try:
                await record()
            except BaseException:  # sans trace d'audit, l'ancienne application revient
                with _closed():
                    if previous is None:
                        await self._secrets.delete(self._client_id)
                    else:
                        await self._secrets.put(
                            self._client_id, CLIENT_KIND, previous, created_by=created_by
                        )
                raise
        old = None if previous is None else _object(previous.get_secret_value())
        if old is not None and old.get("client_id") == value["client_id"]:
            return  # même application (secret renouvelé) : les jetons restent valables
        with _closed():
            connected = await self._secrets.exists(self._token_id)
        if connected:  # jetons émis pour l'ancienne application : inutilisables
            await self._revoked_by_provider()

    async def _revoke(self, bundle: Json) -> None:
        """Révocation chez le fournisseur, au mieux : un échec est journalisé, jamais levé."""
        if self._declaration.revoke_url is None:
            return
        for name in ("refresh_token", "access_token"):
            try:
                status, _ = await self._post(
                    self._declaration.revoke_url,
                    {**await self._client(), "token": bundle[name]},
                )
            except OAuthError as exc:
                log.warning("oauth_revoke_failed code=%s", exc.code)
                continue
            if status != 200:
                log.warning("oauth_revoke_failed status=%d", status)

    async def _revoked_by_provider(self) -> None:
        """Statut `reauth_required`, puis suppression du jeton mort (plus aucun appel avec lui)."""
        log.warning("oauth_reauth_required connector=%s", self._connector)
        with _closed():
            if self._connectors is not None:
                await self._connectors.mark_reauth(self._connector)
            await self._secrets.delete(self._token_id)

    def _parse_bundle(self, status: int, body: bytes) -> Json | None:
        data = _object(body) if status == 200 else None
        if data is None:
            return None
        access, refresh = data.get("access_token"), data.get("refresh_token")
        lifetime, scope = data.get("expires_in"), data.get("scope")
        # Le jeton part dans un en-tête : ASCII imprimable seulement.
        if not (isinstance(access, str) and access and access.isascii() and access.isprintable()):
            return None
        if not (isinstance(refresh, str) and refresh and type(lifetime) is int and lifetime > 0):
            return None
        return {
            "access_token": access,
            "refresh_token": refresh,
            "expires_at": self._clock() + lifetime,
            "scope": scope if isinstance(scope, str) else " ".join(self._declaration.scopes),
        }

    async def _post(self, url: str, form: Mapping[str, str]) -> tuple[int, bytes]:
        body = bytearray()
        complete = False
        try:
            async with (
                asyncio.timeout(TIMEOUT_S),
                httpx2.AsyncClient(
                    transport=self._transport, follow_redirects=False, timeout=TIMEOUT_S
                ) as http,
                http.stream(
                    "POST", url, data=dict(form), headers={"Accept": "application/json"}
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

    async def _consume(self, state: str) -> Json:
        """Lit puis supprime l'état : seul celui qui le supprime peut s'en servir."""
        secret_id = f"oauth_state.{_digest(state)}"
        pending = await self._read(secret_id, STATE_KIND)
        with _closed():
            deleted = await self._secrets.delete(secret_id)
        if pending is None or not deleted:
            raise OAuthError("state_unknown")
        return pending

    async def _client(self) -> dict[str, str]:
        client = await self._read(self._client_id, CLIENT_KIND)
        if client is None:
            raise OAuthError("client_missing")
        return {"client_id": client["client_id"], "client_secret": client["client_secret"]}

    async def _bundle(self) -> Json:
        bundle = await self._read(self._token_id, CONNECTOR_OAUTH_KIND)
        if bundle is None:
            raise OAuthError("not_connected")
        return bundle

    async def _read(self, secret_id: str, kind: str) -> Json | None:
        with _closed():
            secret = await self._secrets.get(secret_id, kind)
        if secret is None:
            return None
        data = _object(secret.get_secret_value())
        if data is None:
            raise OAuthError("storage")
        return data

    async def _put(self, secret_id: str, kind: str, value: Json, created_by: str) -> None:
        with _closed():
            await self._secrets.put(
                secret_id, kind, SecretStr(json.dumps(value)), created_by=created_by
            )

    @asynccontextmanager
    async def _locked(self) -> AsyncIterator[asyncio.Timeout]:
        try:
            async with self._secrets.lock(self._token_id) as hold:
                yield hold
        except TimeoutError:
            raise OAuthError("unavailable") from None
        except StoreError:
            raise OAuthError("storage") from None
