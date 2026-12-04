# Plan d'exécution — OAuth GitLab à jeton unique, MCP, boucle Strands

Complète `oauth-gitlab.md`, `mcp-integrations.md` et `refonte-turnservice.md`. En cas de désaccord, ce fichier prime.

## Chantier 1 : GitLab OAuth, un seul jeton

**D2 remplacé.** Un jeton `main`, scope `api`, une autorisation. Risque accepté : le jeton de lecture peut écrire.
Atténuations figées par test : le modèle ne voit que les outils `read`, le chat refuse toute autre classe,
contrôle Owner à chaque création (`GET /user` puis membres du groupe parent, `access_level >= 50`).

- **Socle générique** : ports dans `core/oauth.py` (`OAuthConnector`, `AccessTokens.bearer`), RFC 6749 et PKCE S256
  dans `infra/oauth.py`, URL et scopes dans le bloc `oauth:` du `connector.yaml` (https seulement).
- **Secrets** : `connector.gitlab.main` (`connector_oauth`, JSON `access_token, refresh_token, expires_at, scope`),
  `connector.gitlab.oauth_client`, `oauth_state.<sha256>` (usage unique, 10 min). `SecretStore.lock(id)`.
- **Contrat** : `IntegrationView.auth`, `oauth {client_configured, redirect_uri}`, statut `reauth_required`,
  `OAuthClientRequest`, `OAuthStartResponse`. Pas d'`OAuthStartRequest` : `start` n'a pas de corps.
- **Routes** (org_admin, session) : `PUT /{c}/oauth/client`, `POST /{c}/oauth/start`, `GET /{c}/oauth/callback`
  (303 vers `/admin?tab=integrations&oauth=connected|denied|failed`), `DELETE /{c}/credentials` déconnecte,
  `PUT /{c}/credentials` répond 404 pour un connecteur OAuth.
- **Migration 0009** (colonnes existantes) : statut `reauth_required` dans le CHECK (migration et `tables.py`),
  suppression des secrets `connector.gitlab.read|write`, ligne `gitlab` en `reauth_required` sans références.
  La descente remet `revoked` et ne restaure pas les jetons. `pg_dump` avant.
- **Sondes** : `connexion_valide` (`GET /oauth/token/info`) et `lire_groupes`.
- **Front** : un seul bouton Connecter/Reconnecter, bloc application, URI à copier, badge « Reconnexion requise ».

| Lot | Contenu | Critère de fin |
|---|---|---|
| PR-A | Contrat (routes en 501), `openapi.json`, types | Dérive OpenAPI et `make check` verts |
| PR-B | Verrou, `mark_reauth`, migration 0009 | Tests PostgreSQL verts en CI |
| PR-C | Socle OAuth, client Bearer, YAML, faux serveur OAuth | 10 lectures concurrentes = 1 rafraîchissement ; `invalid_grant` = `reauth_required` sans fuite |
| PR-D (+F) | Routes et documentation | `state` inconnu, rejoué, expiré ou étranger refusé ; nominal vert |
| PR-E | Écran Intégrations | Test de rendu des trois états |

Aucune version publiée avec 0009 avant l'essai réel E0 (application OAuth gitlab.com, rafraîchissement, révocation).

## Chantiers 2 et 3 : MCP

- **M0** inventaire sourcé et essais E6 (Cloudflare), E7 (OVH sans navigateur), E8 (GitLab MCP) — propriétaire.
- **M1** catalogue (`backend`, `mcp_tool`, bloc `mcp`), gateway (projection sur `output:`, `backend` audité),
  test « `mcp` seulement sous `infra/mcp` ». Le port `ToolAdapter` existant sert de `ToolBackend` (à valider).
- **M2** `infra/mcp` : HTTP streamable, liste blanche d'hôtes, Bearer, bornes, refus d'un outil hors YAML.
- **M3** lecture OVH, **G1** lectures GitLab via MCP à parité, **C1** lectures Cloudflare.
  Aucun YAML d'outil réel avant l'essai correspondant. Aucune écriture via MCP.

## Chantier 4 : boucle Strands

- **S0** filet de tests du comportement actuel (événements, audit, budgets, droit manquant, `ask_user`, fuites).
- **S1** essais E1 à E5 avec un faux `Model`.
- **S2** port `AgentLoop`, `integrations/strands/loop.py`, ancienne boucle supprimée ; filet S0 vert inchangé.
- **S3** essai réel du modèle, avant toute fusion de S2 dans `prod`.
