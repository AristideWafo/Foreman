"""API `/api/admin/integrations` (#260) sur PostgreSQL réel : org_admin seul, jeton jamais rendu."""

import asyncio
import logging
from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from test_admin_api import FORBIDDEN, World, make_team, world  # noqa: F401 - `world` : fixture

from foreman.bootstrap import adapters
from foreman.config.env import ENV_PUBLIC_URL
from foreman.core.store import StoreError
from foreman.infra.db import tables as t
from foreman.infra.db.connectors import PostgresConnectorStore
from foreman.infra.db.engine import make_engine
from foreman.infra.db.migrate import upgrade_head
from foreman.infra.oauth import OAuthClient
from foreman.integrations.gitlab.client import GitLabClient
from gitlab_oauth_fake import CLIENT_ID, CLIENT_SECRET, TOKEN_ID, Clock, FakeGitLabOAuthServer

SECRET = "ZqXkWvJmQzPwYxRtNbHs"  # noqa: S105 - valeur factice, alphabet absent des identifiants
ROUTES = [
    ("GET", "/integrations", None),
    ("PUT", "/integrations/gitlab/credentials", {"token": SECRET, "name": "read"}),
    ("DELETE", "/integrations/gitlab/credentials", None),
    ("PUT", "/integrations/anthropic/model", {"model": "claude-haiku-5-5"}),
    ("POST", "/integrations/gitlab/test", None),
    ("PUT", "/integrations/gitlab/oauth/client", {"client_id": "x", "client_secret": SECRET}),
    ("POST", "/integrations/gitlab/oauth/start", None),
    ("GET", "/integrations/gitlab/oauth/callback", None),
]


async def test_org_admin_only_and_csrf(world: World) -> None:  # noqa: F811
    root = await world.account("root", "org_admin")
    alice, dev = await world.account("alice"), await world.account("dev")
    await make_team(await world.client(root.email), "A", alice)
    for who in (alice, dev):  # team_admin et developer : refus sur tout, rien n'est écrit
        client = await world.client(who.email)
        for method, path, body in ROUTES:
            response = await client.request(method, "/api/admin" + path, json=body)
            assert (response.status_code, response.json()) == (403, FORBIDDEN)
    no_csrf = await world.client(root.email, csrf=False)
    for method, path, body in (r for r in ROUTES if r[0] != "GET"):  # non sûres sans jeton CSRF
        response = await no_csrf.request(method, "/api/admin" + path, json=body)
        assert (response.status_code, response.json()) == (403, FORBIDDEN)
    assert not await world.state.secrets.exists("connector.gitlab.main")


async def test_set_test_configured_never_leaks_token(world: World) -> None:  # noqa: F811
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)
    seen: list[httpx.Response] = []

    async def call(method: str, path: str, body: Any = None) -> httpx.Response:
        response = await client.request(method, "/api/admin/integrations" + path, json=body)
        seen.append(response)
        assert response.headers["cache-control"] == "no-store"
        return response

    async def listing() -> dict[str, Any]:
        return {i["connector"]: i for i in (await call("GET", "")).json()}

    first = await listing()
    assert first["gitlab"]["configured"] is False and first["gitlab"]["status"] == "unprobed"
    assert {m["id"] for m in first["anthropic"]["llm"]["models"]} >= {"claude-haiku-5-5"}

    assert (await call("PUT", "/anthropic/model", {"model": "gpt-4"})).status_code == 422
    assert (await call("PUT", "/anthropic/credentials", {"token": "a b"})).status_code == 422
    # Connecteur OAuth : aucun jeton ne se saisit à la main.
    refused = await call("PUT", "/gitlab/credentials", {"token": SECRET, "name": "main"})
    assert (refused.status_code, first["gitlab"]["auth"]) == (404, "oauth")
    assert not await world.state.secrets.exists("connector.gitlab.main")
    assert (await call("PUT", "/anthropic/credentials", {"token": SECRET})).status_code == 204
    after_set = (await listing())["anthropic"]
    assert (after_set["configured"], after_set["status"]) == (True, "incomplete")

    tested = await call("POST", "/gitlab/test")
    assert (tested.status_code, tested.json()["status"]) == (200, "ok")
    final = (await listing())["gitlab"]
    assert final["status"] == "ok" and final["last_probe_at"]
    assert (await call("DELETE", "/anthropic/credentials")).status_code == 204
    assert (await listing())["anthropic"]["configured"] is False

    engine = make_engine(world.url)
    async with engine.connect() as conn:
        audit = (
            await conn.execute(sa.text("SELECT tool, to_jsonb(a)::text FROM audit_events a"))
        ).all()
        stored = (await conn.execute(sa.text("SELECT to_jsonb(c)::text FROM connectors c"))).all()
    await engine.dispose()
    tools = {row[0] for row in audit}
    assert {"integration.credential.set", "integration.credential.test"} <= tools
    assert "integration.credential.revoke" in tools
    haystack = " ".join(
        [r.text + str(r.headers) for r in seen] + [row[1] for row in audit] + [r[0] for r in stored]
    )
    assert not any(SECRET[i : i + 4] in haystack for i in range(len(SECRET) - 3))


