r"""Behavioral tests for bin/spec-status: every derived lifecycle transition.

The tool is driven as a subprocess against throwaway git repositories under
pytest's ``tmp_path``; ``HOME`` is redirected to a fixture directory, so the
real ``~/.local/share/opencode/approvals`` store is never read or written.
Approval records are hand-crafted (matching the documented record schema) and
evidence files are written by hand on purpose: this file exercises the *reader*
contract of ``spec-status``, not the writers.

Derivation under test (``spec-status`` docstring):

$$
\begin{aligned}
\text{no spec} &\to \text{INTAKE} \\
\text{spec, no valid approval} &\to \text{SPEC\_DESIGN} \\
\text{approval, no valid evidence} &\to \text{APPROVED} \\
\text{approval, some evidence not passing} &\to \text{VERIFY} \\
\text{approval, every check passing} &\to \text{DONE}
\end{aligned}
$$

with

$$
\text{passing} = \text{hash\_matches} \land (\text{exit\_code}=0) \land \neg\,\text{stale},
\qquad
\text{stale} = \text{freshness.model}(H) \text{ says the check is not fresh}
$$

Freshness follows ``ARCH.md`` ``kit-policy`` ``freshness.model`` (§3.4):
``hybrid`` (default) requires a clean tree and scope at capture, the ``v2``
digest marker, an ancestor ``git_head`` and the current scope digest with a
clean scope; ``scope`` compares only ``scope_sha256``; ``head`` is the legacy
``git_head == HEAD`` rule.  An invalid policy is a clean exit-1 error.

INTAKE is observable as an empty contract listing: a project with
``.slim/spec/`` but no spec file yet has no report element at all.  The
gate-integrity-p0 additions are covered here too: an ``archive/**`` report has
``state: null``/``active: false`` and slug lookup falls back to the archive;
``INVALID`` (malformed/unsafe/duplicate ``dod``) is a hard exit-1 failure with
the errors on stderr; approval records classify as ``retired`` (sanctioned
retire) rather than ``orphan`` and are never mirrored into a contract's flags;
``--approvals-dir`` and ``OPENCODE_APPROVALS_DIR`` select the same store.
Stdlib + pytest only.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "spec-status"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

STAMP = "2026-01-01T00:00:00+00:00"
SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
DOD_TWO = '{"checks": [{"id": "a1", "cmd": "true"}, {"id": "a2", "cmd": "true"}]}'

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}

#: Sentinels for hand-crafted evidence shapes (v2/legacy and fresh v3).
_COMPUTE = object()  # compute the current declared-scope digest
_OMIT = object()  # leave the key out of the record entirely


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def git(root: Path, *args: str, env: dict | None = None) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=env or GIT_ENV,
    )


def commit_all(root: Path, *, when: str | None = None) -> None:
    """Stage everything and commit; ``when`` pins author+committer dates."""
    env = dict(GIT_ENV)
    if when is not None:
        env["GIT_AUTHOR_DATE"] = when
        env["GIT_COMMITTER_DATE"] = when
    git(root, "add", "-A", env=env)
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
        env=env,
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


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_spec(
    root: Path,
    slug: str,
    *,
    status: str = "draft",
    retention: str | None = None,
    scope: str | None = SCOPE_OK,
    dod_body: str | None = DOD_TWO,
) -> Path:
    lines = [f"# spec {slug}", "", f"- **Статус спецификации:** `{status}`", ""]
    if retention is not None:
        lines.append(f"- **Retention:** `{retention}`   <!-- task | standing -->")
        lines.append("")
    if scope is not None:
        lines += ["```scope", scope, "```", ""]
    if dod_body is not None:
        lines += ["```dod", dod_body, "```", ""]
    path = root / ".slim" / "spec" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def make_repo(
    tmp_path: Path,
    *,
    with_spec: bool = True,
    name: str = "proj",
    retention: str | None = None,
) -> Path:
    """A throwaway git repository with one commit and an optional draft spec."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    if with_spec:
        write_spec(root, "alpha", retention=retention)
    git(root, "init", "-q")
    commit_all(root)
    return root


def approve_fixture(root: Path, home: Path, spec: Path, *, stamp: str = STAMP) -> None:
    """Flip a spec to approved and write its matching hand-crafted record."""
    approve_into(approvals_root(home), root, spec, stamp=stamp)


