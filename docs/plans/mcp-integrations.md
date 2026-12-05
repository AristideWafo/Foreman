# Plan : outils d'intégration via MCP (client MCP derrière la gateway)

Revue CEO du 2026-11-05 (mode : expansion sélective). Décisions marquées **[délégué]** : prises par l'agent
sur délégation explicite du propriétaire (« prends les décisions »), réversibles par lui.

## Objectif et critère de fin

Les outils des intégrations (GitLab, puis DNS, Vercel, etc., **sauf serveur**) sont fournis par des serveurs MCP,
appelés par **notre** gateway. Critère de fin observable : le scénario S13 (lecture GitLab) et un scénario
d'écriture approuvée passent en CI avec un faux serveur MCP nommé, et sur env-perso une lecture réelle GitLab
passe par MCP, avec zéro jeton dans les logs (`grep -c glpat` = 0).

## Décisions

| # | Décision | Raison |
| --- | --- | --- |
| D1 | **Foreman = client MCP, la gateway reste le seul chemin.** Pas de `mcp_servers` d'Anthropic. | Le jeton ne part pas chez Anthropic ; masquage, audit et budgets s'appliquent. |
| D2 | **Un seul jeton par intégration** (fin de la paire lecture/écriture). **[délégué]** | Demande du propriétaire. Coût : voir risque R1. |
| D3 | **Les outils exposés au modèle viennent du YAML, jamais de `tools/list`.** Descriptions, classe, réversibilité, portée écrites par nous. **[délégué]** | `tools/list` est contrôlé par le serveur : injection de prompt via les descriptions. |
| D4 | **Les outils d'écriture ne sont jamais présentés au modèle.** Seul le moteur d'exécution les appelle, après approbation du hash du plan. **[délégué]** | Compense D2 : un seul jeton `api`, mais le modèle ne peut pas écrire. |
| D5 | **`backend: mcp \| rest` déclaré par outil dans le YAML**, deux implémentations du même port `ToolBackend`. **[délégué]** | Un serveur MCP GitLab peut ne pas offrir `create_group` : on ne force pas. Ce n'est pas une couche de compatibilité. |
| D6 | **Hôtes MCP sur liste blanche, sous-processus stdio épinglé par digest, jeton passé par l'environnement du processus, jamais en argument.** **[délégué]** | SSRF et chaîne d'approvisionnement. |
| D7 | `propose_plan` et `ask_user` restent des outils de contrôle locaux, hors MCP. | Ce ne sont pas des intégrations. |
| D8 | Intégration serveur (SSH, Ansible) exclue. | Demande du propriétaire. |

Précision : côté API Anthropic, le modèle renvoie toujours un `tool_use`. MCP remplace la **définition et
l'exécution** des outils (le dict `TOOLS` et les adaptateurs maison), pas le mécanisme côté modèle.

## Extensions (expansion sélective)

- **Accepté** : détection de dérive de `tools/list` (alerte si le serveur ajoute ou change un outil non listé au YAML). Petit, utile à la sécurité.
- **Reporté (TODOS)** : serveur MCP lecture seule pour IDE (`surfaces/mcp`, ADR 0003 règle 3) ; rappel d'expiration des jetons.
- **Écarté** : ressources et prompts MCP.

## Architecture

```
 Modèle (Anthropic)            Foreman
 ┌──────────┐  tool_use   ┌──────────────────────────────────────────────┐
 │  Claude  │────────────▶│ TurnService                                   │
 └──────────┘◀────────────│   │ outils = YAML (classe read seulement)     │
      ▲ tool_result       │   ▼                                           │
      │ (non fiable)      │ ToolGateway (matrice R1-R10, budget, audit,   │
      │                   │   mask_for_model, aliasing)                   │
      │                   │   │ port core: ToolBackend                    │
      │                   │   ├──────────────┬────────────────┐           │
      │                   │   ▼              ▼                ▼           │
      │                   │ infra/mcp     integrations/    (futur)        │
      │                   │ (client)      gitlab/adapter                  │
      │                   │   │ stdio|http  (rest)                        │
      │                   └───┼──────────────────────────────────────────┘
      │                       ▼
      │               serveur MCP (GitLab, Vercel, DNS...)  ◀── jeton (env), hôte en liste blanche
      │                       │
      └───────────────────────┘ résultat borné, masqué
 Écritures : plan ─▶ approbation (hash) ─▶ ExecutionEngine ─▶ ToolGateway ─▶ backend
```

Couches : `core` définit `ToolBackend` ; `infra/mcp` l'implémente ; `bootstrap` compose. `core` n'importe jamais
`infra`. L'ADR 0003 est réécrit (le test `test_no_mcp_outside_the_gateway` est remplacé par : `mcp` n'est
importé que sous `infra/mcp`, et `mcp_servers` reste interdit partout).

