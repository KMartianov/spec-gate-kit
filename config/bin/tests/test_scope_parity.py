r"""Parity test for the ``scope`` glob matcher and the lifecycle helpers.

The language-neutral vector table ``config/tools/gov/scope_vectors.json`` is the
single source of truth for the observable semantics of both matchers:

* ``spec_scope.glob_match``   ↔ ``globMatch``   in ``plugins/spec-gate.ts``
* ``spec_scope.scope_allows`` ↔ ``scopeAllows`` in ``plugins/spec-gate.ts``

Every ``pattern_cases`` entry is run through ``glob_match`` and every
``scope_cases`` entry through ``scope_allows``.  The TypeScript harness consumes
the same table, so a drift on either side turns this pair red.

The second half exercises the shared lifecycle/conflict helpers of the approved
contract ``lifecycle-conflicts-p0`` (§3.2 policy, §3.3 retention, §3.6
conflicts/derived state):

* policy: exact-``kit-policy`` fence, defaults, invalid JSON/types/values;
* retention: header wins, policy default, invalid → ``standing`` (fail-safe);
* conflicts: deny-shadow both ways, shared-writer, valid-approvals-only,
  ``.slim/spec``/``verify`` exemption, ``dod-history``;
* ``contract_state``: every transition, mirrored from ``bin/spec-status``.

Paths are resolved from this file (never from ``cwd``); stdlib + pytest only.
The lifecycle helpers are Python-only (no TS twin yet), so their expectations
are frozen here rather than in ``scope_vectors.json``.

Invariant (spec §3.5):

$$
\operatorname{match}_{\mathrm{TS}}(r,p) = \operatorname{match}_{\mathrm{PY}}(r,p)
\quad \forall\,(r,p)\in\text{vectors}
$$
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

BIN = Path(__file__).resolve().parents[1]  # config/bin
VECTORS = BIN.parent / "tools" / "gov" / "scope_vectors.json"  # config/tools/gov/...

sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

DATA = json.loads(VECTORS.read_text(encoding="utf-8"))
PATTERN_CASES = DATA["pattern_cases"]
SCOPE_CASES = DATA["scope_cases"]

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
STAMP = "2026-01-01T00:00:00+00:00"
DOD_TWO = '{"checks": [{"id": "a1", "cmd": "true"}, {"id": "a2", "cmd": "true"}]}'


@pytest.fixture(autouse=True)
def _isolated_approvals(tmp_path_factory, monkeypatch) -> None:
    """No test may fall back to the live ``~/.local/share/opencode`` store.

    Every helper takes an explicit ``approvals_dir``; this autouse redirect is
    the second line of defence, so an accidentally omitted argument reads an
    empty throwaway directory instead of the human's real records.
    """
    monkeypatch.setattr(
        spec_scope, "APPROVALS_DIR", tmp_path_factory.mktemp("live-approvals")
    )


def _ids(cases: list[dict]) -> list[str]:
    return [case["id"] for case in cases]


def test_vector_file_shape() -> None:
    """The table is well-formed and covers the mandated minimum."""
    assert DATA.get("version") == 1, "version must be 1"
    assert len(PATTERN_CASES) >= 17, "the 17 mandated pattern cases are missing"
    assert len(SCOPE_CASES) >= 4, "mandated scope cases are missing"
    ids = _ids(PATTERN_CASES) + _ids(SCOPE_CASES)
    assert len(ids) == len(set(ids)), f"duplicate vector ids: {ids}"
    for case in PATTERN_CASES:
        assert set(case) == {"id", "rel", "pattern", "match"}, case
        assert isinstance(case["match"], bool), case
    for case in SCOPE_CASES:
        assert set(case) == {"id", "rel", "allow", "deny", "allowed"}, case
        assert isinstance(case["allowed"], bool), case
        assert isinstance(case["allow"], list), case
        assert isinstance(case["deny"], list), case


@pytest.mark.parametrize("case", PATTERN_CASES, ids=_ids(PATTERN_CASES))
def test_pattern_case(case: dict) -> None:
    """``glob_match`` agrees with the frozen expectation of every vector."""
    got = spec_scope.glob_match(case["rel"], case["pattern"])
    assert got is case["match"], (
        f"pattern case {case['id']!r}: "
        f"glob_match({case['rel']!r}, {case['pattern']!r}) = {got!r}, "
        f"expected {case['match']!r}"
    )


@pytest.mark.parametrize("case", SCOPE_CASES, ids=_ids(SCOPE_CASES))
def test_scope_case(case: dict) -> None:
    """``scope_allows`` agrees with the frozen expectation of every vector."""
    scope = spec_scope.Scope(tuple(case["allow"]), tuple(case["deny"]))
    got = spec_scope.scope_allows(scope, case["rel"])
    assert got is case["allowed"], (
        f"scope case {case['id']!r}: "
        f"scope_allows(allow={case['allow']!r}, deny={case['deny']!r}, "
        f"rel={case['rel']!r}) = {got!r}, expected {case['allowed']!r}"
    )


# ---------------------------------------------------------------------------
# Lifecycle helpers (spec §3.2, §3.3, §3.6)
# ---------------------------------------------------------------------------


def sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def scope_json(allow: list[str] | tuple[str, ...] = (), deny: list[str] | tuple[str, ...] = ()) -> str:
    return json.dumps({"allow": list(allow), "deny": list(deny)})


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True, env=GIT_ENV)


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


def make_repo(tmp_path: Path, *, name: str = "proj") -> Path:
    """Throwaway git repo with tracked files in every conflict-relevant zone."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    files = {
        "src/app.py": "# app\n",
        "src/shared.py": "# shared\n",
        "lib/util.py": "# util\n",
        "config/app.py": "# config\n",
        "docs/readme.md": "# docs\n",
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    return root


