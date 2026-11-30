"""Tests for bin/spec-revoke, driving the CLI as a subprocess.

Every invocation passes ``--approvals-dir <fixture>/approvals`` where the fixture
lives under ``/tmp/opencode`` so the real
``~/.local/share/opencode/approvals`` store is never touched.  Approvals are
hand-crafted here (matching the documented record schema) instead of calling
``spec-approve``: the tests stay independent of that file and exercise the
reader/writer contract directly.  Stdlib only (plus pytest for the runner).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1]
CLI = BIN / "spec-revoke"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

FIXTURE_BASE = Path("/tmp/opencode/spec-revoke-tests")

SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
DOD_OK = '{"checks": [{"id": "smoke", "cmd": "true"}]}'
STAMP = "2020-01-01T00:00:00+00:00"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture
def ws():
    """A unique throwaway workspace under /tmp/opencode, removed afterwards."""
    base = FIXTURE_BASE / f"{os.getpid()}-{uuid.uuid4().hex[:10]}"
    base.mkdir(parents=True, exist_ok=True)
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(Path(path).read_bytes())


def snapshot(root: Path) -> dict[str, str]:
    """Recursive ``relative path -> sha256`` snapshot (directories marked)."""
    if not root.exists():
        return {}
    out: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        out[rel] = "<dir>" if path.is_dir() else sha_file(path)
    return out


def make_draft(path: Path) -> Path:
    lines = [
        "# Test spec",
        "",
        "- **Статус спецификации:** `draft`   <!-- draft | approved -->",
        "",
        "```scope",
        SCOPE_OK,
        "```",
        "",
        "```dod",
        DOD_OK,
        "```",
        "",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def approve_in_place(project: Path, spec: Path, approvals: Path) -> Path:
    """Flip ``spec`` to approved and write its matching record; return the record."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace(
        "\n\n```scope",
        f"\n- **Утверждено:** {STAMP} (human)\n\n```scope",
        1,
    )
    spec.write_text(text, encoding="utf-8")

    record = {
        "root": str(project.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    rec_dir = approvals / spec_scope.root_hash(project.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    rec_file = rec_dir / f"{spec.stem}.json"
    rec_file.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rec_file


def run(project: Path, approvals: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args, "--approvals-dir", str(approvals)],
        cwd=project,
        capture_output=True,
        text=True,
    )


# ---------------------------------------------------------------------------
# P0 regression: revoking one spec must never wipe another's approval
# ---------------------------------------------------------------------------


def test_p0_revoke_one_keeps_other_approval(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    first = make_draft(spec_dir / "alpha.md")
    second = make_draft(spec_dir / "beta.md")
    first_rec = approve_in_place(project, first, approvals)
    second_rec = approve_in_place(project, second, approvals)
    second_bytes = second_rec.read_bytes()
    second_spec_bytes = second.read_bytes()

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    # the other spec's record survives byte-for-byte ...
    assert second_rec.is_file()
    assert second_rec.read_bytes() == second_bytes
    assert sha_file(second_rec) == sha_bytes(second_bytes)
    # ... and still validates through the shared reader
    found_path, record = spec_scope.find_valid_approval(
        project.resolve(), second.resolve(), approvals
    )
    assert record is not None
    assert found_path == second_rec
    # ... and the other spec file itself is untouched
    assert second.read_bytes() == second_spec_bytes
    assert "`approved`" in second.read_text(encoding="utf-8")
    assert "- **Утверждено:**" in second.read_text(encoding="utf-8")

    # the targeted spec is gone from the store and back to draft
    assert not first_rec.exists()
    assert "`draft`" in first.read_text(encoding="utf-8")
    assert "- **Утверждено:**" not in first.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# Only the matching record is removed; foreign records stay byte-identical
# ---------------------------------------------------------------------------


def test_only_matching_record_is_removed(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    for name in ("alpha", "beta", "gamma"):
        spec = make_draft(spec_dir / f"{name}.md")
        approve_in_place(project, spec, approvals)

    before = {str(p): sha_file(p) for p in sorted(approvals.rglob("*.json"))}
    assert len(before) == 3

    result = run(project, approvals, "beta")
    assert result.returncode == 0, result.stderr

    after = {str(p): sha_file(p) for p in sorted(approvals.rglob("*.json"))}
    assert str(approvals / spec_scope.root_hash(project.resolve()) / "beta.json") not in after
    assert set(after) == {k for k in before if not k.endswith("/beta.json")}
    for path in after:
        assert after[path] == before[path]

    # a foreign record is never unlinked even when a malformed JSON record exists
    rec_dir = approvals / spec_scope.root_hash(project.resolve())
    junk = rec_dir / "not-json.json"
    junk.write_text("{ this is not json", encoding="utf-8")
    again = run(project, approvals, "alpha")
    assert again.returncode == 0, again.stderr
    assert junk.read_bytes() == b"{ this is not json"


# ---------------------------------------------------------------------------
# No-arg default / --all: every active contract, then idempotent
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["noarg", "all"])
def test_revoke_all_modes(ws: Path, mode: str) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    beta = make_draft(spec_dir / "beta.md")
    roadmap = make_draft(spec_dir / "ROADMAP.md")
    roadmap.write_text(
        roadmap.read_text(encoding="utf-8").replace("`draft`", "`roadmap`", 1),
        encoding="utf-8",
    )
    approve_in_place(project, alpha, approvals)
    approve_in_place(project, beta, approvals)

    args = [] if mode == "noarg" else ["--all"]
    result = run(project, approvals, *args)

    assert result.returncode == 0, result.stderr
    assert "revoking spec:" in result.stdout
    assert "`draft`" in alpha.read_text(encoding="utf-8")
    assert "`draft`" in beta.read_text(encoding="utf-8")
    # the index is not a contract: untouched
    assert "`roadmap`" in roadmap.read_text(encoding="utf-8")
    assert list(approvals.rglob("*.json")) == []


def test_second_run_is_idempotent(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    approve_in_place(project, alpha, approvals)

    assert run(project, approvals).returncode == 0
    second = run(project, approvals)

    assert second.returncode == 0, second.stderr
    assert "nothing to revert" in second.stdout


def test_all_conflicts_with_positional(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    make_draft(spec_dir / "alpha.md")

    result = run(project, approvals, "alpha", "--all")
    assert result.returncode == 1
    assert "cannot be combined" in result.stderr


# ---------------------------------------------------------------------------
# --list is read-only
# ---------------------------------------------------------------------------


def test_list_is_read_only(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    beta = make_draft(spec_dir / "beta.md")
    approve_in_place(project, alpha, approvals)
    approve_in_place(project, beta, approvals)

    before = snapshot(ws)
    result = run(project, approvals, "--list")

    assert result.returncode == 0, result.stderr
    assert snapshot(ws) == before
    assert "would revoke" in result.stdout
    assert "would remove approval record" in result.stdout
    assert "`approved`" in alpha.read_text(encoding="utf-8")
    assert "`approved`" in beta.read_text(encoding="utf-8")


def test_list_with_positional_is_read_only(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    approve_in_place(project, alpha, approvals)

    before = snapshot(ws)
    result = run(project, approvals, "alpha", "--list")

    assert result.returncode == 0, result.stderr
    assert snapshot(ws) == before
    assert "alpha" in result.stdout


# ---------------------------------------------------------------------------
# Target resolution
# ---------------------------------------------------------------------------


def test_bare_slug_target(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    approve_in_place(project, alpha, approvals)

    result = run(project, approvals, "alpha")
    assert result.returncode == 0, result.stderr
    assert "`draft`" in alpha.read_text(encoding="utf-8")


def test_directory_target(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    beta = make_draft(spec_dir / "beta.md")
    archives = make_draft(spec_dir / "archive" / "old.md")
    approve_in_place(project, alpha, approvals)
    approve_in_place(project, beta, approvals)

    result = run(project, approvals, str(spec_dir))
    assert result.returncode == 0, result.stderr
    assert "`draft`" in alpha.read_text(encoding="utf-8")
    assert "`draft`" in beta.read_text(encoding="utf-8")
    # archive/** is never expanded by a directory target
    assert not archives.exists() or "`draft`" in archives.read_text(encoding="utf-8")


def test_missing_target_exits_1_with_slugs(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    make_draft(spec_dir / "alpha.md")

    result = run(project, approvals, "does-not-exist")

    assert result.returncode == 1
    assert "available slugs" in result.stderr
    assert "alpha" in result.stderr


def test_no_project_root_exits_2(ws: Path) -> None:
    sandbox = ws / "sandbox"
    (sandbox / ".git").mkdir(parents=True)
    approvals = ws / "approvals"

    result = run(sandbox, approvals)

    assert result.returncode == 2
    assert "no project root" in result.stderr


def test_help_exits_0(ws: Path) -> None:
    result = run(ws, ws / "approvals", "--help")
    assert result.returncode == 0
    assert "spec-revoke" in result.stdout


# ---------------------------------------------------------------------------
# Revert invalidates evidence but never deletes it
# ---------------------------------------------------------------------------


def test_revert_does_not_touch_verify(ws: Path) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    approve_in_place(project, alpha, approvals)

    verify_dir = project / "verify"
    verify_dir.mkdir(parents=True)
    evidence = verify_dir / "smoke.json"
    evidence.write_text(
        json.dumps(
            {
                "check": "smoke",
                "cmd": "true",
                "exit_code": 0,
                "spec": str(alpha.resolve()),
                "spec_sha256": sha_file(alpha),
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    before = evidence.read_bytes()

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert evidence.read_bytes() == before
    assert "verify" in result.stderr.lower()
    assert "stale" in result.stderr.lower()


# ---------------------------------------------------------------------------
# Bare-token status line (no backticks): legacy/hand-edited approval
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("status_line", "expected"),
    [
        ("- **Статус спецификации:** approved", "- **Статус спецификации:** `draft`"),
        (
            "-   **Статус спецификации:**   approved   ",
            "-   **Статус спецификации:**   `draft`",
        ),
    ],
)
def test_bare_approved_token_is_reverted(ws: Path, status_line: str, expected: str) -> None:
    project = ws / "proj"
    spec_dir = project / ".slim" / "spec"
    approvals = ws / "approvals"
    alpha = make_draft(spec_dir / "alpha.md")
    rec = approve_in_place(project, alpha, approvals)

    text = alpha.read_text(encoding="utf-8")
    text = text.replace(
        "- **Статус спецификации:** `approved`   <!-- draft | approved -->",
        f"{status_line}   <!-- draft | approved -->",
        1,
    )
    assert "`approved`" not in text.split("<!--", 1)[0]
    alpha.write_text(text, encoding="utf-8")

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    updated = alpha.read_text(encoding="utf-8")
    status_lines = [
        line.strip()
        for line in updated.split("<!--", 1)[0].splitlines()
        if "Статус спецификации" in line
    ]
    assert status_lines == [expected.strip()]
    assert "- **Утверждено:**" not in updated
    assert not rec.exists()


# ---------------------------------------------------------------------------
# Repo-scoped stores: main <-> lane revocation (worktree-lanes-p0 §3.4)
# ---------------------------------------------------------------------------

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )


def commit_all(root: Path) -> None:
    git(root, "add", "-A")
    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-q",
        "-m",
        "fixture",
    )


def make_repo(ws: Path, *, name: str = "proj") -> Path:
    """A committed git repository with one draft contract (alpha)."""
    root = ws / name
    make_draft(root / ".slim" / "spec" / "alpha.md")
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("# app\n", encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    return root


def add_lane(root: Path, path: Path, branch: str = "lane/one") -> Path:
    git(root, "worktree", "add", "-q", "-b", branch, str(path))
    return path


def legacy_record(
    project_root: Path,
    approvals: Path,
    spec: Path,
    *,
    recorded_spec: str | None = None,
) -> Path:
    """A pre-contract record in that project root's own root-hash store."""
    record = {
        "root": str(Path(project_root).resolve()),
        "spec": recorded_spec if recorded_spec is not None else str(Path(spec).resolve()),
        "spec_sha256": sha_file(spec),
        "task": Path(spec).stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    rec_dir = approvals / spec_scope.root_hash(Path(project_root).resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    record_file = rec_dir / f"{Path(spec).stem}.json"
    record_file.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record_file


def test_main_revoke_removes_a_live_lane_legacy_record(ws: Path) -> None:
    root = make_repo(ws)
    lane = add_lane(root, ws / "lane")
    approvals = ws / "approvals"
    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    lane_alpha = legacy_record(lane, approvals, lane_spec)
    lane_beta = legacy_record(lane, approvals, make_draft(lane / ".slim" / "spec" / "beta.md"))
    main_spec = root / ".slim" / "spec" / "alpha.md"

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    # The lane's absolute pre-contract record names the same contract, so it dies.
    assert not lane_alpha.exists()
    # A different spec in the same (foreign) store is never touched.
    assert lane_beta.is_file()
    assert "`draft`" in main_spec.read_text(encoding="utf-8")
    # The message names the removed file and the kept foreign one.
    assert "removed approval record:" in result.stdout
    assert "note: 1 record(s) of other specs were kept" in result.stdout


def test_lane_revoke_removes_the_main_legacy_record(ws: Path) -> None:
    root = make_repo(ws)
    lane = add_lane(root, ws / "lane")
    approvals = ws / "approvals"
    main_alpha = legacy_record(root, approvals, root / ".slim" / "spec" / "alpha.md")
    lane_spec = lane / ".slim" / "spec" / "alpha.md"

    result = run(lane, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert not main_alpha.exists()
    assert "`draft`" in lane_spec.read_text(encoding="utf-8")
    assert "linked worktree" in result.stderr  # the shared-store warning


def test_revoke_from_a_subdirectory_matches_a_root_relative_record(ws: Path) -> None:
    root = make_repo(ws)
    approvals = ws / "approvals"
    spec = root / ".slim" / "spec" / "alpha.md"
    rec_dir = approvals / spec_scope.repo_key(root)
    rec_dir.mkdir(parents=True)
    record = rec_dir / "alpha.json"
    record.write_text(
        json.dumps(
            {
                "root": str(root.resolve()),
                "spec": ".slim/spec/alpha.md",  # the portable, root-relative form
                "spec_sha256": sha_file(spec),
                "task": "alpha",
                "approved_by": "human",
                "approved_at": STAMP,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    result = run(root / "src", approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert not record.exists()
    assert "`draft`" in spec.read_text(encoding="utf-8")


def test_multiple_versions_and_stores_warn_and_are_all_removed(ws: Path) -> None:
    root = make_repo(ws)
    approvals = ws / "approvals"
    spec = root / ".slim" / "spec" / "alpha.md"
    repo_dir = approvals / spec_scope.repo_key(root)
    repo_dir.mkdir(parents=True)
    store_record = repo_dir / "v1.json"
    store_record.write_text(
        json.dumps(
            {
                "root": str(root.resolve()),
                "spec": ".slim/spec/alpha.md",
                "spec_sha256": sha_file(spec),
                "approved_at": STAMP,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    legacy = legacy_record(root, approvals, spec)

    listed = run(root, approvals, "alpha", "--list")

    assert listed.returncode == 0, listed.stderr
    assert "store: repo" in listed.stdout
    assert f"store: root_hash({root.resolve()})" in listed.stdout
    assert listed.stdout.count("would remove approval record:") == 2
    assert store_record.is_file() and legacy.is_file()  # preview writes nothing

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert "2 approval records across" in result.stderr
    assert not store_record.exists() and not legacy.exists()
    # The legacy store became empty and is removed; the shared repo-key store is
    # never removed.
    assert not (approvals / spec_scope.root_hash(root.resolve())).exists()
    assert repo_dir.is_dir()


def test_unattributable_legacy_record_is_reported_and_kept(ws: Path) -> None:
    root = make_repo(ws)
    approvals = ws / "approvals"
    junk_dir = approvals / spec_scope.root_hash(root.resolve())
    junk_dir.mkdir(parents=True)
    junk = junk_dir / "junk.json"
    junk.write_text(
        json.dumps({"root": str(root.resolve()), "spec_sha256": "0" * 64}, indent=2)
        + "\n",
        encoding="utf-8",
    )

    listed = run(root, approvals, "alpha", "--list")

    assert listed.returncode == 0, listed.stderr
    assert "unattributable record (kept, never guessed)" in listed.stdout

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert junk.is_file()  # never guessed, never deleted
    assert junk_dir.is_dir()  # not empty, so the store survives
