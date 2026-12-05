"""OAuth 2.0 d'un client public : découverte et enregistrement automatiques (`oauth_discovery`),
code d'autorisation + PKCE S256 (RFC 6749 et 7636), rotation, révocation.

La ressource, les scopes et les hôtes permis viennent du bloc `oauth:` du `connector.yaml`.
Client enregistré, jetons et états en attente vivent chiffrés dans le `SecretStore`. Aucune
redirection suivie, délai et corps bornés. Rien de secret ne sort : ni journal, ni exception
(codes fermés seulement).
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
from dataclasses import asdict, dataclass
from typing import Any, Final, get_args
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
from foreman.core.oauth import OAuthError, OAuthSetupError, Record
from foreman.core.secrets import SecretError, SecretStore
from foreman.core.store import StoreError
from foreman.infra.oauth_discovery import (
    Endpoints,
    allowed_url,
    discover,
    register_client,
    send,
)
from foreman.infra.oauth_discovery import json_object as _object

log = logging.getLogger(__name__)

REGISTRATION_KIND: Final = "oauth_registration"
ATTEMPTS_KIND: Final = "oauth_registration_attempts"
STATE_KIND: Final = "oauth_state"
TOKEN_NAME: Final = "main"  # noqa: S105 - nom du jeton, pas une valeur
STATE_TTL_S: Final = 600.0
REFRESH_MARGIN_S: Final = 120.0
TIMEOUT_S: Final = 10.0  # durée totale d'un appel, sous le délai de détention du verrou
MAX_REGISTRATIONS: Final = 3  # par fenêtre : GitLab en permet 10 par heure et par IP
REGISTRATION_WINDOW_S: Final = 3600.0
# Réponses RFC 6749 §5.2 qui ne se corrigent qu'en reconnectant (secret d'application renouvelé
# compris).
_DEAD_GRANT: Final = frozenset({"invalid_grant", "invalid_client", "unauthorized_client"})

Json = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Registration:
    """Client public enregistré chez le fournisseur, avec ses points d'accès."""

    client_id: str
    issuer: str
    redirect_uri: str
    authorize_url: str
    token_url: str
    revoke_url: str | None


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
        self._registration_id = connector_secret_id(connector, "oauth_registration")
        self._attempts_id = connector_secret_id(connector, "oauth_registration_attempts")
        self._refreshing: asyncio.Task[SecretStr] | None = None
        # shortcut: en mémoire du processus (un seul worker web) ; à persister s'il y en a plus.
        self.setup_error: OAuthSetupError | None = None

    async def bearer(self, *, rejected: SecretStr | None = None) -> SecretStr:
        bundle = await self._bundle()
        if self._usable(bundle, rejected):
            return SecretStr(bundle["access_token"])
        # Un seul rafraîchissement à la fois par processus (une seule connexion de verrou).
        # Le fournisseur invalide l'ancien jeton de rafraîchissement dès sa réponse : une
        # annulation de l'appelant ne doit pas interrompre l'échange avant l'écriture.
        task = self._refreshing
        if task is None or task.done():
            task = self._refreshing = asyncio.create_task(self._refresh(rejected))
            task.add_done_callback(_retrieve)
        return await asyncio.shield(task)

    async def reject(self, token: SecretStr) -> None:
        async with self._locked() as hold:
            bundle = await self._bundle()
            if bundle["access_token"] != token.get_secret_value():
                return  # déjà remplacé : rien à conclure de ce refus
            hold.reschedule(None)
            await _to_completion(self._revoked_by_provider())

    async def authorize_url(
        self, *, session_hash: str, user_id: UUID, record: Record | None = None
    ) -> str:
        self.setup_error = None  # un nouvel essai efface l'échec précédent
        try:
            endpoints = await discover(self._declaration, self._transport)
            client = await self._ensure_client(endpoints, str(user_id), record)
        except OAuthError as exc:
            if exc.code in get_args(OAuthSetupError):
                self.setup_error = exc.code  # type: ignore[assignment]
            raise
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
            "client_id": client.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "state": state,
            "scope": " ".join(self._declaration.scopes),
            "code_challenge": _challenge(verifier),
            "code_challenge_method": "S256",
        }
        return f"{client.authorize_url}?{urlencode(query)}"

    async def connect(
        self,
        *,
        state: str,
        code: str | None,
        session_hash: str,
        user_id: UUID,
        record: Record | None = None,
    ) -> None:
        self.setup_error = None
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
            client.token_url,
            {
                "client_id": client.client_id,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": pending["code_verifier"],
            },
        )
        bundle = self._parse_bundle(status, body)
        if bundle is None:
            if status in (400, 401) and (_object(body) or {}).get("error") == "invalid_client":
                await self._forget_client(client.client_id)
            log.warning("oauth_exchange_failed connector=%s", self._connector)
            raise OAuthError("exchange_failed")
        try:
            async with self._locked() as hold:  # un rafraîchissement ne doit pas les écraser
                if (await self._client()).client_id != client.client_id:
                    raise OAuthError("exchange_failed")  # client remplacé entre-temps
                hold.reschedule(None)
                await _to_completion(self._store_connection(bundle, str(user_id), record))
        except Exception:  # pas de jeton actif chez le fournisseur sans connexion enregistrée
            await self._revoke(bundle, client)
            raise

    async def disconnect(self, *, record: Record | None = None) -> None:
        self.setup_error = None
        bundle: Json | None = None
        client: Registration | None = None
        try:
            async with self._locked() as hold:
                try:
                    bundle = await self._bundle()
                    client = await self._registration()
                except OAuthError as exc:  # absent ou illisible : on supprime quand même
                    log.warning("oauth_disconnect_unreadable code=%s", exc.code)
                hold.reschedule(None)
                await _to_completion(self._drop_connection(record))
        finally:  # même si le statut n'a pas pu être écrit ; hors verrou (appels lents)
            if bundle is not None:
                if client is None:  # plus de client enregistré : rien à qui adresser la demande
                    log.warning("oauth_revoke_skipped connector=%s", self._connector)
                else:
                    await self._revoke(bundle, client)

    # --- Interne -------------------------------------------------------------------------------

    def _usable(self, bundle: Json, rejected: SecretStr | None) -> bool:
        """Loin de l'échéance, et pas le jeton que le serveur vient de refuser."""
        if rejected is not None and bundle["access_token"] == rejected.get_secret_value():
            return False
        return bool(bundle["expires_at"] - self._clock() >= REFRESH_MARGIN_S)

    async def _refresh(self, rejected: SecretStr | None) -> SecretStr:
        async with self._locked() as hold:
            bundle = await self._bundle()  # relu : un autre appelant a pu rafraîchir
            if self._usable(bundle, rejected):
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

    async def _rotate(self, client: Registration, refresh_token: str) -> SecretStr:
        """Échange et écriture, indissociables : appelé sous verrou par `_to_completion`."""
        status, body = await self._post(
            client.token_url,
            {
                "client_id": client.client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )
        error = (_object(body) or {}).get("error")
        if status in (400, 401) and error in _DEAD_GRANT:
            if error == "invalid_client":  # client supprimé chez le fournisseur : à réenregistrer
                with _closed():
                    await self._secrets.delete(self._registration_id)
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

    async def _ensure_client(
        self, endpoints: Endpoints, created_by: str, record: Record | None
    ) -> Registration:
        """Le client enregistré, sinon un nouveau : un seul enregistrement, sous le verrou."""
        async with self._locked() as hold:
            try:
                current = await self._registration()
            except OAuthError as exc:
                if exc.code != "unreadable":
                    raise
                current = None
            if current is not None and (current.issuer, current.redirect_uri) == (
                endpoints.issuer,
                self.redirect_uri,
            ):
                updated = self._registration_for(current.client_id, endpoints)
                if updated != current:
                    await self._save_registration(updated, created_by)
                return updated
            now = self._clock()
            stored = await self._read(self._attempts_id, ATTEMPTS_KIND) or {}
            recent = [at for at in stored.get("at", []) if now - at < REGISTRATION_WINDOW_S]
            if len(recent) >= MAX_REGISTRATIONS:
                log.warning("oauth_registration_limit connector=%s", self._connector)
                raise OAuthError("registration_throttled")
            hold.reschedule(None)
            return await _to_completion(
                self._register(endpoints, current, [*recent, now], created_by, record)
            )

    async def _register(
        self,
        endpoints: Endpoints,
        previous: Registration | None,
        attempts: list[float],
        created_by: str,
        record: Record | None,
    ) -> Registration:
        # L'essai est compté avant l'appel : un échec compte aussi.
        await self._put(self._attempts_id, ATTEMPTS_KIND, {"at": attempts}, created_by)
        client_id = await register_client(
            endpoints.registration_url,
            self.redirect_uri,
            self._declaration.scopes,
            self._transport,
        )
        client = self._registration_for(client_id, endpoints)
        try:
            old_tokens = await self._read(self._token_id, CONNECTOR_OAUTH_KIND)
        except OAuthError:
            old_tokens = None
        await self._save_registration(client, created_by)
        if record is not None:
            try:
                await record()
            except BaseException:  # pas de client sans trace d'audit
                with _closed():
                    await self._secrets.delete(self._registration_id)
                raise
        if old_tokens is not None:  # émis pour l'ancien client : inutilisables
            await self._revoked_by_provider()
            if previous is not None:
                await self._revoke(old_tokens, previous)
        return client

    def _registration_for(self, client_id: str, endpoints: Endpoints) -> Registration:
        return Registration(
            client_id=client_id,
            issuer=endpoints.issuer,
            redirect_uri=self.redirect_uri,
            authorize_url=endpoints.authorize_url,
            token_url=endpoints.token_url,
            revoke_url=endpoints.revoke_url,
        )

    async def _save_registration(self, client: Registration, created_by: str) -> None:
        await self._put(self._registration_id, REGISTRATION_KIND, asdict(client), created_by)

    async def _registration(self) -> Registration | None:
        """Le client stocké. Les hôtes sont revérifiés : un jeton ne part que chez un hôte permis,
        même si la déclaration a changé. Lève `unreadable` si l'enregistrement est inutilisable."""
        try:
            secret = await self._secrets.get(self._registration_id, REGISTRATION_KIND)
        except SecretError:
            raise OAuthError("unreadable") from None
        except StoreError:
            raise OAuthError("storage") from None
        if secret is None:
            return None
        try:
            client = Registration(**(_object(secret.get_secret_value()) or {}))
        except TypeError:
            raise OAuthError("unreadable") from None
        urls = [client.authorize_url, client.token_url]
        if client.revoke_url is not None:
            urls.append(client.revoke_url)
        if not all(allowed_url(url, self._declaration.allowed_hosts) for url in urls):
            raise OAuthError("unreadable")
        return client

    async def _forget_client(self, client_id: str) -> None:
        """`invalid_client` : le prochain démarrage réenregistre (sauf s'il a déjà été remplacé)."""
        async with self._locked():
            current = await self._registration()
            if current is not None and current.client_id == client_id:
                with _closed():
                    await self._secrets.delete(self._registration_id)

    async def _revoke(self, bundle: Json, client: Registration) -> None:
        """Révocation chez le fournisseur, au mieux : un échec est journalisé, jamais levé."""
        if client.revoke_url is None:
            return
        for name in ("refresh_token", "access_token"):
            try:
                status, _ = await self._post(
                    client.revoke_url, {"client_id": client.client_id, "token": bundle[name]}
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
        return await send("POST", url, form=form, transport=self._transport, timeout_s=TIMEOUT_S)

    async def _consume(self, state: str) -> Json:
        """Lit puis supprime l'état : seul celui qui le supprime peut s'en servir."""
        secret_id = f"oauth_state.{_digest(state)}"
        pending = await self._read(secret_id, STATE_KIND)
        with _closed():
            deleted = await self._secrets.delete(secret_id)
        if pending is None or not deleted:
            raise OAuthError("state_unknown")
        return pending

    async def _client(self) -> Registration:
        client = await self._registration()
        if client is None:
            raise OAuthError("client_missing")
        return client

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