def approve_into(store: Path, root: Path, spec: Path, *, stamp: str = STAMP) -> Path:
    """Flip a spec to approved and record the post-flip bytes in ``store``."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace("\n\n```scope", f"\n- **Утверждено:** {stamp} (human)\n\n```scope", 1)
    spec.write_text(text, encoding="utf-8")

    record = {
        "root": str(root.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": stamp,
    }
    rec_dir = store / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    record_file = rec_dir / f"{spec.stem}.json"
    record_file.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record_file


def record_dir(root: Path, home: Path) -> Path:
    return (
        home
        / ".local"
        / "share"
        / "opencode"
        / "approvals"
        / spec_scope.root_hash(root.resolve())
    )


def write_policy(root: Path, model: object) -> Path:
    """ARCH.md with a ``freshness.model`` (the project-policy override, §3.1)."""
    path = root / "ARCH.md"
    path.write_text(
        "```kit-policy\n" + json.dumps({"freshness": {"model": model}}) + "\n```\n",
        encoding="utf-8",
    )
    return path


def write_evidence(
    root: Path,
    spec: Path,
    check_id: str,
    *,
    git_head_value: str | None,
    tree_dirty: bool = False,
    exit_code: int = 0,
    digest: str | None = None,
    include_git_head: bool = True,
    scope_sha256: object = _COMPUTE,
    scope_digest_algo: object = spec_scope.scope_digest_algo,
    scope_dirty: object = False,
) -> Path:
    """Evidence v3-shaped file; fields spec-status actually reads are explicit.

    ``scope_sha256`` defaults to the digest of the spec's *declared* scope as
    it is now (what ``dod-run`` captures); ``_OMIT`` leaves the key out and an
    explicit value (including ``None``) is written verbatim, which builds the
    legacy v2 shapes the hybrid model must reject.  Only the reader is under
    test here, so no writer is invoked.
    """
    if scope_sha256 is _COMPUTE:
        text = spec.read_text(encoding="utf-8")
        scope_sha256 = spec_scope.scope_digest(root, spec_scope.parse_scope(text))
    record: dict = {
        "check": check_id,
        "cmd": "true",
        "exit_code": exit_code,
        "started_at": STAMP,
        "finished_at": "2026-01-01T00:00:01+00:00",
        "duration_s": 0.001,
        "spec": str(spec.resolve()),
        "spec_sha256": digest if digest is not None else sha_file(spec),
        "tail": "",
        "tree_dirty": tree_dirty,
    }
    if include_git_head:
        record["git_head"] = git_head_value
    if scope_sha256 is not _OMIT:
        record["scope_sha256"] = scope_sha256
    if scope_digest_algo is not _OMIT:
        record["scope_digest_algo"] = scope_digest_algo
    if scope_dirty is not _OMIT:
        record["scope_dirty"] = scope_dirty
    path = root / "verify" / f"{check_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def run(
    root: Path,
    home: Path,
    *args: str,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    # Determinism: the developer's live store must never leak into a test.
    env.pop("OPENCODE_APPROVALS_DIR", None)
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


def report_of(result: subprocess.CompletedProcess[str]) -> dict:
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert len(payload) == 1, payload
    return payload[0]


def approvals_root(home: Path) -> Path:
    return home / ".local" / "share" / "opencode" / "approvals"


@pytest.fixture(autouse=True)
def _isolated_live_store(tmp_path_factory, monkeypatch) -> None:
    """The parent process must never read the live approval store either."""
    monkeypatch.setattr(
        spec_scope, "APPROVALS_DIR", tmp_path_factory.mktemp("live-approvals")
    )


def snapshot(base: Path) -> dict[str, str]:
    """Recursive ``relative path -> sha256`` snapshot (``.git`` internals skipped)."""
    out: dict[str, str] = {}
    if not base.exists():
        return out
    for path in sorted(base.rglob("*")):
        if ".git" in path.relative_to(base).parts:
            continue
        rel = path.relative_to(base).as_posix()
        out[rel] = "<dir>" if path.is_dir() else sha_file(path)
    return out


def done_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    """(root, spec, home) whose ``alpha`` contract has reached DONE."""
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)
    assert spec_scope.contract_state(root, spec, approvals_root(home)) == "DONE"
    return root, spec, home


# ---------------------------------------------------------------------------
# Transition 1: INTAKE (no spec yet)
# ---------------------------------------------------------------------------


def test_intake_no_spec_yet_lists_nothing(tmp_path: Path) -> None:
    root = make_repo(tmp_path, with_spec=False)
    home = tmp_path / "home"

    human = run(root, home)
    assert human.returncode == 0, human.stdout + human.stderr
    assert "active contracts: none" in human.stdout

    payload = json.loads(run(root, home, "--json").stdout)
    assert payload == []  # no spec -> no report element; INTAKE has nothing to hash


# ---------------------------------------------------------------------------
# Transition 2: SPEC_DESIGN (spec, no valid approval)
# ---------------------------------------------------------------------------


def test_spec_design_draft_without_approval(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "SPEC_DESIGN"
    assert report["role"] == "spec" and report["active"] is True
    assert report["approval_record"] is None
    assert report["declared"] == "draft"
    assert [check["id"] for check in report["checks"]] == ["a1", "a2"]
    assert all(check["present"] is False for check in report["checks"])

    human = run(root, home, "--spec", "alpha")
    assert "Derived state (read-only, no store): SPEC_DESIGN" in human.stdout


# ---------------------------------------------------------------------------
# Transition 3: APPROVED (valid approval, no valid evidence)
# ---------------------------------------------------------------------------


def test_approved_valid_record_without_evidence(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "APPROVED"
    assert report["approval_record"] is not None
    assert report["checks"] and all(check["present"] is False for check in report["checks"])


# ---------------------------------------------------------------------------
# Transition 4: VERIFY (approval, evidence exists but not all passing)
# ---------------------------------------------------------------------------


def test_verify_when_check_fails(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value=git_head(root), exit_code=1)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    a1 = report["checks"][0]
    assert a1["present"] is True and a1["passing"] is False
    assert a1["hash_matches"] is True and a1["exit_code"] == 1


# ---------------------------------------------------------------------------
# Transition 5: DONE (approval, every check passing)
# ---------------------------------------------------------------------------


def test_done_when_all_checks_pass(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "DONE"
    assert all(check["passing"] for check in report["checks"])
    assert report["worktree"]["head"] == head
    assert report["worktree"]["dirty"] is False
    assert report["worktree"]["kind"] == "main"
    assert report["worktree"]["linked"] is False
    assert report["worktree"]["project_root"] == str(root)
    assert report["worktree"]["worktree_top"] == str(root)
    assert report["worktree"]["common_root"] == str(root)
    assert report["worktree"]["main_project_root"] == str(root)
    assert report["freshness"] == "hybrid"
    for check in report["checks"]:
        assert check["stale"] is False and check["stale_reason"] == []
        assert check["scope_digest_algo"] == "v2" and check["scope_dirty"] is False


# ---------------------------------------------------------------------------
# Hybrid freshness (§3.3-§3.5): ancestry + unchanged scope, not literal HEAD
# ---------------------------------------------------------------------------


def test_done_survives_the_evidence_commit(tmp_path: Path) -> None:
    """The documented flow -- commit code, dod-run, commit verify/** -- stays DONE."""
    root, _spec, home = done_fixture(tmp_path)
    evidence_head = git_head(root)

    commit_all(root)  # the proof (verify/**) and the approved spec are committed
    assert git_head(root) != evidence_head

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "DONE"
    assert report["freshness"] == "hybrid"
    assert report["worktree"]["head"] == git_head(root)
    for check in report["checks"]:
        assert check["passing"] is True
        assert check["stale_reason"] == []
        assert check["git_head"] == evidence_head  # bound to X, not to HEAD

    human = run(root, home, "--spec", "alpha")
    assert "Derived state (read-only, no store): DONE" in human.stdout
    assert "freshness  : hybrid" in human.stdout
    assert f"head={git_head(root)}" in human.stdout


def test_unrelated_commit_outside_the_scope_keeps_done(tmp_path: Path) -> None:
    root, _spec, home = done_fixture(tmp_path)
    (root / "notes.txt").write_text("outside src/**\n", encoding="utf-8")
    commit_all(root)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "DONE"
    assert all(check["stale_reason"] == [] for check in report["checks"])


def test_scope_change_after_evidence_is_verify(tmp_path: Path) -> None:
    root, _spec, home = done_fixture(tmp_path)
    (root / "src" / "common.py").write_text("# changed inside the scope\n", encoding="utf-8")
    commit_all(root)  # the scope digest changes; ancestry still holds

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    reasons = {reason for check in report["checks"] for reason in check["stale_reason"]}
    assert "scope-changed" in reasons
    assert "not-an-ancestor" not in reasons  # the commit moved HEAD only
    assert all(check["passing"] is False for check in report["checks"])


def test_untracked_file_in_scope_is_verify(tmp_path: Path) -> None:
    """Invariant 7: an untracked non-ignored file in the scope stales evidence."""
    root, _spec, home = done_fixture(tmp_path)
    (root / "src" / "new.py").write_text("# untracked, inside src/**\n", encoding="utf-8")

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    reasons = {reason for check in report["checks"] for reason in check["stale_reason"]}
    assert "scope-dirty" in reasons


def test_v2_evidence_is_stale_under_hybrid(tmp_path: Path) -> None:
    """A v2 record (no algo marker, null digest) can never read DONE by default."""
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(
            root,
            spec,
            check_id,
            git_head_value=head,
            scope_sha256=None,
            scope_digest_algo=_OMIT,
            scope_dirty=_OMIT,
        )

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    a1 = report["checks"][0]
    assert a1["present"] is True and a1["stale"] is True and a1["passing"] is False
    assert "missing-scope-digest-algo" in a1["stale_reason"]
    assert "missing-scope-sha256" in a1["stale_reason"]
    assert a1["scope_digest_algo"] is None and a1["scope_sha256"] is None


def test_scope_model_compares_the_digest_without_ancestry(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write_policy(root, "scope")
    commit_all(root)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)

    at_head = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert at_head["state"] == "DONE"
    assert at_head["freshness"] == "scope"

    commit_all(root)  # HEAD moves, the digest does not: scope has no ancestry rule
    after_commit = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert after_commit["state"] == "DONE"
    assert all(check["stale_reason"] == [] for check in after_commit["checks"])

    (root / "src" / "common.py").write_text("# changed\n", encoding="utf-8")
    commit_all(root)
    changed = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert changed["state"] == "VERIFY"
    assert {r for check in changed["checks"] for r in check["stale_reason"]} == {
        "scope-changed"
    }


def test_head_model_keeps_the_legacy_rule(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write_policy(root, "head")
    commit_all(root)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        # The legacy rule needs only git_head/tree_dirty: no scope fields at all.
        write_evidence(
            root,
            spec,
            check_id,
            git_head_value=head,
            scope_sha256=_OMIT,
            scope_digest_algo=_OMIT,
            scope_dirty=_OMIT,
        )

    at_head = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert at_head["state"] == "DONE"
    assert at_head["freshness"] == "head"

    commit_all(root)  # head policy does not use scope: any commit stales the proof
    after_commit = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert after_commit["state"] == "VERIFY"
    reasons = {r for check in after_commit["checks"] for r in check["stale_reason"]}
    assert reasons == {"head-mismatch"}


@pytest.mark.parametrize(
    "policy",
    ['{"freshness": {"model": "legacy"}}', '{"freshness": {"model": 3}}', "{not json"],
)
def test_invalid_policy_is_a_clean_error(tmp_path: Path, policy: str) -> None:
    root = make_repo(tmp_path)
    (root / "ARCH.md").write_text(f"```kit-policy\n{policy}\n```\n", encoding="utf-8")
    home = tmp_path / "home"

    json_run = run(root, home, "--spec", "alpha", "--json")
    human = run(root, home, "--spec", "alpha")

    for result in (json_run, human):
        assert result.returncode == 1, result.stdout + result.stderr
        assert "spec-status: error:" in result.stderr
        assert "kit-policy" in result.stderr
        assert "Traceback" not in result.stderr
    assert json_run.stdout == ""  # no report is fabricated under an unknown model


# ---------------------------------------------------------------------------
# Stale branches: digest mismatch -> not present -> APPROVED
# ---------------------------------------------------------------------------


def test_wrong_digest_evidence_is_not_present(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value=git_head(root), digest="0" * 64)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "APPROVED"  # no evidence with a matching digest
    a1 = report["checks"][0]
    assert a1["hash_matches"] is False and a1["present"] is False


# ---------------------------------------------------------------------------
# Stale branches: head mismatch / dirty tree / legacy record -> VERIFY
# ---------------------------------------------------------------------------


def test_foreign_git_head_is_stale_and_verify(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value="f" * 40)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    a1 = report["checks"][0]
    assert a1["present"] is True and a1["stale"] is True and a1["passing"] is False
    assert a1["git_head"] == "f" * 40
    assert "not-an-ancestor" in a1["stale_reason"]


def test_dirty_tree_is_stale_and_verify(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value=git_head(root), tree_dirty=True)
    (root / "src" / "dirty.py").write_text("# uncommitted\n", encoding="utf-8")

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"
    assert report["worktree"]["dirty"] is True
    a1 = report["checks"][0]
    assert a1["tree_dirty"] is True and a1["stale"] is True and a1["passing"] is False
    assert "tree-dirty" in a1["stale_reason"]
    assert "scope-dirty" in a1["stale_reason"]  # the untracked src/dirty.py

    human = run(root, home, "--spec", "alpha")
    assert "Derived state (read-only, no store): VERIFY" in human.stdout


def test_legacy_evidence_without_git_head_is_stale(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value=None, include_git_head=False)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "VERIFY"  # legacy evidence can never reach DONE
    a1 = report["checks"][0]
    assert a1["git_head"] is None and a1["stale"] is True and a1["passing"] is False
    assert "missing-git-head" in a1["stale_reason"]


# ---------------------------------------------------------------------------
# Default output compatibility (spec §3.5: additive JSON only)
# ---------------------------------------------------------------------------

REPORT_KEYS = {
    "state",
    "spec",
    "slug",
    "role",
    "active",
    "spec_sha256",
    "approval_record",
    "freshness",
    "declared",
    "scope",
    "worktree",
    "checks",
    "derived_at",
}


def test_default_output_and_existing_json_keys_unchanged(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    plain = run(root, home)
    aged = run(root, home, "--aging-days", "0")

    assert plain.returncode == 0, plain.stderr
    assert aged.returncode == 0, aged.stderr
    assert plain.stdout == aged.stdout  # aging only moves flags, never the report
    assert "Derived state (read-only, no store): SPEC_DESIGN" in plain.stdout
    for word in ("retention", "flags", "orphans", "age_days"):
        assert word not in plain.stdout

    report = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert REPORT_KEYS <= set(report)  # nothing removed
    assert {"age_days", "retention", "flags", "orphans"} <= set(report)
    assert report["age_days"] == 0
    assert report["retention"] == "task"
    assert report["flags"] == []
    assert report["freshness"] == "hybrid"
    assert report["orphans"] == {
        "evidence": [],
        "approvals": [],
        "retired": [],
        "other_worktree": [],
    }


# ---------------------------------------------------------------------------
# --brief: one line per active contract plus the portfolio tail
# ---------------------------------------------------------------------------


def test_brief_portfolio_view(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    write_spec(root, "beta", scope='{"allow": ["lib/**"], "deny": []}')
    write_spec(root, "ROADMAP", status="roadmap")
    (root / ".slim" / "spec" / "notes.md").write_text("# notes\n", encoding="utf-8")
    commit_all(root)

    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)

    result = run(root, home, "--brief")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0] == f"root   : {root}"
    assert lines[1] == f"head   : {head}"
    assert lines[2] == "dirty  : no"
    assert lines[3] == "fresh  : hybrid"
    assert (
        "alpha  DONE  approval=ok  checks=2/2  flags=retire-candidate  retention=task"
        in lines
    )
    assert "beta  SPEC_DESIGN  approval=—  checks=0/2  flags=—  retention=task" in lines
    assert "index: ROADMAP.md (not a contract)" in lines
    assert "undeclared: notes.md (no status line)" in lines
    assert "lane   : main" in lines
    assert "policy : lane=none" in lines
    assert "orphans: evidence=0 approval=0 retired=0 other-worktree=0" in lines


def test_brief_without_contracts(tmp_path: Path) -> None:
    root = tmp_path / "empty"
    (root / ".slim" / "spec").mkdir(parents=True)
    write_spec(root, "ROADMAP", status="roadmap")
    (root / ".slim" / "spec" / "notes.md").write_text("# notes\n", encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    home = tmp_path / "home"

    result = run(root, home, "--brief")

    assert result.returncode == 0, result.stderr
    assert "active contracts: none" in result.stdout
    assert "index: ROADMAP.md (not a contract)" in result.stdout
    assert "undeclared: notes.md (no status line)" in result.stdout
    assert "orphans: evidence=0 approval=0 retired=0" in result.stdout


def test_brief_json_wins(tmp_path: Path) -> None:
    root, _spec, home = done_fixture(tmp_path)

    payload = json.loads(run(root, home, "--brief", "--json").stdout)

    assert isinstance(payload, list) and len(payload) == 1
    assert payload[0]["state"] == "DONE"


def test_brief_is_read_only(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    before = (snapshot(root), snapshot(home))

    result = run(root, home, "--brief")

    assert result.returncode == 0, result.stderr
    assert (snapshot(root), snapshot(home)) == before


# ---------------------------------------------------------------------------
# Flags: retire-candidate / standing
# ---------------------------------------------------------------------------


def test_retire_candidate_flag(tmp_path: Path) -> None:
    root, _spec, home = done_fixture(tmp_path)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "DONE"
    assert report["retention"] == "task"
    assert "retire-candidate" in report["flags"]
    assert "standing" not in report["flags"]


def test_standing_flag(tmp_path: Path) -> None:
    root = make_repo(tmp_path, retention="standing")
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "DONE"
    assert report["retention"] == "standing"
    assert "standing" in report["flags"]
    assert "retire-candidate" not in report["flags"]


# ---------------------------------------------------------------------------
# Flags: stale-approval and --aging-days
# ---------------------------------------------------------------------------


def test_stale_approval_needs_old_record_and_no_passing_evidence(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    old_stamp = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=90)
    ).isoformat()
    approve_fixture(root, home, spec, stamp=old_stamp)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert report["state"] == "APPROVED"
    assert "stale-approval" in report["flags"]

    generous = report_of(
        run(root, home, "--spec", "alpha", "--aging-days", "365", "--json")
    )
    assert "stale-approval" not in generous["flags"]

    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, git_head_value=head)
    done = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert done["state"] == "DONE"
    assert "stale-approval" not in done["flags"]


# ---------------------------------------------------------------------------
# Flags: old-draft (git first commit, mtime fallback)
# ---------------------------------------------------------------------------


def test_old_draft_uses_git_first_commit_date(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    write_spec(root, "alpha")
    git(root, "init", "-q")
    when = (
        datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=90)
    ).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    commit_all(root, when=when)
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["state"] == "SPEC_DESIGN"
    assert report["declared"] == "draft"
    assert report["age_days"] is not None and report["age_days"] >= 89
    assert "old-draft" in report["flags"]

    generous = report_of(
        run(root, home, "--spec", "alpha", "--aging-days", "365", "--json")
    )
    assert "old-draft" not in generous["flags"]


def test_old_draft_falls_back_to_mtime(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "beta")  # untracked: git log has no commit for it
    old = time.time() - 90 * 86400
    os.utime(spec, (old, old))
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "beta", "--json"))

    assert report["age_days"] is not None and report["age_days"] >= 89
    assert "old-draft" in report["flags"]


def test_aging_days_equals_form_is_accepted(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    result = run(root, home, "--spec", "alpha", "--aging-days=0", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)[0]["state"] == "SPEC_DESIGN"


@pytest.mark.parametrize("value", ["-1", "abc", "1.5"])
def test_aging_days_rejects_invalid_values(tmp_path: Path, value: str) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    result = run(root, home, "--brief", "--aging-days", value)

    assert result.returncode == 1
    assert "--aging-days" in result.stderr


# ---------------------------------------------------------------------------
# Orphans: evidence owned by no dod list and approvals of dead specs
# ---------------------------------------------------------------------------


def test_orphan_evidence_and_approval_are_project_level_only(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_fixture(root, home, spec)
    write_evidence(root, spec, "a1", git_head_value=git_head(root))

    ghost = root / "verify" / "ghost.json"
    ghost.write_text("{}\n", encoding="utf-8")
    dead_record = record_dir(root, home) / "gone.json"
    dead_record.write_text(
        json.dumps(
            {
                "root": str(root),
                "spec": str(root / ".slim" / "spec" / "gone.md"),
                "spec_sha256": "0" * 64,
                "task": "gone",
                "approved_by": "human",
                "approved_at": STAMP,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["orphans"]["evidence"] == ["verify/ghost.json"]
    assert report["orphans"]["approvals"] == [str(dead_record)]
    assert report["orphans"]["retired"] == []
    # Project-level counts are reported once (brief/JSON), never mirrored into
    # every active contract's flags (spec §3.8).
    assert "orphan-evidence" not in report["flags"]
    assert "orphan-approval" not in report["flags"]

    brief = run(root, home, "--brief")
    assert "orphans: evidence=1 approval=1 retired=0" in brief.stdout


def test_orphan_evidence_of_an_archived_spec_is_not_orphan(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    archive = root / ".slim" / "spec" / "archive"
    archive.mkdir(parents=True)
    (archive / "legacy.md").write_text(
        "# legacy\n\n- **Статус спецификации:** `approved`\n\n"
        '```dod\n{"checks": [{"id": "legacy", "cmd": "true"}]}\n```\n',
        encoding="utf-8",
    )
    (root / "verify").mkdir()
    (root / "verify" / "legacy.json").write_text("{}\n", encoding="utf-8")
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["orphans"]["evidence"] == []
    assert "orphan-evidence" not in report["flags"]


# ---------------------------------------------------------------------------
# Flags: shared-writer (a tracked path allow-covered by >= 2 active contracts)
# ---------------------------------------------------------------------------


def test_shared_writer_flag(tmp_path: Path) -> None:
    root = make_repo(tmp_path)  # alpha allows src/**
    write_spec(root, "beta", scope='{"allow": ["src/**"], "deny": []}')
    write_spec(root, "gamma", scope='{"allow": ["lib/**"], "deny": []}')
    home = tmp_path / "home"

    alpha = report_of(run(root, home, "--spec", "alpha", "--json"))
    beta = report_of(run(root, home, "--spec", "beta", "--json"))
    gamma = report_of(run(root, home, "--spec", "gamma", "--json"))

    assert "shared-writer" in alpha["flags"]
    assert "shared-writer" in beta["flags"]
    assert "shared-writer" not in gamma["flags"]


# ---------------------------------------------------------------------------
# Non-contract reports keep the additive keys
# ---------------------------------------------------------------------------


def test_non_contract_report_has_additive_keys(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    write_spec(root, "ROADMAP", status="roadmap")
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "ROADMAP", "--json"))

    assert report["role"] == "index"
    assert report["state"] is None
    assert report["freshness"] == "hybrid"  # additive: the model of the project
    assert report["retention"] is None
    assert report["flags"] == []
    assert set(report["orphans"]) == {
        "evidence",
        "approvals",
        "retired",
        "other_worktree",
    }


# ---------------------------------------------------------------------------
# Archive: state null, explicit report, slug lookup (spec §3.8)
# ---------------------------------------------------------------------------


def move_to_archive(root: Path, spec: Path) -> Path:
    """The sanctioned retire shape: move the spec, leave everything else alone."""
    target = root / ".slim" / "spec" / "archive" / spec.name
    target.parent.mkdir(parents=True, exist_ok=True)
    spec.replace(target)
    return target


def test_archived_spec_reports_state_null_and_inactive(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    archived = move_to_archive(root, root / ".slim" / "spec" / "alpha.md")

    report = report_of(run(root, home, "--spec", str(archived), "--json"))

    assert report["role"] == "spec"
    assert report["active"] is False
    assert report["state"] is None
    assert report["archived"] is True
    assert report["approval_record"] is None
    assert report["checks"] == []
    assert report["retention"] == "task"

    human = run(root, home, str(archived))
    assert human.returncode == 0, human.stderr
    assert "archived: inactive contract, no lifecycle state" in human.stdout
    assert "evidence is never evaluated" in human.stdout

    via_selector = report_of(run(root, home, "--spec", str(archived), "--json"))
    assert via_selector["state"] is None and via_selector["active"] is False

    default = run(root, home)
    assert "active contracts: none" in default.stdout
    assert "alpha.md" not in default.stdout


def test_slug_lookup_falls_back_to_archive(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    archived = move_to_archive(root, root / ".slim" / "spec" / "alpha.md")

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["spec"] == str(archived.resolve())
    assert report["state"] is None
    assert report["active"] is False


def test_active_slug_wins_over_the_archive(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    move_to_archive(root, root / ".slim" / "spec" / "alpha.md")
    active = write_spec(root, "alpha")

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["spec"] == str(active.resolve())
    assert report["role"] == "spec" and report["active"] is True
    assert report["state"] == "SPEC_DESIGN"


def test_ambiguous_archive_slug_is_rejected(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    move_to_archive(root, root / ".slim" / "spec" / "alpha.md")
    nested = root / ".slim" / "spec" / "archive" / "old"
    nested.mkdir(parents=True)
    (nested / "alpha.md").write_text(
        "# duplicate\n\n- **Статус спецификации:** `approved`\n", encoding="utf-8"
    )

    result = run(root, home, "--spec", "alpha")

    assert result.returncode == 1
    assert "ambiguous" in result.stderr


# ---------------------------------------------------------------------------
# Retired vs orphan (spec §3.8)
# ---------------------------------------------------------------------------


def test_retired_approval_is_not_an_orphan(tmp_path: Path) -> None:
    root, spec, home = done_fixture(tmp_path)
    record = record_dir(root, home) / "alpha.json"
    archived = move_to_archive(root, spec)

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["spec"] == str(archived.resolve())
    assert report["state"] is None
    assert report["orphans"]["retired"] == [str(record)]
    assert report["orphans"]["approvals"] == []

    brief = run(root, home, "--brief")
    assert brief.returncode == 0, brief.stderr
    assert "orphans: evidence=0 approval=0 retired=1" in brief.stdout

    # The CLI and the shared classifier agree (one classification).
    buckets = spec_scope.classify_approval_records(root, approvals_root(home))
    assert [item.path for item in buckets["retired"]] == [record]
    assert buckets["orphan"] == ()


def test_orphan_record_stays_an_orphan_without_an_archive_counterpart(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    dead = record_dir(root, home) / "gone.json"
    dead.parent.mkdir(parents=True, exist_ok=True)
    dead.write_text(
        json.dumps(
            {
                "root": str(root.resolve()),
                "spec": str(root / ".slim" / "spec" / "gone.md"),
                "spec_sha256": "0" * 64,
                "approved_at": STAMP,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    assert report["orphans"]["approvals"] == [str(dead)]
    assert report["orphans"]["retired"] == []


# ---------------------------------------------------------------------------
# Approval store: --approvals-dir / env parity (spec §3.8)
# ---------------------------------------------------------------------------


def test_approvals_dir_flag_env_and_equals_form_select_one_store(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    alt = tmp_path / "alt-approvals"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_into(alt, root, spec)

    default = report_of(run(root, home, "--spec", "alpha", "--json"))
    flagged = report_of(
        run(root, home, "--spec", "alpha", "--approvals-dir", str(alt), "--json")
    )
    equals = report_of(
        run(root, home, "--spec", "alpha", f"--approvals-dir={alt}", "--json")
    )
    env_used = report_of(
        run(
            root,
            home,
            "--spec",
            "alpha",
            "--json",
            env_extra={"OPENCODE_APPROVALS_DIR": str(alt)},
        )
    )

    assert default["state"] == "SPEC_DESIGN"
    assert default["approval_record"] is None
    for report in (flagged, equals, env_used):
        assert report["state"] == "APPROVED"
        assert report["approval_record"] is not None
        assert Path(report["approval_record"]).is_relative_to(alt)

    def selected(report: dict) -> tuple:
        return (report["state"], report["approval_record"], report["orphans"])

    assert selected(flagged) == selected(equals) == selected(env_used)


def test_approvals_dir_selects_the_orphan_view(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    alt = tmp_path / "alt-approvals"
    rec_dir = alt / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True)
    dead = rec_dir / "gone.json"
    dead.write_text(
        json.dumps(
            {
                "root": str(root.resolve()),
                "spec": ".slim/spec/gone.md",
                "spec_sha256": "0" * 64,
                "approved_at": STAMP,
            }
        )
        + "\n",
        encoding="utf-8",
    )

    default = report_of(run(root, home, "--spec", "alpha", "--json"))
    alt_report = report_of(
        run(root, home, "--spec", "alpha", "--approvals-dir", str(alt), "--json")
    )
    brief = run(root, home, "--brief", "--approvals-dir", str(alt))

    assert default["orphans"]["approvals"] == []
    assert alt_report["orphans"]["approvals"] == [str(dead)]
    assert "orphans: evidence=0 approval=1 retired=0" in brief.stdout


def test_approvals_dir_requires_a_value(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    missing = run(root, home, "--approvals-dir")
    empty = run(root, home, "--approvals-dir=")

    assert missing.returncode == 1 and "--approvals-dir" in missing.stderr
    assert empty.returncode == 1 and "--approvals-dir" in empty.stderr


# ---------------------------------------------------------------------------
# INVALID: an explicit hard failure, never APPROVED/DONE (spec §3.8)
# ---------------------------------------------------------------------------

BROKEN_DODS = [
    ("{not json", "invalid 'dod' block JSON"),
    (
        '{"checks": [{"id": "a", "cmd": "true"}, {"id": "a", "cmd": "true"}]}',
        "duplicate",
    ),
    ('{"checks": [{"id": "../../escape", "cmd": "true"}]}', "unsafe dod check id"),
]


@pytest.mark.parametrize(("dod_body", "fragment"), BROKEN_DODS)
def test_invalid_dod_is_a_hard_error(
    tmp_path: Path, dod_body: str, fragment: str
) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    write_spec(root, "broken", dod_body=dod_body)

    result = run(root, home, "--spec", "broken", "--json")

    assert result.returncode == 1
    payload = json.loads(result.stdout)  # JSON stays parseable and complete
    assert len(payload) == 1
    assert payload[0]["state"] == "INVALID"
    assert payload[0]["errors"]
    assert "spec-status: error:" in result.stderr
    assert fragment in result.stderr

    human = run(root, home, "--spec", "broken")
    assert human.returncode == 1
    assert "Derived state (read-only, no store): INVALID" in human.stdout
    assert "cannot be trusted" in human.stdout


def test_brief_fails_loudly_when_any_contract_is_invalid(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    write_spec(root, "broken", dod_body="{not json")

    result = run(root, home, "--brief")

    assert result.returncode == 1
    assert "broken  INVALID" in result.stdout
    assert "spec-status: error: broken.md" in result.stderr


# ---------------------------------------------------------------------------
# The documented state matrix of valid contracts is unchanged
# ---------------------------------------------------------------------------


def test_state_matrix_is_unchanged_for_valid_contracts(tmp_path: Path) -> None:
    root = make_repo(tmp_path)  # alpha stays a draft (a1/a2, unapproved)
    write_spec(root, "beta")
    write_spec(
        root, "gamma", dod_body='{"checks": [{"id": "g1", "cmd": "true"}]}'
    )
    write_spec(
        root,
        "delta",
        dod_body='{"checks": [{"id": "d1", "cmd": "true"}, {"id": "d2", "cmd": "true"}]}',
    )
    commit_all(root)
    home = tmp_path / "home"
    for slug in ("beta", "gamma", "delta"):
        approve_fixture(root, home, root / ".slim" / "spec" / f"{slug}.md")
    head = git_head(root)
    write_evidence(
        root,
        root / ".slim" / "spec" / "gamma.md",
        "g1",
        git_head_value=head,
        exit_code=1,
    )
    for check_id in ("d1", "d2"):
        write_evidence(
            root, root / ".slim" / "spec" / "delta.md", check_id, git_head_value=head
        )

    payload = json.loads(run(root, home, "--json").stdout)
    states = {report["slug"]: report["state"] for report in payload}

    assert states == {
        "alpha": "SPEC_DESIGN",
        "beta": "APPROVED",
        "gamma": "VERIFY",
        "delta": "DONE",
    }
    for report in payload:
        assert {"archived", "errors"} <= set(report)
        assert report["errors"] == []


# ---------------------------------------------------------------------------
# Lane identity, approval store and lane policy (worktree-lanes-p0 §3.6)
# ---------------------------------------------------------------------------


def branch_of(root: Path) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )
    return result.stdout.strip()


def add_lane(root: Path, path: Path, branch: str = "lane/one") -> Path:
    git(root, "worktree", "add", "-q", "-b", branch, str(path))
    return path


def write_store_record(
    store: Path,
    root: Path,
    spec: Path,
    *,
    recorded_spec: str,
    digest: str | None = None,
) -> Path:
    """A hand-crafted record in one explicit store directory."""
    store.mkdir(parents=True, exist_ok=True)
    record = {
        "root": str(Path(root).resolve()),
        "spec": recorded_spec,
        "spec_sha256": digest if digest is not None else sha_file(spec),
        "task": Path(spec).stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    path = store / f"{Path(spec).stem}.json"
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def test_worktree_identity_of_the_main_checkout(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    identity = report["worktree"]
    assert identity["kind"] == "main"
    assert identity["linked"] is False
    assert identity["branch"] == branch_of(root)
    assert identity["common_root"] == str(root)
    assert identity["worktree_top"] == str(root)
    assert identity["project_root"] == str(root)
    assert identity["main_project_root"] == str(root)
    assert identity["dirty"] is False


def test_worktree_identity_of_a_non_git_root_is_unknown(tmp_path: Path) -> None:
    root = tmp_path / "plain"
    write_spec(root, "alpha")
    home = tmp_path / "home"

    report = report_of(run(root, home, "--spec", "alpha", "--json"))

    identity = report["worktree"]
    assert identity["kind"] == "unknown"
    assert identity["linked"] is False
    assert identity["branch"] is None
    assert identity["common_root"] is None
    assert identity["worktree_top"] is None
    assert identity["main_project_root"] is None
    assert identity["project_root"] == str(root)


def test_lane_identity_and_other_worktree_bucket(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    lane = add_lane(root, tmp_path / "lane")
    lane_spec = write_spec(lane, "lane-only", status="approved")
    record = write_store_record(
        approvals_root(home) / spec_scope.repo_key(lane),
        lane,
        lane_spec,
        recorded_spec=".slim/spec/lane-only.md",
    )

    # From main the record is not an orphan: the spec lives in the lane.
    main_report = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert main_report["orphans"]["other_worktree"] == [str(record)]
    assert main_report["orphans"]["approvals"] == []
    assert main_report["worktree"]["kind"] == "main"
    main_brief = run(root, home, "--brief")
    assert main_brief.returncode == 0, main_brief.stderr
    assert "lane   : main" in main_brief.stdout
    assert "orphans: evidence=0 approval=0 retired=0 other-worktree=1" in main_brief.stdout

    # From the lane the same record is a valid, shared approval.
    lane_report = report_of(run(lane, home, "--spec", "lane-only", "--json"))
    assert lane_report["state"] == "APPROVED"
    assert lane_report["approval_record"] == str(record)
    assert lane_report["store"] == "repo"
    assert lane_report["worktree"]["kind"] == "linked"
    assert lane_report["worktree"]["linked"] is True
    assert lane_report["worktree"]["worktree_top"] == str(lane)
    assert lane_report["worktree"]["project_root"] == str(lane)
    assert lane_report["worktree"]["main_project_root"] == str(root)
    assert lane_report["worktree"]["common_root"] == str(root)
    assert lane_report["orphans"]["other_worktree"] == []
    lane_brief = run(lane, home, "--brief")
    assert lane_brief.returncode == 0, lane_brief.stderr
    assert "lane   : linked" in lane_brief.stdout


def test_subproject_lane_identity_names_the_main_project_root(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    sub = root / "sub" / "proj"
    write_spec(sub, "alpha")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")
    home = tmp_path / "home"

    report = report_of(run(lane / "sub" / "proj", home, "--spec", "alpha", "--json"))

    identity = report["worktree"]
    assert identity["kind"] == "linked"
    assert identity["worktree_top"] == str(lane)
    assert identity["project_root"] == str((lane / "sub" / "proj").resolve())
    assert identity["main_project_root"] == str((root / "sub" / "proj").resolve())


def test_brief_reports_the_lane_policy_and_an_invalid_one_never_aborts(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"lane": {"mode": "worktree"}}\n```\n', encoding="utf-8"
    )

    enabled = run(root, home, "--brief")

    assert enabled.returncode == 0, enabled.stderr
    assert "policy : lane=worktree" in enabled.stdout
    assert "lane   : main" in enabled.stdout

    (root / "ARCH.md").write_text(
        '```kit-policy\n{"lane": {"mode": "parallel"}}\n```\n', encoding="utf-8"
    )
    broken = run(root, home, "--brief")

    assert broken.returncode == 0, broken.stderr  # never bricks the report
    assert "policy : lane=invalid" in broken.stdout
    assert "lane_error: " in broken.stdout
    assert "lane.mode" in broken.stdout
    assert "alpha  SPEC_DESIGN" in broken.stdout
    report = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert report["lane"]["mode"] == "invalid"
    assert "lane.mode" in report["lane_error"]


def test_approval_store_label_repo_legacy_both_none(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    spec = root / ".slim" / "spec" / "alpha.md"
    base = approvals_root(home)
    repo_dir = base / spec_scope.repo_key(root)
    legacy_dir = base / spec_scope.root_hash(root)

    none = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert none["store"] == "none"
    assert none["approval_store"] == str(repo_dir)
    assert none["state"] == "SPEC_DESIGN"

    repo_record = write_store_record(
        repo_dir, root, spec, recorded_spec=".slim/spec/alpha.md"
    )
    repo = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert repo["store"] == "repo"
    assert repo["approval_store"] == str(repo_dir)
    assert repo["approval_record"] == str(repo_record)
    assert repo["state"] == "APPROVED"

    legacy_record = write_store_record(
        legacy_dir, root, spec, recorded_spec=str(spec.resolve())
    )
    both = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert both["store"] == "both"
    assert both["state"] == "APPROVED"

    repo_record.unlink()
    legacy = report_of(run(root, home, "--spec", "alpha", "--json"))
    assert legacy["store"] == "legacy"
    assert legacy["approval_store"] == str(legacy_dir)
    assert legacy["approval_record"] == str(legacy_record)
    assert legacy["state"] == "APPROVED"
