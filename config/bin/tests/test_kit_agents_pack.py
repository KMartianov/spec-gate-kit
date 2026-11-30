"""Static contract tests for the split ``agents`` packs and skill packs.

The tests are read-only: the packs must be inspectable without installing them.
The install smoke is covered by ``check_portability.py agents/skills`` and by
the fresh-target check in the contract.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2]  # config/
REPO = CONFIG.parent
AGENTS = CONFIG / "oh-my-opencode-slim"
TEMPLATES = CONFIG / "templates"
CHECKER = CONFIG / "tools" / "gov" / "check_portability.py"

BUILTIN = {
    "orchestrator_append.md",
    "explorer_append.md",
    "oracle_append.md",
    "fixer_append.md",
    "council_append.md",
}
CUSTOM = {
    "docs-writer_append.md",
    "cpp-expert_append.md",
    "python-expert_append.md",
    "math-verifier_append.md",
    "ml-expert_append.md",
}
KIT_SKILLS = {"communication", "handoff", "spec-gate", "synthesis"}
LOCAL_SKILLS = {
    "cpp-profiling",
    "cpp-python-interop",
    "cpp-sanitizers",
    "ml-experiment",
    "modern-cmake",
    "notebook-verify",
    "project-brief",
    "scientific-python",
    "sympy-verify",
}
OMOS_BUNDLED = {
    "ai-estimates",
    "clonedeps",
    "codemap",
    "deanchor",
    "deepwork",
    "oh-my-opencode-slim",
    "reflect",
    "simplify",
    "step-back",
    "verification-planning",
    "worktrees",
}

# Assemble the machine-specific literal so the paths scan does not see it as a
# hard-coded author home in this test file.
FORBIDDEN_HOME = "/home/" + "asdcxfrt"
FORBIDDEN = (
    FORBIDDEN_HOME,
    "big-pickle",
    "uv-ml-base",
    "OPENROUTER_API_KEY",
    "~/ml_base",
    "librarian",
)


def _kit() -> dict:
    return json.loads((REPO / "kit.json").read_text(encoding="utf-8"))


def test_default_pack_is_builtin_only() -> None:
    include = _kit()["packs"]["agents"]["include"]
    assert isinstance(include, list)
    assert "*.md" not in include
    assert set(include) == BUILTIN
    assert "docs-writer_append.md" not in include
    assert all("librarian" not in entry for entry in include)


def test_custom_pack_is_optional() -> None:
    include = _kit()["packs"]["agents-custom"]["include"]
    assert isinstance(include, list)
    assert set(include) == CUSTOM
    assert "docs-writer_append.md" in include
    assert all("librarian" not in entry for entry in include)


def test_packs_do_not_overlap() -> None:
    assert set(_kit()["packs"]["agents"]["include"]).isdisjoint(
        _kit()["packs"]["agents-custom"]["include"]
    )


def test_custom_example_defines_every_custom_agent() -> None:
    doc = json.loads((TEMPLATES / "custom-agents.example.json").read_text(encoding="utf-8"))
    agents = doc["agents"]
    assert set(agents) == {name.removesuffix("_append.md") for name in CUSTOM}
    for name, node in agents.items():
        assert isinstance(node, dict), name
        assert "model" in node or "inheritModelFrom" in node, name


def test_project_owned_files_are_not_in_the_packs() -> None:
    for pack in ("agents", "agents-custom"):
        include = _kit()["packs"][pack]["include"]
        for name in ("AGENTS.md", "opencode.json", "oh-my-opencode-slim.json"):
            assert name not in include


def test_every_included_file_exists() -> None:
    for pack in ("agents", "agents-custom"):
        for name in _kit()["packs"][pack]["include"]:
            assert (AGENTS / name).is_file(), f"{pack}: {name}"
    assert not (AGENTS / "librarian_append.md").exists()


def test_orchestrator_prompt_budget() -> None:
    path = AGENTS / "orchestrator_append.md"
    assert path.stat().st_size <= 6144
    text = path.read_text(encoding="utf-8").lower()
    assert "answer the reader" in text
    assert "spec-gate" in text
    assert "latex" in text
    assert "docs-writer" not in text


def test_no_machine_or_legacy_tokens() -> None:
    for pack in ("agents", "agents-custom"):
        for name in _kit()["packs"][pack]["include"]:
            text = (AGENTS / name).read_text(encoding="utf-8")
            for token in FORBIDDEN:
                assert token not in text, f"{name}: {token}"


def test_check_portability_agents_is_clean() -> None:
    proc = subprocess.run(
        [sys.executable, "-B", str(CHECKER), "agents"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "check_portability: agents: clean" in proc.stdout


def test_check_portability_skills_is_clean() -> None:
    proc = subprocess.run(
        [sys.executable, "-B", str(CHECKER), "skills"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "check_portability: skills: clean" in proc.stdout


def test_skill_packs_are_split_and_do_not_shadow_omos() -> None:
    kit = {path.name for path in (CONFIG / "skills").iterdir() if path.is_dir()}
    local = {path.name for path in (CONFIG / "skills-local").iterdir() if path.is_dir()}
    assert kit == KIT_SKILLS
    assert local == LOCAL_SKILLS
    assert kit.isdisjoint(OMOS_BUNDLED)
    assert local.isdisjoint(OMOS_BUNDLED)


def test_agents_readme_documents_the_external_split() -> None:
    text = (AGENTS / "README.md").read_text(encoding="utf-8")
    for needle in (
        "agents-custom",
        "custom-agents.example.json",
        "inheritModelFrom",
        "AGENTS.md",
        "opencode.json",
        "oh-my-opencode-slim.json",
    ):
        assert needle in text
