"""Adaptateurs de connecteurs et assemblage de la gateway.

Seul endroit où `integrations` est importé : le cœur et le moteur ne connaissent que le port
`ToolAdapter`, et n'atteignent un adaptateur que par la `Gateway`. Serveur et DNS sont des faux ;
GitLab est le vrai (`RealGitLab`, serveur MCP, sans repli), sauf en CI, EVAL ou `force_fake`.
"""

import os
import secrets
from collections.abc import Mapping

from foreman.config.env import DEFAULT_PUBLIC_URL
from foreman.core.catalog import Backend, Catalog
from foreman.core.connector_state import ConnectorStore
from foreman.core.gateway.pipeline import ToolGateway
from foreman.core.gateway.scope import gitlab_parents
from foreman.core.ports import ConnectorProber, MemberStore, ToolAdapter
from foreman.core.secrets import SecretStore
from foreman.core.store import Stores
from foreman.infra.mcp.client import McpConnection
from foreman.infra.oauth import OAuthClient
from foreman.integrations.dns.simulated import SimulatedDns
from foreman.integrations.gitlab.adapter import RealGitLab
from foreman.integrations.gitlab.simulated import FIRST_PROJECT_ID, SimulatedGitLab
from foreman.integrations.server.simulated import SimulatedServer

# Registre durable (PostgreSQL) : il survit aux redémarrages, le faux GitLab non. Sans base
# aléatoire il redonnerait 5000, déjà inscrit pour un autre projet (`foreign_resource`).
# En mémoire, les identifiants restent déterministes (scénarios rejoués, fixtures du front).
ID_SPACE = 2_000_000_000

Adapters = dict[Backend, dict[str, ToolAdapter]]


def build_oauth(
    catalog: Catalog,
    store: SecretStore,
    *,
    public_url: str = DEFAULT_PUBLIC_URL,
    connector_store: ConnectorStore | None = None,
) -> dict[str, OAuthClient]:
    """Un client OAuth par connecteur `auth: oauth`. L'URI de retour est celle des routes web."""
    base = public_url.rstrip("/")
    return {
        name: OAuthClient(
            name,
            definition.oauth,
            store,
            redirect_uri=f"{base}/api/admin/integrations/{name}/oauth/callback",
            connectors=connector_store,
        )
        for name, definition in catalog.connectors.items()
        if definition.oauth is not None
    }


def build_adapters(
    catalog: Catalog,
    store: SecretStore,
    *,
    durable_registry: bool = False,
    force_fake: bool = False,
    oauth: Mapping[str, OAuthClient] | None = None,
) -> Adapters:
    """Un adaptateur par (backend, connecteur), configuré depuis les référentiels du catalogue.

    `force_fake` (profil EVAL) et la variable `CI` imposent toujours le faux GitLab."""
    parents = gitlab_parents(catalog)
    if not parents:
        raise ValueError("référentiel gitlab-groups : aucun groupe parent déclaré")
    gitlab: ToolAdapter = SimulatedGitLab(
        parents,
        first_project_id=FIRST_PROJECT_ID
        + (secrets.randbelow(ID_SPACE) if durable_registry else 0),
    )
    if not (force_fake or os.environ.get("CI")):
        server = catalog.connectors["gitlab"].mcp
        if server is None:
            raise ValueError("gitlab : bloc mcp requis")
        names = {
            t.tool: t.mcp_tool
            for t in catalog.tools.values()
            if t.connector == "gitlab" and t.mcp_tool is not None
        }
        tokens = (oauth or build_oauth(catalog, store))["gitlab"]
        connection = McpConnection("gitlab", server, RealGitLab.mcp_names(names.values()), tokens)
        gitlab = RealGitLab(connection, names, parents)
    return {
        "rest": {
            "server": SimulatedServer(),
            "dns": SimulatedDns.from_referentiel(catalog.referentiels["infra-staging"].data),
        },
        "mcp": {"gitlab": gitlab},
    }


def build_gateway(
    catalog: Catalog,
    stores: Stores,
    members: MemberStore,
    store: SecretStore,
    *,
    durable_registry: bool = False,
    connector_store: ConnectorStore | None = None,
    force_fake: bool = False,
    oauth: Mapping[str, OAuthClient] | None = None,
) -> ToolGateway:
    adapters = build_adapters(
        catalog, store, durable_registry=durable_registry, force_fake=force_fake, oauth=oauth
    )
    return ToolGateway(
        catalog=catalog,
        stores=stores,
        adapters=adapters["rest"],
        mcp_adapters=adapters["mcp"],
        members=members,
        # Les faux sondent eux-mêmes (`probe`) ; un vrai connecteur fournira son propre sondeur.
        probers={
            name: a
            for by_connector in adapters.values()
            for name, a in by_connector.items()
            if isinstance(a, ConnectorProber)
        },
        connector_store=connector_store,
    )
