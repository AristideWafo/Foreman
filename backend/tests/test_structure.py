"""Garde-fous de structure : ce que import-linter ne couvre pas."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "foreman"
FORBIDDEN_DIRS = {"utils", "common", "helpers", "services", "vendors", "misc"}
MAX_IMPORT_EXCEPTIONS = 0  # voir docs/DEBT.md


def test_no_catch_all_packages() -> None:
    found = {p.name for p in SRC.rglob("*") if p.is_dir() and p.name in FORBIDDEN_DIRS}
    assert not found, f"dossiers fourre-tout interdits : {sorted(found)}"


def test_import_exceptions_are_frozen() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    contracts = config["tool"]["importlinter"]["contracts"]
    ignored = sum(len(c.get("ignore_imports", [])) for c in contracts)
    assert ignored <= MAX_IMPORT_EXCEPTIONS, "nouvelle exception de couche : voir docs/DEBT.md"


def test_the_container_bounds_graceful_shutdown() -> None:
    """Sans borne, un flux SSE ouvert retarde l'arrêt jusqu'au SIGKILL à chaque déploiement."""
    dockerfile = (ROOT.parent / "deploy" / "Dockerfile").read_text()
    cmd = next(line for line in dockerfile.splitlines() if line.startswith("CMD "))
    assert "--timeout-graceful-shutdown" in cmd


def test_mcp_is_only_imported_under_infra_mcp() -> None:
    """ADR 0005 : le SDK `mcp` vit sous `infra/mcp` ; `mcp_servers` (LLM) est interdit partout."""
    sdk = re.compile(r"^\s*(import|from)\s+mcp(_types)?\b", re.M)
    client = SRC / "infra" / "mcp"
    found = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if "mcp_servers" in (text := p.read_text())
        or (sdk.search(text) and not p.is_relative_to(client))
    ]
    assert not found, f"MCP hors de infra/mcp (ADR 0005) : {found}"


def test_strands_is_only_a_model_layer() -> None:
    """ADR 0004 : ni boucle d'agent ni outils Strands ; seuls les modèles (`strands.models`)."""
    pattern = re.compile(r"^\s*(import\s+strands\b(?!\.models)|from\s+strands(?!\.models)\b)", re.M)
    found = [p.name for p in SRC.rglob("*.py") if pattern.search(p.read_text())]
    assert not found, f"seul strands.models est permis (ADR 0004) : {found}"
