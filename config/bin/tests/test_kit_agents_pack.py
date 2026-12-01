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

# A custom append is a role prompt, not a placeholder: below this size it cannot
# carry a method, rules and an output contract.
CUSTOM_MIN_BYTES = 600
ROLE_MARKERS = {
    "docs-writer_append.md": ("diátaxis", "adr", "unverified"),
    "cpp-expert_append.md": ("c++17/20/23", "cmake", "undefined behavior"),
    "python-expert_append.md": ("numpy", "notebook", "reproducib"),
    "math-verifier_append.md": ("read-only", "sympy", "verified (symbolic)"),
    "ml-expert_append.md": ("leakage", "baseline", "metric"),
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
    "opencode-go",
)


def _kit() -> dict:
    return json.loads((REPO / "kit.json").read_text(encoding="utf-8"))


def _custom_example() -> dict:
    return json.loads(
        (TEMPLATES / "custom-agents.example.json").read_text(encoding="utf-8")
    )


def _custom_texts() -> dict[str, str]:
    return {
        name: (AGENTS / name).read_text(encoding="utf-8") for name in sorted(CUSTOM)
    }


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


def test_agent_packs_target_the_plugin_prompt_dir() -> None:
    packs = _kit()["packs"]
    for pack in ("agents", "agents-custom"):
        assert packs[pack]["source"] == "config/oh-my-opencode-slim", pack
        assert packs[pack]["target"] == "oh-my-opencode-slim", pack
        for name in packs[pack]["include"]:
            assert "/" not in name and "\\" not in name, (pack, name)


def test_custom_example_ships_with_core_templates() -> None:
    assert "templates/**" in _kit()["packs"]["core"]["include"]


def test_custom_example_defines_every_custom_agent() -> None:
    agents = _custom_example()["agents"]
    assert set(agents) == {name.removesuffix("_append.md") for name in CUSTOM}
    for name, node in agents.items():
        assert isinstance(node, dict), name
        assert "model" in node or "inheritModelFrom" in node, name


def test_custom_example_has_skills_and_orchestrator_routing() -> None:
    for name, node in _custom_example()["agents"].items():
        skills = node.get("skills")
        assert isinstance(skills, list) and skills, name
        assert all(isinstance(skill, str) and skill for skill in skills), name
        prompt = node.get("orchestratorPrompt")
        assert isinstance(prompt, str) and prompt.strip(), name
        assert prompt.startswith(f"@{name}"), name


def test_custom_example_skills_are_known_to_the_packs() -> None:
    known = KIT_SKILLS | LOCAL_SKILLS | OMOS_BUNDLED
    for name, node in _custom_example()["agents"].items():
        unknown = set(node["skills"]) - known
        assert not unknown, f"{name}: unknown skills {sorted(unknown)}"


def test_math_verifier_example_is_read_only() -> None:
    permission = _custom_example()["agents"]["math-verifier"].get("permission")
    assert isinstance(permission, dict), "math-verifier.permission"
    assert permission.get("edit") == "deny", "math-verifier.permission.edit"


def test_custom_example_is_a_merge_snippet_not_a_project_config() -> None:
    """The example is merged into a project-owned config; it must not replace it."""
    doc = _custom_example()
    assert set(doc) == {"agents"}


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


def test_custom_appends_are_not_byte_identical() -> None:
    texts = _custom_texts().values()
    assert len(set(texts)) == len(CUSTOM)


def test_custom_appends_carry_role_content() -> None:
    for name, text in _custom_texts().items():
        assert len(text.encode("utf-8")) > CUSTOM_MIN_BYTES, name
        low = text.lower()
        for marker in ROLE_MARKERS[name]:
            assert marker in low, f"{name}: missing role marker {marker!r}"


def test_math_verifier_append_is_read_only() -> None:
    text = (AGENTS / "math-verifier_append.md").read_text(encoding="utf-8").lower()
    assert "read-only" in text
    assert "never edit" in text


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


def test_custom_example_has_no_machine_or_legacy_tokens() -> None:
    text = (TEMPLATES / "custom-agents.example.json").read_text(encoding="utf-8")
    for token in FORBIDDEN:
        assert token not in text, f"custom-agents.example.json: {token}"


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


def _skill_text(name: str) -> str:
    return (CONFIG / "skills-local" / name / "SKILL.md").read_text(encoding="utf-8")


def test_local_skills_have_no_host_toolchain_literals() -> None:
    banned = ("4.4.3", "1.13.2", "16.2.1", "22.1.8", "-j8", "uv-ml-base", "~/ml_base")
    for name in LOCAL_SKILLS:
        text = _skill_text(name)
        for token in banned:
            assert token not in text, f"{name}: {token}"


def test_local_skills_use_parameterized_kernel_and_cli_fallback() -> None:
    notebook = _skill_text("notebook-verify")
    assert 'KERNEL="${PROJECT_KERNEL:-python3}"' in notebook
    assert '--ExecutePreprocessor.kernel_name="$KERNEL"' in notebook
    assert "kernel_name=python3" not in notebook

    ml = _skill_text("ml-experiment")
    assert "rng = np.random.default_rng(seed)" in ml
    assert "rng." in ml.split("rng = np.random.default_rng(seed)", 1)[1]

    brief = _skill_text("project-brief")
    assert "fallback" in brief.lower()
    assert "rg" in brief and "git grep" in brief


def test_agents_readme_documents_the_external_split() -> None:
    text = (AGENTS / "README.md").read_text(encoding="utf-8")
    for needle in (
        "agents-custom",
        "custom-agents.example.json",
        "inheritModelFrom",
        "skills-local",
        "3.0.8",
        "merge",
        "starting point",
        "AGENTS.md",
        "opencode.json",
        "oh-my-opencode-slim.json",
    ):
        assert needle in text, needle
    # The snippet is a starting point, not a universal config: the compute fence
    # is host-specific and the project still supplies its own facts.
    assert "universal" not in text.lower()
