# Plan — Boucle Strands, MCP et OAuth2

**Statut** : proposition. ADR liées : 0005 (MCP et OAuth2), 0006 (boucle Strands).
Base : `mcp-integrations.md` et `oauth-gitlab.md`. Conception tirée de la lecture de `core/turn.py` et de
strands-agents 1.68.0 ; aucun essai exécuté.

## Architecture cible

- Port `AgentLoop` dans `core/ports.py`, implémenté dans `integrations/strands/loop.py`. `core` n'importe pas Strands.
- Le `TurnService` garde la réservation du projet, les événements, les échecs et le traitement du plan et de `ask_user`.
- Un `strands.Agent` neuf par tour, sans session, `callback_handler=None`, outils exécutés en séquence.
- Port `ToolBackend` dans `core` (plan MCP, D5), client MCP dans `infra/mcp`, outils déclarés en YAML.

| Invariant | Mécanisme |
|---|---|
| Gateway, seul chemin | Outils Strands écrits à la main qui appellent `Gateway.read` ; ni `@tool` ni outil MCP brut |
| Écritures | Jamais exécutées par le modèle ; `propose_plan` arrête la boucle (`BeforeToolsEvent.cancel`, `AfterToolsEvent.end_turn`) ; moteur d'exécution inchangé |
| Budgets, 5 rondes | `BeforeModelCallEvent.cancel`, compteur de rondes, délai global |
| Droit manquant, `ask_user` | Arrêt du tour sans rappeler le modèle |
| Masquage, aliasing | Avant l'agent (historique) et dans chaque outil (résultats) ; `restore` avant la gateway |
| Journaux | L'outil ne lève jamais ; journaux `strands` et `mcp` restreints |
| Sorties MCP | Projetées sur le schéma `output:` du YAML, tailles bornées, `deny_params` |

Non garanti : stabilité du comportement interne de Strands entre versions, journaux internes des
bibliothèques, changement de sens d'un outil MCP à schéma constant.

## Lots

| # | Prio | Contenu | Critère de fin |
|---|---|---|---|
| 0 | P0 | ADR 0005 et 0006 relues, tickets | ADR acceptées, tickets créés et vérifiés |
| 1 | P0 | **Filet de tests** du comportement actuel (événements, audit, budgets, droit manquant, `ask_user`, fuites) | Tests verts, tests PostgreSQL verts en CI |
| 2 | P0 | Essais jetables E1 à E5 | Résultats consignés |
| 3 | P0 | `AgentLoop` Strands, ancienne boucle et anciens fournisseurs supprimés, nouveaux tests de frontières | Filet du lot 1 vert sans changer ses assertions |
| 4 | P1 | Essai réel du modèle (tour simple, lecture GitLab) | Résultat dans l'ADR 0006 |
| 5 | P1 | Socle OAuth2 | Tests de sécurité et de rafraîchissement concurrent verts |
| 6 | P1 | `ToolBackend`, `infra/mcp`, détection de dérive ; première lecture réelle (OVH) | Lecture visible dans le chat sur staging |
| 7 | P1 | Lectures GitLab via MCP, si parité avec les outils actuels | S13 vert, scénario réel |
| 8 | P2 | Cloudflare (`?codemode=false`) | Outils DNS déclarés un par un, lecture réelle |
| 9 | P2 | Écran Intégrations (OAuth, MCP) | Test de rendu vert |

Essais : E1 historique et `invoke_async` ; E2 arrêt sans nouvel appel modèle ; E3 annulation d'appel et
nouvelles tentatives ; E4 délai pendant un flux ; E5 contenu journalisé en cas d'erreur ; E6 à E8, avant le
lot 5 : session MCP Cloudflare, OAuth OVH sans navigateur, enregistrement et scopes MCP GitLab.

## Volets

- **Agentique** : prompt, budgets et matrice inchangés ; réponses rejouées à réenregistrer.
- **Back-end** : ports, boucle, `infra/mcp`, OAuth, migration ; gateway complétée (projection de sortie).
- **Front-end** : chat inchangé ; écran Intégrations. `make api-types`.
- **Supprimé** : `Provider.complete`, `StrandsProvider`, `SwitchedProvider`, `AnthropicProvider`,
  `replay_provider`, réglage `llm.provider`.
- **Contrats** : événements inchangés ; OpenAPI modifié par OAuth et peut-être par la route du modèle.
- **Risques** : lot 3 volumineux ; MCP GitLab en bêta ; latence d'une session MCP par appel.

## Décidé (2026-12-04)

- Un seul jeton par intégration (le lot 5 adapte `oauth-gitlab.md` : plus d'emplacements `read` et `write`).
- Si OAuth2 est impraticable sans navigateur : MCP avec jeton d'API, puis API directe en dernier recours.
- Écritures GitLab en API directe tant que le contrôle Owner n'a pas d'équivalent MCP.
- OAuth2 par organisation. Vercel après OVH et GitLab.
- Choix du modèle conservé (route à renommer plus tard) ; `llm record` à revoir avec le nouveau rejeu.
