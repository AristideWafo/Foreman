# ADR 0006 — Strands Agents pilote la boucle d'agent

**Statut** : proposé (décision du propriétaire du 2026-12-04, conception à relire). Remplace l'ADR 0004.

## Contexte

L'ADR 0004 limitait Strands à la couche modèle. Le propriétaire choisit de refondre le `TurnService` pour que
Strands pilote la boucle.

## Décision

La boucle de tour passe à `strands.Agent`.

## Contraintes non négociables

- Chaque outil donné à Strands passe par la gateway ; aucun outil ne l'appelle de côté.
- Budgets, plafond de 5 tours, approbation de plan, `ask_user`, carte « droit manquant » conservés.
- Les écritures approuvées restent exécutées par le moteur d'exécution (proposition).
- Aucune requête ni exception de Strands journalisée ou renvoyée.
- Pas de couche de compatibilité : l'ancienne boucle est supprimée dans le même chantier.

## Conséquences

- `test_strands_is_only_a_model_layer` est à remplacer par un test des nouvelles frontières.
- Un filet de tests du comportement actuel est nécessaire avant la refonte.
- Le mécanisme détaillé est décrit dans le plan de refonte.

## Réessais du SDK Anthropic

Le client du modèle est construit avec `max_retries=0`, comme Strands avec `retry_strategy=None` : chaque
requête payante passe par le budget du tour. Un 429 ou une erreur transitoire met donc le tour en échec ;
l'utilisateur le relance.

- Aucune bascule vers l'ancienne boucle : elle est supprimée, il n'y a pas de repli.
- Un essai réel (#374) est obligatoire avant la fusion.
