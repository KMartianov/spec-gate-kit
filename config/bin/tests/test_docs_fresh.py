r"""``docs-lifecycle-p0`` §3.1/§3.4/§3.5: docs policy + ``docs-fresh``.

The contract has two halves:

* ``spec_scope.docs_policy(root, strict=False)`` -- a lazy reader of the first
  ``ARCH.md`` ``kit-policy`` fence: default ``{"profile": "none",
  "roots": ["docs"]}``, profiles ``none|draft|release``, safe relative roots
  (no absolute/``~``/``..``/backslash/NUL/empty/``.`` components, no
  ``.git``/``.slim``/``verify``, no files, no nested roots in either order),
  ``PolicyError`` in strict mode and ``profile: "invalid"`` otherwise.
  ``read_kit_policy`` keeps its exact shape and never validates ``docs``.
* ``bin/docs-fresh`` -- a read-only CLI: leading ``doc-meta`` metadata,
  ``stable`` pages pinned to active/archived spec bytes, ``draft``/
  ``deprecated``/``unversioned``, profile severity, release requirements,
  JSON/quiet/exit codes, symlink containment and a byte-identical project
  (including ``__pycache__``) after the run.

Fixtures live under ``/tmp/opencode`` (the approved scratch dir) and are
removed afterwards.  Stdlib + pytest only.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

CLI = BIN / "docs-fresh"
SCRATCH = Path("/tmp/opencode")

DEFAULTS = {"profile": "none", "roots": ["docs"]}


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def workdir():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="docs-fresh-test-", dir=str(SCRATCH)))
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def write_kit_policy(root: Path, body: object) -> None:
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    (Path(root) / "ARCH.md").write_text(
        f"# ARCH.md\n\n```kit-policy\n{text}\n```\n", encoding="utf-8"
    )


def make_project(base: Path, name: str = "proj", policy: object | None = None) -> Path:
    root = base / name
    (root / ".slim" / "spec").mkdir(parents=True, exist_ok=True)
    if policy is not None:
        write_kit_policy(root, policy)
    return root


def write_spec(
    root: Path, slug: str, text: str = "# spec\n", *, archived: bool = False
) -> str:
    """Write a spec and return the sha256 of its exact bytes."""
    directory = root / ".slim" / "spec"
    if archived:
        directory = directory / "archive"
    directory.mkdir(parents=True, exist_ok=True)
    payload = text.encode("utf-8")
    (directory / f"{slug}.md").write_bytes(payload)
    return hashlib.sha256(payload).hexdigest()


def write_page(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def meta(status: str, sources: object = None, reviewed: str | None = None) -> str:
    body: dict[str, object] = {"status": status}
    if sources is not None:
        body["sources"] = sources
    if reviewed is not None:
        body["reviewed"] = reviewed
    return "```doc-meta\n" + json.dumps(body) + "\n```\n"


def stable_page(digest: str, slug: str = "alpha", title: str = "# Guide\n") -> str:
    return meta("stable", [{"spec": slug, "spec_sha256": digest}]) + "\n" + title


def run(project: Path, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=str(cwd if cwd is not None else project),
        capture_output=True,
        text=True,
    )


def report(project: Path, *args: str, cwd: Path | None = None) -> tuple[int, dict]:
    result = run(project, "--json", *args, cwd=cwd)
    assert result.stdout, result.stderr
    return result.returncode, json.loads(result.stdout)


def page_map(data: dict) -> dict[str, dict]:
    return {row["path"]: row for row in data["pages"]}


def checks(rows: list[dict]) -> list[str]:
    return [row["check"] for row in rows]


# ---------------------------------------------------------------------------
# §3.1 docs_policy
# ---------------------------------------------------------------------------


def test_docs_policy_defaults_when_absent_or_unrelated(tmp_path: Path) -> None:
    assert spec_scope.docs_policy(tmp_path) == DEFAULTS

    (tmp_path / "ARCH.md").write_text("# ARCH.md\n\nno fence here\n", encoding="utf-8")
    assert spec_scope.docs_policy(tmp_path) == DEFAULTS

    write_kit_policy(tmp_path, {"retention": {"default": "task"}})
    assert spec_scope.docs_policy(tmp_path) == DEFAULTS

    write_kit_policy(tmp_path, {"docs": {}})
    assert spec_scope.docs_policy(tmp_path) == DEFAULTS

    write_kit_policy(tmp_path, {"docs": {"profile": "draft"}})
    assert spec_scope.docs_policy(tmp_path) == {"profile": "draft", "roots": ["docs"]}


@pytest.mark.parametrize("profile", ["none", "draft", "release"])
def test_docs_policy_reads_each_profile(tmp_path: Path, profile: str) -> None:
    write_kit_policy(tmp_path, {"docs": {"profile": profile, "roots": ["docs"]}})
    assert spec_scope.docs_policy(tmp_path) == {"profile": profile, "roots": ["docs"]}


def test_docs_policy_normalizes_and_dedupes_roots(tmp_path: Path) -> None:
    write_kit_policy(tmp_path, {"docs": {"roots": ["docs/", "docs//", "docs"]}})
    assert spec_scope.docs_policy(tmp_path)["roots"] == ["docs"]

    write_kit_policy(tmp_path, {"docs": {"roots": ["docs/", "documentation/"]}})
    assert spec_scope.docs_policy(tmp_path)["roots"] == ["docs", "documentation"]


def test_docs_policy_allows_docs_and_documentation(tmp_path: Path) -> None:
    # ``docs`` is the only GOV-2 root; ``documentation`` is allowed and is not
    # GOV-2.  Both are safe roots and do not overlap.
    write_kit_policy(tmp_path, {"docs": {"roots": ["docs", "documentation"]}})
    assert spec_scope.docs_policy(tmp_path) == {
        "profile": "none",
        "roots": ["docs", "documentation"],
    }


def test_docs_policy_prospective_root_is_valid(tmp_path: Path) -> None:
    write_kit_policy(tmp_path, {"docs": {"roots": ["documentation"]}})
    assert not (tmp_path / "documentation").exists()
    assert spec_scope.docs_policy(tmp_path)["roots"] == ["documentation"]


@pytest.mark.parametrize(
    "body",
    [
        {"docs": {"profile": "bogus"}},
        {"docs": {"profile": 1}},
        {"docs": {"profile": None}},
        {"docs": "release"},
        {"docs": None},
        {"docs": {"roots": "docs"}},
        {"docs": {"roots": []}},
        {"docs": {"roots": [1]}},
    ],
)
def test_docs_policy_rejects_invalid_values(tmp_path: Path, body: object) -> None:
    write_kit_policy(tmp_path, body)
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid"
    assert policy["roots"] == []
    assert policy["invalid"]
    with pytest.raises(spec_scope.PolicyError, match="kit-policy.docs"):
        spec_scope.docs_policy(tmp_path, strict=True)


@pytest.mark.parametrize(
    ("root_value", "fragment"),
    [
        ("/absolute/docs", "absolute"),
        ("~/docs", "~"),
        ("..", ".."),
        ("docs/../elsewhere", ".."),
        ("docs\\win", "POSIX"),
        ("docs\x00nested", "NUL"),
        ("", "empty"),
        (".", "'.'"),
        ("./docs", "'.'"),
        ("docs/./nested", "'.'"),
        ("docs//nested", "empty"),
        (".slim", ".slim"),
        (".slim/spec", ".slim"),
        (".slim/drafts/docs", ".slim"),
        ("verify", "verify"),
        ("verify/docs", "verify"),
        (".git", ".git"),
        (".git/docs", ".git"),
        ("docs/.git", ".git"),
    ],
)
def test_docs_policy_rejects_unsafe_roots(
    tmp_path: Path, root_value: str, fragment: str
) -> None:
    write_kit_policy(tmp_path, {"docs": {"roots": [root_value]}})
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid", root_value
    assert fragment in policy["invalid"], policy["invalid"]
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.docs_policy(tmp_path, strict=True)


@pytest.mark.parametrize(
    "roots",
    [
        ["docs", "docs/reference"],
        ["docs/reference", "docs"],
        ["documentation", "documentation/guides/deep"],
        ["documentation/guides/deep", "documentation"],
    ],
)
def test_docs_policy_rejects_nested_roots_in_both_orders(
    tmp_path: Path, roots: list[str]
) -> None:
    write_kit_policy(tmp_path, {"docs": {"roots": roots}})
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid", roots
    assert "overlap" in policy["invalid"]
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.docs_policy(tmp_path, strict=True)


def test_docs_policy_rejects_file_roots(tmp_path: Path) -> None:
    (tmp_path / "docs").write_text("not a directory\n", encoding="utf-8")
    write_kit_policy(tmp_path, {"docs": {"roots": ["docs"]}})
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid"
    assert "not a file" in policy["invalid"]

    # A missing child of an existing file can never become a directory.
    write_kit_policy(tmp_path, {"docs": {"roots": ["docs/nested"]}})
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid"
    assert "not a file" in policy["invalid"]


def test_docs_policy_invalid_json_is_lazy_but_strict_raises(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text(
        "# ARCH.md\n\n```kit-policy\n{broken\n```\n", encoding="utf-8"
    )
    policy = spec_scope.docs_policy(tmp_path)
    assert policy["profile"] == "invalid"
    assert policy["roots"] == []
    with pytest.raises(spec_scope.PolicyError, match="kit-policy"):
        spec_scope.docs_policy(tmp_path, strict=True)


def test_docs_policy_is_independent_of_other_policies(tmp_path: Path) -> None:
    # A broken docs block must not break retention/freshness/lane...
    write_kit_policy(
        tmp_path,
        {
            "retention": {"default": "task"},
            "freshness": {"model": "hybrid"},
            "docs": {"profile": "bogus"},
        },
    )
    assert spec_scope.read_kit_policy(tmp_path)["retention"] == {"default": "task"}
    assert spec_scope.freshness_model(tmp_path) == "hybrid"
    assert spec_scope.lane_policy(tmp_path)["mode"] == "none"
    assert spec_scope.docs_policy(tmp_path)["profile"] == "invalid"

    # ...and a broken retention/lane must not break docs.
    write_kit_policy(
        tmp_path,
        {
            "retention": {"default": "weekly"},
            "lane": {"mode": "bogus"},
            "docs": {"profile": "release"},
        },
    )
    assert spec_scope.docs_policy(tmp_path)["profile"] == "release"
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.read_kit_policy(tmp_path)
    assert spec_scope.lane_policy(tmp_path)["mode"] == "invalid"


def test_read_kit_policy_shape_is_unchanged(tmp_path: Path) -> None:
    assert spec_scope.read_kit_policy(tmp_path) == {
        "retention": {"default": "task"},
        "freshness": {"model": "hybrid"},
    }

    write_kit_policy(tmp_path, {"docs": {"profile": "release", "roots": ["documentation"]}})
    policy = spec_scope.read_kit_policy(tmp_path)
    assert policy["retention"] == {"default": "task"}
    assert policy["freshness"] == {"model": "hybrid"}
    # Unknown top-level keys stay preserved exactly as written (frozen shape).
    assert policy["docs"] == {"profile": "release", "roots": ["documentation"]}


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: stable pages
# ---------------------------------------------------------------------------


def test_stable_active_spec_is_ok(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ERROR" not in result.stdout
    assert "WARN" not in result.stdout

    code, data = report(root)
    assert code == 0
    assert set(data) == {"root", "profile", "roots", "pages", "errors", "warnings"}
    assert data["root"] == str(root.resolve())
    assert data["profile"] == "none"
    assert data["roots"] == [{"path": "docs", "exists": True}]
    assert data["pages"] == [
        {"path": "docs/reference/guide.md", "status": "stable", "result": "ok"}
    ]
    assert data["errors"] == []
    assert data["warnings"] == []


def test_stable_archived_spec_is_ok(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "retired", archived=True)
    write_page(root, "docs/guide.md", stable_page(digest, slug="retired"))

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/guide.md"]["result"] == "ok"


def test_stable_hash_mismatch_is_stale(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha", "# alpha v1\n")
    write_page(root, "docs/guide.md", stable_page(digest))
    write_spec(root, "alpha", "# alpha v2 (edited)\n")

    result = run(root)
    assert result.returncode == 1
    assert "doc-stale" in result.stdout

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "stale"
    assert checks(data["errors"]) == ["doc-stale"]
    assert "spec_sha256 is stale" in data["errors"][0]["message"]


def test_stable_missing_source_is_stale(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(
        root,
        "docs/guide.md",
        meta("stable", [{"spec": "ghost", "spec_sha256": "0" * 64}]) + "# Guide\n",
    )

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "stale"
    assert checks(data["errors"]) == ["doc-stale"]
    assert "source spec not found" in data["errors"][0]["message"]


@pytest.mark.parametrize(
    "sources",
    [None, []],
    ids=["missing-key", "empty-list"],
)
def test_stable_without_sources_is_stale(workdir: Path, sources: object) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", meta("stable", sources) + "# Guide\n")

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "stale"
    assert checks(data["errors"]) == ["doc-stale"]


@pytest.mark.parametrize(
    ("sources", "fragment"),
    [
        ("not-a-list", "'sources' must be a list"),
        ([1], "must be a JSON object"),
        ([{"spec": "bad/slug", "spec_sha256": "0" * 64}], ".spec must match"),
        ([{"spec": "../escape", "spec_sha256": "0" * 64}], ".spec must match"),
        ([{"spec": "alpha", "spec_sha256": "A" * 64}], "64 lowercase hex"),
        ([{"spec": "alpha", "spec_sha256": "abc"}], "64 lowercase hex"),
        ([{"spec": "alpha", "spec_sha256": None}], "64 lowercase hex"),
    ],
)
def test_stable_with_invalid_source_shape_is_invalid(
    workdir: Path, sources: object, fragment: str
) -> None:
    root = make_project(workdir)
    write_spec(root, "alpha")
    write_page(root, "docs/guide.md", meta("stable", sources) + "# Guide\n")

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "invalid"
    assert "doc-invalid" in checks(data["errors"])
    assert any(fragment in row["message"] for row in data["errors"]), data["errors"]


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: draft / deprecated / unversioned
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("profile", [None, "draft"])
def test_draft_page_is_ok_under_none_and_draft(workdir: Path, profile: str | None) -> None:
    root = make_project(workdir, policy={"docs": {"profile": profile}} if profile else None)
    write_page(root, "docs/guide.md", meta("draft", reviewed="2026-11-30") + "# Guide\n")

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/guide.md"] == {
        "path": "docs/guide.md",
        "status": "draft",
        "result": "draft",
    }
    assert data["errors"] == []
    assert data["warnings"] == []


def test_deprecated_page_ignores_sources(workdir: Path) -> None:
    root = make_project(workdir)
    # A deliberately broken source: draft/deprecated are never hash-checked.
    write_page(
        root,
        "docs/old.md",
        meta("deprecated", [{"spec": "ghost", "spec_sha256": "nope"}]) + "# Old\n",
    )

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/old.md"]["status"] == "deprecated"
    assert page_map(data)["docs/old.md"]["result"] == "deprecated"
    assert data["errors"] == []


@pytest.mark.parametrize("profile", [None, "draft"])
def test_unversioned_is_a_warning_under_none_and_draft(
    workdir: Path, profile: str | None
) -> None:
    root = make_project(workdir, policy={"docs": {"profile": profile}} if profile else None)
    write_page(root, "docs/guide.md", "# Guide\n")

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "doc-unversioned" in result.stdout
    assert "WARN" in result.stdout

    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/guide.md"] == {
        "path": "docs/guide.md",
        "status": None,
        "result": "unversioned",
    }
    assert data["errors"] == []
    assert checks(data["warnings"]) == ["doc-unversioned"]


def test_unversioned_is_an_error_under_release(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    write_page(root, "docs/guide.md", "# Guide\n")

    result = run(root)
    assert result.returncode == 1
    code, data = report(root)
    assert code == 1
    assert "doc-unversioned" in checks(data["errors"])
    assert page_map(data)["docs/guide.md"]["result"] == "unversioned"


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: release requirements
# ---------------------------------------------------------------------------


def test_release_missing_root_is_an_error(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})

    result = run(root)
    assert result.returncode == 1
    code, data = report(root)
    assert code == 1
    assert data["roots"] == [{"path": "docs", "exists": False}]
    assert "release-root" in checks(data["errors"])
    assert "release-stable" in checks(data["errors"])


def test_release_empty_root_is_an_error(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    (root / "docs").mkdir()

    code, data = report(root)
    assert code == 1
    assert "release-root" in checks(data["errors"])
    assert "release-stable" in checks(data["errors"])


def test_release_readme_only_root_is_not_empty_but_not_stable(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    write_page(root, "docs/README.md", "# Index\n")

    code, data = report(root)
    assert code == 1
    # The index is skipped as a page, but the root is not empty.
    assert "release-root" not in checks(data["errors"])
    assert "release-stable" in checks(data["errors"])
    assert data["pages"] == []


def test_release_with_a_stable_page_is_clean(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert data["errors"] == []


def test_release_draft_page_is_a_warning(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))
    write_page(root, "docs/guides/wip.md", meta("draft") + "# WIP\n")

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert checks(data["warnings"]) == ["doc-draft"]
    assert data["warnings"][0]["file"] == "docs/guides/wip.md"


def test_release_unversioned_does_not_trigger_release_stable(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "release"}})
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))
    write_page(root, "docs/notes/old.md", "# Old\n")

    code, data = report(root)
    assert code == 1
    assert "doc-unversioned" in checks(data["errors"])
    assert "release-stable" not in checks(data["errors"])


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: policy / metadata errors
# ---------------------------------------------------------------------------


def test_invalid_policy_is_exit_2_with_one_clean_message(workdir: Path) -> None:
    root = make_project(workdir, policy={"docs": {"profile": "bogus"}})

    result = run(root)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "invalid 'kit-policy.docs'" in result.stderr

    # The same failure in JSON mode must not print a misleading empty report.
    result = run(root, "--json")
    assert result.returncode == 2
    assert result.stdout == ""
    assert "invalid 'kit-policy.docs'" in result.stderr


def test_invalid_leading_json_is_invalid(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", "```doc-meta\n{broken\n```\n\n# Guide\n")

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "invalid"
    assert "doc-invalid" in checks(data["errors"])


def test_non_object_leading_metadata_is_invalid(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", "```doc-meta\n[]\n```\n\n# Guide\n")

    code, data = report(root)
    assert code == 1
    assert "doc-invalid" in checks(data["errors"])
    assert page_map(data)["docs/guide.md"]["result"] == "invalid"


@pytest.mark.parametrize(
    "body",
    ["{}", '{"status": null}', '{"status": 3}', '{"status": "bogus"}'],
)
def test_invalid_leading_status_is_invalid(workdir: Path, body: str) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", f"```doc-meta\n{body}\n```\n\n# Guide\n")

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "invalid"
    assert "doc-invalid" in checks(data["errors"])


def test_two_leading_doc_meta_blocks_are_ambiguous(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha")
    write_page(
        root,
        "docs/guide.md",
        meta("stable", [{"spec": "alpha", "spec_sha256": digest}])
        + "\n"
        + meta("draft")
        + "\n# Guide\n",
    )

    code, data = report(root)
    assert code == 1
    assert page_map(data)["docs/guide.md"]["result"] == "invalid"
    assert "doc-invalid" in checks(data["errors"])
    assert "before the first heading" in data["errors"][0]["message"]


def test_post_heading_example_is_ignored(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(
        root,
        "docs/schema.md",
        "# Schema\n\nThe example below is prose, not metadata:\n\n"
        '```doc-meta\n{"status": "bogus"}\n```\n',
    )

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/schema.md"]["result"] == "unversioned"
    assert data["errors"] == []


def test_doc_meta_after_another_leading_fence_is_ignored(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(
        root,
        "docs/guide.md",
        "```bash\necho hi\n```\n\n```doc-meta\n{\"status\": \"bogus\"}\n```\n\n# Guide\n",
    )

    code, data = report(root)
    assert code == 0
    assert page_map(data)["docs/guide.md"]["result"] == "unversioned"
    assert "doc-invalid" not in checks(data["errors"])


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: skips, roots, symlinks
# ---------------------------------------------------------------------------


def test_adr_and_top_level_readme_are_skipped(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(root, "docs/README.md", "```doc-meta\n{broken\n```\n")
    write_page(root, "docs/adr/0001-x.md", "```doc-meta\n{broken\n```\n")
    write_page(root, "docs/adr/deep/0002-y.md", "```doc-meta\n{broken\n```\n")
    write_page(root, "docs/guide.md", "# Guide\n")

    code, data = report(root)
    assert code == 0
    assert [row["path"] for row in data["pages"]] == ["docs/guide.md"]
    assert data["errors"] == []


@pytest.mark.parametrize(
    "rel_dir",
    [
        "docs/archive",
        "docs/_archive",
        "docs/node_modules",
        "docs/__pycache__",
        "docs/.git",
        "docs/sub/archive",
    ],
)
def test_archive_and_cache_components_are_skipped(workdir: Path, rel_dir: str) -> None:
    root = make_project(workdir)
    write_page(root, f"{rel_dir}/page.md", "```doc-meta\n{broken\n```\n")
    write_page(root, "docs/guide.md", "# Guide\n")

    code, data = report(root)
    assert code == 0
    assert [row["path"] for row in data["pages"]] == ["docs/guide.md"]


def test_roots_come_from_arch(workdir: Path) -> None:
    root = make_project(
        workdir, policy={"docs": {"profile": "none", "roots": ["documentation"]}}
    )
    digest = write_spec(root, "alpha")
    write_page(root, "documentation/guide.md", stable_page(digest))
    # A broken page under the default root must not be scanned.
    write_page(root, "docs/broken.md", "```doc-meta\n{broken\n```\n")

    code, data = report(root)
    assert code == 0
    assert data["roots"] == [{"path": "documentation", "exists": True}]
    assert [row["path"] for row in data["pages"]] == ["documentation/guide.md"]
    assert data["errors"] == []


def test_multiple_roots_are_reported_in_order(workdir: Path) -> None:
    root = make_project(
        workdir,
        policy={"docs": {"profile": "none", "roots": ["docs", "documentation"]}},
    )
    write_page(root, "docs/a.md", "# A\n")
    write_page(root, "documentation/b.md", "# B\n")

    code, data = report(root)
    assert code == 0
    assert data["roots"] == [
        {"path": "docs", "exists": True},
        {"path": "documentation", "exists": True},
    ]
    assert [row["path"] for row in data["pages"]] == ["docs/a.md", "documentation/b.md"]
    assert len(data["warnings"]) == 2


def test_symlinked_page_outside_the_project_is_exit_2(workdir: Path) -> None:
    root = make_project(workdir)
    outside = workdir / "outside.md"
    outside.write_text("# Outside\n", encoding="utf-8")
    (root / "docs").mkdir()
    os.symlink(outside, root / "docs" / "leak.md")

    result = run(root)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "outside the project root" in result.stderr


def test_symlinked_root_outside_the_project_is_exit_2(workdir: Path) -> None:
    root = make_project(workdir)
    elsewhere = workdir / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "guide.md").write_text("# Guide\n", encoding="utf-8")
    os.symlink(elsewhere, root / "docs")

    result = run(root)
    assert result.returncode == 2
    assert result.stdout == ""
    assert "outside the project root" in result.stderr


def test_symlinked_page_inside_the_project_is_scanned(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha")
    write_page(root, "docs/real.md", stable_page(digest))
    os.symlink(root / "docs" / "real.md", root / "docs" / "alias.md")

    code, data = report(root)
    assert code == 0
    assert {row["path"]: row["result"] for row in data["pages"]} == {
        "docs/alias.md": "ok",
        "docs/real.md": "ok",
    }


# ---------------------------------------------------------------------------
# §3.4 docs-fresh: JSON / quiet / exit codes / read-only
# ---------------------------------------------------------------------------


def test_json_quiet_empties_warnings_but_keeps_the_report(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", "# Guide\n")

    code, data = report(root, "--quiet")
    assert code == 0
    assert data["warnings"] == []
    assert data["errors"] == []
    assert [row["path"] for row in data["pages"]] == ["docs/guide.md"]
    assert data["profile"] == "none"


def test_quiet_human_suppresses_warnings_only(workdir: Path) -> None:
    root = make_project(workdir)
    write_page(root, "docs/guide.md", "# Guide\n")

    clean = run(root, "--quiet")
    assert clean.returncode == 0
    assert clean.stdout == ""

    write_page(root, "docs/broken.md", "```doc-meta\n{\"status\": \"bogus\"}\n```\n")
    broken = run(root, "--quiet")
    assert broken.returncode == 1
    assert "ERROR:" in broken.stdout
    assert "WARN:" not in broken.stdout


def test_help_and_usage_errors(workdir: Path) -> None:
    help_result = run(workdir, "--help")
    assert help_result.returncode == 0
    assert "Usage:" in help_result.stdout

    unknown = run(workdir, "--bogus")
    assert unknown.returncode == 2
    assert "unknown option" in unknown.stderr

    extra = run(workdir, "one", "two")
    assert extra.returncode == 2
    assert "unexpected argument" in extra.stderr

    missing = run(workdir, "does-not-exist")
    assert missing.returncode == 2
    assert "path not found" in missing.stderr


def test_no_project_root_is_exit_2(workdir: Path) -> None:
    result = run(workdir)
    assert result.returncode == 2
    assert "no project root" in result.stderr


def test_root_discovery_from_subdirectory_and_path_argument(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))

    from_subdir = run(root, "--json", cwd=root / "docs" / "reference")
    assert from_subdir.returncode == 0, from_subdir.stderr
    assert json.loads(from_subdir.stdout)["root"] == str(root.resolve())

    from_outside = run(root, "--json", str(root / "docs"), cwd=workdir)
    assert from_outside.returncode == 0, from_outside.stderr
    assert json.loads(from_outside.stdout)["root"] == str(root.resolve())


def _snapshot(path: Path) -> dict[str, tuple[int, int, bytes | None]]:
    """Byte+size+mtime snapshot of a tree, directories included."""
    rows: dict[str, tuple[int, int, bytes | None]] = {}
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames.sort()
        directory = Path(dirpath)
        rel_dir = directory.relative_to(path)
        stat = directory.stat()
        rows[rel_dir.as_posix() + "/"] = (stat.st_size, stat.st_mtime_ns, None)
        for name in sorted(filenames):
            file = directory / name
            stat = file.stat()
            rows[(rel_dir / name).as_posix()] = (stat.st_size, stat.st_mtime_ns, file.read_bytes())
    return rows


def test_run_is_read_only_including_pycache(workdir: Path) -> None:
    root = make_project(workdir)
    digest = write_spec(root, "alpha")
    write_page(root, "docs/reference/guide.md", stable_page(digest))
    write_page(root, "docs/guide.md", "# Guide\n")

    project_before = _snapshot(root)
    bin_before = _snapshot(BIN)

    result = run(root, "--json")
    assert result.returncode == 0, result.stdout + result.stderr

    assert _snapshot(root) == project_before
    # ``sys.dont_write_bytecode`` keeps config/bin/__pycache__ untouched.
    assert _snapshot(BIN) == bin_before
