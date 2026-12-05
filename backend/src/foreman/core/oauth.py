"""Ports OAuth 2.0 (jetons, découverte, enregistrement automatique, code d'autorisation + PKCE) :
`infra/oauth.py` les implémente.

Les erreurs ne portent qu'un code d'une liste fermée : ni jeton, ni code d'autorisation, ni
`code_verifier`, ni corps de réponse du fournisseur.
"""

from collections.abc import Awaitable, Callable
from typing import Literal, Protocol
from uuid import UUID

from pydantic import SecretStr

OAuthErrorCode = Literal[
    "client_missing",  # aucun client enregistré chez le fournisseur
    "registration_disabled",
    "registration_refused",
    "registration_throttled",
    "metadata_refused",
    "not_connected",  # aucun jeton enregistré
    "reauth_required",  # le fournisseur refuse l'autorisation : un administrateur doit reconnecter
    "state_unknown",  # état inconnu ou déjà utilisé
    "state_expired",
    "session_mismatch",  # état d'une autre session, d'un autre compte ou d'un autre connecteur
    "denied",  # autorisation refusée chez le fournisseur
    "exchange_failed",
    "unavailable",  # fournisseur injoignable, réponse inutilisable, verrou non obtenu à temps
    "storage",
    "unreadable",  # client enregistré illisible ou hors liste blanche : à réenregistrer
]

# Raison affichable d'une connexion qui n'a pas pu démarrer (liste fermée, sans détail fournisseur).
OAuthSetupError = Literal[
    "registration_disabled",  # le fournisseur ne permet pas l'enregistrement automatique
    "registration_refused",  # le fournisseur refuse la demande (adresse de retour, par exemple)
    "registration_throttled",  # trop d'enregistrements demandés
    "metadata_refused",  # métadonnées du fournisseur absentes ou non conformes
    "unavailable",  # fournisseur injoignable
]


# Écriture du statut et de l'audit par l'appelant, exécutée SOUS le verrou du jeton : l'ordre des
# statuts suit alors celui des jetons.
Record = Callable[[], Awaitable[None]]


class OAuthError(Exception):
    def __init__(self, code: OAuthErrorCode) -> None:
        super().__init__(f"oauth : {code}")
        self.code = code


class AccessTokens(Protocol):
    """Jeton Bearer d'UN connecteur, relu à chaque appel. Les deux méthodes lèvent `OAuthError`."""

    async def bearer(self, *, rejected: SecretStr | None = None) -> SecretStr:
        """Jeton d'accès valide, rafraîchi au besoin. `rejected` : jeton que le serveur vient de
        refuser (401) ; s'il est encore le jeton courant, il est rafraîchi même non échu."""
        ...

    async def reject(self, token: SecretStr) -> None:
        """Le serveur refuse aussi un jeton fraîchement renouvelé : s'il est encore le jeton
        courant, la connexion passe à `reauth_required`."""
        ...


class OAuthConnector(Protocol):
    """Connexion d'une organisation à un fournisseur. La surface ne voit jamais un jeton.

    `session_hash` est l'empreinte du cookie de session, calculée par l'appelant. L'appelant
    contrôle le rôle (org_admin) et écrit l'audit. Toutes les méthodes lèvent `OAuthError`.
    """

    redirect_uri: str  # donnée au fournisseur à l'enregistrement du client
    setup_error: OAuthSetupError | None  # dernier échec de démarrage (mémoire du processus)

    async def authorize_url(
        self, *, session_hash: str, user_id: UUID, record: Record | None = None
    ) -> str:
        """URL d'autorisation du fournisseur ; garde un état à usage unique, valable 10 minutes.

        Découvre le fournisseur et enregistre un client la première fois (ou si l'URI de retour ou
        l'émetteur change). `record` n'est appelé que lors d'un enregistrement ; s'il échoue,
        l'enregistrement est abandonné."""
        ...

    async def connect(
        self,
        *,
        state: str,
        code: str | None,
        session_hash: str,
        user_id: UUID,
        record: Record | None = None,
    ) -> None:
        """Retour du fournisseur : consomme l'état puis échange `code` (`None` : refusé). Si
        `record` échoue, la connexion est annulée."""
        ...

    async def disconnect(self, *, record: Record | None = None) -> None:
        """Supprime les jetons locaux et appelle `record`, puis révoque chez le fournisseur au
        mieux."""
        ...
