"""`RealGitLab` : lectures et création de projet par le serveur MCP de GitLab, et sondeur.

Les noms et paramètres des outils viennent des schémas réels (`docs/spikes/gitlab-mcp/tools.json`).
Les formes de réponse NON capturées (branches, pipelines, merge requests, work items, fichier,
`get_project`, `save_project`) sont inconnues : les champs sont cherchés sous leurs noms usuels
(camelCase ou snake_case), une réponse méconnaissable est une erreur, jamais une liste vide, et la
gateway écarte tout champ hors `output:`.

Pas d'éventail de requêtes ni de réessai : une lecture = un appel, une création = au plus quatre.
"""

import asyncio
import base64
import binascii
import json
import re
from collections.abc import Iterable, Mapping
from typing import Final

from pydantic import JsonValue

from foreman.core.ports import (
    AdapterDiagnostic,
    AdapterError,
    AdapterResult,
    PermissionMissing,
    ProbeOutcome,
)
from foreman.infra.mcp.client import McpCall, McpConnection

TOKEN_NAME: Final = "main"  # noqa: S105 - nom du jeton, pas une valeur
PAGE_SIZE: Final = 10  # la gateway borne une sortie à 4 Kio
MAX_CONTENT_CHARS: Final = 480  # la gateway coupe toute chaîne à 500 caractères
MAX_FILE_LINES: Final = 100
MAX_TITLE: Final = 80
MAX_LIST_BYTES: Final = 3500  # sous les 4 Kio de la gateway (`MAX_OUTPUT_BYTES`)
MAX_ITEM_TITLE: Final = 100
LOOKUP_SIZE: Final = 100  # projets examinés avant de créer (une seule page)
MARKING: Final = "managed-by=foreman"
MARK_LINE: Final = f"({MARKING})"
# Appelés en plus des `mcp_tool` du catalogue (vérification du parent, sonde).
HELPER_TOOLS: Final = (
    "get_group",
    "get_user",
    "list_groups",
    "list_merge_requests",
    "list_projects",
    "list_work_items",
)
PROBES: Final[Mapping[str, tuple[str, Mapping[str, JsonValue]]]] = {
    "MCP get_user": ("get_user", {"me": True}),
    "MCP list_groups": ("list_groups", {"first": 1}),
}
_PROJECT_PATH: Final = re.compile(r"[a-z0-9][a-z0-9-]{1,60}")
_BOILERPLATES: Final = ("go-api", "vue-web")
_PROJECT_REF: Final = re.compile(r"[a-z0-9][a-z0-9._-]*(?:/[a-z0-9][a-z0-9._-]*)+", re.IGNORECASE)
_BRANCH_REF: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,199}")
_ITEM_WRAPPERS: Final = ("workItem", "work_item", "mergeRequest", "merge_request")
_GID: Final = re.compile(r"gid://gitlab/[A-Za-z:]+/(\d{1,18})")

