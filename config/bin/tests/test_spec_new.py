r"""Behavioral tests for bin/spec-new: docs-free by default, ``--docs`` opt-in.

Every fixture lives under pytest's ``tmp_path`` and the scaffold runs with
``--no-git``, so the tests are free of git side effects and never touch the
real HOME or the repository root.  The default skeleton is docs-free (spec
``docs-lifecycle-p0``
§3.3):

$$
\text{target} = \langle\text{base}\rangle/\langle\text{name}\rangle \;\supset\;
\{\texttt{.slim/spec/<slug>.md},\ \texttt{.slim/drafts/},\ \texttt{README.md},\
\texttt{.gitignore}\} \;\cap\; \lnot\texttt{docs/**}
$$

With ``--docs`` it additionally holds a docs index, the ADR template plus a
concrete ADR, and the four Diátaxis pages, each led by a ``doc-meta`` fence with
``status: draft`` **before** its ``#`` heading.  Both variants must pass
``bin/docs-lint`` (the default with the ADR WARNING only).

Stdlib + pytest only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "spec-new"
DOCS_LINT = BIN / "docs-lint"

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


def run_docs_lint(project: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(DOCS_LINT)],
        cwd=project,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )


def snapshot(root: Path) -> dict[str, bytes]:
    """Every file under ``root`` keyed by POSIX-relative path."""
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def leading_doc_meta(page: Path) -> dict:
    """Parse the leading ``doc-meta`` fence and assert it precedes the heading."""
    lines = page.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "```doc-meta", f"{page}: metadata is not the first block"
    close = lines.index("```", 1)
    meta = json.loads("\n".join(lines[1:close]))
    heading = next(i for i, line in enumerate(lines) if line.startswith("# "))
    assert close < heading, f"{page}: the # heading precedes the metadata fence"
    return meta


# ---------------------------------------------------------------------------
# Default scaffold: docs-free
# ---------------------------------------------------------------------------


def test_default_scaffold_is_docs_free(tmp_path: Path) -> None:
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
    # Docs-free: the ADR placeholder stays (docs-lint ignores it) and no
    # concrete ADR is invented for a project without docs.
    assert "docs/adr/NNNN-<title>.md" in spec_text

    readme = target / "README.md"
    assert readme.is_file()
    readme_text = readme.read_text(encoding="utf-8")
    assert ".slim/spec/demo-proj.md" in readme_text
    # Portable approval hint: no machine-specific config path, no ml_base venv.
    assert "<opencode-config>/bin/spec-approve" in readme_text
    assert "~/ml_base" not in readme_text
    assert "<opencode-config>/bin/spec-approve" in result.stdout
    assert (target / ".gitignore").is_file()
    assert (target / "src").exists() is False  # spec-first: no code is emitted

    # No docs tree at all: documentation follows the contract, not precedes it.
    assert not (target / "docs").exists()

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


def test_default_scaffold_passes_docs_lint(tmp_path: Path) -> None:
    base = tmp_path / "out"
    result = run(tmp_path, "demo", "--base", str(base), "--no-git")
    assert result.returncode == 0, result.stdout + result.stderr

    lint = run_docs_lint(base / "demo")

    assert lint.returncode == 0, lint.stdout + lint.stderr
    assert "ERROR" not in lint.stdout
    # Exactly the optional-ADR warning; no docs path is required.
    assert lint.stdout.count("WARN:") == 1
    assert "[adr-reference]" in lint.stdout
    assert "[docs-path]" not in lint.stdout


# ---------------------------------------------------------------------------
# --docs: full documentation skeleton
# ---------------------------------------------------------------------------


def test_docs_flag_creates_the_docs_skeleton(tmp_path: Path) -> None:
    base = tmp_path / "out"
    result = run(tmp_path, "demo", "--base", str(base), "--no-git", "--docs")

    assert result.returncode == 0, result.stdout + result.stderr
    target = base / "demo"

    # The docs index, the ADR directory (index, template, one concrete ADR).
    assert (target / "docs" / "README.md").is_file()
    assert (target / "docs" / "adr" / "README.md").is_file()
    assert (target / "docs" / "adr" / "0000-template.md").is_file()
    assert (target / "docs" / "adr" / "0001-demo.md").is_file()

    # Four Diátaxis pages, each led by doc-meta {"status":"draft"} before `#`.
    for rel in DIATAXIS_DIRS:
        page = target / rel / "README.md"
        assert page.is_file(), rel
        assert leading_doc_meta(page)["status"] == "draft"

    # The emitted spec points at the concrete ADR (not the NNNN placeholder).
    spec_text = (target / ".slim" / "spec" / "demo.md").read_text(encoding="utf-8")
    assert "docs/adr/0001-demo.md" in spec_text
    assert "docs/adr/NNNN-<title>.md" not in spec_text
    for placeholder in PLACEHOLDERS:
        assert placeholder not in spec_text, f"unrendered placeholder {placeholder!r}"


def test_docs_scaffold_passes_docs_lint(tmp_path: Path) -> None:
    base = tmp_path / "out"
    result = run(tmp_path, "demo", "--base", str(base), "--no-git", "--docs")
    assert result.returncode == 0, result.stdout + result.stderr

    lint = run_docs_lint(base / "demo")

    assert lint.returncode == 0, lint.stdout + lint.stderr
    assert "ERROR" not in lint.stdout
    assert "WARN" not in lint.stdout  # the ADR reference exists and is concrete


def test_docs_flag_never_edits_an_existing_docs_tree(tmp_path: Path) -> None:
    """--docs is scaffold-time only: an existing page is byte-identical after."""
    base = tmp_path / "out"
    target = base / "demo"
    page = target / "docs" / "reference" / "README.md"
    page.parent.mkdir(parents=True)
    page.write_text("# hand-written reference\n", encoding="utf-8")
    (target / "keep.txt").write_text("keep\n", encoding="utf-8")

    result = run(tmp_path, "demo", "--base", str(base), "--no-git", "--docs", "--force")

    assert result.returncode == 0, result.stdout + result.stderr
    assert page.read_text(encoding="utf-8") == "# hand-written reference\n"
    assert (target / "keep.txt").read_text(encoding="utf-8") == "keep\n"
    # Missing scaffold files are still filled in.
    assert (target / "docs" / "tutorials" / "README.md").is_file()
    assert (target / "docs" / "adr" / "0001-demo.md").is_file()


def test_force_is_idempotent(tmp_path: Path) -> None:
    base = tmp_path / "out"
    target = base / "demo"

    first = run(tmp_path, "demo", "--base", str(base), "--no-git", "--docs")
    assert first.returncode == 0, first.stdout + first.stderr
    before = snapshot(target)

    second = run(tmp_path, "demo", "--base", str(base), "--no-git", "--docs", "--force")

    assert second.returncode == 0, second.stdout + second.stderr
    assert snapshot(target) == before
    assert (target / "docs" / "tutorials" / "README.md").is_file()


# ---------------------------------------------------------------------------
# Naming, refusals, --help
# ---------------------------------------------------------------------------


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


def test_default_base_is_the_current_directory(tmp_path: Path) -> None:
    """No --base: the project is scaffolded under the caller's cwd, not $HOME."""
    result = run(tmp_path, "demo", "--no-git")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "demo" / ".slim" / "spec" / "demo.md").is_file()
    assert (tmp_path / "demo" / "README.md").is_file()
    assert not (tmp_path / ".slim").exists()  # never scattered into the cwd


def test_help_exits_0(tmp_path: Path) -> None:
    result = run(tmp_path, "--help")

    assert result.returncode == 0
    assert "spec-new" in result.stdout
    assert "--docs" in result.stdout
    assert "current directory" in result.stdout
    assert "$HOME/Projects" not in result.stdout


# ---------------------------------------------------------------------------
# .gitignore: existing content preserved, entries appended once
# ---------------------------------------------------------------------------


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
