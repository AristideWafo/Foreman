#!/usr/bin/env bash
# Lance Foreman sur le poste avec la base décrite dans .env.local.
# Usage : scripts/lancer-local.sh [email-admin]   (l'email seulement la première fois)
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env.local ] || { echo ".env.local manquant (voir docs/LOCAL.md)"; exit 1; }
if grep -qE '^FOREMAN_DATABASE_URL=.*(A_REMPLIR|MOT_DE_PASSE)' .env.local; then
  echo "Remplacez MOT_DE_PASSE dans .env.local"; exit 1
fi
make install
(cd frontend && pnpm build)
cd backend
if [ $# -ge 1 ]; then
  echo "Lien d'invitation administrateur (à ouvrir une fois le serveur démarré) :"
  uv run --env-file ../.env.local foreman admin create --email "$1" || echo "Pas de nouvelle invitation (compte déjà actif ?). Démarrage du serveur."
fi
exec uv run --env-file ../.env.local uvicorn foreman.surfaces.web.app:create_app --factory --port 8000
