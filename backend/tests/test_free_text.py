"""Garde-fous des écritures dans un projet existant : texte libre et chemin du projet (#400)."""

from uuid import UUID

import pytest

from foreman.core.gateway.free_text import refused_text
from foreman.core.gateway.scope import PARENTS
from foreman.core.planning import Draft, DraftStep, InvalidPlan, build_content
from support import mechanics_catalog, repository

TOOL = "gitlab.create_project"


@pytest.mark.parametrize(
    "name",
    [
        "/merge",
        "  /merge",
        "\u200b/close",
        "\uff0fclose",
        "a\u2028/merge",
        "ab\u202ecd",
        "glpat-" + "x" * 20,
    ],
)
def test_a_dangerous_text_is_refused_before_the_plan_exists(name: str) -> None:
    params = repository("safe-eat", name=name)
    assert refused_text(TOOL, params, secrets=True)
    draft = Draft(
        title="Plan",
        summary="Résumé",
        environment="staging",
        steps=[DraftStep("Créer", TOOL, params)],
        stack={"backend": "go-api", "frontend": "vue-web"},
        skills=("gitlab-project-creation",),
    )
    with pytest.raises(InvalidPlan):
        build_content(draft, UUID(int=1), mechanics_catalog())


def test_an_ordinary_name_is_accepted() -> None:
    assert not refused_text(TOOL, repository("safe-eat", name="API d'achat / vente"))


def test_only_a_project_under_a_referential_group_is_in_scope() -> None:
    catalog = mechanics_catalog()
    allowed = PARENTS[("gitlab", "project_path")]
    assert allowed(catalog, "foreman-demo/backend/api")
    assert allowed(catalog, "Foreman-Demo/Backend/sous-groupe/api")
    for path in (
        "foreman-demo/backend",
        "foreman-demo/backend-evil/api",
        "foreman-demo/legacy/api",
        "foreman-demo/backend/../frontend/api",
        "foreman-demo/backend/api.git",
        "foreman-demo/backend/%2e%2e/api",
    ):
        assert not allowed(catalog, path), path
