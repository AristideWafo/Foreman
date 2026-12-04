# Essai : serveur MCP de GitLab et enregistrement automatique (lot 0)

Statut : **à faire** par le propriétaire. Aucun résultat réel à ce jour (le script n'a tourné que contre un faux
serveur local).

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

## À trancher avec les résultats

| Question | Réponse |
| --- | --- |
| Redirect URI `http://localhost` acceptée ? | |
| Client public ou confidentiel ? | |
| `save_project` : création et modification ? boilerplate ? | |
| Niveau d'accès au groupe lisible par MCP ? | |
| Rotation du jeton de rafraîchissement ? Durée ? | |
