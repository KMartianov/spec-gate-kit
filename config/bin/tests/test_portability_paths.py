"""Portability checker: shipped examples, bash maps and pack definitions.

Covers the ``config``, ``agents`` and ``skills`` modes of
``config/tools/gov/check_portability.py`` (the ``paths`` and ``install`` smokes
are exercised by CI, by ``test_portable_paths.py`` and by
``test_kit_install.py``):

* the shipped examples are clean, and the legacy snapshot keeps its global
  ``"*": "allow"`` *while* denying the four human-only CLIs explicitly (the
  live global-allow-plus-denies shape);
* a wildcard allow without those denies is a violation, and a key that names a
  human-only CLI must map to ``"deny"``;
* a bare ``"allow"``/``"deny"`` string instead of a bash map is a violation
  (it would erase the global denies);
* ``kit.json`` must target ``oh-my-opencode-slim`` for both agent packs and
  ``skills`` for both skill packs, with explicit (never ``*.md``) includes.

The negative cases run the checker against a throwaway copy of the checked
tree: the checker derives ``REPO_ROOT`` from ``__file__``, so a copy is the only
way to mutate ``kit.json``/the examples without touching the kit.  Stdlib +
pytest only.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

REPO = Path(__file__).resolve().parents[3]
CHECKER_REL = Path("config") / "tools" / "gov" / "check_portability.py"
CHECKER = REPO / CHECKER_REL
SLIM_LEGACY = Path("examples") / "legacy" / "oh-my-opencode-slim.json"
OPENCODE_LEGACY = Path("examples") / "legacy" / "opencode.json"

HUMAN_ONLY_CLIS = ("spec-approve", "spec-revoke", "gate-off", "gate-on")
HUMAN_DENIES = {f"*{name}*": "deny" for name in HUMAN_ONLY_CLIS}

#: Directories the ``config``/``agents``/``skills`` modes read.
COPIED_DIRS = (
    "config/oh-my-opencode-slim",
    "config/templates",
    "config/skills",
    "config/skills-local",
    "examples/legacy",
)


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(
        src, dst, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache")
    )


@pytest.fixture
def sample(tmp_path: Path) -> Path:
    """A throwaway ``REPO_ROOT`` with everything the three modes inspect."""
    root = tmp_path / "kit"
    (root / "config" / "tools" / "gov").mkdir(parents=True)
    shutil.copyfile(CHECKER, root / CHECKER_REL)
    shutil.copyfile(REPO / "kit.json", root / "kit.json")
    for rel in COPIED_DIRS:
        copy_tree(REPO / rel, root / rel)
    return root


def run_mode(root: Path, mode: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", str(root / CHECKER_REL), mode],
        capture_output=True,
        text=True,
    )


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, doc: object) -> None:
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def slim_with_bash(bash: object) -> dict:
    """A minimal legacy slim snapshot with one agent-shaped bash map."""
    return {"agents": {"probe": {"permission": {"bash": bash}}}}


def write_slim(root: Path, doc: object) -> Path:
    path = root / SLIM_LEGACY
    write_json(path, doc)
    return path


# ---------------------------------------------------------------------------
# The shipped tree is clean
# ---------------------------------------------------------------------------


def test_shipped_config_mode_is_clean() -> None:
    """The repository's own examples satisfy the config mode (CI gate)."""
    proc = subprocess.run(
        [sys.executable, "-B", str(CHECKER), "config"],
        cwd=str(REPO),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "check_portability: config: clean" in proc.stdout


def test_legacy_snapshot_keeps_its_global_allow_and_denies_the_human_clis() -> None:
    """The snapshot stays a snapshot, but the human-only CLIs are unreachable."""
    doc = read_json(REPO / SLIM_LEGACY)
    bash_maps = [
        node["permission"]["bash"]
        for node in doc["agents"].values()
        if isinstance(node.get("permission"), dict) and "bash" in node["permission"]
    ]
    wildcards = [bash for bash in bash_maps if bash.get("*") == "allow"]
    assert wildcards, "the legacy snapshot keeps at least one '*' allow map"
    for bash in wildcards:
        denied = [key for key, value in bash.items() if value == "deny"]
        for name in HUMAN_ONLY_CLIS:
            assert any(name in key for key in denied), (name, bash)


# ---------------------------------------------------------------------------
# config: wildcard allow, human-only CLI keys, bare-string maps
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("missing", HUMAN_ONLY_CLIS)
def test_wildcard_allow_requires_every_human_cli_denied(
    sample: Path, missing: str
) -> None:
    """A global allow without the matching deny leaves the CLI reachable."""
    bash = {
        "*": "allow",
        **{key: value for key, value in HUMAN_DENIES.items() if missing not in key},
    }
    write_slim(sample, slim_with_bash(bash))

    proc = run_mode(sample, "config")

    assert proc.returncode == 1, proc.stdout
    assert "wildcard allow" in proc.stdout
    assert missing in proc.stdout


def test_wildcard_allow_with_all_denies_is_clean(sample: Path) -> None:
    write_slim(sample, slim_with_bash({"*": "allow", **HUMAN_DENIES}))

    proc = run_mode(sample, "config")

    assert proc.returncode == 0, proc.stdout
    assert "config: clean" in proc.stdout


@pytest.mark.parametrize("name", HUMAN_ONLY_CLIS)
def test_human_cli_key_must_map_to_deny(sample: Path, name: str) -> None:
    """An explicit allow of a human-only CLI is a grant, wildcard or not."""
    bash = {"*": "allow", **HUMAN_DENIES, f"*{name}*": "allow"}
    write_slim(sample, slim_with_bash(bash))

    proc = run_mode(sample, "config")

    assert proc.returncode == 1, proc.stdout
    assert "grants the human-only CLI" in proc.stdout
    assert name in proc.stdout


@pytest.mark.parametrize("bash", ["allow", "deny", ["*"], 1])
def test_bash_must_be_an_object_map(sample: Path, bash: object) -> None:
    """A bare string would erase the global denies; a list is not a map."""
    write_slim(sample, slim_with_bash(bash))

    proc = run_mode(sample, "config")

    assert proc.returncode == 1, proc.stdout
    assert "object map is required" in proc.stdout


def test_unparsable_legacy_example_is_reported(sample: Path) -> None:
    (sample / SLIM_LEGACY).write_text("{not json", encoding="utf-8")

    proc = run_mode(sample, "config")

    assert proc.returncode == 1, proc.stdout
    assert "cannot read or parse" in proc.stdout


def test_config_mode_is_not_applicable_without_the_examples(sample: Path) -> None:
    """An installed tree ships no legacy examples; that is not a failure."""
    (sample / "examples" / "legacy" / "oh-my-opencode-slim.json").unlink()
    (sample / "examples" / "legacy" / OPENCODE_LEGACY.name).unlink()

    proc = run_mode(sample, "config")

    assert proc.returncode == 0, proc.stdout
    assert "not applicable" in proc.stdout


# ---------------------------------------------------------------------------
# agents / skills: pack targets and explicit includes
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["agents", "skills"])
def test_pack_modes_are_clean_on_the_copy(sample: Path, mode: str) -> None:
    proc = run_mode(sample, mode)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"check_portability: {mode}: clean" in proc.stdout


