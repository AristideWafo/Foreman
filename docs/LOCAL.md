# Lancer Foreman sur son poste (sans la base du serveur)

Depuis la racine du dépôt. Construire d'abord le front : `make install && (cd frontend && pnpm build)`.

## Mode démo (mémoire)

Rien à configurer. Tout est perdu à l'arrêt, GitLab est simulé, le modèle est rejoué : les réponses sont
pré-enregistrées et ne correspondent pas à votre demande. Pas de saisie de clé ni de jeton.

    cd backend
    CI=1 FOREMAN_CATALOG_DIR=../catalog FOREMAN_STATIC_DIR=../frontend/dist \
      uv run uvicorn foreman.surfaces.web.app:create_app --factory --port 8000

Ouvrir http://localhost:8000.

## Mode complet avec Supabase (non testé)

1. Créer un projet Supabase en région européenne et **désactiver la Data API** (Foreman n'en a pas besoin).
2. Bouton « Connect », **Session pooler** (port 5432). Pas le port 6543 : Foreman utilise des verrous de session.
3. Créer `.env.local` à la racine (ignoré par git) :

        FOREMAN_DATABASE_URL=postgresql+psycopg://postgres.<ref>:<mot-de-passe>@<hote>:5432/postgres?sslmode=require
        FOREMAN_SECRETS_KEY_FILE=<chemin absolu hors du dépôt>/master.key
        FOREMAN_AUTH_MODE=session
        FOREMAN_PUBLIC_URL=http://localhost:8000
        FOREMAN_COOKIE_SECURE=0
        FOREMAN_CATALOG_DIR=../catalog
        FOREMAN_STATIC_DIR=../frontend/dist

   Encoder les caractères spéciaux du mot de passe dans l'URL.
4. Créer l'administrateur puis démarrer (les migrations passent au démarrage) :

        cd backend
        uv run --env-file ../.env.local foreman admin create --email vous@exemple.com
        uv run --env-file ../.env.local uvicorn foreman.surfaces.web.app:create_app --factory --port 8000

### GitLab (OAuth)

Rien à créer sur gitlab.com : « Connecter » enregistre l'application (URI de retour
`http://localhost:8000/api/admin/integrations/gitlab/oauth/callback`, acceptée lors de l'essai du 2026-12-05).
Autoriser d'abord l'accès au serveur MCP sur le groupe principal. Détail :
[integrations/gitlab.md](integrations/gitlab.md).

- `FOREMAN_PUBLIC_URL=http://localhost:8000` et `FOREMAN_COOKIE_SECURE=0`, comme ci-dessus.
- Ouvrir Foreman sur `http://localhost:8000`, pas `127.0.0.1` ni le port de Vite : le cookie de session et la page de
  retour dépendent de cet hôte.
- Mode `session` obligatoire (donc la base) : le mode démo n'a pas de connexion OAuth.

**Sauvegarder `master.key`** : sans elle, les jetons enregistrés sont illisibles. `FOREMAN_COOKIE_SECURE=0` est
réservé au poste local.

À vérifier au premier lancement : Foreman passe `statement_timeout` en option de connexion, ce que le pooler
pourrait ignorer ou refuser.

## Clé Anthropic par variable d'environnement (poste local)

Au lieu de saisir la clé dans l'écran Intégrations, ajoutez à `.env.local` (ignoré par git) :

    FOREMAN_ANTHROPIC_API_KEY=<votre clé>
    FOREMAN_LLM_MODEL=<identifiant d'un modèle proposé dans l'écran Intégrations>

La variable l'emporte sur la saisie à l'écran et n'est pas enregistrée en base. Foreman refuse de démarrer
si `FOREMAN_PUBLIC_URL` ne désigne pas ce poste. Elle est sans effet si `CI` est défini (modèle rejoué).
GitLab n'a pas de variable : il passe par le bouton « Connecter GitLab ».

## Groupes GitLab réels (création de projets)

Foreman ne crée des projets que dans les groupes listés. Le dépôt est public : gardez les vôtres hors du dépôt.

```bash
mkdir -p ~/.foreman
cp -n catalog/referentiels/gitlab-groups.yaml ~/.foreman/gitlab-groups.yaml
```

Remplacez dans `~/.foreman/gitlab-groups.yaml` les deux lignes de `groups` par vos groupes (`id` : « Group ID » sur
la page du groupe ; `full_path` : le chemin dans l'adresse ; `kind` : `backend` ou `frontend`), puis relancez
`scripts/lancer-local.sh`.

