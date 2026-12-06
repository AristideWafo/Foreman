# Proposition : texte de la compétence `gitlab-tickets-et-mr`

À relire par le propriétaire, qui écrit `SKILL.md` (les agents ne le créent pas).

```markdown
---
name: gitlab-tickets-et-mr
version: 1
status: draft
description: Créer un ticket ou ouvrir une merge request dans un projet GitLab des groupes de l'équipe.
tools: [gitlab.create_issue, gitlab.create_merge_request]
---

# Objectif
Créer un ticket ou ouvrir une merge request dans un projet d'un groupe du référentiel.

# Instructions
1. Lire `referentiels/gitlab-groups.yaml` : seuls les projets sous ces groupes sont permis.
2. Vérifier par lecture que le projet existe ; pour une merge request, que les deux branches existent.
3. Pour un ticket : titre court, description facultative. Pour une merge request : branches source et cible.
4. Présenter le plan avec le texte exact (titre, description) avant toute création.
5. Rappeler qu'ouvrir une merge request déclenche la CI du projet cible.

# Règles
- Jamais de ligne commençant par « / » dans un texte : GitLab l'exécuterait comme action rapide.
- Ne jamais fusionner, fermer, commenter ni modifier : Foreman crée seulement.
- Ne jamais afficher ni demander la valeur d'un secret.

# Résultat attendu
Référence et URL du ticket ou de la merge request.
```
