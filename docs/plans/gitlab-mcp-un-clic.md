# Plan : connecter GitLab en un clic par son serveur MCP

Statut : proposé. Le lot 0 (essai réel) conditionne les lots 2 et 5.
Remplace, pour GitLab, l'application OAuth saisie à la main de `docs/plans/quatre-chantiers.md`.

## Décisions

- Un bouton « Connecter GitLab », sans identifiant ni secret à saisir (enregistrement dynamique de client, DCR).
- Un seul jeton, de scope `mcp`. Il ne sert qu'au serveur MCP (`https://gitlab.com/api/v4/mcp`) : l'API REST sort.
- Les groupes GitLab se créent et se suppriment **à la main**. Variables CI/CD et `delete_created` sortent aussi.
- gitlab.com seulement ; GitLab auto-géré hors périmètre.

**À confirmer par le propriétaire avant le lot 5** : le contrôle « le compte est Owner » (REST) n'est plus
possible ; il est remplacé par les verrous ci-dessous. L'ADR 0005 est à corriger sur ce point.

## Ce qui est vérifié, ce qui ne l'est pas

Doc GitLab (serveur MCP et liste des outils) : DCR (10 par heure et par IP, désactivable par un administrateur),
accès MCP à autoriser sur le groupe principal, scope `mcp`, aucun outil de création de groupe.
Métadonnées de gitlab.com consultées : `registration_endpoint`, scope `mcp`, PKCE S256 ; les méthodes
d'authentification annoncées sont `client_secret_basic` et `client_secret_post` (pas `none`).

Non vérifié (lot 0) : redirect URI `http://localhost`, client public ou confidentiel, schémas d'entrée et format
des réponses, rotation du jeton, comportement de `save_project`.

## Réutilisé

