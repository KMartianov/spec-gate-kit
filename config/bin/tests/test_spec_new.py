r"""Behavioral tests for bin/spec-new: scaffolding into a throwaway base dir.

Every fixture lives under pytest's ``tmp_path`` and the scaffold runs with
``--no-git``, so the tests are free of git side effects and never touch
``$HOME/Projects``.  The emitted skeleton is checked against the documented
layout:

$$
\text{target} = \langle\text{base}\rangle/\langle\text{name}\rangle \;\supset\;
\{\texttt{.slim/spec/<slug>.md},\ \texttt{docs/\{tutorials,how-to,reference,explanation,adr\}/},\
\texttt{README.md},\ \texttt{.gitignore}\}
$$

Stdlib + pytest only.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "spec-new"

PLACEHOLDERS = ("<Название задачи>", "<branch-or-path>", "<task_slug>", "YYYY-MM-DD")
DIATAXIS_DIRS = ("docs/tutorials", "docs/how-to", "docs/reference", "docs/explanation")


def run(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )


def test_scaffold_creates_the_documented_tree(tmp_path: Path) -> None:
    base = tmp_path / "out"
    result = run(tmp_path, "demo-proj", "--base", str(base), "--no-git")

    assert result.returncode == 0, result.stdout + result.stderr
    target = base / "demo-proj"
    assert target.is_dir()

    spec = target / ".slim" / "spec" / "demo-proj.md"
    assert spec.is_file()
    spec_text = spec.read_text(encoding="utf-8")
    assert "demo-proj" in spec_text
    for placeholder in PLACEHOLDERS:
        assert placeholder not in spec_text, f"unrendered placeholder {placeholder!r}"

    assert (target / "docs" / "adr" / "0000-template.md").is_file()
    assert (target / "docs" / "adr" / "0001-demo-proj.md").is_file()
    for rel in DIATAXIS_DIRS:
        assert (target / rel / "README.md").is_file(), rel

    readme = target / "README.md"
    assert readme.is_file()
    assert ".slim/spec/demo-proj.md" in readme.read_text(encoding="utf-8")
    assert (target / ".gitignore").is_file()
    assert (target / "src").exists() is False  # spec-first: no code is emitted

    # The always-writable agent scratch zone exists, is empty, and is gitignored
    # exactly once by the generated .gitignore.
    drafts = target / ".slim" / "drafts"
    assert drafts.is_dir()
    assert list(drafts.iterdir()) == []
    gitignore = (target / ".gitignore").read_text(encoding="utf-8")
    lines = gitignore.splitlines()
    assert lines.count(".slim/drafts/") == 1

    # The labeled worktrees block: both lane lines exactly once, and the lane
    # directory itself is never created (the worktrees skill owns that).
    assert lines.count(".slim/worktrees/") == 1
    assert lines.count(".slim/worktrees.json") == 1
    assert any("spec-gate worktrees" in line for line in lines)
    assert not (target / ".slim" / "worktrees").exists()
    assert not (target / ".slim" / "worktrees.json").exists()

    # --no-git must leave the scaffold without a repository (the tests never
    # invoke `git init` themselves, so this is a real absence, not a mock).
    assert not (target / ".git").exists()


def test_slug_is_normalized_for_the_spec_name(tmp_path: Path) -> None:
    base = tmp_path / "out"
    result = run(tmp_path, "My_Proj.v1", "--base", str(base), "--no-git")

    assert result.returncode == 0, result.stdout + result.stderr
    # '_' and '.' become '-', the letters are lower-cased; the directory keeps
    # the user-provided name.
    assert (base / "My_Proj.v1" / ".slim" / "spec" / "my-proj-v1.md").is_file()


def test_nonempty_target_is_refused(tmp_path: Path) -> None:
    base = tmp_path / "out"
    target = base / "demo"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")

    result = run(tmp_path, "demo", "--base", str(base), "--no-git")

    assert result.returncode != 0
    assert "not empty" in result.stderr
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep\n"
    assert not (target / ".slim").exists()


def test_help_exits_0(tmp_path: Path) -> None:
    result = run(tmp_path, "--help")

    assert result.returncode == 0
    assert "spec-new" in result.stdout


def test_force_appends_drafts_entry_to_existing_gitignore(tmp_path: Path) -> None:
    base = tmp_path / "out"
    target = base / "demo"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")
    (target / ".gitignore").write_text("*.log\n", encoding="utf-8")

    result = run(tmp_path, "demo", "--base", str(base), "--no-git", "--force")

    assert result.returncode == 0, result.stdout + result.stderr
    text = (target / ".gitignore").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines.count(".slim/drafts/") == 1
    assert lines.count(".slim/worktrees/") == 1
    assert lines.count(".slim/worktrees.json") == 1
    assert "*.log" in lines  # existing content is preserved
    assert lines[0] == "*.log"  # ... and stays first, untouched
    assert (target / ".slim" / "drafts").is_dir()
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep\n"


def test_drafts_gitignore_entry_is_never_duplicated(tmp_path: Path) -> None:
    base = tmp_path / "out"
    target = base / "demo"
    target.mkdir(parents=True)
    (target / ".gitignore").write_text(".slim/drafts/\n*.log\n.slim/drafts/\n", encoding="utf-8")

    # A second scaffold run over the existing directory (--force keeps files).
    result = run(tmp_path, "demo", "--base", str(base), "--no-git", "--force")

    assert result.returncode == 0, result.stdout + result.stderr
    lines = (target / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert lines.count(".slim/drafts/") == 1
    assert "*.log" in lines


def test_worktree_entries_are_appended_once_and_idempotent(tmp_path: Path) -> None:
    """A custom .gitignore gets the labeled block once; a second run is a no-op."""
    base = tmp_path / "out"
    target = base / "demo"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")
    # The user already gitignored one lane line by hand: it must not duplicate,
    # and the missing one is still added (with the label).
    (target / ".gitignore").write_text(
        "*.log\n.slim/worktrees/\n*.tmp\n", encoding="utf-8"
    )

    first = run(tmp_path, "demo", "--base", str(base), "--no-git", "--force")

    assert first.returncode == 0, first.stdout + first.stderr
    text = (target / ".gitignore").read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines.count(".slim/worktrees/") == 1
    assert lines.count(".slim/worktrees.json") == 1
    assert lines.count(".slim/drafts/") == 1
    assert lines[:2] == ["*.log", ".slim/worktrees/"]  # custom order preserved
    assert "*.tmp" in lines
    assert sum("spec-gate worktrees" in line for line in lines) == 1

    second = run(tmp_path, "demo", "--base", str(base), "--no-git", "--force")

    assert second.returncode == 0, second.stdout + second.stderr
    assert (target / ".gitignore").read_text(encoding="utf-8") == text
