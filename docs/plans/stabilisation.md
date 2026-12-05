# Plan — Stabilisation et réalignement des ADR

**Statut** : proposition, en attente des décisions du propriétaire. Base : `prod` `af6b12c`. Aucune nouvelle fonctionnalité avant les lots P0 ; MCP et OAuth2 viennent ensuite en priorité.

## État des lieux (sur une copie du dépôt)

- Passent : ruff, format, mypy, import-linter, 619 tests backend, lint, format, typage, 58 tests et build front.
- Sautés : 115 tests backend (PostgreSQL absent). Tests backend lancés sous Python 3.15.2, alors que la CI est en 3.12.
- Non consulté : statut de la CI GitHub.

## Écarts constatés

1. `deploy/Dockerfile` : image `python:3.15-slim` ; la CI teste en 3.12.
2. `AGENTS.md` et `CONTRIBUTING.md` citent `main` ; la branche distante est `prod`.
3. ADR 0001 : `ansible-runner` et `asyncssh` annoncés, absents du code (serveur simulé).
4. ADR 0002 : « Anthropic seul » ; `expects` / `strip_from_results` dits non appliqués, alors qu'ils le sont.
5. ADR 0004 : cite strands-agents 1.65.0, `pyproject.toml` épingle 1.68.0 ; Strands non validé en réel selon l'ADR.
6. ADR 0002 à 0004 : toujours « proposé ».
7. README : promet un rollback (aucune compensation trouvée) et le provisionnement DNS et serveurs (simulés).
8. ROADMAP : OAuth GitLab « en cours » ; plan présent, pas de migration 0009.
9. Dossier local : 38 fichiers non suivis avec « ␣2 » (25 identiques, 13 différents).

## Décisions à prendre

| # | Question | Recommandation |
|---|---|---|
| D1 | Python en production | Image en 3.12, comme la CI ; 3.15 plus tard, dans une PR à part |
| D2 | Branche de référence | Documenter `prod` |
| D3 | ADR 0001 | Amender : exécution SSH différée |
| D4 | Fournisseur LLM | Strands comme couche modèle, après validation réelle |
| D5 | Boucle d'agent Strands | Non (ADR 0004 inchangée sur ce point) |
| D6 | MCP (ADR 0003) | **Demandé par le propriétaire : MCP en priorité**, avec OAuth2. Remplacer l'ADR 0003 (voir ci-dessous) |
| D7 | Rollback annoncé | Retirer la promesse ; compensation avant tout DNS réel |
| D8 | Fichiers « ␣2 » différents | Relecture au cas par cas ; aucune suppression sans accord |

## Lots

| Lot | Priorité | Contenu | Critère de fin |
|---|---|---|---|
| A1 | P0 | Image Python alignée ; règle dependabot pour l'image | CI verte, `python --version` = 3.12 dans l'image |
| A2 | P0 | `prod` dans AGENTS.md et CONTRIBUTING.md | Plus de `main` comme branche de base |
| A3 | P1 | ADR 0002 et 0004 | Statut tranché, affirmations vérifiables dans le code |
| A4 | P1 | ADR 0001, ARCHITECTURE.md, README | Aucune promesse sans code |
| A5 | P0 | ADR 0005 (MCP et OAuth2), remplace l'ADR 0003 | ADR acceptée, test de structure adapté dans le plan |
| B1 | P1 | Essai réel de Strands (tour simple et lecture GitLab), clé requise | Résultat consigné dans l'ADR 0004 |
| B2 | P1 | Défaut `llm.provider` = `strands` (après B1) | CI verte |
| B3 | P1 | Retirer `AnthropicProvider` (après B2) | CI verte, classe supprimée |
| A6 | P2 | ROADMAP à jour (OAuth, #105, #190, #225, migration 0005 à vérifier) | Chaque reste a un état daté |
| C1 | P3 | Découper le bundle front (644 kB) | Build sans avertissement |

**Attention sur B3** : `integrations/anthropic` ne peut pas être supprimé en bloc. Les modèles, les tarifs,
`TOOLS` et les conversions de noms sont utilisés ailleurs, `bootstrap/llm.py` se sert d'`AnthropicProvider`,
et la route `/integrations/anthropic/model` fait partie du contrat d'API. À cadrer avant de commencer.

## Volets

- **Agentique** : fournisseur par défaut (B2, B3) ; ADR 0002 à 0004. Skills, outils, matrice et budgets inchangés.
- **Back-end** : Dockerfile, dependabot, fournisseur LLM, documentation. Pas de migration.
- **Front-end** : inchangé, sauf C1.
- **Ajouté** : recette d'ajout d'outil ; un test à fort signal si B2 en manque. **Modifié** : fichiers cités.
  **Supprimé** : `AnthropicProvider` (B3).
- **Contrats figés** : aucun changement prévu ; à revérifier pour B3.
- **Risques** : CI peut-être déjà rouge ; comportement réel de Strands inconnu ; copies « ␣2 » pouvant
  contenir du travail non repris.

## Critère de fin global

CI verte sur `prod`, image en 3.12, ADR 0001 à 0004 tranchées, README et ROADMAP conformes au code,
Strands validé puis par défaut.

## Avant exécution (CLAUDE.md)

Créer les tickets (priorité, jalon, critère de fin), puis les faire vérifier par un sous-agent Haiku.

## Suite : Strands, MCP, OAuth2

Décisions du 2026-12-04 : Strands pilote la boucle ; OAuth2 relie Foreman aux outils ; MCP et OAuth2 d'abord,
API directe en dernier recours. Voir `refonte-turnservice.md`, ADR 0005 et 0006.
Elles remplacent ici D4, D5, D6 et les lots A3, A5, B1 à B3.