async def test_soon_connectors_are_listed_but_refuse_writes(world: World) -> None:  # noqa: F811
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)
    base = "/api/admin/integrations"
    listing = {i["connector"]: i for i in (await client.get(base)).json()}
    assert {c: listing[c]["availability"] for c in ("server", "dns", "gitlab", "anthropic")} == {
        "server": "soon",
        "dns": "soon",
        "gitlab": "available",
        "anthropic": "available",
    }
    for method, path, body in [
        ("PUT", "/server/credentials", {"token": SECRET, "name": "read"}),
        ("DELETE", "/dns/credentials", None),
        ("POST", "/server/test", None),
    ]:
        response = await client.request(method, base + path, json=body)
        assert (response.status_code, response.json()) == (404, {"error": "not_found"})
    assert not await world.state.secrets.exists("connector.server.read")


async def test_mark_reauth_changes_status_and_audits_as_system(blank_database_url: str) -> None:
    await asyncio.to_thread(upgrade_head, blank_database_url)
    engine = make_engine(blank_database_url)
    try:
        store = PostgresConnectorStore(engine)
        await store.save_change("gitlab", {}, "oauth.connect", {}, uuid4())
        await store.mark_reauth("gitlab")
        assert (await store.states())["gitlab"].status == "reauth_required"
        # Une sonde en échec ne masque pas la reconnexion à faire ; reconnecter la lève.
        await store.save_probe("gitlab", {}, "incomplete", (), uuid4())
        assert (await store.states())["gitlab"].status == "reauth_required"
        await store.save_change("gitlab", {}, "oauth.connect", {}, uuid4())
        assert (await store.states())["gitlab"].status == "incomplete"
        await store.mark_reauth("gitlab")
        audit = t.audit_events.c
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    sa.select(
                        audit.actor_kind, audit.actor_id, audit.tool, audit.params_redacted
                    ).order_by(audit.id.desc())
                )
            ).first()
        assert row is not None
        assert tuple(row) == (
            "system",
            None,
            "integration.oauth.reauth_required",
            {"connecteur": "gitlab"},
        )
    finally:
        await engine.dispose()


class GitLabCom:
    """Faux gitlab.com branché à la place du réseau, avant la composition de l'application."""

    def __init__(self) -> None:
        self.server = FakeGitLabOAuthServer()
        self.clock = Clock()


@pytest.fixture
def gitlab_com(monkeypatch: pytest.MonkeyPatch) -> GitLabCom:
    """À demander AVANT `world`. Sans `CI`, l'adaptateur est le vrai : il parle au faux serveur."""
    fake = GitLabCom()
    monkeypatch.delenv("CI")
    monkeypatch.setenv(ENV_PUBLIC_URL, "https://foreman.test/")
    oauth = partial(OAuthClient, transport=fake.server, clock=fake.clock)
    monkeypatch.setattr(adapters, "OAuthClient", oauth)
    monkeypatch.setattr(adapters, "GitLabClient", partial(GitLabClient, transport=fake.server))
    return fake