## Risques

- **R1 (élevé, accepté par le propriétaire)** : un jeton unique `api` couvre aussi les lectures. Un serveur MCP
  compromis, ou une faille de la gateway, ouvre l'écriture. Atténuations : D4, D3, D6, rôle Owner vérifié à chaque
  création, jeton à expiration courte. Le moindre privilège (deux jetons) reste possible à rétablir plus tard.
- **R2** : serveurs MCP tiers non vérifiés. Je n'ai pas vérifié lesquels existent pour GitLab, DNS ou Vercel, ni
  les outils qu'ils offrent. Premier travail : un inventaire sourcé (ticket de tête).
- **R3** : `AGENTS.md` interdit la couche de compatibilité ; D5 reste conforme si chaque outil a un seul backend.

## Registre des erreurs et récupération

| Chemin | Défaillance | Classe | Récupéré ? | L'utilisateur voit |
| --- | --- | --- | --- | --- |
| Appel MCP | délai dépassé | `McpTimeout` | Oui, 1 nouvel essai puis échec | « Service indisponible » |
| Appel MCP | JSON-RPC mal formé | `McpProtocolError` | Oui, échec propre | Erreur générique, détail en log |
| Appel MCP | processus stdio mort | `McpServerCrashed` | Oui, redémarrage borné | « Service indisponible » |
| Appel MCP | 401 ou 403 | `McpAuthRejected` | Oui | Carte « Droit manquant » + Relancer |
| Appel MCP | 429 | `McpRateLimited` | Oui, attente bornée | Transparent, puis échec |
| Appel MCP | résultat trop gros | `McpResultTooLarge` | Oui, coupe à la limite | Résultat tronqué signalé |
| Démarrage | outil hors YAML | `McpToolNotAllowlisted` | Oui, refus | Rien (outil invisible), alerte de dérive |
| Appel MCP | hôte hors liste blanche | `McpHostDenied` | Oui, refus | Erreur générique |

Aucune ligne « non récupérée, non testée, silencieuse » : pas de lacune critique si les tests ci-dessous existent.

## Tests (1 à 3 par fonctionnalité, selon `CLAUDE.md`)

1. **Sécurité** : un outil d'écriture n'est jamais dans la liste envoyée au modèle ; un outil absent du YAML est refusé ; le jeton n'apparaît ni dans les logs ni dans les événements.
2. **Contrats et couches** : import-linter (`mcp` seulement sous `infra/mcp`) ; schéma YAML du connecteur figé.
3. **Scénario nominal** : S13 sur un faux serveur MCP (classe nommée) puis écriture approuvée de bout en bout.

## Plan de déploiement

Pas d'utilisateurs réels aujourd'hui : bascule directe sur env-perso après CI verte. Retour arrière : `git revert`
du merge, ou `backend: rest` sur l'outil concerné. Migration des jetons stockés (`read`/`write` vers `token`)
et des sondes. Vérification après déploiement : une lecture réelle, `grep -c glpat` = 0 dans les logs.

## Tâches

- [ ] **T1 (P0, humain ~2 j / CC ~1 h)** — Inventaire sourcé des serveurs MCP (GitLab, DNS, Vercel) : transport, auth, outils, licence. Surfacé par : risque R2.
- [ ] **T2 (P0, ~1 j / ~30 min)** — Réécrire l'ADR 0003 et le test de structure ; relecture du propriétaire. Surfacé par : D1.
- [ ] **T3 (P1, ~1 j / ~1 h)** — Port `ToolBackend` dans `core` et champ `backend: mcp | rest` (+ bloc `mcp:` du connecteur). Les outils viennent déjà du YAML (`integrations/gitlab/tools/*.yaml`) : rien à générer. Surfacé par : D5, revue d'ingénierie 2.
- [ ] **T4 (P1, ~3 j / ~2 h)** — `infra/mcp` : client stdio et HTTP, délais, taille, liste blanche d'hôtes, jeton par l'environnement. Surfacé par : D6, registre des erreurs.
- [ ] **T5 (P1, ~2 j / ~1 h)** — Jeton unique : migration du magasin, sondes, carte « Droit manquant ». Surfacé par : D2.
- [ ] **T6 (P1, ~2 j / ~1 h)** — Migration des 8 outils GitLab de lecture vers MCP, S13 en CI. Surfacé par : critère de fin.
- [ ] **T7 (P2, ~1 j / ~30 min)** — Détection de dérive de `tools/list`. Surfacé par : extension acceptée.
- [ ] **T8 (P0, ~2 j par intégration / ~1 h)** — Lectures Vercel et DNS via MCP, plus `created_at` et la stack côté GitLab : c'est le critère de valeur du propriétaire (inventaire en langage naturel). Surfacé par : office-hours finale. Passe avant T6.

