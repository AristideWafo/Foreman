"""OAuth en un clic (faux serveur) : métadonnées hostiles, enregistrement et rafraîchissement
uniques, autorisation perdue, état et PKCE."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from pydantic import JsonValue, SecretStr

from foreman.core.connector_state import CONNECTOR_OAUTH_KIND
from foreman.core.oauth import OAuthError
from foreman.infra import oauth as oauth_module
from foreman.infra.db.engine import make_engine
from foreman.infra.db.migrate import upgrade_head
from foreman.infra.db.secrets import PostgresSecretStore
from foreman.infra.secrets import InMemorySecretStore, Keyring
from gitlab_oauth_fake import (
    REGISTRATION_ID,
    RESOURCE_PATH,
    SERVER_PATH,
    TOKEN_ID,
    FakeGitLabAuthServer,
    oauth_client,
    oauth_world,
)

EVIL = "https://evil.example"


@pytest.mark.parametrize(
    ("path", "field", "value"),
    [
        (RESOURCE_PATH, "resource", f"{EVIL}/api/v4/mcp"),
        (RESOURCE_PATH, "authorization_servers", [EVIL]),
        (SERVER_PATH, "issuer", EVIL),
        (SERVER_PATH, "token_endpoint", f"{EVIL}/oauth/token"),
        (SERVER_PATH, "registration_endpoint", "http://gitlab.com/oauth/register"),
        (SERVER_PATH, "authorization_endpoint", "https://gitlab.com@evil.example/oauth"),
        (SERVER_PATH, "code_challenge_methods_supported", ["plain"]),
    ],
)
async def test_hostile_metadata_is_refused_before_any_registration(
    path: str, field: str, value: JsonValue
) -> None:
    server = FakeGitLabAuthServer()
    server.documents[path][field] = value
    oauth, store, _, _ = oauth_client(server)

    with pytest.raises(OAuthError) as refused:
        await oauth.authorize_url(session_hash="s1", user_id=uuid4())

    assert refused.value.code == "metadata_refused" == oauth.setup_error
    assert server.registrations == [] and server.hosts == {"gitlab.com"}
    assert not await store.exists(REGISTRATION_ID)


async def test_concurrent_starts_register_once_and_a_dead_client_is_limited_per_hour() -> None:
    server = FakeGitLabAuthServer()
    oauth, store, connectors, clock = oauth_client(server)
    admin = uuid4()

    async def start() -> str:
        return await oauth.authorize_url(session_hash="s1", user_id=admin)

    await asyncio.gather(*(start() for _ in range(10)))
    assert len(server.registrations) == 1
    assert server.registrations[0]["token_endpoint_auth_method"] == "none"  # noqa: S105

    for _ in range(3):  # client supprimé chez GitLab : l'échange le découvre, on réenregistre
        code, state = server.authorize(await start())
        server.clients.clear()
        with pytest.raises(OAuthError):
            await oauth.connect(state=state, code=code, session_hash="s1", user_id=admin)
        assert not await store.exists(REGISTRATION_ID)
    with pytest.raises(OAuthError) as limited:  # quatrième enregistrement dans l'heure
        await start()
    assert limited.value.code == "registration_throttled" and len(server.registrations) == 3

    clock.now += 3601
    code, state = server.authorize(await start())
    assert len(server.registrations) == 4 and oauth.setup_error is None
    await oauth.connect(state=state, code=code, session_hash="s1", user_id=admin)
    server.clients.clear()  # supprimé pendant qu'on est connecté : vu au rafraîchissement
    clock.now += 7200
    with pytest.raises(OAuthError) as dead:
        await oauth.bearer()
    assert dead.value.code == "reauth_required" and connectors.reauth == ["gitlab"]
    assert not await store.exists(REGISTRATION_ID)


async def test_a_refused_registration_is_not_reported_as_disabled_by_an_administrator() -> None:
    server = FakeGitLabAuthServer()
    oauth, _, _, _ = oauth_client(server)
    server.register_status = 400  # la demande est refusée, la fonction n'est pas coupée
    with pytest.raises(OAuthError) as refused:
        await oauth.authorize_url(session_hash="s1", user_id=uuid4())
    assert refused.value.code == "registration_refused" == oauth.setup_error
    server.register_status = 201
    await oauth.authorize_url(session_hash="s1", user_id=uuid4())
    assert oauth.setup_error is None  # le message précédent ne reste pas affiché


async def test_ten_concurrent_reads_with_an_expired_token_refresh_once() -> None:
    server = FakeGitLabAuthServer()
    tokens, store, connectors, _ = await oauth_world(server, connected_for_s=-1)

    await asyncio.gather(*(tokens.bearer() for _ in range(10)))

    assert [p["grant_type"] for p in server.token_posts] == ["refresh_token"]
    saved = await store.get(TOKEN_ID, CONNECTOR_OAUTH_KIND)
    assert saved is not None
    assert {json.loads(saved.get_secret_value())["refresh_token"]} == server.refresh
    assert connectors.reauth == []


async def test_a_dead_grant_asks_for_reconnection_once_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeGitLabAuthServer()
    tokens, store, connectors, _ = await oauth_world(server, connected_for_s=60)
    server.refresh.clear()  # autorisation retirée chez GitLab

    failures = await asyncio.gather(*(tokens.bearer() for _ in range(3)), return_exceptions=True)

    assert all(isinstance(f, OAuthError) and f.__cause__ is None for f in failures)
    assert {f.code for f in failures if isinstance(f, OAuthError)} <= {
        "reauth_required",
        "not_connected",
    }
    assert connectors.reauth == ["gitlab"] and len(server.token_posts) == 1
    assert not await store.exists(TOKEN_ID)
    exposed = caplog.text + " ".join(str(f) for f in failures)
    assert not any(secret in exposed for secret in server.issued)


async def test_state_is_single_use_bound_to_the_session_and_expires(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeGitLabAuthServer()
    oauth, store, _, clock = await oauth_world(server)
    admin = uuid4()

    async def refused(state: str, code: str, session: str = "s1", user: object = admin) -> str:
        with pytest.raises(OAuthError) as failure:
            await oauth.connect(state=state, code=code, session_hash=session, user_id=user)  # type: ignore[arg-type]
        return failure.value.code

    async def start() -> tuple[str, str]:
        return server.authorize(await oauth.authorize_url(session_hash="s1", user_id=admin))

    code, state = await start()
    assert await refused("inconnu", code) == "state_unknown"
    assert await refused(state, code, session="s2") == "session_mismatch"
    code, state = await start()
    assert await refused(state, code, user=uuid4()) == "session_mismatch"
    code, state = await start()
    clock.now += 601
    assert await refused(state, code) == "state_expired"
    assert server.token_posts == [] and not await store.exists(TOKEN_ID)

    code, state = await start()
    await oauth.connect(state=state, code=code, session_hash="s1", user_id=admin)
    assert (await oauth.bearer()).get_secret_value() in server.access  # PKCE vérifié par le faux
    assert await refused(state, code) == "state_unknown"  # rejeu

    issued = set(server.access | server.refresh)
    await oauth.disconnect()
    assert set(server.revoked) == issued and not await store.exists(TOKEN_ID)
    assert not any(secret in caplog.text for secret in server.issued)


class SlowTokenWrites(InMemorySecretStore):
    """L'écriture du jeton dure plus longtemps que la détention permise du verrou."""

    write_s = 0.0

    async def put(self, secret_id: str, kind: str, value: SecretStr, *, created_by: str) -> None:
        if secret_id == TOKEN_ID:
            await asyncio.sleep(self.write_s)
        await super().put(secret_id, kind, value, created_by=created_by)