def write_spec(
    root: Path,
    slug: str,
    *,
    token: str = "`draft`",
    scope: str = '{"allow": [], "deny": []}',
    dod: str | None = None,
    retention: str | None = None,
    status_line: bool = True,
    subdir: Path | None = None,
) -> Path:
    lines = [f"# spec {slug}", ""]
    if status_line:
        lines.append(f"- **Статус спецификации:** {token}")
    if retention is not None:
        lines.append(f"- **Retention:** `{retention}`   <!-- task | standing -->")
    lines.append("")
    lines += ["```scope", scope, "```", ""]
    if dod is not None:
        lines += ["```dod", dod, "```", ""]
    directory = root / ".slim" / "spec" if subdir is None else root / ".slim" / "spec" / subdir
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{slug}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_record(root: Path, approvals: Path, spec: Path) -> None:
    """Hand-crafted valid approval record for the spec's current bytes."""
    record = {
        "root": str(root.resolve()),
        "spec": spec_scope.spec_rel(root.resolve(), spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    rec_dir = approvals / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{spec.stem}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def approve_spec(root: Path, approvals: Path, spec: Path) -> None:
    """Flip the status line to approved, then record the post-flip digest."""
    text = spec.read_text(encoding="utf-8").replace("`draft`", "`approved`", 1)
    text = text.replace("\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1)
    spec.write_text(text, encoding="utf-8")
    write_record(root, approvals, spec)


def write_evidence(
    root: Path,
    check_id: str,
    *,
    spec_ref: str | None,
    digest: str,
    head: str | None = None,
    tree_dirty: bool = False,
    exit_code: int = 0,
) -> Path:
    """Hand-crafted evidence (the fields ``contract_state`` actually reads)."""
    record: dict = {
        "check": check_id,
        "cmd": "true",
        "exit_code": exit_code,
        "spec_sha256": digest,
        "tree_dirty": tree_dirty,
    }
    if spec_ref is not None:
        record["spec"] = spec_ref
    if head is not None:
        record["git_head"] = head
    path = root / "verify" / f"{check_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


ARCH_POLICY = """# ARCH.md

```kit-policy
{
  "delivery": {"system": "gitlab", "issue_required": true},
  "lane": {"mode": "worktree", "path": ".slim/worktrees"},
  "docs": {"profile": "draft", "roots": ["docs"]},
  "retention": {"default": "standing"}
}
```
"""


# --- policy ---------------------------------------------------------------


def test_policy_absent_returns_documented_default(tmp_path: Path) -> None:
    assert spec_scope.read_kit_policy(tmp_path) == {"retention": {"default": "task"}}


def test_policy_parses_fence_and_preserves_unknown_keys(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text(ARCH_POLICY, encoding="utf-8")

    policy = spec_scope.read_kit_policy(tmp_path)

    assert policy["retention"] == {"default": "standing"}
    assert policy["delivery"] == {"system": "gitlab", "issue_required": True}
    assert policy["lane"]["mode"] == "worktree"
    assert policy["docs"]["roots"] == ["docs"]


def test_policy_without_retention_gets_the_default(tmp_path: Path) -> None:
    body = '{"delivery": {"system": "none"}}'
    (tmp_path / "ARCH.md").write_text(f"```kit-policy\n{body}\n```\n", encoding="utf-8")

    assert spec_scope.read_kit_policy(tmp_path)["retention"] == {"default": "task"}


def test_policy_other_fences_are_not_the_policy(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text("```other\n{broken json\n```\n", encoding="utf-8")

    assert spec_scope.read_kit_policy(tmp_path) == {"retention": {"default": "task"}}


def test_policy_invalid_json_raises(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text('```kit-policy\n{"retention": \n```\n', encoding="utf-8")

    with pytest.raises(spec_scope.PolicyError, match="invalid 'kit-policy' JSON"):
        spec_scope.read_kit_policy(tmp_path)


def test_policy_non_object_body_raises(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text('```kit-policy\n["task"]\n```\n', encoding="utf-8")

    with pytest.raises(spec_scope.PolicyError, match="must be a JSON object"):
        spec_scope.read_kit_policy(tmp_path)


def test_policy_invalid_retention_raises(tmp_path: Path) -> None:
    body = '{"retention": {"default": "forever"}}'
    (tmp_path / "ARCH.md").write_text(f"```kit-policy\n{body}\n```\n", encoding="utf-8")

    with pytest.raises(spec_scope.PolicyError, match="retention.default"):
        spec_scope.read_kit_policy(tmp_path)


def test_policy_invalid_retention_type_raises(tmp_path: Path) -> None:
    body = '{"retention": {"default": 1}}'
    (tmp_path / "ARCH.md").write_text(f"```kit-policy\n{body}\n```\n", encoding="utf-8")

    with pytest.raises(spec_scope.PolicyError, match="must be a string"):
        spec_scope.read_kit_policy(tmp_path)


# --- retention header -----------------------------------------------------


def test_retention_header_wins_over_policy(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text(ARCH_POLICY, encoding="utf-8")

    assert spec_scope.retention_for(tmp_path, "- **Retention:** `task`") == "task"
    assert spec_scope.retention_for(tmp_path, "- **Retention:** `standing`") == "standing"


def test_retention_missing_header_uses_policy_default(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text(ARCH_POLICY, encoding="utf-8")

    assert spec_scope.retention_for(tmp_path, "# spec\n") == "standing"
    assert spec_scope.retention_for(tmp_path, None) == "standing"


def test_retention_missing_policy_defaults_to_task(tmp_path: Path) -> None:
    assert spec_scope.retention_for(tmp_path, "# spec\n") == "task"


def test_retention_invalid_value_fails_safe_to_standing(tmp_path: Path) -> None:
    text = "- **Retention:** `forever`"

    assert spec_scope.retention_for(tmp_path, text) == "standing"
    problem = spec_scope.retention_problem(text)
    assert problem is not None and "forever" in problem


def test_retention_value_is_exact_lowercase(tmp_path: Path) -> None:
    """The key is case-insensitive; the value is not (fail-safe ``standing``)."""
    text = "- **retention:** `TASK`"

    assert spec_scope.retention_for(tmp_path, text) == "standing"
    assert spec_scope.retention_problem(text) is not None


def test_retention_empty_value_is_invalid(tmp_path: Path) -> None:
    text = "- **Retention:**   <!-- task | standing -->"

    assert spec_scope.retention_for(tmp_path, text) == "standing"
    assert "empty" in (spec_scope.retention_problem(text) or "")


def test_retention_valid_and_absent_have_no_problem(tmp_path: Path) -> None:
    assert spec_scope.retention_problem("- **Retention:** `task`") is None
    assert spec_scope.retention_problem("# spec\n") is None
    assert spec_scope.retention_problem(None) is None


def test_retention_invalid_policy_is_visible_to_callers(tmp_path: Path) -> None:
    (tmp_path / "ARCH.md").write_text('```kit-policy\n{"retention": \n```\n', encoding="utf-8")

    # Display default stays ``task``; the raise is available to a destructive caller.
    assert spec_scope.retention_for(tmp_path, "# spec\n") == "task"
    assert (
        spec_scope.retention_for(tmp_path, "# spec\n", on_policy_error="standing")
        == "standing"
    )
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.read_kit_policy(tmp_path)


# --- approval conflicts ---------------------------------------------------


def test_conflicts_deny_shadow_both_directions_and_shared_writer(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["src/**", "lib/**"], deny=["config/**"]))
    new = write_spec(
        root,
        "new",
        scope=scope_json(allow=["config/app.py", "src/shared.py"], deny=["lib/**"]),
    )
    commit_all(root)
    approve_spec(root, approvals, old)

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [
        (conflict.kind, conflict.severity, conflict.path, conflict.pattern, conflict.detail)
        for conflict in conflicts
    ] == [
        ("deny-shadow", "error", "config/app.py", "config/**", "existing deny blocks candidate"),
        ("deny-shadow", "error", "lib/util.py", "lib/**", "candidate deny blocks existing"),
        ("shared-writer", "warning", "src/shared.py", "src/shared.py", "both scopes allow the file"),
    ]
    assert {conflict.spec for conflict in conflicts} == {".slim/spec/old.md"}
    assert all(conflict.path != "src/app.py" for conflict in conflicts)


def test_conflicts_compare_valid_approvals_only(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["src/app.py"]))
    new = write_spec(root, "new", scope=scope_json(allow=["src/app.py"]))
    commit_all(root)
    assert spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    ) == []

    # An approval whose spec bytes changed is invalid: still no conflict.
    approve_spec(root, approvals, old)
    old.write_text(old.read_text(encoding="utf-8") + "\nstale edit\n", encoding="utf-8")
    assert spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    ) == []

    # A fresh record for the new bytes brings the existing allow into play.
    write_record(root, approvals, old)
    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )
    assert [(conflict.kind, conflict.path) for conflict in conflicts] == [
        ("shared-writer", "src/app.py")
    ]


def test_conflicts_skip_spec_and_verify_zones(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=[".slim/spec/**", "verify/**"]))
    new = write_spec(root, "new", scope=scope_json(deny=[".slim/spec/**", "verify/**"]))
    (root / "verify").mkdir()
    (root / "verify" / "e.json").write_text("{}\n", encoding="utf-8")
    commit_all(root)
    approve_spec(root, approvals, old)

    assert spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    ) == []


def test_conflicts_ignore_the_candidates_own_approval(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", scope=scope_json(allow=["src/**"]))
    commit_all(root)
    approve_spec(root, approvals, spec)

    assert spec_scope.approval_conflicts(
        root, spec, spec_scope.parse_scope(spec.read_text(encoding="utf-8")), approvals
    ) == []


def test_conflicts_dod_history(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["config/**"]))
    dod = json.dumps(
        {
            "checks": [
                {"id": cid, "cmd": "true"}
                for cid in ("shared", "own", "broken", "archived", "missing", "nameless")
            ]
        }
    )
    new = write_spec(root, "new", scope=scope_json(allow=["src/**"]), dod=dod)
    commit_all(root)
    approve_spec(root, approvals, old)

    verify = root / "verify"
    verify.mkdir()
    (verify / "shared.json").write_text(
        json.dumps({"spec": ".slim/spec/old.md"}), encoding="utf-8"
    )
    (verify / "own.json").write_text(
        json.dumps({"spec": ".slim/spec/new.md"}), encoding="utf-8"
    )
    (verify / "broken.json").write_text("{not json", encoding="utf-8")
    (verify / "archived.json").write_text(
        json.dumps({"spec": ".slim/spec/archive/gone.md"}), encoding="utf-8"
    )
    (verify / "missing.json").write_text(
        json.dumps({"spec": ".slim/spec/deleted.md"}), encoding="utf-8"
    )
    (verify / "nameless.json").write_text(json.dumps({}), encoding="utf-8")

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(conflict.kind, conflict.severity, conflict.path, conflict.spec) for conflict in conflicts] == [
        ("dod-history", "error", "verify/archived.json", ".slim/spec/archive/gone.md"),
        ("dod-history", "error", "verify/missing.json", ".slim/spec/deleted.md"),
        ("dod-history", "error", "verify/nameless.json", "unknown"),
        ("dod-history", "error", "verify/shared.json", ".slim/spec/old.md"),
    ]
    assert all(conflict.pattern is None for conflict in conflicts)


def test_conflicts_are_sorted_deterministically(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["src/**"], deny=["docs/**"]))
    new = write_spec(root, "new", scope=scope_json(allow=["docs/readme.md", "src/**"]))
    commit_all(root)
    approve_spec(root, approvals, old)
    scope = spec_scope.parse_scope(new.read_text(encoding="utf-8"))

    first = spec_scope.approval_conflicts(root, new, scope, approvals)
    second = spec_scope.approval_conflicts(root, new, scope, approvals)

    assert first == second
    assert first == sorted(first, key=lambda c: (c.severity, c.kind, c.path, c.spec))


# --- derived contract state -----------------------------------------------


def test_contract_state_intake_and_inactive(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    index = write_spec(root, "ROADMAP", token="`roadmap`")
    undeclared = write_spec(root, "loose", status_line=False)
    archived = write_spec(root, "gone", subdir=Path("archive"))
    commit_all(root)

    assert spec_scope.contract_state(root, root / ".slim" / "spec" / "absent.md", approvals) == "INTAKE"
    for spec in (index, undeclared, archived):
        assert spec_scope.contract_state(root, spec, approvals) == "INACTIVE"


def test_contract_state_full_transition_sequence(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", dod=DOD_TWO)
    commit_all(root)
    head = git_head(root)
    spec_ref = ".slim/spec/alpha.md"

    assert spec_scope.contract_state(root, spec, approvals) == "SPEC_DESIGN"

    approve_spec(root, approvals, spec)
    assert spec_scope.contract_state(root, spec, approvals) == "APPROVED"

    digest = sha_file(spec)
    write_evidence(root, "a1", spec_ref=spec_ref, digest=digest, head=head)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"

    write_evidence(root, "a2", spec_ref=spec_ref, digest=digest, head=head)
    assert spec_scope.contract_state(root, spec, approvals) == "DONE"

    # Any single failing check drops the whole contract back to VERIFY.
    write_evidence(root, "a2", spec_ref=spec_ref, digest=digest, head=head, exit_code=1)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"


def test_contract_state_requires_fresh_evidence(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", dod=DOD_TWO)
    commit_all(root)
    head = git_head(root)
    approve_spec(root, approvals, spec)
    digest = sha_file(spec)  # the post-approval bytes are the identity
    spec_ref = ".slim/spec/alpha.md"

    stale_head = "0" * 40
    write_evidence(root, "a1", spec_ref=spec_ref, digest=digest, head=stale_head)
    write_evidence(root, "a2", spec_ref=spec_ref, digest=digest, head=head)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"

    write_evidence(root, "a1", spec_ref=spec_ref, digest=digest, head=head, tree_dirty=True)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"

    # Legacy evidence without git_head is stale by definition.
    write_evidence(root, "a1", spec_ref=spec_ref, digest=digest, head=None)
    assert spec_scope.contract_state(root, spec, approvals) == "VERIFY"


def test_contract_state_untraceable_evidence_is_not_present(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", dod=DOD_TWO)
    commit_all(root)
    head = git_head(root)
    approve_spec(root, approvals, spec)

    # Evidence for another revision: neither check is present -> APPROVED.
    write_evidence(root, "a1", spec_ref=".slim/spec/alpha.md", digest="0" * 64, head=head)
    write_evidence(root, "a2", spec_ref=".slim/spec/alpha.md", digest="0" * 64, head=head)
    assert spec_scope.contract_state(root, spec, approvals) == "APPROVED"


def test_contract_state_spec_edit_invalidates_the_approval(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha")
    commit_all(root)
    approve_spec(root, approvals, spec)
    assert spec_scope.contract_state(root, spec, approvals) == "APPROVED"

    spec.write_text(spec.read_text(encoding="utf-8") + "\nlater edit\n", encoding="utf-8")

    assert spec_scope.contract_state(root, spec, approvals) == "SPEC_DESIGN"