GITLAB = "/api/admin/integrations/gitlab"
APPLICATION = {"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}


async def _start(client: httpx.AsyncClient, server: FakeGitLabOAuthServer) -> tuple[str, str]:
    """Démarre une autorisation et l'accepte chez le fournisseur : (code, state)."""
    response = await client.post(f"{GITLAB}/oauth/start")
    assert response.status_code == 200
    return server.authorize(response.json()["authorize_url"])


async def _return(client: httpx.AsyncClient, **query: str) -> httpx.Response:
    """Navigation retour depuis le fournisseur : cookie seul, ni CSRF ni `Origin` du site."""
    cookies = "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar)
    async with httpx.AsyncClient(transport=client._transport, base_url="http://test") as bare:
        response = await bare.get(
            f"{GITLAB}/oauth/callback?{urlencode(query)}",
            headers={"Cookie": cookies, "Referer": "https://gitlab.com/"},
        )
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    return response


def _landed(outcome: str) -> Callable[[httpx.Response], None]:
    def check(response: httpx.Response) -> None:
        assert (response.status_code, response.content) == (303, b"")
        assert response.headers["location"] == f"/admin?tab=integrations&oauth={outcome}"

    return check


async def _audit_rows(url: str) -> list[Any]:
    engine = make_engine(url)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                sa.text(
                    "SELECT tool, params_redacted, to_jsonb(a)::text FROM audit_events a"
                    " ORDER BY id"
                )
            )
        ).all()
    await engine.dispose()
    return list(rows)


async def test_oauth_state_is_single_use_and_bound_to_session(
    gitlab_com: GitLabCom,
    world: World,  # noqa: F811
) -> None:
    server, clock = gitlab_com.server, gitlab_com.clock
    root = await world.account("root", "org_admin")
    other = await world.account("other", "org_admin")
    first, second = await world.client(root.email), await world.client(root.email)
    stranger = await world.client(other.email)
    assert (await first.post(f"{GITLAB}/oauth/start")).status_code == 409  # pas d'application
    assert (await first.put(f"{GITLAB}/oauth/client", json=APPLICATION)).status_code == 204

    _landed("failed")(await _return(first, code="x", state="inconnu"))
    for intruder in (second, stranger):  # autre session du même compte, puis autre admin
        code, state = await _start(first, server)
        _landed("failed")(await _return(intruder, code=code, state=state))
        _landed("failed")(await _return(first, code=code, state=state))  # état consommé
    code, state = await _start(first, server)
    clock.now += 601
    _landed("failed")(await _return(first, code=code, state=state))
    assert not server.token_posts and not await world.state.secrets.exists(TOKEN_ID)

    code, state = await _start(first, server)
    _landed("connected")(await _return(first, code=code, state=state))
    _landed("failed")(await _return(first, code=code, state=state))  # rejeu
    assert len(server.token_posts) == 1
    reasons = [r[1]["raison"] for r in await _audit_rows(world.url) if r[0].endswith("refused")]
    assert reasons == [
        "state_unknown",
        *["session_mismatch", "state_unknown"] * 2,
        "state_expired",
        "state_unknown",
    ]


async def test_oauth_never_leaks_client_secret_tokens_or_code(
    gitlab_com: GitLabCom,
    world: World,  # noqa: F811
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    server = gitlab_com.server
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)
    seen = [await client.put(f"{GITLAB}/oauth/client", json=APPLICATION)]
    states: list[str] = []

    code, state = await _start(client, server)  # refus chez le fournisseur
    states.append(state)
    seen.append(await _return(client, error="access_denied", state=state))
    _landed("denied")(seen[-1])
    code, state = await _start(client, server)  # échange refusé : le faux recopie le formulaire
    states.append(state)
    seen.append(await _return(client, code="code-invalide-PoIuYt", state=state))
    _landed("failed")(seen[-1])
    code, state = await _start(client, server)
    states.append(state)
    seen.append(await _return(client, code=code, state=state))
    seen.append(await client.get("/api/admin/integrations"))
    seen.append(await client.post(f"{GITLAB}/test"))
    seen.append(await client.delete(f"{GITLAB}/credentials"))
    too_long = await _return(client, code="Z" * 1025, state="s")
    assert (too_long.status_code, too_long.json()) == (422, {"error": "invalid_request"})

    secrets = [CLIENT_SECRET, "code-invalide-PoIuYt", *server.issued, *states]
    audit = [row[2] for row in await _audit_rows(world.url)]
    # `httpx` journalise les URL du navigateur de test ; le serveur, lui, utilise `httpx2`.
    logs = [r.getMessage() for r in caplog.records if r.name.split(".")[0] != "httpx"]
    haystack = " ".join([r.text + str(r.headers) for r in seen] + audit + logs)
    assert server.revoked and not [s for s in secrets if s in haystack]


