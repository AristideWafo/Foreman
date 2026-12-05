"""Périmètre d'un appel : où l'outil a le droit d'agir.

- création : le parent est une racine déclarée par un référentiel, rien d'autre. GitLab : la liste
  FERMÉE de `referentiels/gitlab-groups.yaml` ;
- mise à jour : la cible est une ressource du registre du projet (de la même famille que l'outil) ;
- lecture : pas de contrainte de registre.

Fermé par défaut : un couple (connecteur, paramètre parent) absent de `PARENTS` est refusé. Un
nouvel outil de création doit donc déclarer ici d'où vient son parent.
"""

import re
from collections.abc import Callable, Mapping
from typing import Final
from uuid import UUID

from pydantic import JsonValue

from foreman.core.catalog import Catalog, ToolDefinition
from foreman.core.store import ResourceRegistry


def _environment_roots(catalog: Catalog) -> frozenset[str]:
    ref = catalog.referentiels.get("environments")
    environments = ref.data.get("environments") if ref is not None else None
    return frozenset(environments) if isinstance(environments, dict) else frozenset()


def gitlab_parents(catalog: Catalog) -> Mapping[int, str]:
    """Groupes parents permis (`gitlab-groups`) : identifiant -> chemin complet attendu. Une
    entrée mal formée est ignorée : fermé par défaut."""
    ref = catalog.referentiels.get("gitlab-groups")
    groups = ref.data.get("groups") if ref is not None else None
    found: dict[int, str] = {}
    for entry in groups if isinstance(groups, list) else []:
        if not isinstance(entry, dict):
            continue
        group_id, full_path = entry.get("id"), entry.get("full_path")
        if type(group_id) is int and group_id > 0 and isinstance(full_path, str) and full_path:
            found[group_id] = full_path
    return found


_PROJECT_PATH: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*(/[A-Za-z0-9][A-Za-z0-9_.-]*)+")


def _in_gitlab_group_id(catalog: Catalog, parent: str) -> bool:
    return parent in {str(group_id) for group_id in gitlab_parents(catalog)}


def _under_gitlab_group(catalog: Catalog, path: str) -> bool:
    """Projet existant situé sous un groupe du référentiel, sous-groupes inclus. Le `/` final
    écarte un voisin (`groupe/backend-evil`). L'adaptateur vérifie que ce chemin est bien celui
    du projet visé."""
    if not _PROJECT_PATH.fullmatch(path) or ".." in path or path.lower().endswith(".git"):
        return False
    lowered = path.lower()
    return any(lowered.startswith(f"{root.lower()}/") for root in gitlab_parents(catalog).values())


def _environment(catalog: Catalog, parent: str) -> bool:
    return parent in _environment_roots(catalog)


# (connecteur, paramètre parent) -> les seuls parents permis, lus dans un référentiel.
PARENTS: Final[Mapping[tuple[str, str], Callable[[Catalog, str], bool]]] = {
    # Les groupes sont créés à la main : seul le référentiel les désigne.
    ("gitlab", "parent_group_id"): _in_gitlab_group_id,
    ("gitlab", "project_path"): _under_gitlab_group,
    ("server", "environment"): _environment,
}


def _identifier(value: JsonValue | None) -> str | None:
    """Forme textuelle d'un identifiant de ressource (entier ou chaîne), sinon `None`."""
    if isinstance(value, bool) or not isinstance(value, int | str):
        return None
    text = str(value)
    return text or None


async def _owned_by_another_project(
    registry: ResourceRegistry,
    project_id: UUID,
    tool: ToolDefinition,
    params: Mapping[str, JsonValue],
) -> bool:
    """Vrai si la ressource à créer (son identifiant est un paramètre) est celle d'un autre projet.

    Un identifiant lu en SORTIE (GitLab) ne peut être contrôlé qu'après l'exécution : la gateway le
    fait alors (`foreign_resource`).
    """
    if tool.registry is None or (
        "{" not in tool.registry.external_id and (tool.registry.external_id not in params)
    ):
        return False
    external_id = _identifier(tool.registry.identify(params))
    if external_id is None:
        return True  # identifiant inutilisable : refusé
    return await registry.exists_elsewhere(
        project_id, tool.connector, tool.registry.resource_type, external_id
    )


async def in_scope(
    *,
    catalog: Catalog,
    registry: ResourceRegistry,
    project_id: UUID,
    tool: ToolDefinition,
    params: Mapping[str, JsonValue],
) -> bool:
    """Vrai si l'appel reste dans le périmètre du projet (registre cloisonné par `project_id`)."""
    scope = tool.effective_scope(params)
    if scope.kind == "read":
        return True
    if scope.kind == "create":
        allowed = PARENTS.get((tool.connector, scope.parent or ""))
        parent = _identifier(params.get(scope.parent or ""))
        if allowed is None or parent is None or not allowed(catalog, parent):
            return False
        return not await _owned_by_another_project(registry, project_id, tool, params)
    if tool.registry is None:
        return False
    # Le projet visé est identifié comme à son enregistrement (gabarit environnement/slug).
    target = _identifier(tool.registry.identify(params)) if scope.target else None
    if target is None:
        return False
    return await registry.contains(project_id, tool.connector, tool.registry.resource_type, target)
