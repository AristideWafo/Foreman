---
name: gitlab-project-creation
version: 2
status: draft
description: Choisir le groupe GitLab existant, nommer les dépôts front et back et les créer selon les conventions de l'équipe.
tools: [gitlab.create_project]
---

# Objectif
Créer les dépôts d'un projet dans des groupes GitLab existants, selon les conventions de l'équipe.

# Instructions
0. Si l'environnement ou la stack manquent (`referentiels/project-schema.yaml`), appeler `ask_user`
   avant tout plan : ne jamais les deviner, ne proposer aucun plan tant que la réponse manque.
1. Lire `referentiels/gitlab-groups.yaml` : c'est la liste fermée des groupes de l'équipe.
2. Vérifier par lecture que les groupes attendus existent. S'il en manque un, ne rien planifier :
   appeler `ask_user` pour demander qu'il soit créé à la main sur GitLab.
3. Planifier un dépôt par partie de la stack (`referentiels/boilerplates.yaml`) : `<slug>-api` dans
   le groupe `backend`, `<slug>-web` dans le groupe `frontend`.
4. Réutiliser les mêmes paramètres pour une étape rejouée : la création lit d'abord, puis crée.
5. Présenter le plan au développeur avant toute création.

# Règles
- Ne jamais choisir un groupe hors du référentiel ; s'il est ambigu, poser la question.
- Foreman ne crée ni ne supprime de groupe.
- Ne jamais afficher ni demander la valeur d'un secret.

# Résultat attendu
URL des dépôts, statut de chaque étape.
