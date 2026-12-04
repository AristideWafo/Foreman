"""Socle OAuth (faux serveur) : rafraîchissement unique, autorisation perdue, état et PKCE."""

import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from pydantic import SecretStr

from foreman.core.connector_state import CONNECTOR_OAUTH_KIND
from foreman.core.oauth import OAuthError
from foreman.core.ports import PermissionMissing
from foreman.infra import oauth as oauth_module
from foreman.infra.db.engine import make_engine
from foreman.infra.db.migrate import upgrade_head
from foreman.infra.db.secrets import PostgresSecretStore
from foreman.infra.secrets import InMemorySecretStore, Keyring
from foreman.integrations.gitlab.client import GitLabClient
from gitlab_oauth_fake import (
    CLIENT_SECRET,
    TOKEN_ID,
    FakeGitLabOAuthServer,
    oauth_world,
)

TOKEN_INFO = "https://gitlab.com/oauth/token/info"  # noqa: S105


async def test_ten_concurrent_reads_with_an_expired_token_refresh_once() -> None:
    server = FakeGitLabOAuthServer()
    tokens, store, connectors, _ = await oauth_world(server, connected_for_s=-1)
    client = GitLabClient(tokens, token_info_url=TOKEN_INFO, transport=server)

    await asyncio.gather(*(client.get("/groups") for _ in range(10)))

    assert [p["grant_type"] for p in server.token_posts] == ["refresh_token"]
    saved = await store.get(TOKEN_ID, CONNECTOR_OAUTH_KIND)
    assert saved is not None
    assert {json.loads(saved.get_secret_value())["refresh_token"]} == server.refresh
    assert connectors.reauth == []


async def test_a_dead_grant_asks_for_reconnection_once_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeGitLabOAuthServer()
    tokens, store, connectors, _ = await oauth_world(server, connected_for_s=60)
    server.refresh.clear()  # autorisation retirée chez GitLab
    client = GitLabClient(tokens, token_info_url=TOKEN_INFO, transport=server)

    failures = await asyncio.gather(
        *(client.get("/groups") for _ in range(3)), return_exceptions=True
    )

    assert all(isinstance(f, PermissionMissing) and f.__cause__ is None for f in failures)
    assert connectors.reauth == ["gitlab"] and len(server.token_posts) == 1
    assert not await store.exists(TOKEN_ID)
    exposed = caplog.text + " ".join(str(f) for f in failures)
    assert not any(secret in exposed for secret in (*server.issued, CLIENT_SECRET))


async def test_state_is_single_use_bound_to_the_session_and_expires(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = FakeGitLabOAuthServer()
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
    assert not any(secret in caplog.text for secret in (*server.issued, CLIENT_SECRET))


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
    server = FakeGitLabOAuthServer()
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
