"""Faux GitLab déterministe : mêmes noms de paramètres et formes de sortie que `RealGitLab`,
création en « lecture puis création », état inspectable par les tests.

Les groupes préexistent (créés à la main) : ceux du référentiel `gitlab-groups`, leur racine et un
groupe `legacy` hors référentiel. Aucun outil n'en crée.
"""

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import ClassVar
from uuid import uuid4

from pydantic import JsonValue

from foreman.core.ports import AdapterError, AdapterResult, ForeignResource, ProbeOutcome

BASE_URL = "https://gitlab.example.org"
ROOT_GROUP_ID = 1000
ROOT_GROUP_PATH = "foreman-demo"
BACKEND_GROUP_ID = 1001
FRONTEND_GROUP_ID = 1002
FOREIGN_GROUP_ID = 1500
FOREIGN_PROJECT_ID = 4500
FIRST_PROJECT_ID = 5000
MARKING = "managed-by=foreman"
DEFAULT_PARENTS: Mapping[int, str] = {
    BACKEND_GROUP_ID: f"{ROOT_GROUP_PATH}/backend",
    FRONTEND_GROUP_ID: f"{ROOT_GROUP_PATH}/frontend",
}


@dataclass(frozen=True, slots=True)
class SimulatedGroup:
    id: int
    parent_id: int | None
    name: str
    full_path: str
    web_url: str


@dataclass(frozen=True, slots=True)
class SimulatedProject:
    id: int
    group_id: int
    name: str
    path: str
    boilerplate: str
    web_url: str
    description: str


def _int(params: Mapping[str, JsonValue], key: str) -> int:
    value = params.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise AdapterError("paramètre invalide")
    return value


def _str(params: Mapping[str, JsonValue], key: str) -> str:
    value = params.get(key)
    if not isinstance(value, str) or not value:
        raise AdapterError("paramètre invalide")
    return value


def _group(group_id: int, parent_id: int | None, full_path: str) -> SimulatedGroup:
    name = full_path.rsplit("/", 1)[-1]
    return SimulatedGroup(group_id, parent_id, name, full_path, f"{BASE_URL}/{full_path}")


def _page(nodes: list[JsonValue]) -> dict[str, JsonValue]:
    return {"nodes": nodes, "pageInfo": {"hasNextPage": False, "endCursor": ""}}


_DATE = "2026-01-01T00:00:00Z"
_COMMIT: dict[str, JsonValue] = {
    "shortId": "a1b2c3d",
    "title": "Initialiser le dépôt",
    "author": "demo",
    "createdAt": _DATE,
}
_JOB: dict[str, JsonValue] = {"id": 7002, "name": "test", "stage": "test", "status": "failed"}
_MR: dict[str, JsonValue] = {
    "iid": 1,
    "title": "Ajouter la page d'accueil",
    "state": "opened",
    "author": "demo",
}
# Lectures sans état : outil -> réponse fixe (liste si c'est une liste).
_CANNED: dict[str, list[JsonValue] | dict[str, JsonValue]] = {
    "gitlab.list_commits": [_COMMIT],
    "gitlab.get_commit": _COMMIT,
    "gitlab.list_tags": [{"name": "v1.0.0", "commitShortId": "a1b2c3d"}],
    "gitlab.list_releases": [{"tagName": "v1.0.0", "name": "1.0.0", "releasedAt": _DATE}],
    "gitlab.list_milestones": [{"iid": 1, "title": "v1", "state": "active"}],
    "gitlab.list_repository_tree": [{"name": "README.md", "type": "blob"}],
    "gitlab.list_project_members": [{"username": "demo", "name": "Démo", "accessLevel": "OWNER"}],
    "gitlab.list_pipeline_schedules": [
        {"id": 1, "description": "Nuit", "ref": "main", "cron": "0 2 * * *", "active": True}
    ],
    "gitlab.get_pipeline": {"id": 9002, "status": "failed", "ref": "feat/demo", "jobs": [_JOB]},
    "gitlab.get_job": {**_JOB, "failureReason": "script_failure"},
    "gitlab.get_merge_request": {**_MR, "sourceBranch": "feat/demo", "targetBranch": "main"},
    "gitlab.get_work_item": {"iid": 1, "title": "Ajouter l'authentification", "state": "opened"},
}


