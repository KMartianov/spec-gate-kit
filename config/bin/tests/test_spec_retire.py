r"""Behavioral tests for bin/spec-retire: the terminal DONE -> archive transition.

The CLI is driven as a subprocess against throwaway git repositories under
pytest's ``tmp_path``; ``HOME`` is redirected into the fixture and the approval
store is passed explicitly with ``--approvals-dir``, so the real
``~/.local/share/opencode/approvals`` store is never read or written.  Approval
records and evidence are hand-crafted on purpose (documented schemas): this file
exercises the *retire* contract, not the writers.

Contract under test (spec §3.4):

$$
\begin{aligned}
&\text{target} \in \text{active contracts (not index/undeclared/archive)} \\
&\text{state} = \text{DONE} \ \lor\ \texttt{--force} \\
&\text{state} \ne \text{INVALID} \quad (\texttt{--force}\ \text{does not override}) \\
&\text{retention} = \text{task} \ \lor\ \texttt{--force} \\
&\neg\,\text{linked worktree} \ \lor\ \texttt{--in-lane} \\
&\text{archive}/<\text{slug}>.md \notin \text{filesystem} \\
&\Rightarrow \operatorname{os.replace}\bigl(\text{spec}, \text{archive}/<\text{slug}>.md\bigr)
\end{aligned}
$$

``--done`` and ``--force`` are mutually exclusive (exit 2).  On success the
printed ``deny`` set is the one that stops applying: the valid approval
record's additive ``scope_deny`` wins, else the spec's ``scope`` fence is read;
an empty set is printed as ``deny: (none)`` and as ``"deny": []`` in JSON.

The approval record and ``verify/**`` stay byte-identical (retire без delete),
and the archived file is inactive: readers ignore it by location.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
CLI = BIN / "spec-retire"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

STAMP = "2026-01-01T00:00:00+00:00"
SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
DOD_TWO = '{"checks": [{"id": "a1", "cmd": "true"}, {"id": "a2", "cmd": "true"}]}'

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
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


def commit_all(root: Path, message: str = "fixture") -> None:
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


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_spec(
    root: Path,
    slug: str,
    *,
    status: str | None = "draft",
    retention: str | None = None,
    scope: str | None = SCOPE_OK,
    dod_body: str | None = DOD_TWO,
) -> Path:
    lines = [f"# spec {slug}", ""]
    if status is not None:
        lines.append(f"- **Статус спецификации:** `{status}`")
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
    name: str = "proj",
    status: str | None = "draft",
    retention: str | None = None,
    scope: str | None = SCOPE_OK,
) -> Path:
    """A throwaway git repository with one committed contract (alpha)."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    write_spec(root, "alpha", status=status, retention=retention, scope=scope)
    git(root, "init", "-q")
    commit_all(root)
    return root


