"""Socle OAuth (faux serveur) : rafraîchissement unique, autorisation perdue, état et PKCE."""

import asyncio
import json
import logging
from uuid import uuid4

import pytest

from foreman.core.connector_state import CONNECTOR_OAUTH_KIND
from foreman.core.oauth import OAuthError
from foreman.core.ports import PermissionMissing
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