# Champ de sortie -> noms acceptés dans la réponse (le premier est celui de GitLab MCP observé).
Fields = Mapping[str, tuple[str, ...]]
_GROUP: Final[Fields] = {
    "id": ("id",),
    "name": ("name",),
    "fullPath": ("fullPath", "full_path"),
    "visibility": ("visibility",),
    "webUrl": ("webUrl", "web_url"),
}
_PROJECT: Final[Fields] = {
    **_GROUP,
    "fullPath": ("fullPath", "full_path", "path_with_namespace", "pathWithNamespace"),
    "archived": ("archived",),
}
_DETAIL: Final[Fields] = {**_PROJECT, "defaultBranch": ("defaultBranch", "default_branch")}
_BRANCH: Final[Fields] = {
    "name": ("name",),
    "default": ("default",),
    "protected": ("protected",),
    "commitShortId": ("commitShortId", "commit.shortId", "commit.short_id"),
}
_PIPELINE: Final[Fields] = {
    "id": ("id",),
    "status": ("status",),
    "ref": ("ref",),
    "webUrl": ("webUrl", "web_url"),
    "createdAt": ("createdAt", "created_at"),
}
_MERGE_REQUEST: Final[Fields] = {
    "iid": ("iid",),
    "title": ("title",),
    "state": ("state",),
    "sourceBranch": ("sourceBranch", "source_branch"),
    "targetBranch": ("targetBranch", "target_branch"),
    "author": ("author.username", "author"),
    "webUrl": ("webUrl", "web_url"),
}
_ISSUE: Final[Fields] = {
    "iid": ("iid",),
    "title": ("title",),
    "state": ("state",),
    "webUrl": ("webUrl", "web_url"),
    "updatedAt": ("updatedAt", "updated_at"),
}
_COMMIT: Final[Fields] = {
    "shortId": ("shortId", "short_id"),
    "title": ("title",),
    "author": ("authorName", "author_name", "author.name", "author"),
    "createdAt": ("createdAt", "created_at", "committedDate", "committed_date"),
    "webUrl": ("webUrl", "web_url"),
}
_TAG: Final[Fields] = {
    "name": ("name",),
    "commitShortId": ("commitShortId", "commit.shortId", "commit.short_id"),
}
_RELEASE: Final[Fields] = {
    "tagName": ("tagName", "tag_name"),
    "name": ("name",),
    "releasedAt": ("releasedAt", "released_at"),
}
_MILESTONE: Final[Fields] = {
    "iid": ("iid",),
    "title": ("title",),
    "state": ("state",),
    "dueDate": ("dueDate", "due_date"),
    "webUrl": ("webUrl", "web_url", "webPath"),
}
_ENTRY: Final[Fields] = {"name": ("name",), "type": ("type",)}
_MEMBER: Final[Fields] = {
    "username": ("username", "user.username"),
    "name": ("name", "user.name"),
    "accessLevel": ("accessLevel.stringValue", "accessLevel", "role", "access_level"),
}
_SCHEDULE: Final[Fields] = {
    "id": ("id",),
    "description": ("description",),
    "ref": ("ref",),
    "cron": ("cron",),
    "active": ("active",),
}
_JOB: Final[Fields] = {
    "id": ("id",),
    "name": ("name",),
    "stage": ("stage.name", "stage"),
    "status": ("status",),
    "failureReason": ("failureReason", "failure_reason", "failureMessage"),
    "webUrl": ("webUrl", "web_url", "webPath"),
}
# Listes : outil -> (champs, arguments par défaut).
_CURSOR: Final[Mapping[str, int]] = {"first": PAGE_SIZE}
_PAGED: Final[Mapping[str, int]] = {"page": 1, "per_page": PAGE_SIZE}
_LISTS: Final[Mapping[str, tuple[Fields, Mapping[str, int]]]] = {
    "gitlab.list_groups": (_GROUP, _CURSOR),
    "gitlab.list_projects": (_PROJECT, _CURSOR),
    "gitlab.list_merge_requests": (_MERGE_REQUEST, _CURSOR),
    "gitlab.list_issues": (_ISSUE, _CURSOR),
    "gitlab.list_commits": (_COMMIT, _CURSOR),
    "gitlab.list_tags": (_TAG, _CURSOR),
    "gitlab.list_milestones": (_MILESTONE, _CURSOR),
    "gitlab.list_project_members": (_MEMBER, _CURSOR),
    "gitlab.list_repository_tree": (_ENTRY, {}),  # l'outil distant n'a pas de `first`
    "gitlab.list_branches": (_BRANCH, _PAGED),
    "gitlab.list_pipelines": (_PIPELINE, _PAGED),
    "gitlab.list_releases": (_RELEASE, _PAGED),
    "gitlab.list_pipeline_schedules": (_SCHEDULE, _PAGED),
}
# Détails : outil -> (champs, enveloppe éventuelle de la réponse).
_DETAILS: Final[Mapping[str, tuple[Fields, str]]] = {
    "gitlab.get_project": (_DETAIL, "project"),
    "gitlab.get_commit": (_COMMIT, "commit"),
    "gitlab.get_pipeline": (_PIPELINE, "pipeline"),
    "gitlab.get_job": (_JOB, "job"),
    "gitlab.get_merge_request": (_MERGE_REQUEST, "mergeRequest"),
    "gitlab.get_work_item": (_ISSUE, "workItem"),
}


