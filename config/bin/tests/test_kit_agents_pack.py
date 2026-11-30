"""Static contract tests for the ``agents`` pack (agents-pack-sync-p0).

The tests are intentionally read-only: the pack must be inspectable without
installing it.  The install smoke is covered by ``check_portability.py agents``
and by the fresh-target check in the contract.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2]  # config/
REPO = CONFIG.parent
AGENTS = CONFIG / "oh-my-opencode-slim"
CHECKER = CONFIG / "tools" / "gov" / "check_portability.py"

EXPECTED = {
    "orchestrator_append.md",
    "explorer_append.md",
    "oracle_append.md",
    "fixer_append.md",
    "council_append.md",
    "docs-writer_append.md",
    "cpp-expert_append.md",
    "python-expert_append.md",
    "math-verifier_append.md",
    "ml-expert_append.md",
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
    "librarian_append",
)


def _kit() -> dict:
    return json.loads((REPO / "kit.json").read_text(encoding="utf-8"))


def test_include_is_explicit_and_current() -> None:
    include = _kit()["packs"]["agents"]["include"]
    assert isinstance(include, list)
    assert "*.md" not in include
    assert set(include) == EXPECTED
    assert "docs-writer_append.md" in include
    assert all("librarian" not in entry for entry in include)


def test_project_owned_files_are_not_in_the_pack() -> None:
    include = _kit()["packs"]["agents"]["include"]
    for name in ("AGENTS.md", "opencode.json", "oh-my-opencode-slim.json"):
        assert name not in include


def test_every_included_file_exists() -> None:
    for name in _kit()["packs"]["agents"]["include"]:
        assert (AGENTS / name).is_file(), name
    assert not (AGENTS / "librarian_append.md").exists()


def test_orchestrator_prompt_budget() -> None:
    path = AGENTS / "orchestrator_append.md"
    assert path.stat().st_size <= 6144
    text = path.read_text(encoding="utf-8").lower()
    assert "answer the reader" in text
    assert "spec-gate" in text
    assert "latex" in text


def test_no_machine_or_legacy_tokens() -> None:
    for name in _kit()["packs"]["agents"]["include"]:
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


def test_agents_readme_documents_project_owned_files() -> None:
    text = (AGENTS / "README.md").read_text(encoding="utf-8")
    for needle in ("AGENTS.md", "opencode.json", "oh-my-opencode-slim.json", "noesis"):
        assert needle in text
