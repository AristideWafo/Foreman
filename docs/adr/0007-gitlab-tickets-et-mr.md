# ADR 0007 — Tickets et merge requests GitLab : écritures R8, création seule

**Statut** : décidé par le propriétaire le 2026-12-05.

## Contexte

Foreman doit créer des tickets et ouvrir des merge requests dans les projets des groupes du référentiel
`gitlab-groups`, y compris des projets qu'il n'a pas créés. La règle R9 (`write_foreign`,
`adoption_approved_by_admin`) est déclarée mais non implémentée.

## Décision

- Option A : ces créations sont des `write_registry` irréversibles, donc la règle R8 (`team_admin` ou
  `org_admin`, niveau 2 minimum, plan validé et approbation administrateur). R9 reste fermée ; la matrice ne change pas.
- Deux écritures MCP ajoutées à la liste fermée `MCP_WRITES` : `save_work_item` et `save_merge_request`, en
  **création seule** : aucun `iid` n'est jamais envoyé, donc rien n'est modifié, fermé ni fusionné.
- Le projet est désigné par son chemin, sous un groupe du référentiel (prédicat `project_path`, vérifié par la
  gateway puis par l'adaptateur).
- Texte libre refusé s'il peut déclencher une action rapide (ligne commençant par « / », après NFKC, espaces et
  caractères invisibles), s'il contient des caractères bidi ou de contrôle, ou un secret.
- Lecture avant création (titre exact pour un ticket ; branches source et cible pour une MR ouverte) ; une
  ressource trouvée mais absente du registre est refusée (`foreign_resource`).
- Marquage `managed-by=foreman` en dernière ligne de la description.

## Conséquences

- Ouvrir une merge request déclenche la CI du projet cible : la carte de plan le dit.
- Les formes de réponse de `save_*` ne sont pas observées : l'adaptateur relit par la liste ; essai réel (#399) à faire.
- Hors périmètre : fusionner, commenter, modifier, fermer, pousser des commits.
