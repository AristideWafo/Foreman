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
audite le backend de chaque lecture. Le catalogue refuse un outil MCP d'une autre classe que `read`.

Le client (`infra/mcp`, HTTP streamable seul) reçoit son jeton par le port `AccessTokens` (`core/ports.py`).
**Raccordement restant** : fusionner ce port avec `core/oauth.py` des lots OAuth, traduire `OAuthError` en
`PermissionMissing` ou `AdapterError`, et construire les adaptateurs `mcp_adapters` dans `bootstrap/adapters.py`.
D'ici là, un outil `backend: mcp` au catalogue fait échouer le démarrage.

## Conséquences

- Le test `test_no_mcp_outside_the_gateway` est à adapter : `mcp` autorisé sous `infra/mcp` seulement.
- Toute sortie MCP est projetée sur le schéma `output:` du YAML (champs hors liste écartés).
- Socle OAuth2 commun, à partir de `docs/plans/oauth-gitlab.md`.
- **Cloudflare** : utiliser `?codemode=false` (un outil par opération d'API), pas `execute`, que la gateway ne
  saurait pas classer
  (https://developers.cloudflare.com/agents/model-context-protocol/cloudflare/servers-for-cloudflare/).

## Non validé

Aucun serveur MCP n'a été appelé. Scopes, noms d'outils et rafraîchissement sans navigateur restent à vérifier
pour GitLab, OVHcloud et Cloudflare.

## Décisions du propriétaire (2026-12-04)

- **Un seul jeton par intégration** : plus de paire lecture et écriture. Remplace le D2 de `oauth-gitlab.md`
  et confirme le D2 de `mcp-integrations.md`.
- Connexion OAuth2 par organisation.
- Écritures GitLab en API directe tant que MCP ne permet pas de vérifier le rôle Owner.

**Risque accepté** : le jeton utilisé en lecture peut aussi écrire. Atténuations obligatoires : les outils
d'écriture ne sont jamais présentés au modèle, seul le moteur les appelle après approbation, outils déclarés
en YAML, vérification du rôle Owner à chaque création.

`docs/plans/mcp-integrations.md` reste la base ; l'ADR 0006 change son hypothèse sur la boucle.