## Hors périmètre

Intégration serveur (SSH, Ansible) ; serveur MCP pour IDE (reporté) ; ressources et prompts MCP ; `mcp_servers`
d'Anthropic ; rétablir deux jetons.

## Revue d'ingénierie (2026-11-05, toutes les décisions **[délégué]**)

Périmètre : pas de réduction (6 modules touchés, 1 nouveau module `infra/mcp`). Dépendance ajoutée : le SDK
`mcp`, version épinglée, couverte par le job Audit existant.

| # | Constat | Confiance | Preuve | Décision |
| --- | --- | --- | --- | --- |
| 1 | **[P1]** Les protections de l'adaptateur REST n'ont aucun équivalent dans le chemin MCP : liste blanche de champs (`_pick`), refus de `.env` et clés (`_forbidden`, adapter.py:163), lecture bornée à 480 caractères (`_read_file`), rôle Owner contrôlé à chaque création (`_owner_check`, adapter.py:232). Un serveur MCP renvoie des charges complètes. | 9/10 | `RealGitLab` : `_pick`, `_forbidden`, `_owner_check`, `_read_file` | La gateway projette toute sortie MCP sur le schéma `output:` du YAML (champs hors liste écartés), borne les chaînes, et applique des règles `deny_params` déclarées en YAML (chemins interdits). Le contrôle Owner reste un préalable REST : les écritures GitLab restent en `backend: rest`. |
| 2 | **[P2]** Le plan surestime T3 : les outils sont déjà définis en YAML (classe, schéma d'entrée `additionalProperties: false`, `redact`, `timeout_s`), et la gateway refuse déjà toute écriture en chat (`pipeline.py` `_authorize_read` : `tool.tool_class != "read"` → `policy_denied`). D3 et D4 existent donc déjà. | 9/10 | `list_projects.yaml`, `pipeline.py:~340` | T3 réduit à `ToolBackend` + champ `backend`. D3 et D4 deviennent des tests de non-régression, pas du code. |
| 3 | **[P1]** Jeton unique : les sondes (`jeton_ecriture_valide`, `token: write`) et `tools_enabled_when` raisonnent par jeton `read`/`write`, et `PermissionCardData` porte un champ `token`. | 8/10 | `connector.yaml` GitLab, `core/events.py` | `tokens:` passe à une entrée unique `main` (portée `api`) ; `tools_enabled_when` devient une liste de capacités ; migration du secret `write` vers `main` et suppression de `read` ; la carte « Droit manquant » affiche la portée. Test de régression obligatoire. |
| 4 | **[P1]** Le processus stdio vit dans la boucle asynchrone : un appel bloquant ou un processus mort bloque tous les tours (règle AGENTS.md). | 8/10 | AGENTS.md « appels bloquants » | Sous-processus asynchrone (`asyncio`), un par connecteur, démarrage paresseux, limite de concurrence, `timeout_s` du YAML, redémarrage borné (2 par minute) puis disjoncteur → `CallFailed` opaque. |
| 5 | **[P2]** L'intérêt de MCP est nul pour GitLab, déjà couvert en REST et testé ; il est réel pour les **nouvelles** intégrations (DNS, Vercel). Le plan migre pourtant d'abord GitLab (T6), alors qu'aucun serveur MCP GitLab n'est vérifié. | 8/10 | T1 non fait | T6 devient conditionnel : un outil GitLab ne passe en `mcp` que si un serveur épinglé passe le test de parité sur les 8 outils de lecture. Sinon il reste en `rest`. Le premier gain réel est T8 (nouvelle intégration). |
| 6 | **[P2]** Observabilité : l'audit de lecture (`_read_entry`) ne dit pas quel backend ni quelle version de serveur a répondu. | 7/10 | `pipeline.py` `_read_entry` | Ajouter `backend` et version de serveur à l'entrée d'audit ; alerte de dérive de `tools/list` (T7) ; un journal structuré par appel (tool, backend, durée, code). |

### Diagramme de couverture

```
CHEMINS DE CODE                                         FLUX UTILISATEUR
[+] core/ports : ToolBackend                            [+] Lecture GitLab via MCP (S13)
  ├── [À FAIRE ★★★] outil absent du YAML → refus          ├── [À FAIRE ★★★] nominal, faux serveur nommé
  └── [À FAIRE ★★ ] outil d'écriture jamais listé         ├── [À FAIRE ★★★] 401 → carte « Droit manquant »
[+] infra/mcp (client)                                    └── [À FAIRE ★★ ] délai → « Service indisponible »
  ├── [À FAIRE ★★★] timeout, JSON-RPC mal formé,         [+] Écriture approuvée (hash)
  │                  processus mort, résultat trop gros     ├── [À FAIRE ★★★] bout en bout, Owner vérifié
  ├── [À FAIRE ★★★] hôte hors liste blanche (SSRF)        └── [À FAIRE ★★ ] jeton absent des logs/événements
  └── [À FAIRE ★★ ] jeton jamais en argument ni en log   [+] Migration jeton unique
[+] gateway : projection de sortie                          └── [RÉGRESSION ★★★] sondes + carte avec `main`
  └── [À FAIRE ★★★] champ hors schéma écarté
[+] import-linter : `mcp` seulement sous infra/mcp
COUVERTURE : 0/14 aujourd'hui (nouveau code) | LACUNES : 14 | RÉGRESSION critique : 1 (jeton unique)
```

Tests retenus (règle `CLAUDE.md` : 1 à 3 par fonctionnalité, ordre sécurité, contrats, scénario) : (1) sécurité :
outil hors YAML refusé, écriture jamais listée, jeton absent des logs ; (2) contrats : couches + schéma YAML figé +
projection de sortie ; (3) scénario S13 puis écriture approuvée. Plus la **régression obligatoire** sur les sondes
et la carte avec le jeton unique. Les évaluations du prompt système sont à rejouer si la liste d'outils exposée change.

### Performance

Aucun problème d'accès base (pas de nouvelle requête). Démarrage paresseux du processus stdio (coût à froid
mesuré en T4), connexion HTTP réutilisée, budget de tour inchangé (`MAX_READS_PER_ROUND = 3`, 5 tours).