def gitlab_error(message: str, code: str = "adapter_error") -> AdapterError:
    return AdapterError(f"gitlab : {message}", AdapterDiagnostic(code=code, logs=(message,)))


def _bad_response() -> AdapterError:
    return gitlab_error("réponse non reconnue", "invalid_output")


def _lookup(item: Mapping[str, JsonValue], path: str) -> JsonValue:
    node: JsonValue = dict(item)
    for key in path.split("."):
        node = node.get(key) if isinstance(node, dict) else None
    return node


def _number(value: JsonValue) -> JsonValue:
    """Identifiant rendu en texte (`"12"`, `gid://gitlab/Project/12`) -> entier."""
    if isinstance(value, str):
        if value.isdecimal():
            return int(value)
        if match := _GID.fullmatch(value):
            return int(match.group(1))
    return value


def _shape(item: JsonValue, fields: Fields) -> dict[str, JsonValue]:
    if not isinstance(item, dict):
        raise _bad_response()
    out: dict[str, JsonValue] = {}
    for name, aliases in fields.items():
        value = next((v for a in aliases if (v := _lookup(item, a)) is not None), None)
        if value is None or (name == "author" and not isinstance(value, str)):
            continue
        if name in ("id", "iid"):
            value = _number(value)
        if name in ("title", "description") and isinstance(value, str):
            value = value[:MAX_TITLE]
        out[name] = value
    if not out:
        raise _bad_response()
    return out


def _items(data: JsonValue) -> list[JsonValue]:
    """`nodes` (observé), à défaut `items` ou un tableau nu (outils à pages, non capturés)."""
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("nodes", "items"):
            found = data.get(key)
            if isinstance(found, list):
                return found
    raise _bad_response()


def _listing(data: JsonValue, fields: Fields, limit: int = PAGE_SIZE) -> dict[str, JsonValue]:
    nodes: list[JsonValue] = [_shape(i, fields) for i in _items(data)[:limit]]
    # shortcut: filet de sécurité, les derniers éléments sont écartés (sans le dire) si la page
    # dépasse le budget ; à revoir si le schéma de sortie gagne un indicateur.
    while len(nodes) > 1 and len(json.dumps(nodes)) > MAX_LIST_BYTES:
        nodes.pop()
    output: dict[str, JsonValue] = {"nodes": nodes}
    page = data.get("pageInfo") if isinstance(data, dict) else None
    if isinstance(page, dict):
        output["pageInfo"] = {
            "hasNextPage": page.get("hasNextPage"),
            "endCursor": page.get("endCursor"),
        }
    return output


def _detail(data: JsonValue, tool: str) -> dict[str, JsonValue]:
    fields, wrapper = _DETAILS[tool]
    nested = data.get(wrapper) if isinstance(data, dict) else None
    item = nested or data
    output = _shape(item, fields)
    if tool == "gitlab.get_pipeline" and isinstance(data, dict):
        jobs = data.get("jobs") or (item.get("jobs") if isinstance(item, dict) else None)
        if jobs is not None:
            output["jobs"] = _listing(jobs, _JOB)["nodes"]
    return output


