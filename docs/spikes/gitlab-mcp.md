# Essai : serveur MCP de GitLab et enregistrement automatique (lot 0)

Statut : **fait** le 2026-12-05 contre gitlab.com par le propriétaire. Résultats dans `docs/spikes/gitlab-mcp/`.

## Avant

- Sur gitlab.com, autoriser l'accès au serveur MCP sur le groupe principal.
- Arrêter Foreman (le script écoute sur le port 8000, celui de l'adresse de retour réelle).

## Lancer

```bash
uv run --no-project python scripts/essai_gitlab_mcp.py --groupe <ID ou chemin d'un groupe>
```

Le script enregistre une application « Foreman (essai) », ouvre le navigateur, liste les outils, lit son propre
utilisateur et le groupe donné (forme de la réponse seulement), rafraîchit puis révoque le jeton. Il n'écrit rien
dans GitLab. L'application enregistrée peut rester côté GitLab après la révocation.

Il écrit `docs/spikes/gitlab-mcp/{discovery,resultat,tools}.json`, sans jeton ni secret. `tools.json` contient les
noms de champs des réponses : relire avant de committer dans ce dépôt public.

## Résultats : go

| Question | Réponse |
| --- | --- |
| Redirect URI `http://localhost` acceptée ? | Oui, l'URI réelle de Foreman. |
| Client public ou confidentiel ? | Public (`none`, aucun secret), PKCE S256, scope `mcp`. |
| `save_project` : création et modification ? boilerplate ? | Création seulement (aucun champ ne désigne un projet existant). `initialize_with_readme`, `template_name` (modèles intégrés) ; modèles personnalisés : Premium. **Sans `namespace_id`, le projet est créé dans l'espace personnel** : à rendre obligatoire. |
| Niveau d'accès au groupe lisible par MCP ? | Non : `get_group` ne le rend pas. `list_projects` a un filtre `min_access_level` (projets, pas groupe). |
| Rotation du jeton de rafraîchissement ? Durée ? | Rotation à chaque rafraîchissement ; jeton d'accès 7200 s. |

Aussi constaté : REST refusé (403) avec le jeton `mcp` ; révocation 200 ; aucun outil de création ou suppression
de groupe ; **limitation de débit (HTTP 429)** en lisant les groupes en rafale ; sorties en camelCase
(`nodes`, `pageInfo`) ; `project_id` et `group_id` sont des chaînes.
