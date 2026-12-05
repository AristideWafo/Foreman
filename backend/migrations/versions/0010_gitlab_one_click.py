"""GitLab en un clic : l'application OAuth saisie à la main et ses jetons disparaissent (#389).

Zone sensible, à relire. Faire un `pg_dump` avant le déploiement. Destructive pour les secrets.
0009 est déjà appliquée sur des bases : son contenu ne change pas, le reste est ici.

- Upgrade : supprime les secrets `connector.gitlab.oauth_client` (application manuelle) et
  `connector.gitlab.main` (jeton de scope `api` émis pour elle) ; un connecteur `gitlab` connecté
  passe en `reauth_required`, sans références ni droits vérifiés. Aucun changement de schéma.
- Les jetons supprimés ne sont PAS révoqués chez GitLab : retirer l'application à la main.
- Downgrade : sans effet, rien n'est restauré (reprendre du `pg_dump`).
- Verrous : quelques lignes de `secrets` et `connectors`, très bref.
- Versions mixtes : l'ancien code ne trouve plus son application ; déployer hors usage.

Revision ID: 0010
Revises: 0009
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "DELETE FROM secrets WHERE id IN ('connector.gitlab.oauth_client', 'connector.gitlab.main')"
    )
    op.execute(
        "UPDATE connectors SET status = 'reauth_required', verified_scopes = '{}', "
        "read_secret_ref = NULL, write_secret_ref = NULL, last_probe_at = NULL "
        "WHERE provider = 'gitlab' AND status IN ('ok', 'incomplete')"
    )


def downgrade() -> None:
    pass  # données supprimées : rien à rétablir
