"""GitLab passe des jetons d'accès personnels à OAuth, un seul jeton (#333).

Zone sensible, à relire. Faire un `pg_dump` avant le déploiement. Destructive pour les jetons.

- Upgrade : autorise le statut `reauth_required` dans `connectors` ; supprime les secrets
  `connector.gitlab.read` et `connector.gitlab.write` ; la ligne `gitlab` passe en
  `reauth_required`, sans références ni droits vérifiés. Aucune colonne ajoutée.
- Downgrade : `reauth_required` redevient `revoked` et l'ancien CHECK est rétabli. Les jetons
  supprimés ne sont PAS restaurés : ils sont à ressaisir (ou à reprendre du `pg_dump`).
- Verrous : ALTER TABLE sur `connectors` (quelques lignes), verrou exclusif très bref.
- Versions mixtes : l'ancien code ne trouve plus de jeton GitLab ; déployer hors usage.

Revision ID: 0009
Revises: 0008
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _status_check(*statuses: str) -> None:
    allowed = ", ".join(f"'{s}'" for s in statuses)
    op.execute("ALTER TABLE connectors DROP CONSTRAINT connectors_status_check")
    op.execute(
        "ALTER TABLE connectors ADD CONSTRAINT connectors_status_check "
        f"CHECK (status IN ({allowed}))"
    )


def upgrade() -> None:
    _status_check("ok", "incomplete", "revoked", "reauth_required")
    op.execute(
        "DELETE FROM secrets WHERE id IN ('connector.gitlab.read', 'connector.gitlab.write')"
    )
    op.execute(
        "UPDATE connectors SET status = 'reauth_required', verified_scopes = '{}', "
        "read_secret_ref = NULL, write_secret_ref = NULL, last_probe_at = NULL "
        "WHERE provider = 'gitlab'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE connectors SET status = 'revoked', verified_scopes = '{}' "
        "WHERE status = 'reauth_required'"
    )
    _status_check("ok", "incomplete", "revoked")