@pytest.mark.parametrize("pack", ["agents", "agents-custom"])
def test_agent_pack_target_must_be_oh_my_opencode_slim(
    sample: Path, pack: str
) -> None:
    kit = read_json(sample / "kit.json")
    kit["packs"][pack]["target"] = "agents"
    write_json(sample / "kit.json", kit)

    proc = run_mode(sample, "agents")

    assert proc.returncode == 1, proc.stdout
    assert f"packs.{pack}.target must be 'oh-my-opencode-slim'" in proc.stdout


@pytest.mark.parametrize("pack", ["skills", "skills-local"])
def test_skill_pack_target_must_be_skills(sample: Path, pack: str) -> None:
    kit = read_json(sample / "kit.json")
    kit["packs"][pack]["target"] = "."
    write_json(sample / "kit.json", kit)

    proc = run_mode(sample, "skills")

    assert proc.returncode == 1, proc.stdout
    assert f"packs.{pack}.target must be 'skills'" in proc.stdout


def test_skill_pack_source_must_point_at_its_own_tree(sample: Path) -> None:
    kit = read_json(sample / "kit.json")
    kit["packs"]["skills"]["source"] = "config/skills-local"
    write_json(sample / "kit.json", kit)

    proc = run_mode(sample, "skills")

    assert proc.returncode == 1, proc.stdout
    assert "packs.skills.source must be 'config/skills'" in proc.stdout


def test_agent_include_must_stay_explicit(sample: Path) -> None:
    """A ``*.md`` include would ship the retired/foreign appends too."""
    kit = read_json(sample / "kit.json")
    kit["packs"]["agents"]["include"] = ["*.md"]
    write_json(sample / "kit.json", kit)

    proc = run_mode(sample, "agents")

    assert proc.returncode == 1, proc.stdout
    assert "include must be explicit, not '*.md'" in proc.stdout


def test_agent_include_must_list_every_builtin(sample: Path) -> None:
    kit = read_json(sample / "kit.json")
    kit["packs"]["agents"]["include"] = [
        name for name in kit["packs"]["agents"]["include"] if name != "council_append.md"
    ]
    write_json(sample / "kit.json", kit)

    proc = run_mode(sample, "agents")

    assert proc.returncode == 1, proc.stdout
    assert "agents include is missing council_append.md" in proc.stdout
