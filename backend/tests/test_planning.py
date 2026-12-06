"""Planning : hash stable et sensible ; plan refusé sans rien écrire ; classe venue du catalogue."""

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue

from foreman.core.catalog import Catalog, SkillDocument, parse_skill
from foreman.core.planning import (
    Draft,
    DraftStep,
    InvalidPlan,
    Planner,
    build_content,
    content_hash,
)
from foreman.core.ports import ConversationMessage, ToolCall
from foreman.core.store import DEV_USER_ID
from foreman.core.turn import TurnRequest, TurnService
from foreman.infra.file_catalog import load_catalog
from foreman.infra.in_memory import InMemoryEventLog, InMemoryProjectStore, in_memory_stores
from support import ModelReply, NoReads, loop_for, mechanics_catalog, repository

CATALOG_ROOT = Path(__file__).resolve().parents[2] / "catalog"
PROJECT = UUID("00000000-0000-4000-8000-000000000001")
SKILL = "gitlab-project-creation"
REPOSITORY: dict[str, JsonValue] = repository("safe-eat", name="Safe Eat")
FROM_STEP_1: dict[str, JsonValue] = {"$from": {"step": 1, "field": "project_id"}}
NESTED: dict[str, JsonValue] = {"a": {"$from": {"step": 1, "field": "web_url"}}}


def draft(
    *,
    title: str = "Plan",
    step_title: str = "Créer le groupe",
    params: dict[str, JsonValue] | None = None,
    skills: Sequence[str] = (SKILL,),
) -> Draft:
    return Draft(
        title=title,
        summary="Résumé",
        environment="staging",
        steps=[DraftStep(step_title, "gitlab.create_project", params or REPOSITORY)],
        stack={"backend": "go-api", "frontend": "vue-web"},
        skills=skills,
    )


def hash_of(catalog: Catalog, proposed: Draft) -> str:
    return build_content(proposed, PROJECT, catalog)[1]


def with_skill_bytes(catalog: Catalog, name: str, change: bytes) -> Catalog:
    """Le même catalogue, dont un SKILL.md diffère d'un octet (relu par le vrai analyseur)."""
    raw = (CATALOG_ROOT / "skills" / name / "SKILL.md").read_bytes()
    edited: SkillDocument = parse_skill(raw.replace(b"# Objectif", b"# Objectif" + change, 1), name)
    return replace(catalog, skills={**catalog.skills, name: edited})


def test_a_draft_skill_in_a_production_plan_is_refused() -> None:
    # Catalog construit à la main : le brouillon y est admis, le planner doit quand même refuser.
    catalog = load_catalog(CATALOG_ROOT, environment="staging")
    drafted = catalog.skills[SKILL].model_copy(update={"status": "draft"})
    catalog = replace(catalog, skills={**catalog.skills, SKILL: drafted})
    proposed = replace(draft(), environment="production")
    with pytest.raises(InvalidPlan):
        build_content(proposed, PROJECT, catalog)


# --- 1. Hash stable et sensible ---------------------------------------------------------------


def test_the_plan_hash_is_stable_and_changes_with_any_meaningful_byte() -> None:
    catalog = load_catalog(CATALOG_ROOT, environment="staging")
    base = hash_of(catalog, draft())
    reordered = dict(reversed(REPOSITORY.items()))
    assert hash_of(catalog, draft(params=reordered)) == base  # l'ordre des clés est sans effet
    assert hash_of(catalog, draft()) == base  # déterministe

    different = {
        "un paramètre": hash_of(catalog, draft(params={**REPOSITORY, "path": "safe-eat-2"})),
        "un titre d'étape": hash_of(catalog, draft(step_title="Autre titre")),
        "le titre du plan": hash_of(catalog, draft(title="Autre plan")),
        "un octet de SKILL.md": hash_of(with_skill_bytes(catalog, SKILL, b" "), draft()),
    }
    assert base not in different.values()
    assert len(set(different.values())) == len(different)


# --- 2. Plan refusé : rien en base ; la classe vient du catalogue ------------------------------


class ProposalProvider:
    """Le modèle (rejoué) propose exactement ces arguments."""

    def __init__(self, arguments: dict[str, Any]) -> None:
        self._arguments = arguments

    async def complete(self, messages: Sequence[ConversationMessage]) -> ModelReply:
        return ModelReply(text="ok", tool_calls=(ToolCall("propose_plan", self._arguments),))


