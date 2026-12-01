"""Tests for bin/spec-approve, driving the CLI as a subprocess.

Every invocation passes ``--approvals-dir <tmp>/approvals`` so the real
``~/.local/share/opencode/approvals`` store is never touched.  Conflict tests
build a throwaway git repository because ``approval_conflicts`` compares
*candidates with valid approvals over tracked files*; without git there is
nothing to compare.  Stdlib only (plus pytest for the runner).

The approval-truthfulness cases of the approved contract ``gate-integrity-p0``
(§3.4, §3.5, §3.9, §3.10) live in the second half: ``unchanged`` needs a valid
record, an edited approved spec is refused until ``--restamp`` (which prints a
diff), a text-approved spec without a record is ``recorded`` (single) or
``needs-record`` (bulk, exit 3, unless ``--record-missing``), duplicate
``scope``/``dod`` fences and unsafe ``dod`` ids are hard refusals, a failed
record write restores the spec bytes, and the record schema carries the
additive fields -- including ``claimed_stamp``, which keeps an untrusted
``Утверждено`` text stamp out of ``approved_at``/aging (P2 review).
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

os.environ.setdefault("SPEC_GATE_TEST_NONINTERACTIVE", "1")

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "spec-approve"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402  (shared governance semantics)

SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
DOD_OK = '{"checks": [{"id": "smoke", "cmd": "true"}]}'
STAMP = "2020-01-01T00:00:00+00:00"
FUTURE_STAMP = "2099-01-01T00:00:00+00:00"

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    return sha_bytes(Path(path).read_bytes())


def make_spec(
    path: Path,
    *,
    token: str = "`draft`",
    scope: str | None = SCOPE_OK,
    dod: str | None = DOD_OK,
    approved: str | None = None,
    retention: str | None = None,
    status_line: bool = True,
) -> Path:
    """Build a minimal spec carrying a status line, a scope fence and a dod fence."""
    lines = ["# Test spec", ""]
    if status_line:
        lines.append(f"- **Статус спецификации:** {token}   <!-- draft | approved -->")
        if approved is not None:
            lines.append(f"- **Утверждено:** {approved} (human)")
        if retention is not None:
            lines.append(f"- **Retention:** `{retention}`")
    lines.append("")
    if scope is not None:
        lines.extend(["```scope", scope, "```", ""])
    if dod is not None:
        lines.extend(["```dod", dod, "```", ""])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def edit_text(path: Path, old: str, new: str) -> None:
    """Replace one exact fragment in a file; the fragment must be present."""
    text = path.read_text(encoding="utf-8")
    assert old in text, (old, text)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def append_text(path: Path, extra: str) -> None:
    """Append a fragment to a file (used to build ambiguous fence layouts)."""
    path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")


def run(project: Path, approvals: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args, "--approvals-dir", str(approvals)],
        cwd=project,
        capture_output=True,
        text=True,
    )


def records(approvals: Path) -> list[Path]:
    if not approvals.exists():
        return []
    return sorted(approvals.rglob("*.json"))


def record_for(approvals: Path, suffix: str) -> tuple[Path, dict]:
    """The one record naming a spec (path suffix), parsed."""
    found = [
        path
        for path in records(approvals)
        if json.loads(path.read_text(encoding="utf-8"))["spec"].endswith(suffix)
    ]
    assert len(found) == 1, [str(path) for path in found]
    return found[0], json.loads(found[0].read_text(encoding="utf-8"))


def latest_record_for(approvals: Path, suffix: str) -> tuple[Path, dict]:
    """The newest record naming a spec: several byte versions may coexist."""
    found = [
        (path, json.loads(path.read_text(encoding="utf-8")))
        for path in records(approvals)
        if json.loads(path.read_text(encoding="utf-8"))["spec"].endswith(suffix)
    ]
    assert found, suffix
    return max(found, key=lambda item: (item[1].get("approved_at") or "", item[0].name))


def record_root_hash(project: Path) -> str:
    return sha_bytes(str(project.resolve()).encode("utf-8"))[:16]


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )


def commit_all(root: Path, message: str = "init") -> None:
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
        message,
    )


def git_head(root: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )
    return result.stdout.strip()


def make_repo(tmp_path: Path, *, name: str = "proj") -> Path:
    """A throwaway git repo with tracked files in every conflict-relevant zone."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    files = {
        "src/app.py": "# app\n",
        "src/shared.py": "# shared\n",
        "lib/util.py": "# util\n",
        "config/app.py": "# config\n",
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    return root


def write_evidence(root: Path, check_id: str, *, spec_rel: str, digest: str) -> Path:
    """Attested (passing at HEAD) evidence v3: the only way a contract reads DONE.

    The freshness fields are the ones ``dod-run`` captures: the spec's declared
    scope digest now, the ``v2`` marker and a clean scope.  Committing this file
    afterwards (a new HEAD, the same scope) must keep the contract DONE.
    """
    scope = spec_scope.parse_scope((root / spec_rel).read_text(encoding="utf-8"))
    record = {
        "check": check_id,
        "cmd": "true",
        "exit_code": 0,
        "spec_sha256": digest,
        "git_head": git_head(root),
        "tree_dirty": False,
        "scope_sha256": spec_scope.scope_digest(root, scope),
        "scope_digest_algo": spec_scope.scope_digest_algo,
        "scope_dirty": False,
        "spec": spec_rel,
    }
    path = root / "verify" / f"{check_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 1. happy path
# ---------------------------------------------------------------------------


def test_happy_path(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    text = spec.read_text(encoding="utf-8")
    assert "`approved`" in text
    assert "- **Утверждено:**" in text
    found = records(approvals)
    assert len(found) == 1
    record = json.loads(found[0].read_text(encoding="utf-8"))
    assert record["spec_sha256"] == sha_file(spec)
    assert "gate: allow" in result.stdout


# ---------------------------------------------------------------------------
# 2. re-approve preserves the spec bytes (P0-1)
# ---------------------------------------------------------------------------


def test_reapprove_preserves_spec_bytes(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    first = run(project, approvals, "alpha")
    assert first.returncode == 0, first.stderr
    digest_after_first = sha_file(spec)

    second = run(project, approvals, "alpha")
    assert second.returncode == 0, second.stderr
    assert sha_file(spec) == digest_after_first
    assert "unchanged" in second.stdout


# ---------------------------------------------------------------------------
# 3. --restamp rewrites the stamp and warns about staleness
# ---------------------------------------------------------------------------


def test_restamp_rewrites_stamp_and_warns(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    assert run(project, approvals, "alpha").returncode == 0
    digest_before = sha_file(spec)

    result = run(project, approvals, "alpha", "--restamp")

    assert result.returncode == 0, result.stderr
    assert sha_file(spec) != digest_before
    assert "stale" in result.stderr.lower()


# ---------------------------------------------------------------------------
# 4. bare slug resolution (P0-2)
# ---------------------------------------------------------------------------


def test_bare_slug_resolution(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    assert run(project, approvals, "alpha").returncode == 0
    assert run(project, approvals, "alpha.md").returncode == 0

    missing = run(project, approvals, "does-not-exist")
    assert missing.returncode == 1
    assert "alpha" in missing.stderr


# ---------------------------------------------------------------------------
# 5. index refused (P0-3)
# ---------------------------------------------------------------------------


def test_index_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    roadmap = make_spec(project / ".slim" / "spec" / "ROADMAP.md", token="`roadmap`")
    before = sha_file(roadmap)
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "ROADMAP")

    assert result.returncode == 2
    assert records(approvals) == []
    assert sha_file(roadmap) == before


# ---------------------------------------------------------------------------
# 6. archive refused (P0-3)
# ---------------------------------------------------------------------------


def test_archive_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    archived = make_spec(project / ".slim" / "spec" / "archive" / "x.md")
    approvals = tmp_path / "approvals"

    result = run(project, approvals, str(archived))

    assert result.returncode == 2
    assert records(approvals) == []


# ---------------------------------------------------------------------------
# 7. outside .slim/spec refused (P0-3)
# ---------------------------------------------------------------------------


def test_outside_spec_dir_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    (project / ".slim" / "spec").mkdir(parents=True)
    outside = make_spec(project / "other.md")
    approvals = tmp_path / "approvals"

    result = run(project, approvals, str(outside))

    assert result.returncode == 2
    assert records(approvals) == []


# ---------------------------------------------------------------------------
# 8. no status line -> undeclared, refused
# ---------------------------------------------------------------------------


def test_no_status_line_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "empty.md", status_line=False)
    before = sha_file(spec)
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "empty")

    assert result.returncode == 2
    assert sha_file(spec) == before
    assert records(approvals) == []


# ---------------------------------------------------------------------------
# 9. bare (non-backticked) token still flips (P0-4)
# ---------------------------------------------------------------------------


def test_bare_token_flips(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "beta.md", token="draft")
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "beta")

    assert result.returncode == 0, result.stderr
    assert "`approved`" in spec.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 10. missing scope fence: warning, or refusal under --strict