class SimulatedGitLab:
    """Les identifiants de dépôt sont séquentiels (dès 5000 par défaut). Le registre de ressources
    survit aux redémarrages, pas ce faux : un serveur démarre donc à une base aléatoire
    (`bootstrap/adapters.py`) pour ne jamais redonner un identifiant déjà inscrit.

    Un dépôt préexistant NON marqué `managed-by=foreman` (`legacy-api`, dans le groupe backend) est
    semé au départ : « lire puis créer » ne doit jamais adopter ce que Foreman n'a pas créé, le fake
    lève `ForeignResource`.

    La lecture et la création partagent une même section critique (`_lock`) : deux appels
    concurrents pour le même dépôt ne créent qu'une ressource. Le `await sleep(0)` entre les deux
    rend la course réelle si le verrou disparaît.
    """

    def __init__(
        self,
        parents: Mapping[int, str] = DEFAULT_PARENTS,
        *,
        seed_foreign: bool = True,
        first_project_id: int = FIRST_PROJECT_ID,
    ) -> None:
        self.epoch = uuid4().hex[:8]  # état en mémoire : voir `ToolAdapter` (époque d'adaptateur)
        self._parents = dict(parents)
        root = next(iter(self._parents.values()), ROOT_GROUP_PATH).split("/")[0]
        self.groups: dict[int, SimulatedGroup] = {ROOT_GROUP_ID: _group(ROOT_GROUP_ID, None, root)}
        for group_id, full_path in self._parents.items():
            self.groups[group_id] = _group(group_id, ROOT_GROUP_ID, full_path)
        self.projects: dict[int, SimulatedProject] = {}
        if seed_foreign:
            self._seed_foreign(root)
        self._lock = asyncio.Lock()
        self._next_project_id = first_project_id
        # Tickets et merge requests créés : (genre, projet, titre ou branches) -> iid.
        self.items: dict[tuple[str, ...], int] = {}

    def _seed_foreign(self, root: str) -> None:
        """Ressources préexistantes que Foreman n'a PAS créées (sans marquage `managed-by`)."""
        self.groups[FOREIGN_GROUP_ID] = _group(FOREIGN_GROUP_ID, ROOT_GROUP_ID, f"{root}/legacy")
        group_id = next(iter(self._parents), FOREIGN_GROUP_ID)
        self.projects[FOREIGN_PROJECT_ID] = SimulatedProject(
            id=FOREIGN_PROJECT_ID,
            group_id=group_id,
            name="legacy-api",
            path="legacy-api",
            boilerplate="go-api",
            web_url=f"{self.groups[group_id].web_url}/legacy-api",
            description="Dépôt historique",
        )

    async def probe(self, token: str, name: str, call: str) -> ProbeOutcome:
        """Faux : tous les droits déclarés sont présents (et seulement eux), aucun état touché."""
        scopes = frozenset({"mcp"}) if token == "main" else frozenset()  # noqa: S105
        return ProbeOutcome(ok=True, scopes=scopes)

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        # La clé n'est pas stockée : l'idempotence est celle de l'outil (lecture puis création).
        if tool == "gitlab.create_project":
            return await self._create_project(params)
        if tool in ("gitlab.create_issue", "gitlab.create_merge_request"):
            return await self._create_item(tool, params)
        if (canned := _CANNED.get(tool)) is not None:
            self._project(params, "id" if "id" in params else "project_id")
            if isinstance(canned, list):
                return AdapterResult(output=_page(canned), logs=[])
            return AdapterResult(output=dict(canned), logs=[])
        reader = self._READS.get(tool)
        if reader is not None:
            return AdapterResult(output=reader(self, params), logs=[])
        raise AdapterError("outil non fourni par ce connecteur")

    # --- Lectures (chat) : listes courtes et déterministes, sans état modifié ------------------

    def _find_group(self, ref: str) -> SimulatedGroup | None:
        return next((g for g in self.groups.values() if ref in (str(g.id), g.full_path)), None)

    def _project(
        self, params: Mapping[str, JsonValue], key: str = "project_id"
    ) -> SimulatedProject:
        ref = _str(params, key)
        for project in self.projects.values():
            if ref in (str(project.id), self._full_path(project)):
                return project
        raise AdapterError("projet introuvable")

    def _full_path(self, project: SimulatedProject) -> str:
        return f"{self.groups[project.group_id].full_path}/{project.path}"

    def _list_groups(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        parent: int | None = None
        if "group_id" in params:
            found = self._find_group(_str(params, "group_id"))
            if found is None:
                raise AdapterError("groupe introuvable")
            parent = found.id
        search = str(params.get("search", "")).lower()
        return _page(
            [
                {
                    "id": g.id,
                    "name": g.name,
                    "fullPath": g.full_path,
                    "visibility": "private",
                    "webUrl": g.web_url,
                }
                for g in self.groups.values()
                if g.parent_id == parent and search in g.full_path.lower()
            ]
        )

    def _summary(self, project: SimulatedProject) -> dict[str, JsonValue]:
        return {
            "id": project.id,
            "name": project.name,
            "fullPath": self._full_path(project),
            "visibility": "private",
            "webUrl": project.web_url,
            "archived": False,
        }

    def _list_projects(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        group = self._find_group(_str(params, "group_id"))
        search = str(params.get("search", "")).lower()
        return _page(
            [
                self._summary(p)
                for p in self.projects.values()
                if group is not None
                and self._full_path(p).startswith(f"{group.full_path}/")
                and search in p.name.lower()
            ]
        )

    def _get_project(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        return {**self._summary(self._project(params)), "defaultBranch": "main"}

    def _list_branches(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        self._project(params, "id")
        search = str(params.get("search", "")).lower()
        branches = [("main", True, True, "a1b2c3d"), ("feat/demo", False, False, "d4e5f6a")]
        return {
            "nodes": [
                {"name": n, "default": d, "protected": pr, "commitShortId": c}
                for n, d, pr, c in branches
                if search in n
            ]
        }

    def _list_pipelines(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        project = self._project(params, "id")
        rows = [(9001, "success", "main"), (9002, "failed", "feat/demo")]
        return {
            "nodes": [
                {
                    "id": i,
                    "status": st,
                    "ref": ref,
                    "webUrl": f"{project.web_url}/-/pipelines/{i}",
                    "createdAt": "2026-01-01T00:00:00Z",
                }
                for i, st, ref in rows
                if params.get("ref", ref) == ref and params.get("status", st) == st
            ]
        }

    def _list_issues(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        project = self._project(params)
        state, search = params["state"], str(params.get("search", "")).lower()
        rows = [(1, "Ajouter l'authentification", "opened"), (2, "Corriger le logo", "closed")]
        return _page(
            [
                {
                    "iid": i,
                    "title": t,
                    "state": st,
                    "webUrl": f"{project.web_url}/-/issues/{i}",
                    "updatedAt": "2026-01-01T00:00:00Z",
                }
                for i, t, st in rows
                if state in ("all", st) and search in t.lower()
            ]
        )

    def _list_merge_requests(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        project = self._project(params)
        state, search = params["state"], str(params.get("search", "")).lower()
        rows = [
            (1, "Ajouter la page d'accueil", "opened"),
            (2, "Mettre à jour le README", "merged"),
        ]
        return _page(
            [
                {
                    "iid": i,
                    "title": t,
                    "state": st,
                    "sourceBranch": "feat/demo",
                    "targetBranch": "main",
                    "author": "demo",
                    "webUrl": f"{project.web_url}/-/merge_requests/{i}",
                }
                for i, t, st in rows
                if state in ("all", st) and search in t.lower()
            ]
        )

    def _read_file(self, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
        project = self._project(params)
        path = _str(params, "file_path")
        if path != "README.md":
            raise AdapterError("fichier introuvable")
        content = f"# {project.name}\n\n{project.description}\n"
        return {
            "filePath": path,
            "ref": str(params.get("ref", "HEAD")),
            "content": content[:480],
            "truncated": len(content) > 480,
        }

    _READS: ClassVar[
        dict[str, Callable[["SimulatedGitLab", Mapping[str, JsonValue]], dict[str, JsonValue]]]
    ] = {
        "gitlab.list_groups": _list_groups,
        "gitlab.list_projects": _list_projects,
        "gitlab.get_project": _get_project,
        "gitlab.list_branches": _list_branches,
        "gitlab.list_pipelines": _list_pipelines,
        "gitlab.list_issues": _list_issues,
        "gitlab.list_merge_requests": _list_merge_requests,
        "gitlab.read_file": _read_file,
    }

    # --- Création ------------------------------------------------------------------------------

    async def _create_project(self, params: Mapping[str, JsonValue]) -> AdapterResult:
        group_id, name, path = (
            _int(params, "parent_group_id"),
            _str(params, "name"),
            _str(params, "path"),
        )
        boilerplate = _str(params, "boilerplate")
        async with self._lock:
            if group_id not in self._parents:
                raise AdapterError("groupe parent absent du référentiel gitlab-groups")
            group = self.groups[group_id]
            existing = next(
                (p for p in self.projects.values() if p.group_id == group_id and p.path == path),
                None,
            )
            await asyncio.sleep(0)  # point de suspension : la course serait réelle sans verrou
            if existing is not None:
                if MARKING not in existing.description:
                    raise ForeignResource("dépôt existant non géré par Foreman")
                return self._project_result(existing, created=False)
            project = SimulatedProject(
                id=self._next_project_id,
                group_id=group_id,
                name=name,
                path=path,
                boilerplate=boilerplate,
                web_url=f"{group.web_url}/{path}",
                description=f"Dépôt créé par Foreman ({MARKING})",
            )
            self._next_project_id += 1
            self.projects[project.id] = project
            return self._project_result(project, created=True)

    @staticmethod
    def _project_result(project: SimulatedProject, *, created: bool) -> AdapterResult:
        verb = "créé" if created else "déjà présent"
        return AdapterResult(
            output={"project_id": project.id, "web_url": project.web_url},
            logs=[f"dépôt {project.path} {verb} (boilerplate {project.boilerplate})"],
            created=created,
        )

    async def _create_item(self, tool: str, params: Mapping[str, JsonValue]) -> AdapterResult:
        """Ticket ou merge request : « lire puis créer », projet d'un groupe du référentiel."""
        path, title = _str(params, "project_path"), _str(params, "title")
        project = next(
            (
                p
                for p in self.projects.values()
                if self._full_path(p).lower() == path.lower() and p.group_id in self._parents
            ),
            None,
        )
        if project is None:
            raise AdapterError("projet hors des groupes du référentiel gitlab-groups")
        full = self._full_path(project)
        if tool == "gitlab.create_issue":
            key: tuple[str, ...] = ("issue", full, title)
            mark, url = "#", "issues"
        else:
            key = ("mr", full, _str(params, "source_branch"), _str(params, "target_branch"))
            mark, url = "!", "merge_requests"
        async with self._lock:
            await asyncio.sleep(0)  # point de suspension : la course serait réelle sans verrou
            created = key not in self.items
            if created:
                self.items[key] = 1 + sum(1 for k in self.items if k[:2] == key[:2])
            iid = self.items[key]
        return AdapterResult(
            output={
                "iid": iid,
                "ref": f"{full}{mark}{iid}",
                "web_url": f"{project.web_url}/-/{url}/{iid}",
            },
            logs=[f"{url} {mark}{iid} {'créé' if created else 'déjà présent'}"],
            created=created,
        )