def proposal(*steps: dict[str, Any], skills: Sequence[str] = (SKILL,)) -> dict[str, Any]:
    return {
        "title": "Plan",
        "summary": "Résumé",
        "environment": "staging",
        "steps": list(steps),
        "skills": list(skills),
    }


def group(**extra: Any) -> dict[str, Any]:
    return {"title": "Groupe", "tool": "gitlab.create_project", "params": REPOSITORY, **extra}


def subgroup(parent: Any) -> dict[str, Any]:
    params = repository("backend", name="Backend", parent=parent)
    return {"title": "Sous-groupe", "tool": "gitlab.create_project", "params": params}


async def turn(arguments: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[UUID, Any]]:
    catalog = mechanics_catalog(CATALOG_ROOT)
    state, stores = in_memory_stores()
    log = InMemoryEventLog()
    service = TurnService(
        loop_for(ProposalProvider(arguments)),
        log,
        Planner(catalog, stores.plans, stores.registry),
        InMemoryProjectStore(),
        NoReads(),
    )
    project_id = uuid4()
    await service.run(TurnRequest(DEV_USER_ID, project_id, "salut"), service.begin(project_id))
    events = [e.model_dump(mode="json") for e in await log.read_after(project_id, 0)]
    return events, state.plans


@pytest.mark.parametrize(
    "arguments",
    [
        pytest.param(
            proposal({"title": "x", "tool": "shell.run", "params": {}}), id="outil-inconnu"
        ),
        pytest.param(
            proposal(subgroup({"$from": {"step": 2, "field": "project_id"}}), group()),
            id="reference-vers-l-avant",
        ),
        pytest.param(
            proposal(group(), subgroup({"$from": {"step": 1, "field": "inconnu"}})),
            id="champ-inconnu",
        ),
        pytest.param(proposal(group(), skills=("skill-fantome",)), id="skill-inconnu"),
        pytest.param(proposal(group(tool_class="read")), id="classe-fournie-par-le-modele"),
        pytest.param(
            proposal(group(), subgroup({"$from": {"step": 1, "field": "web_url"}})),
            id="chaine-dans-un-parametre-entier",
        ),
        pytest.param(
            proposal(group(), {**subgroup(1), "params": {**REPOSITORY, "name": FROM_STEP_1}}),
            id="entier-dans-un-parametre-chaine",
        ),
        pytest.param(
            proposal(group(), {**subgroup(1), "params": {**REPOSITORY, "name": NESTED}}),
            id="reference-imbriquee",
        ),
        pytest.param({**proposal(group()), "title": "plan\x00piege"}, id="caractere-nul"),
    ],
)
async def test_a_refused_plan_is_reported_and_nothing_is_stored(arguments: dict[str, Any]) -> None:
    events, stored = await turn(arguments)
    assert [e["type"] for e in events][-2:] == ["error", "turn_status"]
    assert events[-2]["data"]["code"] == "invalid_plan"
    assert "card" not in [e["type"] for e in events]
    assert stored == {}


async def test_the_card_carries_the_class_and_reversibility_of_the_catalog() -> None:
    events, stored = await turn(proposal(group(), subgroup(FROM_STEP_1)))
    card = next(e["data"] for e in events if e["type"] == "card")
    assert [(s["tool_class"], s["reversibility"]) for s in card["steps"]] == [
        ("write_registry", "compensable"),
        ("write_registry", "compensable"),
    ]
    (record,) = (entry.record for entry in stored.values())
    assert card["plan_hash"] == record.content_hash == content_hash(record.content)


def test_preview_shows_the_text_of_a_ticket_write_and_masks_secrets() -> None:
    from foreman.core.planning import _preview

    fields = _preview(
        "gitlab.create_issue",
        {"project_path": "g/p", "title": "T", "description": "token glpat-" + "a" * 24},
    )
    assert fields is not None
    shown = {f.label: f.value for f in fields}
    assert shown["Projet"] == "g/p" and "glpat-" + "a" * 24 not in shown["Description"]
    assert _preview("gitlab.list_groups", {"title": "x"}) is None