class SlowPostgresTokenWrites(PostgresSecretStore):
    write_s = 0.0

    async def put(self, secret_id: str, kind: str, value: SecretStr, *, created_by: str) -> None:
        if secret_id == TOKEN_ID:
            await asyncio.sleep(self.write_s)
        await super().put(secret_id, kind, value, created_by=created_by)


Slow = SlowTokenWrites | SlowPostgresTokenWrites


@pytest.fixture(params=["memory", "postgres"])
async def slow_store(request: pytest.FixtureRequest) -> AsyncIterator[Slow]:
    ring = Keyring.of(os.urandom(32))
    if request.param == "memory":
        yield SlowTokenWrites(ring)
        return
    url = request.getfixturevalue("blank_database_url")
    await asyncio.to_thread(upgrade_head, url)
    engine = make_engine(url)
    try:
        yield SlowPostgresTokenWrites(engine, lambda: ring)
    finally:
        await engine.dispose()


async def test_a_rotated_token_is_written_before_the_lock_deadline_can_cut(
    slow_store: Slow, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = FakeGitLabAuthServer()
    tokens, _, _, _ = await oauth_world(server, connected_for_s=-1, store=slow_store)
    monkeypatch.setattr(oauth_module, "TIMEOUT_S", 0.5)

    slow_store.lock_timeout_s = 0.4  # moins qu'un échange : rien n'est demandé au fournisseur
    with pytest.raises(OAuthError) as refused:
        await tokens.bearer()
    assert refused.value.code == "unavailable" and server.token_posts == []

    slow_store.lock_timeout_s, slow_store.write_s = 1.0, 1.2
    bearer = (await tokens.bearer()).get_secret_value()

    saved = await slow_store.get(TOKEN_ID, CONNECTOR_OAUTH_KIND)
    assert saved is not None
    bundle = json.loads(saved.get_secret_value())
    assert bundle["access_token"] == bearer and {bundle["refresh_token"]} == server.refresh
