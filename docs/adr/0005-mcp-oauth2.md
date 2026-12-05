# ADR 0005 — Intégrations : serveurs MCP avec OAuth2 d'abord

**Statut** : proposé (décisions du propriétaire du 2026-12-04, texte à relire). Remplace l'ADR 0003.

## Contexte

L'ADR 0003 excluait MCP. Le propriétaire veut MCP et OAuth2 en priorité pour connecter Foreman aux outils.

## Décision

Pour chaque intégration, dans cet ordre :

1. **Serveur MCP du fournisseur, authentifié par OAuth2.**
2. Si OAuth2 est impraticable pour un service sans navigateur : serveur MCP avec jeton d'API.
3. **API directe seulement si MCP ne permet pas de faire le travail.** La raison est consignée dans
   `docs/integrations/<fournisseur>.md`.


## Règles conservées de l'ADR 0003

- La gateway reste le seul chemin d'exécution. L'agent ne reçoit jamais un outil MCP brut.
- Chaque outil est déclaré en YAML (classe, réversibilité, portée) ; rien n'est importé depuis `tools/list`.
- Pas de paramètre `mcp_servers` côté fournisseur LLM : l'appel MCP part de Foreman.
- Les sorties MCP sont des données non fiables : masquage, aliasing et taille bornée.

## Port d'exécution

Le port `ToolAdapter` (`core/ports.py`) **est** le `ToolBackend` du plan : pas de second port. Un outil déclare
`backend: rest | mcp` (et `mcp_tool` pour MCP) ; la gateway choisit l'adaptateur par connecteur et backend, et
audite le backend de chaque lecture. Le client (`infra/mcp`, HTTP streamable seul) reçoit son jeton par le port
`AccessTokens` de `core/oauth.py` : après un 401, un rafraîchissement, puis `reauth_required`. Aucun autre réessai
(un 429 remonte tel quel).

**Écriture par MCP, fermée** : un outil `backend: mcp` qui n'est pas `read` est refusé au chargement du catalogue,
sauf s'il figure dans la table `MCP_WRITES` (`core/catalog.py`, figée par test) avec exactement le même outil MCP et
les mêmes paramètres, en `write_registry`, `irreversible`, `lookup_then_create` et portée `create`. Une seule entrée :
`gitlab.create_project` → `save_project`. `save_project` sait aussi **modifier** un projet : aucun paramètre désignant
un projet existant n'est déclaré, et l'adaptateur construit ses arguments un à un.

## Création de projet GitLab : ce qui remplace le contrôle « Owner »

Le jeton `mcp` est refusé par l'API REST (essai du 2026-12-05, `docs/spikes/gitlab-mcp.md`) : le niveau d'accès du
compte sur le groupe parent ne peut plus être vérifié. **Décision du propriétaire** (choix « B » : lectures et
création ensemble) : ce contrôle est remplacé par quatre verrous.

1. Parent limité à la liste fermée de `catalog/referentiels/gitlab-groups.yaml` : refus avant tout appel (portée
   de la gateway, puis adaptateur).
2. `get_group(parent)` doit rendre le même identifiant et le `full_path` attendu.
3. Approbation du plan : l'outil est `irreversible` (règle R8 : demandeur `team_admin` ou `org_admin`, validation du
   plan puis approbation administrateur) ; le moteur seul l'appelle.
4. Droits GitLab du compte connecté (compte de service conseillé).

S'y ajoutent : `namespace_id` toujours envoyé (sans lui GitLab crée dans l'espace personnel) ; lecture avant
création ; un projet existant hors du registre du projet Foreman est refusé (`foreign_resource`).

**Risque accepté** : Foreman peut créer un projet dans un groupe du référentiel où le compte n'est pas Owner, si son
rôle GitLab le permet. Le référentiel devient une pièce de sécurité : toute modification se relit comme du code.
Le référentiel n'est pas cloisonné par équipe : toute équipe peut créer dans tout groupe listé.

## Conséquences

- Le test `test_no_mcp_outside_the_gateway` est à adapter : `mcp` autorisé sous `infra/mcp` seulement.
- Toute sortie MCP est projetée sur le schéma `output:` du YAML (champs hors liste écartés).
- Socle OAuth2 commun, à partir de `docs/plans/oauth-gitlab.md`.
- **Cloudflare** : utiliser `?codemode=false` (un outil par opération d'API), pas `execute`, que la gateway ne
  saurait pas classer
  (https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/).

## Non validé

Vérifiés par l'essai GitLab : découverte, enregistrement, scope `mcp`, rafraîchissement, schémas d'entrée des outils,
formes de `get_user`, `get_group`, `list_groups`, `list_projects`. **Non capturées** : les réponses de `save_project`,
`get_project`, `get_repository_file`, `list_branches`, `list_pipelines`, `list_merge_requests` et
`list_work_items`. OVHcloud et Cloudflare : aucun serveur appelé.

## Décisions du propriétaire (2026-12-04, amendées le 2026-12-05)

- **Un seul jeton par intégration** : plus de paire lecture et écriture. Remplace le D2 de `oauth-gitlab.md`
  et confirme le D2 de `mcp-integrations.md`.
- Connexion OAuth2 par organisation.
- GitLab : lectures et création de projet par MCP ; les groupes se créent et se suppriment à la main.

**Risque accepté** : le jeton utilisé en lecture peut aussi écrire. Atténuations obligatoires : les outils
d'écriture ne sont jamais présentés au modèle, seul le moteur les appelle après approbation, outils déclarés
en YAML, table `MCP_WRITES` fermée, parent pris dans le référentiel.

`docs/plans/mcp-integrations.md` reste la base ; l'ADR 0006 change son hypothèse sur la boucle.