def approve(root: Path, approvals: Path, spec: Path, *, stamp: str = STAMP) -> Path:
    """Flip a spec to approved and write its matching hand-crafted record."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace(
        "\n\n```scope", f"\n- **Утверждено:** {stamp} (human)\n\n```scope", 1
    )
    spec.write_text(text, encoding="utf-8")

    record = {
        "root": str(root.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": stamp,
    }
    rec_dir = approvals / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    record_file = rec_dir / f"{spec.stem}.json"
    record_file.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return record_file


def write_evidence(
    root: Path,
    spec: Path,
    check_id: str,
    head: str,
    *,
    exit_code: int = 0,
    tree_dirty: bool = False,
) -> Path:
    """Evidence shaped exactly as ``contract_state`` reads it (GOV-4 v3).

    A fresh hybrid capture: clean tree, clean scope, the ``v2`` digest marker and
    the digest of the spec's declared scope at write time.
    """
    scope = spec_scope.parse_scope(spec.read_text(encoding="utf-8"))
    record = {
        "check": check_id,
        "cmd": "true",
        "exit_code": exit_code,
        "started_at": STAMP,
        "finished_at": STAMP,
        "duration_s": 0.001,
        "spec": str(spec.resolve()),
        "spec_sha256": sha_file(spec),
        "tail": "",
        "git_head": head,
        "tree_dirty": tree_dirty,
        "scope_sha256": spec_scope.scope_digest(root, scope),
        "scope_digest_algo": spec_scope.scope_digest_algo,
        "scope_dirty": False,
    }
    path = root / "verify" / f"{check_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def approve_and_pass(root: Path, approvals: Path, spec: Path) -> None:
    """Bring the committed contract to DONE: approval + fresh passing evidence."""
    approve(root, approvals, spec)
    head = git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, spec, check_id, head)


def make_done(
    tmp_path: Path,
    *,
    retention: str | None = None,
    name: str = "proj",
    scope: str | None = SCOPE_OK,
) -> tuple[Path, Path, Path]:
    """(root, spec, approvals) of a contract whose derived state is DONE."""
    root = make_repo(tmp_path, name=name, retention=retention, scope=scope)
    approvals = tmp_path / f"{name}-approvals"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve_and_pass(root, approvals, spec)
    assert spec_scope.contract_state(root, spec, approvals) == "DONE"
    return root, spec, approvals


def record_file(approvals: Path, root: Path) -> Path:
    """The single record file of the fixture store."""
    matches = sorted((approvals / spec_scope.root_hash(root.resolve())).glob("*.json"))
    assert len(matches) == 1, matches
    return matches[0]


def set_record_scope_deny(record: Path, deny: list[str]) -> None:
    """Add the additive §3.4 ``scope_deny`` field to a valid record."""
    payload = json.loads(record.read_text(encoding="utf-8"))
    payload["scope_deny"] = deny
    record.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def run(root: Path, approvals: Path, *args: str) -> subprocess.CompletedProcess[str]:
    home = root.parent / f"{root.name}-home"
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run(
        [sys.executable, str(CLI), *args, "--approvals-dir", str(approvals)],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


def archive_path(spec: Path) -> Path:
    return spec.parent / "archive" / spec.name


# ---------------------------------------------------------------------------
# The transition: DONE -> archive/**, nothing deleted
# ---------------------------------------------------------------------------


def test_done_contract_moves_to_archive(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)
    spec_bytes = spec.read_bytes()
    evidence_before = {p.name: p.read_bytes() for p in sorted((root / "verify").glob("*.json"))}
    records_before = {p: p.read_bytes() for p in sorted(approvals.rglob("*.json"))}
    assert spec_bytes and records_before and evidence_before

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "retired alpha" in result.stdout
    assert "state=DONE" in result.stdout and "retention=task" in result.stdout
    assert not spec.exists()
    assert archive.is_file() and archive.read_bytes() == spec_bytes
    # no delete of the governance artifacts, byte for byte
    assert {p.name: p.read_bytes() for p in sorted((root / "verify").glob("*.json"))} == evidence_before
    assert {p: p.read_bytes() for p in sorted(approvals.rglob("*.json"))} == records_before


def test_archived_contract_is_inactive(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)
    assert run(root, approvals, "alpha").returncode == 0

    # the file is still a contract by class, but inactive by location (GOV-3/6)
    text = archive.read_text(encoding="utf-8")
    assert spec_scope.classify(text) == "spec"
    assert spec_scope.is_active_spec(root, archive) is False
    assert spec_scope.contract_state(root, archive, approvals) == "INACTIVE"
    assert spec_scope.find_valid_approval(root, archive, approvals) == (None, None)
    assert spec_scope.approved_scopes(root, approvals) == []


# ---------------------------------------------------------------------------
# State gate: DONE (or the human --force)
# ---------------------------------------------------------------------------


def test_spec_design_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha")

    assert result.returncode == 2
    assert "not DONE" in result.stderr and "SPEC_DESIGN" in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


def test_verify_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = root / ".slim" / "spec" / "alpha.md"
    approve(root, approvals, spec)
    write_evidence(root, spec, "a1", git_head(root), exit_code=1)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"

    result = run(root, approvals, "alpha")

    assert result.returncode == 2
    assert "not DONE" in result.stderr and "VERIFY" in result.stderr
    assert spec.is_file()


def test_done_flag_does_not_bypass_done(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--done")

    assert result.returncode == 2
    assert "--done does not bypass DONE" in result.stderr
    assert spec.is_file()


def test_done_flag_is_accepted_on_done(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)

    result = run(root, approvals, "alpha", "--done")

    assert result.returncode == 0, result.stderr
    assert archive_path(spec).is_file()


def test_done_flag_works_after_the_evidence_commit(tmp_path: Path) -> None:
    """Hybrid: committing verify/** keeps DONE, so the agent may retire with --done."""
    root, spec, approvals = make_done(tmp_path)
    evidence_head = git_head(root)

    commit_all(root, "commit the proof")

    assert git_head(root) != evidence_head
    assert spec_scope.contract_state(root, spec, approvals) == "DONE"

    result = run(root, approvals, "alpha", "--done", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["state"] == "DONE"
    assert payload["freshness"] == "hybrid"
    assert archive_path(spec).is_file()


def test_force_allows_a_non_done_contract(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--force")

    assert result.returncode == 0, result.stderr
    assert archive_path(spec).is_file() and not spec.exists()


# ---------------------------------------------------------------------------
# Retention: standing (or a broken header/policy) needs --force
# ---------------------------------------------------------------------------


def test_standing_retention_requires_force(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path, retention="standing")

    refused = run(root, approvals, "alpha")

    assert refused.returncode == 2
    assert "standing" in refused.stderr and "--force" in refused.stderr
    assert spec.is_file() and not archive_path(spec).exists()

    forced = run(root, approvals, "alpha", "--force")

    assert forced.returncode == 0, forced.stderr
    assert archive_path(spec).is_file()


def test_invalid_retention_header_fails_safe_to_standing(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path, retention="forever")

    refused = run(root, approvals, "alpha")

    assert refused.returncode == 2
    assert "invalid 'Retention'" in refused.stderr  # fail-safe warning
    assert spec.is_file()

    assert run(root, approvals, "alpha", "--force").returncode == 0
    assert archive_path(spec).is_file()


def test_policy_standing_blocks_without_force(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"retention": {"default": "standing"}}\n```\n', encoding="utf-8"
    )
    assert spec_scope.retention_for(root, spec.read_text(encoding="utf-8")) == "standing"

    refused = run(root, approvals, "alpha")

    assert refused.returncode == 2 and "standing" in refused.stderr
    assert spec.is_file()
    assert run(root, approvals, "alpha", "--force").returncode == 0
    assert archive_path(spec).is_file()


def test_invalid_policy_is_a_clean_refusal(tmp_path: Path) -> None:
    """An unreadable policy has no freshness model: DONE cannot be proven."""
    root, spec, approvals = make_done(tmp_path)
    (root / "ARCH.md").write_text("```kit-policy\n{not json\n```\n", encoding="utf-8")

    refused = run(root, approvals, "alpha")

    assert refused.returncode == 2, refused.stdout + refused.stderr
    assert "spec-retire: error:" in refused.stderr
    assert "kit-policy" in refused.stderr and "freshness" in refused.stderr
    assert "Traceback" not in refused.stderr
    assert spec.is_file() and not archive_path(spec).exists()

    forced = run(root, approvals, "alpha", "--force")
    assert forced.returncode == 2  # a broken policy is not a --force case
    assert spec.is_file()


def test_invalid_freshness_model_is_a_clean_refusal(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"freshness": {"model": "legacy"}}\n```\n', encoding="utf-8"
    )

    result = run(root, approvals, "alpha")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "freshness.model" in result.stderr
    assert "Traceback" not in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


def test_broken_policy_refuses_even_with_explicit_task_retention(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path, retention="task")
    (root / "ARCH.md").write_text("```kit-policy\n{not json\n```\n", encoding="utf-8")
    # The header still wins locally for display (retention_for), but the CLI
    # cannot derive a state at all without a freshness model.
    assert spec_scope.retention_for(
        root, spec.read_text(encoding="utf-8"), on_policy_error="standing"
    ) == "task"

    result = run(root, approvals, "alpha")

    assert result.returncode == 2, result.stdout + result.stderr
    assert "kit-policy" in result.stderr and "Traceback" not in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


# ---------------------------------------------------------------------------
# Linked worktree: .git is a file -> --in-lane
# ---------------------------------------------------------------------------


def test_linked_worktree_requires_in_lane(tmp_path: Path) -> None:
    main = make_repo(tmp_path, name="main")
    lane = tmp_path / "lane"
    git(main, "worktree", "add", "-q", "--detach", str(lane), "HEAD")
    assert (lane / ".git").is_file()  # a linked worktree, not a plain repo

    approvals = tmp_path / "lane-approvals"
    spec = lane / ".slim" / "spec" / "alpha.md"
    approve_and_pass(lane, approvals, spec)
    assert spec_scope.contract_state(lane, spec, approvals) == "DONE"

    refused = run(lane, approvals, "alpha")

    assert refused.returncode == 2
    assert "linked worktree" in refused.stderr and "--in-lane" in refused.stderr
    assert spec.is_file() and not archive_path(spec).exists()

    accepted = run(lane, approvals, "alpha", "--in-lane")

    assert accepted.returncode == 0, accepted.stderr
    assert archive_path(spec).is_file()


def test_plain_repository_needs_no_in_lane(tmp_path: Path) -> None:
    root, _spec, approvals = make_done(tmp_path)
    assert not (root / ".git").is_file()

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# Archive collision and class/location refusals
# ---------------------------------------------------------------------------


def test_archive_collision_is_refused(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)
    archive.parent.mkdir(parents=True)
    archive.write_text("# older occupant\n", encoding="utf-8")

    result = run(root, approvals, "alpha")

    assert result.returncode == 2
    assert "already exists" in result.stderr
    assert spec.is_file()
    assert archive.read_text(encoding="utf-8") == "# older occupant\n"


def test_index_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path, status="roadmap")
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha")

    assert result.returncode == 2
    assert "index" in result.stderr and "not a contract" in result.stderr
    assert (root / ".slim" / "spec" / "alpha.md").is_file()


def test_undeclared_file_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    mystery = root / ".slim" / "spec" / "mystery.md"
    mystery.write_text("# no status line here\n", encoding="utf-8")
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "mystery")

    assert result.returncode == 2
    assert "undeclared" in result.stderr
    assert mystery.is_file()


def test_already_archived_path_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    archived = root / ".slim" / "spec" / "archive" / "old.md"
    archived.parent.mkdir(parents=True)
    archived.write_text(
        "# old\n\n- **Статус спецификации:** `approved`\n", encoding="utf-8"
    )
    approvals = tmp_path / "approvals"

    result = run(root, approvals, str(archived))

    assert result.returncode == 2
    assert "not an active contract" in result.stderr
    assert archived.is_file()


def test_spec_outside_spec_dir_is_refused(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    stray = root / ".slim" / "spec" / "notes" / "stray.md"
    stray.parent.mkdir(parents=True)
    stray.write_text("# stray\n\n- **Статус спецификации:** `approved`\n", encoding="utf-8")
    approvals = tmp_path / "approvals"

    result = run(root, approvals, str(stray))

    assert result.returncode == 2
    assert "not an active contract" in result.stderr


# ---------------------------------------------------------------------------
# Dry run and JSON: the exact payload, and nothing written
# ---------------------------------------------------------------------------


def test_dry_run_prints_plan_and_writes_nothing(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)
    before = {
        "spec": spec.read_bytes(),
        "verify": {p.name: p.read_bytes() for p in sorted((root / "verify").glob("*.json"))},
        "approvals": {p: p.read_bytes() for p in sorted(approvals.rglob("*.json"))},
    }

    result = run(root, approvals, "alpha", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "would retire alpha" in result.stdout
    assert "state=DONE" in result.stdout
    assert "freshness=hybrid" in result.stdout
    assert "retention=task" in result.stdout
    assert f"from: {spec.resolve()}" in result.stdout
    assert f"to  : {archive.resolve()}" in result.stdout
    assert result.stdout.count("would retire") == 1
    # nothing moved, nothing written
    assert spec.read_bytes() == before["spec"]
    assert not archive.exists()
    assert {p.name: p.read_bytes() for p in sorted((root / "verify").glob("*.json"))} == before["verify"]
    assert {p: p.read_bytes() for p in sorted(approvals.rglob("*.json"))} == before["approvals"]


def test_json_dry_run_payload(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)

    result = run(root, approvals, "alpha", "--dry-run", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload == {
        "slug": "alpha",
        "state": "DONE",
        "freshness": "hybrid",
        "retention": "task",
        "from": str(spec.resolve()),
        "to": str(archive.resolve()),
        "moved": False,
        "deny": [],
    }
    assert spec.is_file() and not archive.exists()


def test_json_success_payload(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    archive = archive_path(spec)

    result = run(root, approvals, "alpha", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["slug"] == "alpha"
    assert payload["state"] == "DONE"
    assert payload["freshness"] == "hybrid"
    assert payload["retention"] == "task"
    assert payload["from"] == str(spec.resolve())
    assert payload["to"] == str(archive.resolve())
    assert payload["moved"] is True
    assert payload["deny"] == []
    assert set(payload) == {
        "slug",
        "state",
        "freshness",
        "retention",
        "from",
        "to",
        "moved",
        "deny",
    }
    assert archive.is_file()


# ---------------------------------------------------------------------------
# The deny set that stops applying (spec §3.8)
# ---------------------------------------------------------------------------

DENY_SCOPE = '{"allow": ["src/**"], "deny": ["docs/**", "config/command/**"]}'


def test_success_prints_the_deny_set_of_the_spec_fence(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path, scope=DENY_SCOPE)

    result = run(root, approvals, "alpha")

    assert result.returncode == 0, result.stderr
    assert "deny: docs/**, config/command/**" in result.stdout
    assert "stops applying" in result.stdout
    assert archive_path(spec).is_file()


def test_dry_run_prints_the_deny_set_without_writing(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path, scope=DENY_SCOPE)

    result = run(root, approvals, "alpha", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "would retire alpha" in result.stdout
    assert "deny: docs/**, config/command/**" in result.stdout
    assert spec.is_file() and not archive_path(spec).exists()


def test_deny_set_prefers_the_valid_approval_record(tmp_path: Path) -> None:
    root, _spec, approvals = make_done(tmp_path)  # the fence itself denies nothing
    set_record_scope_deny(record_file(approvals, root), ["evidence/**", "*.db"])

    result = run(root, approvals, "alpha", "--dry-run", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["deny"] == ["evidence/**", "*.db"]


def test_approval_deny_wins_over_the_spec_fence(tmp_path: Path) -> None:
    root, _spec, approvals = make_done(tmp_path, scope=DENY_SCOPE)
    set_record_scope_deny(record_file(approvals, root), ["approvals-only/**"])

    result = run(root, approvals, "alpha", "--dry-run", "--json")

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["deny"] == ["approvals-only/**"]


def test_no_deny_prints_none(tmp_path: Path) -> None:
    root, _spec, approvals = make_done(tmp_path, scope='{"allow": ["src/**"], "deny": []}')

    human = run(root, approvals, "alpha", "--dry-run")
    payload = json.loads(run(root, approvals, "alpha", "--dry-run", "--json").stdout)

    assert human.returncode == 0, human.stderr
    assert "deny: (none)" in human.stdout
    assert payload["deny"] == []


def test_force_without_a_valid_approval_prints_the_fence_deny(tmp_path: Path) -> None:
    root = make_repo(tmp_path, scope=DENY_SCOPE)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--force", "--dry-run", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["state"] == "SPEC_DESIGN"
    assert payload["deny"] == ["docs/**", "config/command/**"]


# ---------------------------------------------------------------------------
# --done/--force exclusivity and the INVALID hard refusal
# ---------------------------------------------------------------------------


def test_done_and_force_are_mutually_exclusive(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)

    result = run(root, approvals, "alpha", "--done", "--force")

    assert result.returncode == 2
    assert "mutually exclusive" in result.stderr
    assert "--done" in result.stderr and "--force" in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


def test_done_and_force_are_refused_for_a_draft_too(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--force", "--done")

    assert result.returncode == 2
    assert "mutually exclusive" in result.stderr
    assert (root / ".slim" / "spec" / "alpha.md").is_file()


BROKEN_DODS = [
    ("{not json", "invalid 'dod' block JSON"),
    (
        '{"checks": [{"id": "a", "cmd": "true"}, {"id": "a", "cmd": "true"}]}',
        "duplicate",
    ),
    ('{"checks": [{"id": "../../escape", "cmd": "true"}]}', "unsafe dod check id"),
]


@pytest.mark.parametrize(("dod_body", "fragment"), BROKEN_DODS)
def test_invalid_contract_is_refused(tmp_path: Path, dod_body: str, fragment: str) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha", dod_body=dod_body)
    approvals = tmp_path / "approvals"
    assert spec_scope.contract_state(root, spec, approvals) == "INVALID"

    result = run(root, approvals, "alpha")

    assert result.returncode == 2
    assert "INVALID" in result.stderr
    assert fragment in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


@pytest.mark.parametrize(("dod_body", "fragment"), BROKEN_DODS)
def test_force_does_not_override_invalid(tmp_path: Path, dod_body: str, fragment: str) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha", dod_body=dod_body)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--force")

    assert result.returncode == 2
    assert "INVALID" in result.stderr and "--force" in result.stderr
    assert fragment in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


# ---------------------------------------------------------------------------
# Target resolution and CLI surface
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target", ["alpha", "alpha.md", ".slim/spec/alpha.md"])
def test_target_forms(tmp_path: Path, target: str) -> None:
    root, spec, approvals = make_done(tmp_path)

    result = run(root, approvals, target)

    assert result.returncode == 0, result.stderr
    assert archive_path(spec).is_file()


def test_unknown_slug_exits_1(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "does-not-exist")

    assert result.returncode == 1
    assert "available slugs" in result.stderr and "alpha" in result.stderr


def test_no_project_root_exits_2(tmp_path: Path) -> None:
    sandbox = tmp_path / "sandbox"
    (sandbox / ".git").mkdir(parents=True)
    stray = sandbox / "alpha.md"
    stray.write_text("# stray\n\n- **Статус спецификации:** `approved`\n", encoding="utf-8")
    approvals = tmp_path / "approvals"

    result = run(sandbox, approvals, str(stray))

    assert result.returncode == 2
    assert "no project root" in result.stderr


def test_missing_target_exits_1(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals)

    assert result.returncode == 1
    assert "target is required" in result.stderr


def test_unknown_option_exits_1(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "alpha", "--nope")

    assert result.returncode == 1
    assert "unknown option" in result.stderr


def test_approvals_dir_requires_a_value(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}

    for extra in (["--approvals-dir"], ["--approvals-dir="]):
        result = subprocess.run(
            [sys.executable, str(CLI), "alpha", *extra],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 1, (extra, result.stdout, result.stderr)
        assert "--approvals-dir" in result.stderr, extra
    assert (root / ".slim" / "spec" / "alpha.md").is_file()


def test_help_exits_0(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"

    result = run(root, approvals, "--help")

    assert result.returncode == 0
    assert "spec-retire" in result.stdout
    assert "--in-lane" in result.stdout and "--force" in result.stdout


def test_state_is_derived_from_the_given_approvals_dir(tmp_path: Path) -> None:
    root, spec, _approvals = make_done(tmp_path)
    empty_store = tmp_path / "empty-approvals"  # same spec, no matching record

    result = run(root, empty_store, "alpha")

    assert result.returncode == 2
    assert "SPEC_DESIGN" in result.stderr  # the record is not visible here
    assert spec.is_file()


def test_env_approvals_dir_fallback(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)
    home = tmp_path / "proj-home"
    home.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "OPENCODE_APPROVALS_DIR": str(approvals),
        "PYTHONDONTWRITEBYTECODE": "1",
    }

    result = subprocess.run(
        [sys.executable, str(CLI), "alpha"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert archive_path(spec).is_file()


# ---------------------------------------------------------------------------
# Lane policy: --in-lane names a genuine linked worktree, nothing else (§3.7)
# ---------------------------------------------------------------------------


def test_in_lane_in_the_main_checkout_is_refused_before_the_state(
    tmp_path: Path,
) -> None:
    """A draft in main with --in-lane: the flag is named, never the DONE state."""
    root = make_repo(tmp_path)  # alpha is a draft: DONE would also refuse
    approvals = tmp_path / "approvals"
    spec = root / ".slim" / "spec" / "alpha.md"

    result = run(root, approvals, "alpha", "--in-lane")

    assert result.returncode == 2
    assert "--in-lane" in result.stderr
    assert "not one" in result.stderr or "not a linked worktree" in result.stderr
    assert "not DONE" not in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


def test_in_lane_in_the_main_checkout_is_refused_even_when_done(tmp_path: Path) -> None:
    root, spec, approvals = make_done(tmp_path)

    result = run(root, approvals, "alpha", "--in-lane")

    assert result.returncode == 2
    assert "--in-lane" in result.stderr
    assert spec.is_file() and not archive_path(spec).exists()


def test_linked_refusal_names_the_main_project_root(tmp_path: Path) -> None:
    main = make_repo(tmp_path, name="main")
    lane = tmp_path / "lane"
    git(main, "worktree", "add", "-q", "--detach", str(lane), "HEAD")
    approvals = tmp_path / "lane-approvals"
    spec = lane / ".slim" / "spec" / "alpha.md"
    approve_and_pass(lane, approvals, spec)

    refused = run(lane, approvals, "alpha")

    assert refused.returncode == 2
    assert "linked worktree" in refused.stderr
    assert "--in-lane" in refused.stderr
    assert str(main.resolve()) in refused.stderr  # the main project root, not the top
    assert "merged" in refused.stderr  # the retire policy is stated
    assert spec.is_file() and not archive_path(spec).exists()


def test_subproject_lane_archives_inside_the_project_root(tmp_path: Path) -> None:
    """A lane of ``repo/sub/proj`` archives in ``<lane>/sub/proj/.slim/spec``."""
    main = make_repo(tmp_path, name="main")
    sub = main / "sub" / "proj"
    write_spec(sub, "alpha")
    commit_all(main)
    lane = tmp_path / "lane"
    git(main, "worktree", "add", "-q", "-b", "lane/sub", str(lane))

    lane_project = lane / "sub" / "proj"
    lane_spec = lane_project / ".slim" / "spec" / "alpha.md"
    assert lane_spec.is_file()
    approvals = tmp_path / "lane-approvals"
    approve_and_pass(lane_project, approvals, lane_spec)
    assert spec_scope.contract_state(lane_project, lane_spec, approvals) == "DONE"
    assert spec_scope.is_linked_worktree(lane_project) is True

    result = run(lane_project, approvals, "alpha", "--in-lane")

    assert result.returncode == 0, result.stderr
    archive = lane_project / ".slim" / "spec" / "archive" / "alpha.md"
    assert archive.is_file()
    assert not lane_spec.exists()
    # Branch-local and project-scoped: nothing is archived at the lane worktree
    # top, and main keeps its own active copy for the post-merge retire.
    assert not (lane / ".slim" / "spec" / "archive" / "alpha.md").exists()
    assert (main / "sub" / "proj" / ".slim" / "spec" / "alpha.md").is_file()
