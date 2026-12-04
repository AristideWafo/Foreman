"""API `/api/admin/integrations` (#260) sur PostgreSQL réel : org_admin seul, jeton jamais rendu."""

import asyncio
from typing import Any
from uuid import uuid4

import httpx
import sqlalchemy as sa
from test_admin_api import FORBIDDEN, World, make_team, world  # noqa: F401 - `world` : fixture

from foreman.infra.db import tables as t
from foreman.infra.db.connectors import PostgresConnectorStore
from foreman.infra.db.engine import make_engine
from foreman.infra.db.migrate import upgrade_head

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
