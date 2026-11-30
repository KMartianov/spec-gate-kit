"""Subprocess tests for bin/docs-lint (contract-only lint + duplicate dod ids).

``docs-lint`` is contract-only: it never requires a docs tree, a Diátaxis
quadrant or an ADR, and it never reads the project's docs policy.  The tests
pin that contract (spec ``docs-lifecycle-p0`` §3.2/§4.2):

* no docs directories at all -> rc 0;
* a missing ADR reference is a WARNING (``adr-reference``), not an ERROR;
* a *referenced* ADR that does not exist is an ERROR (reported once);
* an empty quadrant is not a warning any more;
* a missing file-like ``docs/...`` path is an ERROR;
* placeholder/planned paths (``NNNN-<title>.md``, ``*.md``, ``{a,b}``,
  ``docs/**``, a bare ``docs/reference/``) are ignored;
* the raw spec template itself lints clean (only the ADR warning).

Fixtures are built under ``/tmp/opencode`` (the approved scratch dir) and each
test owns a fresh directory that is removed afterwards.  Stdlib only (plus
pytest for the runner).
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "docs-lint"
DOD_RUN = BIN / "dod-run"
SPEC_STATUS = BIN / "spec-status"
SPEC_TEMPLATE = BIN.parent / "templates" / "spec-template.md"
SCRATCH = Path("/tmp/opencode")

SCOPE_OK = '{"allow": ["src/**"], "deny": []}'


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def workdir():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="docs-lint-test-", dir=str(SCRATCH)))
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def make_project(base: Path, name: str = "proj") -> Path:
    """A bare gated project: only the spec directory is structural."""
    root = base / name
    root.mkdir(parents=True, exist_ok=True)
    return root


def add_adr(root: Path, rel: str = "docs/adr/0001-test.md") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# ADR 1\n", encoding="utf-8")
    return path


def add_spec(
    root: Path,
    slug: str,
    *,
    token: str = "draft",
    dod_ids: tuple[str, ...] | None = ("build",),
    adr_ref: str | None = "docs/adr/0001-test.md",
    create_adr: bool = True,
    body: tuple[str, ...] = (),
) -> Path:
    lines = [f"# {slug}", "", f"- **Статус спецификации:** `{token}`", ""]
    if adr_ref is not None:
        lines += [f"See {adr_ref}.", ""]
        if create_adr:
            add_adr(root, adr_ref)
    lines += [*body, ""]
    lines += ["```scope", SCOPE_OK, "```", ""]
    if dod_ids is not None:
        checks = ", ".join(f'{{"id": "{cid}", "cmd": "true"}}' for cid in dod_ids)
        lines += ["```dod", f'{{"checks": [{checks}]}}', "```", ""]
    spec = root / ".slim" / "spec" / f"{slug}.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text("\n".join(lines), encoding="utf-8")
    return spec


def run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=project,
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# 1. clean project lints clean
# ---------------------------------------------------------------------------


def test_clean_project_no_error(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("alpha_build",))
    add_spec(root, "beta", dod_ids=("beta_build",))

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout


# ---------------------------------------------------------------------------
# 2. docs are optional: no directories, no ADR -> rc 0, one WARNING
# ---------------------------------------------------------------------------


def test_no_docs_directories_is_clean(workdir: Path) -> None:
    """A project with only ``.slim/spec`` is valid: docs are not mandatory."""
    root = make_project(workdir)
    add_spec(root, "alpha", adr_ref=None, dod_ids=("alpha_build",))

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout
    assert "diataxis" not in result.stdout.lower()
    assert not (root / "docs").exists()


def test_adr_absence_is_a_warning_not_an_error(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", adr_ref=None, dod_ids=("alpha_build",))

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "[adr-reference]" in result.stdout
    assert result.stdout.startswith("WARN:")
    assert "ERROR" not in result.stdout


def test_missing_referenced_adr_is_an_error(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", adr_ref="docs/adr/9999-missing.md", create_adr=False)

    result = run(root)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "ERROR" in result.stdout
    assert "[adr-reference]" in result.stdout
    assert "docs/adr/9999-missing.md" in result.stdout
    # A broken ADR is reported once, as adr-reference (not again as docs-path).
    assert "[docs-path]" not in result.stdout


def test_empty_quadrant_has_no_warning(workdir: Path) -> None:
    """An existing quadrant holding only its README is fine (no dirs checks)."""
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("alpha_build",))
    for rel in ("docs/tutorials", "docs/how-to", "docs/reference", "docs/explanation"):
        quadrant = root / rel
        quadrant.mkdir(parents=True, exist_ok=True)
        (quadrant / "README.md").write_text("# index\n", encoding="utf-8")

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "WARN" not in result.stdout  # not even the ADR warning: one exists
    assert "diataxis" not in result.stdout.lower()


# ---------------------------------------------------------------------------
# 3. file-like docs paths are checked; placeholders/plans are not
# ---------------------------------------------------------------------------


def test_missing_file_like_docs_path_is_an_error(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(
        root,
        "alpha",
        body=("See `docs/reference/api.md` for the contract.",),
    )

    result = run(root)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "[docs-path]" in result.stdout
    assert "docs/reference/api.md" in result.stdout


def test_existing_file_like_docs_path_is_clean(workdir: Path) -> None:
    root = make_project(workdir)
    page = root / "docs" / "reference" / "api.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text("# API\n", encoding="utf-8")
    add_spec(root, "alpha", body=("See `docs/reference/api.md`.",))

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout


def test_placeholder_and_planned_paths_are_ignored(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(
        root,
        "alpha",
        adr_ref=None,
        body=(
            (
                "Планы: `docs/adr/NNNN-<title>.md`, `docs/reference/*.md`, "
                "`docs/{a,b}/x.md`, `docs/**`, `docs/reference/`."
            ),
            "Планируемый файл: docs/guides/<slug>/index.md",
        ),
    )

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "[docs-path]" not in result.stdout
    assert "ERROR" not in result.stdout


def test_docs_path_boundary_rejects_longer_components(workdir: Path) -> None:
    """`agent-docs/...` and `project-docs/adr/...` are not `docs/...` tokens."""
    root = make_project(workdir)
    add_spec(
        root,
        "alpha",
        adr_ref=None,
        body=(
            "See `agent-docs/guide.md` and `project-docs/adr/0001-x.md`.",
        ),
    )

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "[docs-path]" not in result.stdout
    assert "ERROR" not in result.stdout
    assert "[adr-reference]" in result.stdout  # absence WARNING, not the fake ADR


def test_raw_template_placeholders_are_ignored(workdir: Path) -> None:
    """The shipped spec template itself lints clean: only the ADR WARNING."""
    root = make_project(workdir)
    spec = root / ".slim" / "spec" / "raw-template.md"
    spec.parent.mkdir(parents=True, exist_ok=True)
    spec.write_text(SPEC_TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout
    assert "[adr-reference]" in result.stdout  # the NNNN placeholder is not a ref
    assert result.stdout.count("WARN:") == 1


# ---------------------------------------------------------------------------
# 4. two contracts sharing a check id -> ERROR naming both
# ---------------------------------------------------------------------------


def test_two_specs_share_check_id(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("build",))
    add_spec(root, "beta", dod_ids=("build",))

    result = run(root)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "ERROR" in result.stdout
    assert "alpha.md" in result.stdout
    assert "beta.md" in result.stdout
    assert "'build'" in result.stdout
    assert "DONE" in result.stdout  # the consequence is explained


def test_no_duplicate_is_silent(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("a_build",))
    add_spec(root, "beta", dod_ids=("b_build",))

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "dod-duplicate" not in result.stdout


# ---------------------------------------------------------------------------
# 5. duplicate id within one spec -> ERROR
# ---------------------------------------------------------------------------


def test_duplicate_within_one_spec(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("build", "build"))

    result = run(root)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "'build'" in result.stdout
    assert "2 times" in result.stdout


# ---------------------------------------------------------------------------
# 6. --spec lints only that file and reports its collisions
# ---------------------------------------------------------------------------


def test_spec_mode_only_that_file(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("shared",))
    add_spec(root, "beta", dod_ids=("shared",))
    # A third, broken spec: its missing-ADR error must NOT appear in --spec mode.
    add_spec(root, "broken", dod_ids=("other",), adr_ref="docs/adr/9999-missing.md", create_adr=False)

    default = run(root)
    assert default.returncode == 1
    assert "broken.md" in default.stdout

    result = run(root, "--spec", "alpha")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "alpha.md" in result.stdout
    assert "beta.md" in result.stdout  # its collision is reported
    assert "'shared'" in result.stdout
    assert "broken.md" not in result.stdout  # not linted at all


def test_spec_mode_accepts_slug_md_and_path(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("alpha_build",))

    assert run(root, "--spec", "alpha").returncode == 0
    assert run(root, "--spec", "alpha.md").returncode == 0
    assert run(root, "--spec", ".slim/spec/alpha.md").returncode == 0


# ---------------------------------------------------------------------------
# 7. --spec with an unknown slug -> nonzero + available list
# ---------------------------------------------------------------------------


def test_spec_unknown_slug(workdir: Path) -> None:
    root = make_project(workdir)
    add_spec(root, "alpha", dod_ids=("alpha_build",))

    result = run(root, "--spec", "does-not-exist")

    assert result.returncode != 0
    assert "no spec matches does-not-exist" in result.stderr
    assert "available" in result.stderr
    assert "alpha" in result.stderr


# ---------------------------------------------------------------------------
# 8. an index file is never linted as a contract
# ---------------------------------------------------------------------------


def test_index_is_not_linted_as_contract(workdir: Path) -> None:
    root = make_project(workdir)
    # Point the index at a missing ADR and give it a scope fence: if it were
    # treated as a contract it would produce an ERROR, but it is an index.
    add_spec(
        root,
        "ROADMAP",
        token="roadmap",
        dod_ids=None,
        adr_ref="docs/adr/9999-missing.md",
        create_adr=False,
    )

    result = run(root)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout


# ---------------------------------------------------------------------------
# 9. sibling tools still import / run
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("tool", [DOD_RUN, SPEC_STATUS])
def test_sibling_tools_import(tool: Path, workdir: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(tool), "--help"],
        cwd=workdir,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# 10. the changed CLIs byte-compile
# ---------------------------------------------------------------------------


def test_changed_clis_compile(tmp_path: Path) -> None:
    import py_compile

    for tool in (CLI, BIN / "spec-approve"):
        out = tmp_path / (tool.name + ".pyc")
        py_compile.compile(str(tool), cfile=str(out), doraise=True)
        assert out.is_file()