| Source | Repris | Changé |
| --- | --- | --- |
| Pile OAuth (#377 à #382) | ports `OAuthConnector`/`AccessTokens`/`OAuthError`, PKCE, état à usage unique, verrou et rotation, `reauth_required`, révocation, routes `start`/`callback`/`DELETE`, migration 0009, faux serveur, bouton | `PUT /oauth/client` et le formulaire disparaissent ; URL issues de la découverte ; client public ou confidentiel |
| Socle MCP (#385) | `infra/mcp` (HTTP streamable, hôtes autorisés, taille bornée), `backend: mcp`, `mcp_tool`, projection sur `output:` | un seul port `AccessTokens` ; écriture MCP permise de façon fermée (lot 5) |

La branche d'essai (#386) n'est jamais fusionnée. La boucle Strands n'est pas touchée.

## Volet agentique

- Lectures en `backend: mcp`, mêmes noms de catalogue : `list_groups`, `list_projects`, `get_project`,
  `list_branches`, `list_pipelines`, `list_merge_requests`, `read_file` → `get_repository_file`,
  `list_issues` → `list_work_items`. Sorties projetées sur `output:`. Le refus de `.env` et des fichiers de clés
  devient une règle de la gateway.
- `gitlab.create_group` supprimé. `gitlab.create_project` → `save_project`, classe `write_registry`,
  `irreversible` (aucun outil de suppression) : R8, approbation obligatoire.
- `referentiels/gitlab-groups.yaml` devient la liste fermée des groupes parents (id et chemin), créés à la main.
- Skill `gitlab-project-creation` et prompt système : un agent **propose** le texte (groupe absent → `ask_user`),
  le propriétaire l'écrit.
- Rejeux `s01`, `s02`, évaluations et fixtures du front : sans `create_group`. Fakes nommés :
  `FakeGitLabMcpServer` (outils copiés de `docs/spikes/gitlab-mcp/tools.json`), `FakeGitLabAuthServer`.
- Matrice et budgets inchangés.

## Volet back-end

- `core` : `OAuthDeclaration` = `{discovery: mcp, scopes: [mcp], allowed_hosts}` ; écriture MCP autorisée seulement
  si `write_registry`, `lookup_then_create`, entrée fermée et outil listé dans une table `MCP_WRITES` figée par test ;
  `gateway/scope.py` prend les racines de `parent_group_id` dans le référentiel.
- `infra` : découverte (RFC 9728 puis 8414) ; https, aucune redirection, corps bornés, `issuer` vérifié, hôtes en
  liste blanche, S256 exigé. DCR une seule fois sous verrou, client chiffré dans le `SecretStore`, réenregistrement
  seulement si redirect URI ou émetteur change, ou `invalid_client`, 3 essais par heure au plus. Client MCP : 401 →
  un rafraîchissement puis `reauth_required`.
- `integrations/gitlab` : bloc `mcp` dans `connector.yaml`, sondes MCP ; REST (`client.py`, partie REST
  d'`adapter.py`, `create_group.yaml`) supprimé.
- Redirect URI inchangée : `<base>/api/admin/integrations/gitlab/oauth/callback`.
- Migration 0009 adaptée : `reauth_required`, suppression des anciens jetons et client GitLab. `pg_dump` avant ;
  vérifier qu'aucune exécution active n'a d'étape `create_group`.

### Sécurité

1. Sans contrôle Owner : (a) parent limité au référentiel, refus avant appel ; (b) `get_group(parent)` doit rendre
   le chemin attendu ; (c) droits GitLab du compte connecté (compte de service conseillé). Si le lot 0 montre que
   le niveau d'accès est lisible par MCP, on le vérifie en plus.
2. `save_project` : aucun champ désignant un projet existant ; lecture avant création ; projet existant hors
   registre → `foreign_resource` ; outil appelé par le moteur seulement, après approbation.
3. Métadonnée refusée : journal côté serveur, message générique côté client. Aucun jeton dans les journaux.

## Volet front-end

- `IntegrationRow` et `OAuthConnection` : « Connecter » / « Reconnecter » / « Déconnecter », aucun champ.
- Messages : enregistrement désactivé par l'administrateur ; trop d'essais ; accès MCP non autorisé sur le groupe.
- Types régénérés (`make api-types`). Aucun nouvel événement.

## Contrats

- OpenAPI : `IntegrationView.oauth` = `{connected_as, error}` ; `OAuthClientRequest` et `PUT .../oauth/client`
  supprimés ; `OAuthStartResponse` inchangé.
- Événements : schéma inchangé.

## Risques

- Redirect URI refusée (localhost, puis production : tranché aux lots 0 et 6).
- `save_project` ne crée pas proprement, ou pas depuis un boilerplate : repli `add_commit` ou retrait des
  boilerplates, au choix du propriétaire.
- DCR désactivé par un administrateur : aucun repli sans saisie, message clair.
- Limite DCR partagée par IP. Durée et rotation du jeton inconnues.

## Lots

| Lot | Priorité | Contenu | Tests principaux | Critère de fin |
| --- | --- | --- | --- | --- |
| 0 | P0 | `scripts/essai_gitlab_mcp.py`, lancé par le propriétaire ; rapport `docs/spikes/gitlab-mcp.md` | aucun en CI | résultats committés et rapport qui tranche : redirect URI, type de client, `save_project`, niveau d'accès, rotation |
| 1 | P0 | contrat OpenAPI, routes en 501 | dérive OpenAPI ; `PUT /oauth/client` absent | CI verte |
| 2 | P0 | découverte, DCR, jetons, migration 0009 | métadonnée hostile refusée avant DCR ; concurrence (un seul DCR et un seul rafraîchissement) ; migration sur PostgreSQL | parcours `start` → `callback` → connecté vert avec le faux serveur |
| 3 | P1 | lectures par MCP, suppression du REST | S13 ; champ hors `output:` et `.env` bloqués ; `reauth_required` | S13 vert et carte affichée |
| 4 | P1 | écran Intégrations | rendu des états | test de rendu vert, capture dans la PR |
| 5 | P1 | création de projet par `save_project`, sans `create_group` | parent hors référentiel refusé ; projet étranger non modifiable ; rejeu S01 | S01 vert et carte de plan affichée |
| 6 | P3 | essai sur l'URI de production, ADR 0005, documentation, ROADMAP | aucun | lecture réelle affichée, documents relus |

Pas de lot 2 ni 5 sans « go » du lot 0. Le lot 1 ne dépend pas de l'essai. Lots 3 et 4 en parallèle au plus.
