"""Adaptateurs de connecteurs et assemblage de la gateway.

Seul endroit où `integrations` est importé : le cœur et le moteur ne connaissent que le port
`ToolAdapter`, et n'atteignent un adaptateur que par la `Gateway`. Cette semaine, ce sont les
faux (serveur, DNS) ; GitLab est le vrai (`RealGitLab`, sans repli), sauf en CI, EVAL ou
`force_fake`.
"""

import os
import secrets
from collections.abc import Mapping

from foreman.config.env import DEFAULT_PUBLIC_URL
from foreman.core.catalog import Catalog
from foreman.core.connector_state import ConnectorStore
from foreman.core.gateway.pipeline import ToolGateway
from foreman.core.ports import ConnectorProber, MemberStore, ToolAdapter
from foreman.core.secrets import SecretStore
from foreman.core.store import Stores
from foreman.infra.oauth import OAuthClient
from foreman.integrations.dns.simulated import SimulatedDns
from foreman.integrations.gitlab.adapter import RealGitLab
from foreman.integrations.gitlab.client import GitLabClient
from foreman.integrations.gitlab.simulated import (
    FIRST_GROUP_ID,
    FIRST_PROJECT_ID,
    SimulatedGitLab,
)
from foreman.integrations.server.simulated import SimulatedServer

# Registre durable (PostgreSQL) : il survit aux redémarrages, le faux GitLab non. Sans base
# aléatoire il redonnerait 2000 et 5000, déjà inscrits pour un autre projet (`foreign_resource`).
# En mémoire, les identifiants restent déterministes (scénarios rejoués, fixtures du front).
ID_SPACE = 2_000_000_000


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
) -> dict[str, ToolAdapter]:
    """Un adaptateur par connecteur, configuré depuis les référentiels du catalogue.

    `force_fake` (profil EVAL) et la variable `CI` imposent toujours le faux GitLab."""
    fake = SimulatedGitLab.from_referentiel(
        catalog.referentiels["gitlab-groups"].data,
        first_group_id=FIRST_GROUP_ID + (secrets.randbelow(ID_SPACE) if durable_registry else 0),
        first_project_id=FIRST_PROJECT_ID
        + (secrets.randbelow(ID_SPACE) if durable_registry else 0),
    )
    gitlab: ToolAdapter = fake
    if not (force_fake or os.environ.get("CI")):
        declaration = catalog.connectors["gitlab"].oauth
        if declaration is None or declaration.token_info_url is None:
            raise ValueError("gitlab : bloc oauth avec token_info_url requis")
        tokens = (oauth or build_oauth(catalog, store))["gitlab"]
        gitlab = RealGitLab(GitLabClient(tokens, token_info_url=declaration.token_info_url))
    return {
        "gitlab": gitlab,
        "server": SimulatedServer(),
        "dns": SimulatedDns.from_referentiel(catalog.referentiels["infra-staging"].data),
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
        adapters=adapters,
        members=members,
        # Les faux sondent eux-mêmes (`probe`) ; un vrai connecteur fournira son propre sondeur.
        probers={name: a for name, a in adapters.items() if isinstance(a, ConnectorProber)},
        connector_store=connector_store,
    )