# ---------------------------------------------------------------------------


def test_missing_scope_warns_or_refuses(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "gamma.md", scope=None)
    before = sha_file(spec)
    approvals = tmp_path / "approvals"

    strict = run(project, approvals, "gamma", "--strict")
    assert strict.returncode == 2
    assert sha_file(spec) == before
    assert records(approvals) == []

    relaxed = run(project, approvals, "gamma")
    assert relaxed.returncode == 0, relaxed.stderr
    assert "warning" in relaxed.stderr
    assert len(records(approvals)) == 1


# ---------------------------------------------------------------------------
# 11. missing dod fence: warning, or refusal under --strict
# ---------------------------------------------------------------------------


def test_missing_dod_warns_or_refuses(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    make_spec(project / ".slim" / "spec" / "delta.md", dod=None)
    approvals = tmp_path / "approvals"

    strict = run(project, approvals, "delta", "--strict")
    assert strict.returncode == 2
    assert records(approvals) == []

    relaxed = run(project, approvals, "delta")
    assert relaxed.returncode == 0, relaxed.stderr
    assert "warning" in relaxed.stderr


# ---------------------------------------------------------------------------
# 12. --list is read-only and prints one row per file
# ---------------------------------------------------------------------------


def test_list_is_read_only(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec_dir = project / ".slim" / "spec"
    make_spec(spec_dir / "a.md")
    make_spec(spec_dir / "ROADMAP.md", token="`roadmap`")
    make_spec(spec_dir / "broken.md", status_line=False)
    approvals = tmp_path / "approvals"

    before = {p: sha_file(p) for p in spec_dir.glob("*.md")}
    result = run(project, approvals, "--list")

    assert result.returncode == 0, result.stderr
    lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(lines) == 3
    for slug in ("a", "ROADMAP", "broken"):
        assert slug in result.stdout
    assert not approvals.exists()
    for path, digest in before.items():
        assert sha_file(path) == digest


# ---------------------------------------------------------------------------
# 13. --all leaves approved bytes untouched, approves drafts, skips ROADMAP
# ---------------------------------------------------------------------------


def test_all_bulk(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec_dir = project / ".slim" / "spec"
    c1 = make_spec(
        spec_dir / "c1.md",
        dod='{"checks": [{"id": "c1-check", "cmd": "true"}]}',
    )
    c2 = make_spec(
        spec_dir / "c2.md",
        dod='{"checks": [{"id": "c2-check", "cmd": "true"}]}',
    )
    c3 = make_spec(
        spec_dir / "c3.md",
        token="`approved`",
        approved=STAMP,
        dod='{"checks": [{"id": "c3-check", "cmd": "true"}]}',
    )
    make_spec(spec_dir / "ROADMAP.md", token="`roadmap`")
    c3_before = sha_file(c3)
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "--all")

    # c3 is text-approved but has no record: bulk never records that implicitly
    # (spec §3.4), so the run is partial (exit 3) and c3 is left alone.
    assert result.returncode == 3, result.stderr
    assert "`approved`" in c1.read_text(encoding="utf-8")
    assert "`approved`" in c2.read_text(encoding="utf-8")
    assert sha_file(c3) == c3_before
    assert "skipped c3 (needs record" in result.stdout
    assert "ROADMAP" in result.stdout
    assert "summary:" in result.stdout
    assert len(records(approvals)) == 2

    recorded = run(project, approvals, "--all", "--record-missing")

    assert recorded.returncode == 0, recorded.stderr
    assert "recorded c3" in recorded.stdout
    assert sha_file(c3) == c3_before
    assert len(records(approvals)) == 3
    _record_file, c3_record = record_for(approvals, "/c3.md")
    assert c3_record["claimed_stamp"] == STAMP
    assert c3_record["approved_at"] != STAMP
    assert c3_record["spec_sha256"] == sha_file(c3)


# ---------------------------------------------------------------------------
# 14. no-clobber: a foreign record is never touched
# ---------------------------------------------------------------------------


def test_foreign_record_untouched(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    record_dir = approvals / record_root_hash(project)
    record_dir.mkdir(parents=True)
    foreign = record_dir / "foreign.json"
    foreign_payload = (
        json.dumps(
            {
                "root": str(project.resolve()),
                "spec": str(project / "elsewhere" / "other.md"),
                "spec_sha256": "deadbeef",
                "task": "other",
                "approved_by": "human",
                "approved_at": "2020-01-01T00:00:00+00:00",
            },
            indent=2,
        )
        + "\n"
    )
    foreign.write_text(foreign_payload, encoding="utf-8")

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert foreign.read_text(encoding="utf-8") == foreign_payload


# ---------------------------------------------------------------------------
# 15. no temp litter survives any run
# ---------------------------------------------------------------------------


def test_no_temp_litter(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec_dir = project / ".slim" / "spec"
    make_spec(spec_dir / "a.md")
    make_spec(spec_dir / "ROADMAP.md", token="`roadmap`")
    approvals = tmp_path / "approvals"

    assert run(project, approvals, "a").returncode == 0
    assert run(project, approvals, "nope").returncode == 1
    assert run(project, approvals, "--all").returncode == 0

    leftovers = [p for p in tmp_path.rglob("*.tmp-*")]
    assert leftovers == []


# ---------------------------------------------------------------------------
# 16. deny-shadow refuses both directions and writes nothing
# ---------------------------------------------------------------------------


def test_deny_shadow_refuses_both_directions(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["lib/**"], "deny": ["config/**"]}')
    assert run(root, approvals, "old").returncode == 0

    new = make_spec(
        spec_dir / "new.md", scope='{"allow": ["config/app.py"], "deny": ["lib/**"]}'
    )
    before = sha_file(new)
    records_before = {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    }

    result = run(root, approvals, "new")

    assert result.returncode == 2, result.stdout
    assert "deny-shadow" in result.stderr
    assert "config/app.py" in result.stderr  # existing deny blocks candidate
    assert "lib/util.py" in result.stderr  # candidate deny blocks existing
    assert ".slim/spec/old.md" in result.stderr
    assert "spec-retire" in result.stderr
    assert sha_file(new) == before
    assert "`approved`" not in new.read_text(encoding="utf-8")
    assert {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    } == records_before


# ---------------------------------------------------------------------------
# 17. allow/allow overlap warns but does not block; record schema is additive
# ---------------------------------------------------------------------------


def test_shared_writer_warns_but_allows(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["src/**"], "deny": []}')
    assert run(root, approvals, "old").returncode == 0

    new = make_spec(
        spec_dir / "new.md", scope='{"allow": ["src/shared.py"], "deny": []}'
    )

    result = run(root, approvals, "new")

    assert result.returncode == 0, result.stderr
    assert "shared-writer" in result.stderr
    assert "src/shared.py" in result.stderr
    assert "`approved`" in new.read_text(encoding="utf-8")
    found = records(approvals)
    assert len(found) == 2
    for record_file in found:
        record = json.loads(record_file.read_text(encoding="utf-8"))
        # Frozen core keys plus the additive fields (readers ignore them).
        assert set(record) == {
            "root",
            "spec",
            "spec_sha256",
            "task",
            "approved_by",
            "approved_at",
            "claimed_stamp",
            "previous_sha256",
            "scope_allow",
            "scope_deny",
            "dod_ids",
            "retention",
        }


# ---------------------------------------------------------------------------
# 18. --all skips derived DONE contracts; --include-done processes them
# ---------------------------------------------------------------------------


def test_all_skips_done_unless_include_done(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    alpha = make_spec(
        spec_dir / "alpha.md",
        scope='{"allow": ["src/app.py"], "deny": []}',
        dod='{"checks": [{"id": "alpha-check", "cmd": "true"}]}',
    )
    make_spec(
        spec_dir / "beta.md",
        scope='{"allow": ["lib/util.py"], "deny": []}',
        dod='{"checks": [{"id": "beta-check", "cmd": "true"}]}',
    )
    assert run(root, approvals, "alpha").returncode == 0
    write_evidence(
        root, "alpha-check", spec_rel=".slim/spec/alpha.md", digest=sha_file(alpha)
    )
    evidence_head = git_head(root)
    commit_all(root, "commit the proof")  # hybrid: the DONE verdict survives it
    assert git_head(root) != evidence_head
    alpha_before = sha_file(alpha)
    alpha_record = next(
        path
        for path in records(approvals)
        if json.loads(path.read_text(encoding="utf-8"))["spec"].endswith("alpha.md")
    )
    alpha_record_before = alpha_record.read_text(encoding="utf-8")

    skipped = run(root, approvals, "--all")

    assert skipped.returncode == 0, skipped.stderr
    assert "skipped alpha (DONE" in skipped.stdout
    assert "approved beta" in skipped.stdout
    assert sha_file(alpha) == alpha_before
    assert alpha_record.read_text(encoding="utf-8") == alpha_record_before
    assert len(records(approvals)) == 2

    included = run(root, approvals, "--all", "--include-done")

    assert included.returncode == 0, included.stderr
    assert "skipped alpha (DONE" not in included.stdout
    assert "unchanged alpha" in included.stdout
    assert sha_file(alpha) == alpha_before


# ---------------------------------------------------------------------------
# 18b. an invalid ARCH.md freshness policy is a clean bulk error (spec §3.1)
# ---------------------------------------------------------------------------


def test_all_with_an_invalid_policy_is_a_clean_error(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"freshness": {"model": "legacy"}}\n```\n', encoding="utf-8"
    )
    before = sha_file(spec)

    for mode in ("--all", "--changed"):
        result = run(root, approvals, mode)

        assert result.returncode == 1, result.stdout + result.stderr
        assert "spec-approve: error:" in result.stderr
        assert "freshness.model" in result.stderr
        assert "Traceback" not in result.stderr
        assert sha_file(spec) == before  # nothing was approved
        assert records(approvals) == []


# ---------------------------------------------------------------------------
# 19. --all aborts the whole batch on one hard conflict (nothing approved)
# ---------------------------------------------------------------------------


def test_all_aborts_on_hard_conflict(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["lib/**"], "deny": ["config/**"]}')
    assert run(root, approvals, "old").returncode == 0

    new = make_spec(spec_dir / "new.md", scope='{"allow": ["config/app.py"], "deny": []}')
    zeta = make_spec(spec_dir / "zeta.md", scope='{"allow": ["src/app.py"], "deny": []}')
    new_before, zeta_before = sha_file(new), sha_file(zeta)
    records_before = {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    }

    result = run(root, approvals, "--all")

    assert result.returncode == 2, result.stdout
    assert "deny-shadow" in result.stderr
    assert "nothing was approved" in result.stderr
    assert sha_file(new) == new_before
    assert sha_file(zeta) == zeta_before
    assert {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    } == records_before


def test_all_aborts_on_intra_batch_conflict(tmp_path: Path) -> None:
    """Two draft candidates can shadow each other before any record exists."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    left = make_spec(
        spec_dir / "left.md",
        scope='{"allow": ["src/app.py"], "deny": ["src/shared.py"]}',
        dod='{"checks": [{"id": "left-check", "cmd": "true"}]}',
    )
    right = make_spec(
        spec_dir / "right.md",
        scope='{"allow": ["src/shared.py"], "deny": ["src/app.py"]}',
        dod='{"checks": [{"id": "right-check", "cmd": "true"}]}',
    )
    left_before, right_before = sha_file(left), sha_file(right)

    result = run(root, approvals, "--all")

    assert result.returncode == 2, result.stdout
    assert "deny-shadow" in result.stderr
    # A tracked file decides this pair precisely, so the static-prefix warning
    # is suppressed (the same rule `approval_conflicts` applies, §3.9).
    assert "pattern-shadow" not in result.stderr
    assert "nothing was approved" in result.stderr
    assert sha_file(left) == left_before
    assert sha_file(right) == right_before
    assert records(approvals) == []


def test_all_aborts_on_intra_batch_dod_collision(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    left = make_spec(
        spec_dir / "left.md",
        scope='{"allow": ["src/app.py"], "deny": []}',
        dod='{"checks": [{"id": "same-check", "cmd": "true"}]}',
    )
    right = make_spec(
        spec_dir / "right.md",
        scope='{"allow": ["lib/util.py"], "deny": []}',
        dod='{"checks": [{"id": "same-check", "cmd": "true"}]}',
    )
    left_before, right_before = sha_file(left), sha_file(right)

    result = run(root, approvals, "--all")

    assert result.returncode == 2, result.stdout
    assert "dod-history" in result.stderr
    assert "nothing was approved" in result.stderr
    assert sha_file(left) == left_before
    assert sha_file(right) == right_before
    assert records(approvals) == []


def test_all_warns_on_intra_batch_pattern_shadow(tmp_path: Path) -> None:
    """A new/untracked zone two drafts disagree on is a warning, not a block.

    No tracked file lives under ``src/new/``, so the precise tracked-file check
    decides nothing; the candidate-vs-candidate static-prefix heuristic (spec
    §3.9) must still surface the ``old deny`` / ``new allow`` collision.
    """
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    old = make_spec(
        spec_dir / "old.md",
        scope='{"allow": ["lib/**"], "deny": ["src/new/**"]}',
        dod='{"checks": [{"id": "old-check", "cmd": "true"}]}',
    )
    new = make_spec(
        spec_dir / "new.md",
        scope='{"allow": ["src/new/**"], "deny": []}',
        dod='{"checks": [{"id": "new-check", "cmd": "true"}]}',
    )

    result = run(root, approvals, "--all")

    assert result.returncode == 0, result.stderr
    assert "pattern-shadow" in result.stderr
    # `spec_files` is name-sorted, so the pre-scan compares (left=new, right=old)
    # and reports the left allow against the right deny.
    assert "left allow 'src/new/**' and right deny 'src/new/**'" in result.stderr
    assert "not proof" in result.stderr
    assert "`approved`" in old.read_text(encoding="utf-8")
    assert "`approved`" in new.read_text(encoding="utf-8")
    assert len(records(approvals)) == 2


def test_all_pair_pattern_shadow_keeps_the_shared_limits(tmp_path: Path) -> None:
    """Governance zones and magic-first patterns never emit a pair warning.

    Same limits as ``approval_conflicts`` (§3.9): ``.slim/spec/**`` /
    ``verify/**`` are conflict-exempt, and a pattern whose static prefix is
    empty (``**/feature/**``) matches anything, so it is skipped.
    """
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(
        spec_dir / "old.md",
        scope='{"allow": ["lib/**"], "deny": [".slim/spec/**", "**/feature/**"]}',
        dod='{"checks": [{"id": "old-check", "cmd": "true"}]}',
    )
    make_spec(
        spec_dir / "new.md",
        scope='{"allow": [".slim/spec/**", "**/feature/**"], "deny": []}',
        dod='{"checks": [{"id": "new-check", "cmd": "true"}]}',
    )

    result = run(root, approvals, "--all")

    assert result.returncode == 0, result.stderr
    assert "pattern-shadow" not in result.stderr
    assert len(records(approvals)) == 2


def test_all_pair_pattern_shadow_without_git(tmp_path: Path) -> None:
    """With no ``git ls-files`` output the pair warning still fires (soft)."""
    project = tmp_path / "proj"  # not a git repository: zero tracked files
    spec_dir = project / ".slim" / "spec"
    make_spec(
        spec_dir / "old.md",
        scope='{"allow": ["lib/**"], "deny": ["src/new/**"]}',
        dod='{"checks": [{"id": "old-check", "cmd": "true"}]}',
    )
    make_spec(
        spec_dir / "new.md",
        scope='{"allow": ["src/new/**"], "deny": []}',
        dod='{"checks": [{"id": "new-check", "cmd": "true"}]}',
    )
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "--all")

    assert result.returncode == 0, result.stderr
    assert "conflict-check-unavailable" in result.stderr
    assert "pattern-shadow" in result.stderr
    assert len(records(approvals)) == 2


# ---------------------------------------------------------------------------
# 20. --changed keeps skip-valid behaviour but still runs conflict checks
# ---------------------------------------------------------------------------


def test_changed_skips_valid_but_checks_conflicts(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["lib/**"], "deny": ["config/**"]}')
    assert run(root, approvals, "old").returncode == 0

    new = make_spec(spec_dir / "new.md", scope='{"allow": ["config/app.py"], "deny": []}')
    before = sha_file(new)
    records_before = {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    }

    result = run(root, approvals, "--changed")

    assert result.returncode == 2, result.stdout
    assert "skipped old (unchanged)" in result.stdout
    assert "deny-shadow" in result.stderr
    assert sha_file(new) == before
    assert {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    } == records_before


# ---------------------------------------------------------------------------
# 21. --list previews conflicts and stays read-only
# ---------------------------------------------------------------------------


def test_list_shows_conflicts_read_only(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["lib/**"], "deny": ["config/**"]}')
    assert run(root, approvals, "old").returncode == 0
    make_spec(spec_dir / "new.md", scope='{"allow": ["config/app.py"], "deny": []}')

    before = {path: sha_file(path) for path in spec_dir.glob("*.md")}
    records_before = {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    }

    result = run(root, approvals, "--list")

    assert result.returncode == 0, result.stderr
    assert "deny-shadow" in result.stdout
    assert "config/app.py" in result.stdout
    assert ".slim/spec/old.md" in result.stdout
    assert {path: sha_file(path) for path in spec_dir.glob("*.md")} == before
    assert {
        path: path.read_text(encoding="utf-8") for path in records(approvals)
    } == records_before


# ---------------------------------------------------------------------------
# 22. --include-done is documented in --help
# ---------------------------------------------------------------------------


def test_help_mentions_include_done() -> None:
    result = subprocess.run(
        [sys.executable, str(CLI), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0
    assert "--include-done" in result.stdout
    assert "deny-shadow" in result.stdout


def test_help_mentions_record_missing() -> None:
    result = subprocess.run(
        [sys.executable, str(CLI), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0
    assert "--record-missing" in result.stdout
    assert "needs-record" in result.stdout


# ---------------------------------------------------------------------------
# 23. unchanged requires a valid record; the record bytes never move
# ---------------------------------------------------------------------------


def test_unchanged_keeps_record_bytes_and_stamp(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"

    assert run(project, approvals, "alpha").returncode == 0
    record_file, record = record_for(approvals, "/alpha.md")
    record_bytes = record_file.read_bytes()
    spec_bytes = spec.read_bytes()

    second = run(project, approvals, "--all")

    assert second.returncode == 0, second.stderr
    assert "unchanged alpha" in second.stdout
    assert spec.read_bytes() == spec_bytes
    assert record_file.read_bytes() == record_bytes
    assert (
        json.loads(record_file.read_text(encoding="utf-8"))["approved_at"]
        == record["approved_at"]
    )


# ---------------------------------------------------------------------------
# 24. edited approved spec: --all refuses, --restamp prints a diff and records
# ---------------------------------------------------------------------------


def test_edited_approved_bulk_refuses_without_restamp(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0
    record_file, record = record_for(approvals, "/alpha.md")
    record_bytes = record_file.read_bytes()

    # The human approved ``src/**``; the agent silently widened it to ``lib/**``
    # while keeping the approved token and stamp.  Text proves nothing.
    edit_text(spec, '"allow": ["src/**"]', '"allow": ["lib/**"]')
    edited_bytes = spec.read_bytes()

    result = run(project, approvals, "--all")

    assert result.returncode == 2, result.stdout
    assert "previous_sha256" in result.stderr
    assert record["spec_sha256"] in result.stderr
    assert "scope.allow" in result.stderr
    assert "lib/**" in result.stderr
    assert "dod ids" in result.stderr
    assert "Retention: task" in result.stderr
    assert "restamp" in result.stderr
    assert spec.read_bytes() == edited_bytes
    assert record_file.read_bytes() == record_bytes


def test_edited_approved_restamp_prints_diff_and_records(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0
    first_file, first = record_for(approvals, "/alpha.md")
    first_bytes = first_file.read_bytes()

    edit_text(spec, '"allow": ["src/**"]', '"allow": ["lib/**"]')

    result = run(project, approvals, "--all", "--restamp")

    assert result.returncode == 0, result.stderr
    assert "restamped alpha" in result.stdout
    assert "restamp review for alpha.md" in result.stdout
    assert "@@" in result.stdout  # unified diff hunk header
    assert "lib/**" in result.stdout
    assert "src/**" in result.stdout  # the previous mandate, for comparison
    assert "(was" in result.stdout
    assert "stale" in result.stderr.lower()
    # Content-addressed records: the old byte version stays, the new one is
    # added (a normal approval never destroys another version, §3.2).
    found = records(approvals)
    assert len(found) == 2
    assert first_file.read_bytes() == first_bytes
    _record_file, record = latest_record_for(approvals, "/alpha.md")
    assert record["spec_sha256"] == sha_file(spec)
    assert record["previous_sha256"] == first["spec_sha256"]
    assert record["claimed_stamp"] == first["approved_at"]  # the stamp it replaced
    assert record["scope_allow"] == ["lib/**"]
    assert record["approved_at"] != first["approved_at"]


# ---------------------------------------------------------------------------
# 25. text-approved spec without a record: recorded (single) / needs-record (bulk)
# ---------------------------------------------------------------------------


def test_text_approved_without_record_single_records(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(
        project / ".slim" / "spec" / "alpha.md",
        token="`approved`",
        approved=STAMP,
    )
    approvals = tmp_path / "approvals"
    before = spec.read_bytes()

    result = run(project, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert "recorded approval for the current bytes" in result.stdout
    assert "recorded review for alpha.md" in result.stdout
    assert "scope.allow: ['src/**']" in result.stdout
    assert spec.read_bytes() == before  # the spec is never touched
    _record_file, record = record_for(approvals, "/alpha.md")
    assert record["spec_sha256"] == sha_file(spec)
    assert record["claimed_stamp"] == STAMP  # the text's claim, kept for audit
    assert record["approved_at"] != STAMP  # the moment of recording, not the claim
    assert record["previous_sha256"] is None
    assert record["scope_allow"] == ["src/**"]
    assert record["dod_ids"] == ["smoke"]
    assert record["retention"] == "task"


def test_recorded_uses_now_not_the_claimed_stamp_for_aging(tmp_path: Path) -> None:
    """A text stamp is a claim, not a clock: ``recorded`` must age from now.

    ``spec-status --aging-days`` flags ``stale-approval`` when
    ``(now - approved_at).days > N``; copying a far-future ``Утверждено`` value
    into ``approved_at`` would make the record age negatively forever, so the
    claim is kept in ``claimed_stamp`` (audit) and never used for aging or
    ordering.
    """
    project = tmp_path / "proj"
    spec = make_spec(
        project / ".slim" / "spec" / "alpha.md",
        token="`approved`",
        approved=FUTURE_STAMP,
    )
    approvals = tmp_path / "approvals"
    before = datetime.datetime.now(datetime.timezone.utc)

    result = run(project, approvals, "alpha")

    after = datetime.datetime.now(datetime.timezone.utc)
    assert result.returncode == 0, result.stderr
    # The human sees what is being recorded and what the text claimed.
    assert "recorded review for alpha.md" in result.stdout
    assert "scope.allow: ['src/**']" in result.stdout
    assert "dod ids: ['smoke']" in result.stdout
    assert "Retention: task" in result.stdout
    assert f"claimed stamp: {FUTURE_STAMP}" in result.stdout
    # The spec keeps its (untrusted) claim; only the record is re-timestamped.
    assert f"- **Утверждено:** {FUTURE_STAMP} (human)" in spec.read_text(
        encoding="utf-8"
    )

    _record_file, record = record_for(approvals, "/alpha.md")
    assert record["claimed_stamp"] == FUTURE_STAMP
    assert record["approved_at"] != FUTURE_STAMP
    approved_at = datetime.datetime.fromisoformat(record["approved_at"])
    assert approved_at.year != 2099
    assert (
        before - datetime.timedelta(seconds=5)
        <= approved_at
        <= after + datetime.timedelta(seconds=5)
    )
    # The aging arithmetic of `spec-status --aging-days`: a fresh record is
    # zero days old, so the future claim can no longer hide the approval.
    age = after - approved_at
    assert age.total_seconds() >= 0
    assert age.days == 0
    # Had the claim been trusted, `now - approved_at` would be negative.
    assert datetime.datetime.fromisoformat(FUTURE_STAMP) > after


def test_recorded_claim_cannot_fake_stale_approval(tmp_path: Path) -> None:
    """End-to-end: aging reads ``approved_at``, which is the recording moment.

    A text-approved spec whose ``Утверждено`` line claims an old date would be
    flagged ``stale-approval`` the instant it was recorded if the claim were
    copied into ``approved_at`` (the P2 bug).  The control at the end writes the
    claim *into* ``approved_at`` and shows the flag appear, so the first
    assertion cannot pass vacuously.
    """
    project = tmp_path / "proj"
    claimed = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=90)
    ).isoformat()
    make_spec(
        project / ".slim" / "spec" / "alpha.md",
        token="`approved`",
        approved=claimed,
    )
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0

    def status_flags() -> list[str]:
        result = subprocess.run(
            [
                sys.executable,
                str(BIN / "spec-status"),
                "--spec",
                "alpha",
                "--json",
                "--aging-days",
                "30",
                "--approvals-dir",
                str(approvals),
            ],
            cwd=project,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert len(payload) == 1, payload
        assert payload[0]["state"] == "APPROVED"
        return payload[0]["flags"]

    assert "stale-approval" not in status_flags()

    # Control: the same claim *as* approved_at (what the bug did) is stale.
    record_file, record = record_for(approvals, "/alpha.md")
    record["approved_at"] = claimed
    record_file.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    assert "stale-approval" in status_flags()


def test_text_approved_without_record_bulk_needs_record(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(
        project / ".slim" / "spec" / "alpha.md",
        token="`approved`",
        approved=STAMP,
    )
    approvals = tmp_path / "approvals"
    before = spec.read_bytes()

    result = run(project, approvals, "--all")

    assert result.returncode == 3, result.stdout
    assert "skipped alpha (needs record" in result.stdout
    assert "--record-missing" in result.stdout
    assert records(approvals) == []
    assert spec.read_bytes() == before

    changed = run(project, approvals, "--changed")

    assert changed.returncode == 3, changed.stdout
    assert "needs record" in changed.stdout
    assert records(approvals) == []

    recorded = run(project, approvals, "--all", "--record-missing")

    assert recorded.returncode == 0, recorded.stderr
    assert "recorded alpha" in recorded.stdout
    assert spec.read_bytes() == before
    assert len(records(approvals)) == 1


# ---------------------------------------------------------------------------
# 26. duplicate scope/dod fences: refused with line numbers
# ---------------------------------------------------------------------------


def fence_lines(spec: Path, info: str) -> list[int]:
    opener = "```" + info
    return [
        number
        for number, line in enumerate(spec.read_text(encoding="utf-8").splitlines(), 1)
        if line.strip() == opener
    ]


def test_duplicate_scope_fence_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    append_text(spec, '```scope\n{"allow": ["**"], "deny": []}\n```\n')
    lines = fence_lines(spec, "scope")
    assert len(lines) == 2
    before = spec.read_bytes()
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "alpha")

    assert result.returncode == 2, result.stdout
    assert "2 'scope' fences" in result.stderr
    assert f"lines {lines[0]}, {lines[1]}" in result.stderr
    assert records(approvals) == []
    assert spec.read_bytes() == before


def test_duplicate_dod_fence_refused(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    append_text(spec, '```dod\n{"checks": [{"id": "other", "cmd": "true"}]}\n```\n')
    lines = fence_lines(spec, "dod")
    assert len(lines) == 2
    before = spec.read_bytes()
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "alpha")

    assert result.returncode == 2, result.stdout
    assert "2 'dod' fences" in result.stderr
    assert f"lines {lines[0]}, {lines[1]}" in result.stderr
    assert records(approvals) == []
    assert spec.read_bytes() == before


# ---------------------------------------------------------------------------
# 27. dod defects are hard refusals even without --strict
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ('{"checks": [{"id": "../../../tmp/x", "cmd": "true"}]}', "unsafe dod check id"),
        ('{"checks": [{"id": "a/b", "cmd": "true"}]}', "path separator in dod check id"),
        ('{"checks": [{"id": "..", "cmd": "true"}]}', "relative path segment"),
        ('{"checks": [{"id": "", "cmd": "true"}]}', "non-empty string 'id'"),
        (
            '{"checks": [{"id": "dup", "cmd": "true"}, {"id": "dup", "cmd": "false"}]}',
            "duplicate 'dod' check id",
        ),
        ('{"checks": [', "invalid 'dod' block JSON"),
    ],
    ids=["traversal", "separator", "dotdot", "empty", "duplicate", "malformed-json"],
)
def test_invalid_dod_block_refused_without_strict(
    tmp_path: Path, body: str, fragment: str
) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md", dod=body)
    before = spec.read_bytes()
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "alpha")

    assert result.returncode == 2, result.stdout
    assert fragment in result.stderr
    assert records(approvals) == []
    assert spec.read_bytes() == before


# ---------------------------------------------------------------------------
# 28. conflict warnings: no-git is soft, refused under --strict
# ---------------------------------------------------------------------------


def test_strict_refuses_when_conflict_check_unavailable(tmp_path: Path) -> None:
    project = tmp_path / "proj"  # deliberately not a git repository
    spec_dir = project / ".slim" / "spec"
    make_spec(spec_dir / "alpha.md", scope='{"allow": ["src/**"], "deny": []}')
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0

    beta = make_spec(spec_dir / "beta.md", scope='{"allow": ["src/**"], "deny": []}')
    before = beta.read_bytes()

    strict = run(project, approvals, "beta", "--strict")

    assert strict.returncode == 2, strict.stdout
    assert "conflict-check-unavailable" in strict.stderr
    assert len(records(approvals)) == 1  # only alpha's
    assert beta.read_bytes() == before

    relaxed = run(project, approvals, "beta")

    assert relaxed.returncode == 0, relaxed.stderr
    assert "conflict-check-unavailable" in relaxed.stderr
    assert "`approved`" in beta.read_text(encoding="utf-8")


def test_pattern_shadow_warns_but_allows(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec_dir = root / ".slim" / "spec"
    make_spec(spec_dir / "old.md", scope='{"allow": ["lib/**"], "deny": ["src/**"]}')
    assert run(root, approvals, "old").returncode == 0

    new = make_spec(spec_dir / "new.md", scope='{"allow": ["src/new/**"], "deny": []}')

    result = run(root, approvals, "new")

    assert result.returncode == 0, result.stderr
    assert "pattern-shadow" in result.stderr
    assert "src/new/**" in result.stderr
    assert "`approved`" in new.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 29. record schema: additive §3.4 fields, previous_sha256 null on the first
# ---------------------------------------------------------------------------


def test_record_schema_carries_additive_fields(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(
        project / ".slim" / "spec" / "alpha.md",
        scope='{"allow": ["src/**"], "deny": ["docs/**"]}',
        dod='{"checks": [{"id": "a1", "cmd": "true"}, {"id": "a2", "cmd": "false"}]}',
        retention="standing",
    )
    approvals = tmp_path / "approvals"

    assert run(project, approvals, "alpha").returncode == 0
    _record_file, record = record_for(approvals, "/alpha.md")

    assert set(record) == {
        "root",
        "spec",
        "spec_sha256",
        "task",
        "approved_by",
        "approved_at",
        "claimed_stamp",
        "previous_sha256",
        "scope_allow",
        "scope_deny",
        "dod_ids",
        "retention",
    }
    assert record["root"] == str(project.resolve())
    assert record["spec"] == ".slim/spec/alpha.md"  # portable, root-relative (§3.2)
    assert record["spec_sha256"] == sha_file(spec)
    assert record["approved_by"] == "human"
    assert record["claimed_stamp"] is None  # a fresh flip claims nothing
    assert record["previous_sha256"] is None
    assert record["scope_allow"] == ["src/**"]
    assert record["scope_deny"] == ["docs/**"]
    assert record["dod_ids"] == ["a1", "a2"]
    assert record["retention"] == "standing"


# ---------------------------------------------------------------------------
# 30. a failed record write restores the spec bytes, never destroys the record
# ---------------------------------------------------------------------------


def test_record_write_failure_restores_spec_bytes(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    before = spec.read_bytes()
    blocker = tmp_path / "blocked"
    blocker.write_text("not a directory\n", encoding="utf-8")
    approvals = blocker / "approvals"  # mkdir under a regular file always fails

    result = run(project, approvals, "alpha")

    assert result.returncode == 1, result.stdout
    assert "restored the original bytes" in result.stderr
    assert spec.read_bytes() == before
    assert "`approved`" not in spec.read_text(encoding="utf-8")


@pytest.mark.skipif(
    getattr(os, "geteuid", lambda: 1)() == 0,
    reason="root ignores directory permissions",
)
def test_record_write_failure_keeps_previous_record(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    spec = make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0
    record_file, _record = record_for(approvals, "/alpha.md")
    record_bytes = record_file.read_bytes()

    edit_text(spec, '"allow": ["src/**"]', '"allow": ["lib/**"]')
    edited_bytes = spec.read_bytes()

    record_dir = record_file.parent
    record_dir.chmod(0o555)  # no new temp file can be created there
    try:
        result = run(project, approvals, "alpha", "--restamp")
    finally:
        record_dir.chmod(0o755)

    assert result.returncode == 1, result.stdout
    assert "restored the original bytes" in result.stderr
    assert spec.read_bytes() == edited_bytes  # the flip was rolled back
    assert record_file.read_bytes() == record_bytes  # old record intact


# ---------------------------------------------------------------------------
# 31. --list exposes the missing record instead of calling it approved
# ---------------------------------------------------------------------------


def test_list_reports_needs_record(tmp_path: Path) -> None:
    project = tmp_path / "proj"
    make_spec(
        project / ".slim" / "spec" / "alpha.md",
        token="`approved`",
        approved=STAMP,
    )
    approvals = tmp_path / "approvals"

    result = run(project, approvals, "--list")

    assert result.returncode == 0, result.stderr
    assert "needs-record" in result.stdout
    assert not approvals.exists()


# ---------------------------------------------------------------------------
# 32. a pre-contract filename is another byte version: never deleted
# ---------------------------------------------------------------------------


def test_old_record_name_is_kept_as_another_version(tmp_path: Path) -> None:
    """A normal approval removes only a same-spec *and* same-digest duplicate.

    A record with an old (pre-content-addressing) file name carries the
    previous digest, so it is a different byte version and stays byte-identical
    (worktree-lanes-p0 §3.2); the new content-addressed record is added.
    """
    project = tmp_path / "proj"
    make_spec(project / ".slim" / "spec" / "alpha.md")
    approvals = tmp_path / "approvals"
    assert run(project, approvals, "alpha").returncode == 0
    record_file, record = record_for(approvals, "/alpha.md")

    legacy = record_file.with_name("alpha.json")  # pre-0.4 filename
    record_file.replace(legacy)
    legacy_bytes = legacy.read_bytes()

    result = run(project, approvals, "alpha", "--restamp")

    assert result.returncode == 0, result.stderr
    assert "migrated legacy record" not in result.stdout
    assert legacy.is_file() and legacy.read_bytes() == legacy_bytes
    new_file, new_record = latest_record_for(approvals, "/alpha.md")
    assert new_file.name != "alpha.json"
    assert new_record["previous_sha256"] == record["spec_sha256"]
    assert len(records(approvals)) == 2


# ---------------------------------------------------------------------------
# 33. repo-scoped, content-addressed records (worktree-lanes-p0 §3.1/§3.2)
# ---------------------------------------------------------------------------


def add_lane(root: Path, path: Path, branch: str = "lane/one") -> Path:
    git(root, "worktree", "add", "-q", "-b", branch, str(path))
    return path


def legacy_dir(approvals: Path, root: Path) -> Path:
    return approvals / spec_scope.root_hash(root.resolve())


def legacy_payload(root: Path, spec: Path, *, digest: str | None = None, **extra) -> dict:
    """A pre-contract record: legacy absolute ``spec`` plus every additive field."""
    payload = {
        "root": str(root.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": digest if digest is not None else sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
        "claimed_stamp": STAMP,
        "previous_sha256": None,
        "scope_allow": ["src/**"],
        "scope_deny": [],
        "dod_ids": ["smoke"],
        "retention": "task",
    }
    payload.update(extra)
    return payload


def write_legacy(
    approvals: Path, root: Path, name: str, payload: dict
) -> tuple[Path, str]:
    directory = legacy_dir(approvals, root)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    text = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    path.write_text(text, encoding="utf-8")
    return path, text


def test_record_is_content_addressed_in_the_repo_key_store(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    record_file, record = record_for(approvals, "/alpha.md")
    assert record_file.parent == approvals / spec_scope.repo_key(root)
    assert record_file.parent.name != spec_scope.root_hash(root.resolve())
    assert record["spec"] == ".slim/spec/alpha.md"
    assert record["spec_sha256"] == sha_file(spec)
    rel_hash = sha_bytes(b".slim/spec/alpha.md")[:16]
    assert record_file.name == f"{rel_hash}-{sha_file(spec)[:16]}-alpha.json"
    assert not legacy_dir(approvals, root).exists()


def test_approval_on_main_is_visible_in_a_lane(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")
    assert run(root, approvals, "alpha").returncode == 0
    commit_all(root, "approved spec")
    lane = add_lane(root, tmp_path / "lane")
    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    assert lane_spec.read_bytes() == spec.read_bytes()

    result = run(lane, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert "unchanged" in result.stdout
    assert len(records(approvals)) == 1  # one shared record, never a second copy
    found, _record = spec_scope.find_valid_approval(lane, lane_spec, approvals)
    assert found is not None
    assert found.parent == approvals / spec_scope.repo_key(root)


def test_normal_approval_keeps_the_other_version_and_the_legacy_record(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")
    assert run(root, approvals, "alpha").returncode == 0
    first_file, first = record_for(approvals, "/alpha.md")
    legacy, legacy_text = write_legacy(
        approvals, root, "alpha.json", legacy_payload(root, spec)
    )

    edit_text(spec, '"allow": ["src/**"]', '"allow": ["lib/**"]')
    result = run(root, approvals, "alpha", "--restamp")

    assert result.returncode == 0, result.stderr
    assert first_file.is_file()  # the previous byte version survives
    assert legacy.read_text(encoding="utf-8") == legacy_text  # never touched
    second_file, second = latest_record_for(approvals, "/alpha.md")
    assert second_file != first_file
    assert second["spec_sha256"] == sha_file(spec)
    assert second["previous_sha256"] == first["spec_sha256"]
    found, _record = spec_scope.find_valid_approval(root, spec, approvals)
    assert found == second_file


def test_list_labels_the_approval_store(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")

    none = run(root, approvals, "--list")
    assert none.returncode == 0, none.stderr
    assert "store=none" in none.stdout

    assert run(root, approvals, "alpha").returncode == 0
    repo = run(root, approvals, "--list")
    assert "store=repo" in repo.stdout
    assert str(approvals / spec_scope.repo_key(root)) in repo.stdout
    assert str(next(iter(records(approvals)))) in repo.stdout  # the record path

    write_legacy(approvals, root, "copy.json", legacy_payload(root, spec))
    both = run(root, approvals, "--list")
    assert "store=both" in both.stdout
    assert both.stdout.count("record: ") == 2

    beta = make_spec(root / ".slim" / "spec" / "beta.md", token="`approved`", approved=STAMP)
    write_legacy(approvals, root, "beta.json", legacy_payload(root, beta))
    legacy_only = run(root, approvals, "--list")
    beta_row = next(
        line for line in legacy_only.stdout.splitlines() if line.startswith("beta ")
    )
    assert "store=legacy" in beta_row


# ---------------------------------------------------------------------------
# 34. --migrate-approvals / --prune-legacy (worktree-lanes-p0 §3.3)
# ---------------------------------------------------------------------------


def test_migrate_approvals_copies_fields_preserves_legacy_and_is_idempotent(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    payload = legacy_payload(root, spec)
    legacy, legacy_text = write_legacy(approvals, root, "alpha.json", payload)

    result = run(root, approvals, "--migrate-approvals")

    assert result.returncode == 0, result.stderr
    target = spec_scope.approval_target_path(root, spec, sha_file(spec), approvals)
    assert target.is_file()
    migrated = json.loads(target.read_text(encoding="utf-8"))
    assert migrated["spec"] == ".slim/spec/alpha.md"
    for key in (
        "root",
        "spec_sha256",
        "approved_at",
        "claimed_stamp",
        "previous_sha256",
        "scope_allow",
        "scope_deny",
        "dod_ids",
        "retention",
        "task",
    ):
        assert migrated[key] == payload[key], key
    assert migrated["approved_at"] == STAMP  # aging does not move
    # Copy-only: the legacy source stays byte-identical.
    assert legacy.is_file() and legacy.read_text(encoding="utf-8") == legacy_text
    assert spec_scope.find_valid_approval(root, spec, approvals)[0] == target

    first_bytes = target.read_bytes()
    second = run(root, approvals, "--migrate-approvals")

    assert second.returncode == 0, second.stderr
    assert "already migrated" in second.stdout
    assert target.read_bytes() == first_bytes
    assert legacy.is_file()


def test_migrate_approvals_prune_legacy_removes_only_the_source(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    legacy, _text = write_legacy(approvals, root, "alpha.json", legacy_payload(root, spec))
    kept, _kept_text = write_legacy(
        approvals, root, "beta.json", legacy_payload(root, spec, digest="0" * 64)
    )

    alone = run(root, approvals, "--prune-legacy")
    assert alone.returncode == 2
    assert "--migrate-approvals" in alone.stderr
    assert legacy.is_file() and kept.is_file()

    result = run(root, approvals, "--migrate-approvals", "--prune-legacy")

    assert result.returncode == 0, result.stderr
    assert not legacy.exists()  # the migrated source is pruned
    assert kept.is_file()  # stale/other records are never removed
    target = spec_scope.approval_target_path(root, spec, sha_file(spec), approvals)
    assert target.is_file()
    assert "pruned legacy source" in result.stdout


def test_migrate_approvals_reports_stale_and_never_migrates_it(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    legacy, legacy_text = write_legacy(
        approvals, root, "alpha.json", legacy_payload(root, spec, digest="1" * 64)
    )

    result = run(root, approvals, "--migrate-approvals", "--prune-legacy")

    assert result.returncode == 0, result.stderr
    assert "stale" in result.stdout
    assert legacy.read_text(encoding="utf-8") == legacy_text
    assert not (approvals / spec_scope.repo_key(root)).exists()


def test_migrate_approvals_without_a_legacy_store_is_a_noop(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "--migrate-approvals")

    assert result.returncode == 0, result.stderr
    assert "no legacy approval store" in result.stdout
    assert not approvals.exists()


def test_migrate_approvals_list_is_a_preview(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    legacy, legacy_text = write_legacy(approvals, root, "alpha.json", legacy_payload(root, spec))

    result = run(root, approvals, "--migrate-approvals", "--list")

    assert result.returncode == 0, result.stderr
    assert "would copy" in result.stdout
    assert not (approvals / spec_scope.repo_key(root)).exists()
    assert legacy.read_text(encoding="utf-8") == legacy_text


@pytest.mark.parametrize(
    "args",
    [
        ("alpha",),
        ("--all",),
        ("--changed",),
        ("--record-missing",),
        ("--restamp",),
        ("--include-done",),
        ("--strict",),
    ],
    ids=["target", "all", "changed", "record-missing", "restamp", "include-done", "strict"],
)
def test_migrate_approvals_rejects_incompatible_flags(
    tmp_path: Path, args: tuple[str, ...]
) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    before = spec.read_bytes()
    write_legacy(approvals, root, "alpha.json", legacy_payload(root, spec))

    result = run(root, approvals, "--migrate-approvals", *args)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "--migrate-approvals cannot be combined" in result.stderr
    assert spec.read_bytes() == before
    assert not (approvals / spec_scope.repo_key(root)).exists()


def test_lane_legacy_approval_migrates_prunes_and_cannot_resurrect(
    tmp_path: Path,
) -> None:
    """The pre-contract lane record is copied, pruned, and stays gone."""
    root = make_repo(tmp_path)
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")
    commit_all(root, "draft spec")
    lane = add_lane(root, tmp_path / "lane")
    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    approvals = tmp_path / "approvals"

    # A pre-contract approval inside the lane: approved bytes + absolute lane path.
    text = lane_spec.read_text(encoding="utf-8").replace("`draft`", "`approved`", 1)
    text = text.replace(
        "\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1
    )
    lane_spec.write_text(text, encoding="utf-8")
    commit_all(lane, "approved in the lane")
    legacy, _text = write_legacy(approvals, lane, "alpha.json", legacy_payload(lane, lane_spec))

    migrated = run(lane, approvals, "--migrate-approvals", "--prune-legacy")

    assert migrated.returncode == 0, migrated.stderr
    target = spec_scope.approval_target_path(lane, lane_spec, sha_file(lane_spec), approvals)
    assert target.is_file()
    assert not legacy.exists()
    # Only the migrated source record is removed; an empty store dir is inert.
    assert list(legacy_dir(approvals, lane).glob("*.json")) == []

    # Same bytes on main: the one shared record now validates there too.
    spec.write_bytes(lane_spec.read_bytes())
    found, _record = spec_scope.find_valid_approval(root, spec, approvals)
    assert found == target

    # Recreate the lane at the same path: only the repo-key record is left, and
    # it is valid exactly as long as the bytes match (no legacy resurrection).
    git(root, "worktree", "remove", "--force", str(lane))
    git(root, "worktree", "add", "-q", str(lane), "lane/one")
    recreated = lane / ".slim" / "spec" / "alpha.md"
    assert recreated.read_bytes() == spec.read_bytes()
    found, _record = spec_scope.find_valid_approval(lane, recreated, approvals)
    assert found == target


def test_unchanged_accepts_a_valid_legacy_record(tmp_path: Path) -> None:
    """The ``unchanged`` proof scans the legacy store too (no new write)."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md", token="`approved`", approved=STAMP)
    write_legacy(approvals, root, "alpha.json", legacy_payload(root, spec))
    before = spec.read_bytes()

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert "already approved, unchanged" in result.stdout
    assert "gate: allow" in result.stdout
    assert spec.read_bytes() == before
    assert not (approvals / spec_scope.repo_key(root)).exists()


# ---------------------------------------------------------------------------
# 35. the approval is human-only: a non-TTY invocation is refused
# ---------------------------------------------------------------------------


def noninteractive_env() -> dict[str, str]:
    """``os.environ`` without the documented test hook, so the guard is armed."""
    return {
        key: value
        for key, value in os.environ.items()
        if key != "SPEC_GATE_TEST_NONINTERACTIVE"
    }


def run_without_tty(
    project: Path, approvals: Path, env: dict[str, str], *args: str
) -> subprocess.CompletedProcess[str]:
    """Run the CLI with stdin pinned to ``/dev/null`` (never an inherited TTY)."""
    return subprocess.run(
        [sys.executable, str(CLI), *args, "--approvals-dir", str(approvals)],
        cwd=project,
        capture_output=True,
        text=True,
        env=env,
        stdin=subprocess.DEVNULL,
    )


def test_non_interactive_approval_is_refused(tmp_path: Path) -> None:
    """A shell/subagent invocation without a TTY cannot approve."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = make_spec(root / ".slim" / "spec" / "alpha.md")
    before = spec.read_bytes()

    result = run_without_tty(root, approvals, noninteractive_env(), "alpha")

    assert result.returncode == 2, result.stdout
    assert "human-only" in result.stderr
    assert "--list" in result.stderr
    assert records(approvals) == []
    assert spec.read_bytes() == before


def test_non_interactive_list_is_allowed(tmp_path: Path) -> None:
    """``--list`` is read-only: it stays usable without a TTY and writes nothing."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    make_spec(root / ".slim" / "spec" / "alpha.md")

    result = run_without_tty(root, approvals, noninteractive_env(), "--list")

    assert result.returncode == 0, result.stderr
    assert "alpha" in result.stdout
    assert "draft" in result.stdout
    assert records(approvals) == []


def test_human_tui_flag_allows_the_tui_command_path(tmp_path: Path) -> None:
    """The TUI command passes ``--human-tui``; it is not an agent API."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    make_spec(root / ".slim" / "spec" / "alpha.md")

    result = run_without_tty(root, approvals, noninteractive_env(), "alpha", "--human-tui")

    assert result.returncode == 0, result.stderr
    assert "approved " in result.stdout
    assert "alpha.md" in result.stdout
    assert records(approvals)


def test_documented_test_hook_lifts_the_tty_guard(tmp_path: Path) -> None:
    """``SPEC_GATE_TEST_NONINTERACTIVE=1`` is the only non-TTY way in."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    make_spec(root / ".slim" / "spec" / "alpha.md")

    result = run_without_tty(
        root, approvals, {**os.environ, "SPEC_GATE_TEST_NONINTERACTIVE": "1"}, "alpha"
    )

    assert result.returncode == 0, result.stderr
    assert "approved" in result.stdout
    assert len(records(approvals)) == 1


# ---------------------------------------------------------------------------
# 36. shared pattern vectors: ``**`` is a whole path component
# ---------------------------------------------------------------------------

VECTORS = BIN.parent / "tools" / "gov" / "scope_vectors.json"
DOUBLESTAR_ERROR = "'**' must be a whole path component"
REJECT_CASES = json.loads(VECTORS.read_text(encoding="utf-8"))["reject_cases"]


def test_reject_vectors_are_refused_by_python_parsing() -> None:
    """Every shared ``reject_cases`` entry fails closed in the Python parser.

    The TypeScript mirror (``patternError``) reads the same table, so a pattern
    one side accepts and the other rejects turns that pair red.  Only the rule
    fragment is asserted: each language quotes the pattern in its own way.
    """
    assert REJECT_CASES, "the shared table must pin the rejected patterns"
    for case in REJECT_CASES:
        pattern = case["pattern"]
        fence = "```scope\n" + json.dumps({"allow": [pattern], "deny": []}) + "\n```\n"
        report = spec_scope.scope_report(fence)
        assert report.present, case
        assert report.scope is None, case
        assert any(DOUBLESTAR_ERROR in error for error in report.errors), case
        # Fail-closed: an invalid fence grants nothing, whatever the path is.
        assert not spec_scope.scope_allows(report.scope, "a/b/c"), case


@pytest.mark.parametrize(
    "pattern", [case["pattern"] for case in REJECT_CASES], ids=[case["id"] for case in REJECT_CASES]
)
def test_doublestar_inside_component_is_refused(tmp_path: Path, pattern: str) -> None:
    """``--strict`` refuses the fence; without it the approval grants nothing."""
    project = tmp_path / "proj"
    spec = make_spec(
        project / ".slim" / "spec" / "alpha.md",
        scope=json.dumps({"allow": [pattern], "deny": []}),
    )
    approvals = tmp_path / "approvals"
    before = spec.read_bytes()

    strict = run(project, approvals, "alpha", "--strict")

    assert strict.returncode == 2, strict.stdout
    assert DOUBLESTAR_ERROR in strict.stderr
    assert records(approvals) == []
    assert spec.read_bytes() == before

    loose = run(project, approvals, "alpha")

    assert loose.returncode == 0, loose.stderr
    assert "grants nothing" in loose.stderr
    assert "gate: allow via alpha (scope grants nothing)" in loose.stdout
    assert len(records(approvals)) == 1