async def test_oauth_connect_probe_disconnect(
    gitlab_com: GitLabCom,
    world: World,  # noqa: F811
) -> None:
    server = gitlab_com.server
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)

    async def gitlab() -> dict[str, Any]:
        listing = (await client.get("/api/admin/integrations")).json()
        return next(i for i in listing if i["connector"] == "gitlab")

    assert (await gitlab())["oauth"] == {
        "client_configured": False,
        "redirect_uri": f"https://foreman.test{GITLAB}/oauth/callback",
    }
    assert (await client.put(f"{GITLAB}/oauth/client", json=APPLICATION)).status_code == 204
    code, state = await _start(client, server)
    _landed("connected")(await _return(client, code=code, state=state))
    connected = await gitlab()
    assert (connected["status"], connected["configured"]) == ("ok", True)  # sonde faite au retour
    assert connected["oauth"]["client_configured"] and connected["last_probe_at"]

    assert (await client.delete(f"{GITLAB}/credentials")).status_code == 204
    after = await gitlab()
    assert (after["status"], after["configured"]) == ("revoked", False)
    assert after["oauth"]["client_configured"]  # l'application reste enregistrée
    assert len(server.revoked) == 2 and not server.access and not server.refresh
    tools = [r[0] for r in await _audit_rows(world.url) if r[0].startswith("integration.")]
    assert tools == [
        "integration.oauth.client.set",
        "integration.oauth.connect",
        "integration.credential.test",
        "integration.oauth.disconnect",
    ]


async def _gitlab(client: httpx.AsyncClient) -> dict[str, Any]:
    listing = (await client.get("/api/admin/integrations")).json()
    return next(i for i in listing if i["connector"] == "gitlab")


async def _connect(client: httpx.AsyncClient, server: FakeGitLabOAuthServer) -> None:
    code, state = await _start(client, server)
    _landed("connected")(await _return(client, code=code, state=state))


async def test_reconnecting_during_a_disconnect_is_not_left_revoked(
    gitlab_com: GitLabCom,
    world: World,  # noqa: F811
) -> None:
    server = gitlab_com.server
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)
    assert (await client.put(f"{GITLAB}/oauth/client", json=APPLICATION)).status_code == 204
    await _connect(client, server)

    server.revocation_open.clear()  # la déconnexion reste dans la révocation distante
    leaving = asyncio.create_task(client.delete(f"{GITLAB}/credentials"))
    await asyncio.wait_for(server.revocation_started.wait(), 5)
    await _connect(client, server)
    server.revocation_open.set()
    assert (await leaving).status_code == 204

    after = await _gitlab(client)
    assert (after["status"], after["configured"]) == ("ok", True)


class FailingAudit:
    async def __call__(self, *args: object) -> None:
        raise StoreError("stockage indisponible")


async def test_changing_the_oauth_application_keeps_it_or_asks_to_reconnect(
    gitlab_com: GitLabCom,
    world: World,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server = gitlab_com.server
    root = await world.account("root", "org_admin")
    client = await world.client(root.email)
    put = partial(client.put, f"{GITLAB}/oauth/client")
    assert (await put(json=APPLICATION)).status_code == 204
    await _connect(client, server)
    other = {"client_id": "autre-app", "client_secret": "autre-secret"}

    with monkeypatch.context() as patch:  # sans audit : l'application qui marchait reste
        patch.setattr(PostgresConnectorStore, "save_change", FailingAudit())
        assert (await put(json=other)).status_code == 500
    kept = await world.state.secrets.get("connector.gitlab.oauth_client", "oauth_client")
    assert kept is not None and CLIENT_ID in kept.get_secret_value()
    assert await world.state.secrets.exists(TOKEN_ID)

    assert (await put(json=other)).status_code == 204
    changed = await _gitlab(client)
    assert (changed["status"], changed["configured"]) == ("reauth_required", False)

    # Application disparue au moment d'un rafraîchissement : visible aussi.
    assert (await put(json=APPLICATION)).status_code == 204
    await _connect(client, server)
    await world.state.secrets.delete("connector.gitlab.oauth_client")
    gitlab_com.clock.now += 7200
    await client.post(f"{GITLAB}/test")
    assert (await _gitlab(client))["status"] == "reauth_required"