def _file(data: JsonValue, params: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    partial, encoding = False, None
    if isinstance(data, dict):
        partial = bool(data.get("system_instruction"))
        encoding = data.get("encoding")
        data = data.get("content")
    if not isinstance(data, str):
        raise _bad_response()
    text = data
    if encoding == "base64":
        try:
            text = base64.b64decode(data, validate=False).decode("utf-8")
        except (binascii.Error, ValueError):
            raise gitlab_error("fichier binaire") from None
    if "\x00" in text:
        raise gitlab_error("fichier binaire")
    # Pas de masquage ligne à ligne ici : il effacerait le marqueur `BEGIN ... PRIVATE KEY`
    # dont la gateway a besoin pour masquer le corps de la clé. La gateway masque la chaîne.
    return {
        "filePath": params.get("file_path"),
        "ref": params.get("ref", "HEAD"),
        "content": text[:MAX_CONTENT_CHARS],
        "truncated": partial or len(text) > MAX_CONTENT_CHARS or text.count("\n") >= MAX_FILE_LINES,
    }


class RealGitLab:
    """`ToolAdapter` + `ConnectorProber` sur le serveur MCP de GitLab.

    `tools` : outil du catalogue -> outil MCP (`mcp_tool` du YAML). `parents` : liste fermée du
    référentiel `gitlab-groups`, identifiant -> chemin complet attendu.
    """

    def __init__(
        self,
        server: McpConnection,
        tools: Mapping[str, str],
        parents: Mapping[int, str],
    ) -> None:
        self._server = server
        self._tools = dict(tools)
        self._parents = dict(parents)
        self._write_lock = asyncio.Lock()  # « lire puis créer » d'une instance, sans course

    @staticmethod
    def mcp_names(tools: Iterable[str]) -> frozenset[str]:
        """Les seuls outils MCP appelables : ceux du catalogue et les lectures auxiliaires."""
        return frozenset(tools) | frozenset(HELPER_TOOLS)

    async def execute(
        self, tool: str, params: Mapping[str, JsonValue], idempotency_key: str
    ) -> AdapterResult:
        # Lectures sans effet ; création en « lire puis créer » : la clé est inutile.
        name = self._tools.get(tool)
        if name is None:
            raise gitlab_error("outil non fourni par ce connecteur")
        if tool == "gitlab.create_project":
            return await self._create_project(name, params)
        if tool in ("gitlab.create_issue", "gitlab.create_merge_request"):
            return await self._create_item(tool, name, params)
        # Refus AVANT tout appel : un outil sans traitement prévu n'atteint jamais le serveur.
        if tool not in {*_LISTS, *_DETAILS, "gitlab.read_file"}:
            raise gitlab_error("outil non fourni par ce connecteur")
        args = dict(params)
        if tool in _LISTS:
            args = {**_LISTS[tool][1], **args}
        if tool == "gitlab.list_issues":
            args["types"] = ["ISSUE"]
        elif tool == "gitlab.get_pipeline":
            args |= {"include": ["jobs"], "first": PAGE_SIZE}
        elif tool == "gitlab.read_file":
            args.setdefault("ref", "HEAD")
            args["limit"] = MAX_FILE_LINES

        async def read(call: McpCall) -> JsonValue:
            return await call(name, args)

        data = await self._server.run(read)
        if tool == "gitlab.list_repository_tree":
            # Jusqu'à 100 entrées par page distante : on en garde autant que le budget le permet.
            output = _listing(data, _ENTRY, limit=100)
            kept = output["nodes"]
            output["truncated"] = isinstance(kept, list) and len(kept) < len(_items(data))
            return AdapterResult(output=output)
        if tool in _LISTS:
            return AdapterResult(output=_listing(data, _LISTS[tool][0]))
        if tool in _DETAILS:
            return AdapterResult(output=_detail(data, tool))
        return AdapterResult(output=_file(data, args))

    async def _create_project(self, save: str, params: Mapping[str, JsonValue]) -> AdapterResult:
        """Parent du référentiel, chemin vérifié, lecture, puis `save_project`.

        `namespace_id` est TOUJOURS envoyé (sans lui GitLab crée dans l'espace personnel) et les
        arguments sont construits ici un à un : aucun champ ne désigne un projet existant.
        """
        parent_id = params.get("parent_group_id")
        expected = self._parents.get(parent_id) if type(parent_id) is int else None
        if expected is None:
            raise gitlab_error("groupe parent absent du référentiel gitlab-groups")
        name, path = params.get("name"), params.get("path")
        boilerplate = params.get("boilerplate")
        if not isinstance(name, str) or not name or len(name) > 64:
            raise gitlab_error("paramètre invalide")
        if not isinstance(path, str) or not _PROJECT_PATH.fullmatch(path):
            raise gitlab_error("paramètre invalide")
        if boilerplate not in _BOILERPLATES:
            raise gitlab_error("paramètre invalide")
        full_path = f"{expected}/{path}"
        body: dict[str, JsonValue] = {
            "namespace_id": parent_id,
            "name": name,
            "path": path,
            "visibility": "private",
            "initialize_with_readme": True,
            # PoC : dépôt avec README ; import du boilerplate : décision n°2 (ROADMAP).
            "description": f"Dépôt Foreman ({MARKING}) ; boilerplate {boilerplate}",
        }

        async def work(call: McpCall) -> tuple[dict[str, JsonValue], bool]:
            group = await call("get_group", {"group_id": str(parent_id)})
            if not isinstance(group, dict):
                raise _bad_response()
            seen = group.get("fullPath")
            if group.get("id") != parent_id or seen != expected:
                raise gitlab_error("le groupe parent ne correspond pas au référentiel")
            found = await self._find(call, str(parent_id), path, full_path)
            if found is not None:
                return found, False  # la gateway refuse tout projet hors registre
            saved = await call(save, body, write=True)
            # Forme de `save_project` non capturée : retenue seulement si elle prouve le chemin,
            # sinon relue par `list_projects` (forme observée).
            created = _created(saved, full_path)
            if created is None:
                created = await self._find(call, str(parent_id), path, full_path)
            if created is None:
                raise gitlab_error(
                    "création demandée mais projet introuvable : vérifiez sur GitLab avant de "
                    "relancer"
                )
            return created, True

        async with self._write_lock:
            item, created = await self._server.run(work)
        verb = "créé" if created else "déjà présent"
        return AdapterResult(
            output={"project_id": item["id"], "web_url": item["webUrl"]},
            logs=[f"dépôt {path} {verb}"],
            created=created,
        )

    def _project_of(self, params: Mapping[str, JsonValue]) -> str:
        """Chemin d'un projet sous un groupe du référentiel (casse ignorée), sinon refus."""
        path = params.get("project_path")
        if (
            not isinstance(path, str)
            or not _PROJECT_REF.fullmatch(path)
            or ".." in path
            or path.lower().endswith(".git")
            or not any(path.lower().startswith(f"{g.lower()}/") for g in self._parents.values())
        ):
            raise gitlab_error("projet hors des groupes du référentiel gitlab-groups")
        return path

    async def _create_item(
        self, tool: str, save: str, params: Mapping[str, JsonValue]
    ) -> AdapterResult:
        """Ticket ou merge request : lire les existants, puis `save_*` SANS iid (création seule).

        Les arguments sont construits un à un ; un iid ne part jamais, donc rien n'est modifié.
        Forme de réponse non capturée : retenue seulement si elle prouve le titre (ou les branches),
        sinon relue par la liste.
        """
        is_issue = tool == "gitlab.create_issue"
        full_path = self._project_of(params)
        title, description = params.get("title"), params.get("description")
        if not isinstance(title, str) or not title or len(title) > MAX_ITEM_TITLE:
            raise gitlab_error("paramètre invalide")
        if description is not None and not isinstance(description, str):
            raise gitlab_error("paramètre invalide")
        body: dict[str, JsonValue] = {"project_id": full_path, "title": title}
        match: dict[str, JsonValue] = {"title": title}
        if is_issue:
            body["type_name"] = "Issue"
        else:
            source, target = params.get("source_branch"), params.get("target_branch")
            if not all(isinstance(b, str) and _BRANCH_REF.fullmatch(b) for b in (source, target)):
                raise gitlab_error("paramètre invalide")
            body |= {"source_branch": source, "target_branch": target}
            match = {"sourceBranch": source, "targetBranch": target}
        # Marquage en dernière ligne (jamais en tête : une ligne en « / » serait une action rapide).
        body["description"] = f"{description}\n\n{MARK_LINE}" if description else MARK_LINE
        lookup: tuple[str, Mapping[str, JsonValue]] = (
            ("list_work_items", {"state": "all", "types": ["ISSUE"], "search": title[:100]})
            if is_issue
            else ("list_merge_requests", {"state": "opened"})
        )

        async def work(call: McpCall) -> tuple[dict[str, JsonValue], bool]:
            found = await self._find_item(call, lookup, full_path, match)
            if found is not None:
                return found, False  # la gateway refuse tout ce qui n'est pas au registre
            created = _item_of(await call(save, body, write=True), match)
            if created is None:
                created = await self._find_item(call, lookup, full_path, match)
            if created is None:
                raise gitlab_error(
                    "création demandée mais introuvable : vérifiez sur GitLab avant de relancer"
                )
            return created, True

        async with self._write_lock:
            item, created = await self._server.run(work)
        mark = "#" if is_issue else "!"
        verb = "créé" if created else "déjà présent"
        return AdapterResult(
            output={
                "iid": item["iid"],
                "ref": f"{full_path}{mark}{item['iid']}",
                "web_url": item["webUrl"],
            },
            logs=[f"{'ticket' if is_issue else 'merge request'} {mark}{item['iid']} {verb}"],
            created=created,
        )

    async def _find_item(
        self,
        call: McpCall,
        lookup: tuple[str, Mapping[str, JsonValue]],
        full_path: str,
        match: Mapping[str, JsonValue],
    ) -> dict[str, JsonValue] | None:
        """L'élément qui porte `match`, ou `None` si la liste est complète et ne l'a pas."""
        tool, extra = lookup
        data = await call(tool, {"project_id": full_path, "first": LOOKUP_SIZE, **extra})
        for item in _items(data):
            if (found := _item_of(item, match)) is not None:
                return found
        page = data.get("pageInfo") if isinstance(data, dict) else None
        if not isinstance(page, dict) or page.get("hasNextPage") is not False:
            raise gitlab_error("recherche incomplète : la création est refusée")
        return None

    async def _find(
        self, call: McpCall, group_id: str, path: str, full_path: str
    ) -> dict[str, JsonValue] | None:
        """Le projet de ce chemin exact, ou `None` si la liste est complète et ne l'a pas."""
        data = await call(
            "list_projects",
            {"group_id": group_id, "search": path, "archived": "include", "first": LOOKUP_SIZE},
        )
        for item in _items(data):
            match = _created(item, full_path)
            if match is not None:
                return match
            if not isinstance(item, dict) or not isinstance(item.get("fullPath"), str):
                raise _bad_response()
        page = data.get("pageInfo") if isinstance(data, dict) else None
        if not isinstance(page, dict) or page.get("hasNextPage") is not False:
            raise gitlab_error("recherche incomplète : la création est refusée")
        return None

    async def probe(self, token: str, name: str, call: str) -> ProbeOutcome:
        """Une lecture MCP à arguments fixes (`PROBES`)."""
        declared = PROBES.get(call)
        if token != TOKEN_NAME or declared is None:
            raise gitlab_error("sonde non fournie par ce connecteur")
        tool, args = declared

        async def work(session: McpCall) -> JsonValue:
            return await session(tool, args)

        try:
            await self._server.run(work)
        except PermissionMissing:
            return ProbeOutcome(ok=False)
        return ProbeOutcome(ok=True)


def _created(item: JsonValue, full_path: str) -> dict[str, JsonValue] | None:
    """`{id, webUrl}` si `item` est le projet `full_path` (casse ignorée), sinon `None`."""
    if not isinstance(item, dict):
        return None
    try:
        shaped = _shape(item, _PROJECT)
    except AdapterError:
        return None
    seen, url, item_id = shaped.get("fullPath"), shaped.get("webUrl"), shaped.get("id")
    if not isinstance(seen, str) or seen.lower() != full_path.lower():
        return None
    if type(item_id) is not int or not isinstance(url, str):
        return None
    return {"id": item_id, "webUrl": url}


def _item_of(item: JsonValue, match: Mapping[str, JsonValue]) -> dict[str, JsonValue] | None:
    """`{iid, webUrl}` si `item` (éventuellement enveloppé) porte exactement les champs `match`."""
    if isinstance(item, dict):
        for key in _ITEM_WRAPPERS:
            if isinstance(item.get(key), dict):
                item = item[key]
                break
    if not isinstance(item, dict):
        return None
    try:
        shaped = _shape(item, {**_ISSUE, **_MERGE_REQUEST})
    except AdapterError:
        return None
    full_title = item.get("title")  # `_shape` coupe le titre : comparer l'original
    seen = {**shaped, **({"title": full_title} if "title" in shaped else {})}
    if any(seen.get(k) != v for k, v in match.items()):
        return None
    iid, url = shaped.get("iid"), shaped.get("webUrl")
    if type(iid) is not int or not isinstance(url, str):
        return None
    return {"iid": iid, "webUrl": url}
