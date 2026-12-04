"""Ports OAuth 2.0 (code d'autorisation + PKCE) : `infra/oauth.py` les implémente.

Les erreurs ne portent qu'un code d'une liste fermée : ni jeton, ni code d'autorisation, ni
`code_verifier`, ni secret client, ni corps de réponse du fournisseur.
"""

from typing import Literal, Protocol
from uuid import UUID

from pydantic import SecretStr

OAuthErrorCode = Literal[
    "client_missing",  # application OAuth (identifiant et secret) non saisie
    "not_connected",  # aucun jeton enregistré
    "reauth_required",  # le fournisseur refuse l'autorisation : un administrateur doit reconnecter
    "state_unknown",  # état inconnu ou déjà utilisé
    "state_expired",
    "session_mismatch",  # état d'une autre session, d'un autre compte ou d'un autre connecteur
    "denied",  # autorisation refusée chez le fournisseur
    "exchange_failed",
    "unavailable",  # fournisseur injoignable, réponse inutilisable, verrou non obtenu à temps
    "storage",
]


class OAuthError(Exception):
    def __init__(self, code: OAuthErrorCode) -> None:
        super().__init__(f"oauth : {code}")
        self.code = code


class AccessTokens(Protocol):
    async def bearer(self) -> SecretStr:
        """Jeton d'accès valide, rafraîchi au besoin. Lève `OAuthError`."""
        ...


class OAuthConnector(Protocol):
    """Connexion d'une organisation à un fournisseur. La surface ne voit jamais un jeton.

    `session_hash` est l'empreinte du cookie de session, calculée par l'appelant. L'appelant
    contrôle le rôle (org_admin) et écrit l'audit. Toutes les méthodes lèvent `OAuthError`.
    """

    redirect_uri: str  # à déclarer à l'identique chez le fournisseur

    async def set_client(
        self, client_id: str, client_secret: SecretStr, *, created_by: str
    ) -> None: ...

    async def client_configured(self) -> bool: ...

    async def authorize_url(self, *, session_hash: str, user_id: UUID) -> str:
        """URL d'autorisation du fournisseur ; garde un état à usage unique, valable 10 minutes."""
        ...

    async def connect(
        self, *, state: str, code: str | None, session_hash: str, user_id: UUID
    ) -> None:
        """Retour du fournisseur : consomme l'état puis échange `code` (`None` : refusé)."""
        ...

    async def disconnect(self) -> None:
        """Supprime les jetons locaux, puis les révoque chez le fournisseur au mieux."""
        ...