### Modes de défaillance

| Chemin | Défaillance | Récupéré | Test | Visible | Journalisé |
| --- | --- | --- | --- | --- | --- |
| Appel MCP | délai, processus mort, 429, JSON-RPC invalide | Oui | Oui | Oui (erreur opaque) | Oui |
| Projection de sortie | champ inattendu du serveur | Oui (écarté) | Oui | Non (volontaire) | Oui (compteur) |
| Jeton unique | ancien secret `write` absent | Oui (carte) | Oui (régression) | Oui | Oui |

Aucune ligne « non récupéré, non testé, silencieux » : 0 lacune critique si les tests ci-dessus sont écrits.

### Parallélisation

Voie A : T2, T3, T4 (backend, séquentiel). Voie B : T5 (jeton unique, front et migration) en parallèle de T4. T6
après T4 et T5. T8 par intégration, ensuite. Deux voies au plus, conforme à `CLAUDE.md`.

### Hors périmètre ajouté par la revue

Réécrire les 8 outils en JSON-RPC à la main ; migrer les écritures GitLab vers MCP sans préalable Owner équivalent.

### Ce qui existe déjà (réutilisé)

`ToolGateway` (matrice, audit, `_filtered`, `mask_for_model`), définitions d'outils YAML, `ConnectorProbes`,
`PermissionCardData`, `TokenDeclaration`, budgets de tour, `RealGitLab` (conservé pour les écritures et le préalable Owner).

### Nouvelles tâches issues de la revue

- [ ] **T9 (P1, ~1 j / ~1 h)** — Projection de sortie sur le schéma `output:` et règles `deny_params` dans la gateway. Surfacé par : constat 1. Fichiers : `core/gateway/pipeline.py`, YAML d'outils. Vérification : test « champ hors schéma écarté ».
- [ ] **T10 (P1, ~0,5 j / ~30 min)** — Régression : sondes et carte « Droit manquant » avec le jeton unique. Surfacé par : constat 3. Vérification : test de régression nommé.
- [ ] **T11 (P2, ~0,5 j / ~30 min)** — Audit enrichi (`backend`, version de serveur) et journal structuré par appel. Surfacé par : constat 6.

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
| --- | --- | --- | --- | --- | --- |
| CEO Review | `/plan-ceo-review` | Scope & strategy | 1 | issues_open | 4 proposals, 1 accepted, 2 deferred |
| Outside Review | aucun | Independent 2nd opinion | 0 | skipped (Codex absent, non remplacé) | pas de couverture externe |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | clean | 6 issues, 0 critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | n/a | carte « Droit manquant » touchée, non revue |
| DX Review | `/plan-devex-review` | Developer experience gaps | 0 | n/a | n/a |

- **OUTSIDE COVERAGE:** plan-review, aucune revue externe ni sous-agent natif lancés. Couverture manquante.
- **VERDICT:** ENG CLEARED, prêt à implémenter une fois l'ADR 0003 réécrit et relu par le propriétaire (T2) ; risque R1 (jeton unique) accepté par délégation.

NO UNRESOLVED DECISIONS
