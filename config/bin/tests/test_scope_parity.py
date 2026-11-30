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

The third part exercises the shared-library phase of the approved contract
``gate-integrity-p0`` (§3.5, §3.7, §3.8, §3.9, §3.10):

* ``DOD_ID_RE``/``dod_id_problem``/``dod_checks_strict``: unsafe ids never
  become a ``verify/`` path, malformed and duplicate ``dod`` are explicit;
* ``tree_dirty`` ignores ``.slim/drafts/**`` (symmetric with ``.slim/spec``);
* ``atomic_write`` fsyncs the payload before the rename and keeps the original
  file + no temp litter on failure;
* approval records: one-spec listing with digests/additive fields, portfolio
  ``active``/``retired``/``orphan`` classification, env/flag store resolver;
* ``evidence_state``: the single state renderer, parity with
  ``contract_state``, archive → ``INACTIVE``, malformed/duplicate → ``INVALID``;
* conflicts: ``conflict-check-unavailable`` without git and the conservative
  ``pattern-shadow`` warning for untracked paths.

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
    scope_sha256: str | None = None,
    scope_digest_algo: str | None = spec_scope.scope_digest_algo,
    scope_dirty: bool = False,
    exit_code: int = 0,
) -> Path:
    """Hand-crafted evidence v3 (the fields ``evidence_state`` actually reads).

    The fixture contracts declare an empty ``allow`` mandate, so their current
    digest is the SHA-256 over no files; ``scope_sha256`` defaults to exactly
    that, i.e. evidence that is fresh under the default ``hybrid`` model.
    """
    if scope_sha256 is None:
        scope_sha256 = spec_scope.scope_digest(root, spec_scope.Scope((), ()))
    record: dict = {
        "check": check_id,
        "cmd": "true",
        "exit_code": exit_code,
        "spec_sha256": digest,
        "tree_dirty": tree_dirty,
        "scope_sha256": scope_sha256,
        "scope_digest_algo": scope_digest_algo,
        "scope_dirty": scope_dirty,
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
    assert spec_scope.read_kit_policy(tmp_path) == {
        "retention": {"default": "task"},
        "freshness": {"model": "hybrid"},
    }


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

    assert spec_scope.read_kit_policy(tmp_path) == {
        "retention": {"default": "task"},
        "freshness": {"model": "hybrid"},
    }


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


# ---------------------------------------------------------------------------
# gate-integrity-p0: DoD-id safety (spec §3.5)
# ---------------------------------------------------------------------------


CHECK_FIELDS = {
    "id",
    "cmd",
    "evidence",
    "hash_matches",
    "exit_code",
    "passing",
    "present",
    "stale",
    "stale_reason",
    "git_head",
    "tree_dirty",
    "scope_sha256",
    "scope_digest_algo",
    "scope_dirty",
}


def state_of(root: Path, spec: Path, approvals: Path) -> dict:
    """``evidence_state`` for the spec's current bytes and the project HEAD."""
    try:
        payload = spec.read_bytes()
        text = payload.decode("utf-8")
        digest: str | None = spec_scope.sha256_hex(payload)
    except (OSError, UnicodeDecodeError):
        text = None
        digest = None
    return spec_scope.evidence_state(
        root, spec, text, digest, spec_scope.git_head(root), approvals
    )


def dod_body(*checks: tuple[str, str]) -> str:
    return json.dumps({"checks": [{"id": cid, "cmd": cmd} for cid, cmd in checks]})


@pytest.mark.parametrize(
    "cid", ["a", "0", "check-1", "a.b_c-d", "A" * 128, "x.y.z", "9lives"]
)
def test_dod_id_problem_accepts_plain_file_names(cid: str) -> None:
    assert spec_scope.dod_id_problem(cid) is None, cid


@pytest.mark.parametrize(
    ("cid", "fragment"),
    [
        ("", "empty"),
        (".", "relative path"),
        ("..", "relative path"),
        ("a/b", "separator"),
        ("a\\b", "separator"),
        ("../verify/x", "separator"),
        ("/etc/passwd", "absolute"),
        ("C:\\x", "absolute"),
        ("x\x00y", "NUL"),
        ("A" * 129, "longer"),
        ("-lead", "plain file name"),
        ("a b", "plain file name"),
        ("a\nb", "plain file name"),
        ("ключ", "plain file name"),
    ],
)
def test_dod_id_problem_rejects_every_unsafe_form(cid: str, fragment: str) -> None:
    problem = spec_scope.dod_id_problem(cid)
    assert problem is not None, cid
    assert fragment in problem, (cid, problem)


def test_dod_checks_strict_parses_valid_order_and_commands() -> None:
    text = "```dod\n" + dod_body(("b2", "ctest"), ("a1", "pytest -q")) + "\n```\n"

    parsed = spec_scope.dod_checks_strict(text)

    assert parsed.present is True
    assert parsed.errors == ()
    assert parsed.checks == (("b2", "ctest"), ("a1", "pytest -q"))
    assert parsed.ids == ("b2", "a1")
    # An empty checks list is a legal (if useless) block: no error, no checks.
    empty = spec_scope.dod_checks_strict("```dod\n" + dod_body() + "\n```\n")
    assert empty.present is True and empty.errors == () and empty.checks == ()


def test_dod_checks_strict_reports_a_missing_fence() -> None:
    parsed = spec_scope.dod_checks_strict("# spec\n\nno dod here\n")

    assert parsed.present is False
    assert parsed.checks == ()
    assert parsed.errors == (spec_scope.DOD_MISSING_ERROR,)


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ("{not json", "invalid 'dod' block JSON"),
        ("[]", "must be an object"),
        ('{"checks": {}}', "must be an object"),
        ('{"checks": [1]}', "not an object"),
        ('{"checks": [{"cmd": "true"}]}', "non-empty string 'id'"),
        ('{"checks": [{"id": 3, "cmd": "true"}]}', "non-empty string 'id'"),
        ('{"checks": [{"id": "a"}]}', "string 'cmd'"),
        ('{"checks": [{"id": "a", "cmd": 1}]}', "string 'cmd'"),
        ('{"checks": [{"id": "a/b", "cmd": "true"}]}', "unsafe dod check id"),
        ('{"checks": [{"id": "..", "cmd": "true"}]}', "unsafe dod check id"),
        ('{"checks": [{"id": "a", "cmd": "true"}, {"id": "a", "cmd": "true"}]}', "duplicate"),
    ],
)
def test_dod_checks_strict_reports_every_defect(body: str, fragment: str) -> None:
    parsed = spec_scope.dod_checks_strict("```dod\n" + body + "\n```\n")

    assert parsed.present is True
    assert parsed.checks == (), "a defective block must never expose usable checks"
    assert any(fragment in error for error in parsed.errors), parsed.errors


def test_dod_checks_strict_reports_unsafe_ids_as_errors_not_checks() -> None:
    body = dod_body(("../../../tmp/x", "true"), ("a/b", "true"), ("..", "true"))
    parsed = spec_scope.dod_checks_strict("```dod\n" + body + "\n```\n")

    assert parsed.checks == ()
    assert len(parsed.errors) == 3
    for fragment in ("../../../tmp/x", "a/b", ".."):
        assert fragment in "\n".join(parsed.errors)


def test_dod_check_ids_stays_tolerant_and_unvalidated() -> None:
    """Compatibility view: the ids come back verbatim, safety is the caller's job."""
    text = "```dod\n" + dod_body(("../escape", "true"), ("ok", "true"), ("ok", "true")) + "\n```\n"

    assert spec_scope.dod_check_ids(text) == ["../escape", "ok", "ok"]
    assert spec_scope.dod_checks_strict(text).errors


def test_evidence_path_never_leaves_verify(tmp_path: Path) -> None:
    assert spec_scope.evidence_path(tmp_path, "ok") == tmp_path / "verify" / "ok.json"
    for cid in ("../x", "../../../../tmp/opencode/x", "/etc/passwd", "a/b", "a\\b", "..", "."):
        assert spec_scope.evidence_path(tmp_path, cid) is None, cid


def test_evidence_outside_verify_is_never_read(tmp_path: Path) -> None:
    """An id escaping ``verify/`` cannot produce DONE, even with valid evidence."""
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", dod=dod_body(("../../outside", "true")))
    commit_all(root)
    head = git_head(root)
    approve_spec(root, approvals, spec)
    (root / "verify").mkdir()  # the traversal only resolves if `verify/` exists

    # ``root/verify/../../outside.json`` == ``tmp_path/outside.json``: a
    # perfectly valid evidence payload at the path the traversal would read.
    # The pre-fix reader returned DONE here; the strict id rule must not.
    outside = tmp_path / "outside.json"
    outside.write_text(
        json.dumps(
            {
                "check": "../../outside",
                "cmd": "true",
                "exit_code": 0,
                "spec_sha256": sha_file(spec),
                "git_head": head,
                "tree_dirty": False,
            }
        ),
        encoding="utf-8",
    )

    state = state_of(root, spec, approvals)

    assert state["state"] == "INVALID"
    assert state["checks"] == []
    assert state["errors"]
    assert any("unsafe dod check id" in error for error in state["errors"])
    assert spec_scope.contract_state(root, spec, approvals) == "INVALID"
    assert spec_scope.evidence_path(root, "../../outside") is None


def test_approval_conflicts_report_unsafe_ids_as_invalid_check(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["config/**"]))
    new = write_spec(root, "new", dod=dod_body(("../escape", "true")))
    commit_all(root)
    approve_spec(root, approvals, old)

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(conflict.kind, conflict.severity, conflict.path) for conflict in conflicts] == [
        ("invalid-check", "error", ".slim/spec/new.md")
    ]
    assert "path separator" in conflicts[0].detail


# ---------------------------------------------------------------------------
# gate-integrity-p0: fence occurrences (spec §3.4.5)
# ---------------------------------------------------------------------------


def test_fence_occurrences_returns_count_and_lines() -> None:
    text = "\n".join(
        [
            "# spec",  # 1
            "",  # 2
            "```scope",  # 3
            scope_json(allow=["a"]),  # 4
            "```",  # 5
            "",  # 6
            "```dod",  # 7
            dod_body(("a1", "true")),  # 8
            "```",  # 9
            "",  # 10
            "```scope",  # 11
            scope_json(allow=["b"]),  # 12
            "```",  # 13
        ]
    )

    scope_hits = spec_scope.fence_occurrences(text, "scope")
    dod_hits = spec_scope.fence_occurrences(text, "dod")

    assert [(hit.info, hit.line) for hit in scope_hits] == [("scope", 3), ("scope", 11)]
    assert [(hit.info, hit.line) for hit in dod_hits] == [("dod", 7)]
    # parse_fences stays first-wins: the duplicate is ignored by every reader.
    assert json.loads(spec_scope.parse_fences(text)["scope"])["allow"] == ["a"]
    assert scope_hits[1].body == scope_json(allow=["b"])


def test_fence_occurrences_matches_tilde_and_unclosed_fences() -> None:
    text = "~~~dod\n" + dod_body(("a1", "true")) + "\n~~~\n\n```dod\n{\"checks\": []"

    hits = spec_scope.fence_occurrences(text, "dod")

    assert [(hit.line, hit.body) for hit in hits] == [
        (1, dod_body(("a1", "true"))),
        (5, '{"checks": []'),
    ]
    assert spec_scope.parse_fences(text)["dod"] == dod_body(("a1", "true"))


# ---------------------------------------------------------------------------
# gate-integrity-p0: drafts never make the tree dirty (spec §3.7)
# ---------------------------------------------------------------------------


def test_tree_dirty_ignores_drafts_specs_and_verify(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "scratch.md").write_text("notes\n", encoding="utf-8")
    write_spec(root, "draft-only")
    (root / "verify").mkdir()
    (root / "verify" / "e.json").write_text("{}\n", encoding="utf-8")

    assert spec_scope.tree_dirty(root) is False

    (root / "src" / "app.py").write_text("# changed\n", encoding="utf-8")
    assert spec_scope.tree_dirty(root) is True


def test_tree_dirty_untracked_draft_is_clean_but_new_source_is_not(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "note.md").write_text("x\n", encoding="utf-8")
    assert spec_scope.tree_dirty(root) is False

    (root / "src" / "brand-new.py").write_text("# new\n", encoding="utf-8")
    assert spec_scope.tree_dirty(root) is True


# ---------------------------------------------------------------------------
# gate-integrity-p0: write durability (spec §3.10)
# ---------------------------------------------------------------------------


def test_atomic_write_fsyncs_before_replace(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "record.json"
    events: list[str] = []
    real_fsync = os.fsync
    real_replace = os.replace

    def tracking_fsync(descriptor: int) -> None:
        events.append("fsync")
        real_fsync(descriptor)

    def tracking_replace(source, destination) -> None:
        events.append("replace")
        real_replace(source, destination)

    monkeypatch.setattr(spec_scope.os, "fsync", tracking_fsync)
    monkeypatch.setattr(spec_scope.os, "replace", tracking_replace)

    spec_scope.atomic_write(target, b'{"ok": true}\n')

    assert target.read_bytes() == b'{"ok": true}\n'
    assert events.count("replace") == 1
    assert events.index("fsync") < events.index("replace")
    # fsync applies to the payload before the rename; the directory fsync is
    # best-effort and must not be required for the write to succeed.
    assert events.count("fsync") >= 1


def test_atomic_write_failure_keeps_the_original_and_no_temp(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "record.json"
    target.write_bytes(b"original\n")

    def failing_replace(source, destination) -> None:
        raise OSError("boom")

    monkeypatch.setattr(spec_scope.os, "replace", failing_replace)

    with pytest.raises(OSError, match="boom"):
        spec_scope.atomic_write(target, b"new\n")

    assert target.read_bytes() == b"original\n"
    assert [path.name for path in tmp_path.iterdir()] == ["record.json"]


# ---------------------------------------------------------------------------
# gate-integrity-p0: approval records (spec §3.4, §3.8)
# ---------------------------------------------------------------------------


def record_payload(root: Path, spec: Path, **extra) -> dict:
    record = {
        "root": str(root.resolve()),
        "spec": spec_scope.spec_rel(root.resolve(), spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    record.update(extra)
    return record


def write_record_file(approvals: Path, root: Path, name: str, payload: dict) -> Path:
    rec_dir = approvals / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    path = rec_dir / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def test_spec_approval_records_lists_valid_and_stale_with_additive_fields(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha")
    commit_all(root)
    approve_spec(root, approvals, spec)
    stale_digest = sha_file(spec)

    # A later edit makes the old record stale; a hand-written legacy record for
    # the *current* bytes (arbitrary filename) is the valid one.  Records are
    # matched by their `spec` field, never by filename.
    spec.write_text(spec.read_text(encoding="utf-8") + "\nlater edit\n", encoding="utf-8")
    legacy = write_record_file(
        approvals,
        root,
        "zz-legacy-alpha.json",
        record_payload(
            root,
            spec,
            previous_sha256="a" * 64,
            scope_allow=["src/**"],
            scope_deny=["docs/**"],
            dod_ids=["a1", "a2"],
            retention="task",
            unknown_future_field={"ignored": True},
        ),
    )

    records = spec_scope.spec_approval_records(root, spec, approvals)

    assert [record.path.name for record in records] == ["alpha.json", "zz-legacy-alpha.json"]
    assert [record.valid for record in records] == [False, True]
    assert [record.sha256 for record in records] == [stale_digest, sha_file(spec)]
    current = records[1]
    assert current.path == legacy
    assert current.spec == spec.resolve()
    assert current.recorded_spec == ".slim/spec/alpha.md"
    assert current.previous_sha256 == "a" * 64
    assert current.scope_allow == ("src/**",)
    assert current.scope_deny == ("docs/**",)
    assert current.dod_ids == ("a1", "a2")
    assert current.retention == "task"
    assert current.approved_at == STAMP
    assert current.malformed is False
    assert spec_scope.spec_approval_records(root, write_spec(root, "other"), approvals) == []


def test_classify_approval_records_active_retired_orphan(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    active = write_spec(root, "active")
    stale = write_spec(root, "stale")
    gone = write_spec(root, "gone")
    archived = write_spec(root, "archived-direct", subdir=Path("archive"))
    index = write_spec(root, "ROADMAP", token="`roadmap`")
    commit_all(root)
    approve_spec(root, approvals, active)
    approve_spec(root, approvals, stale)
    approve_spec(root, approvals, gone)
    approve_spec(root, approvals, archived)
    stale.write_text(stale.read_text(encoding="utf-8") + "\nedited\n", encoding="utf-8")
    # The sanctioned `spec-retire` flow: move the spec, keep the record naming
    # the old active path (spec-retire never rewrites the record).
    (root / ".slim" / "spec" / "archive").mkdir(parents=True, exist_ok=True)
    gone.replace(root / ".slim" / "spec" / "archive" / "gone.md")
    write_record_file(approvals, root, "roadmap.json", record_payload(root, index))
    write_record_file(
        approvals,
        root,
        "deleted.json",
        {
            "root": str(root.resolve()),
            "spec": ".slim/spec/deleted.md",
            "spec_sha256": "0" * 64,
            "approved_at": STAMP,
        },
    )
    # A missing path outside `.slim/spec` never borrows an archive file name.
    write_record_file(
        approvals,
        root,
        "outside.json",
        {
            "root": str(root.resolve()),
            "spec": "lib/gone.md",
            "spec_sha256": "0" * 64,
            "approved_at": STAMP,
        },
    )
    rec_dir = approvals / spec_scope.root_hash(root.resolve())
    (rec_dir / "broken.json").write_text("{not json\n", encoding="utf-8")
    (rec_dir / "nameless.json").write_text(
        json.dumps({"root": str(root.resolve()), "spec_sha256": "0" * 64}),
        encoding="utf-8",
    )

    buckets = spec_scope.classify_approval_records(root, approvals)

    assert sorted(record.path.name for record in buckets["active"]) == ["active.json", "stale.json"]
    assert sorted(record.path.name for record in buckets["retired"]) == [
        "archived-direct.json",
        "gone.json",
    ]
    assert sorted(record.path.name for record in buckets["orphan"]) == [
        "broken.json",
        "deleted.json",
        "nameless.json",
        "outside.json",
        "roadmap.json",
    ]
    by_name = {record.path.name: record for records in buckets.values() for record in records}
    assert by_name["active.json"].valid is True
    assert by_name["stale.json"].valid is False
    assert by_name["gone.json"].valid is False
    assert by_name["archived-direct.json"].valid is False
    assert by_name["broken.json"].malformed is True
    assert by_name["nameless.json"].malformed is True


def test_approval_store_env_and_explicit_resolver(tmp_path: Path, monkeypatch) -> None:
    root = make_repo(tmp_path)
    store = tmp_path / "env-approvals"
    spec = write_spec(root, "alpha")
    commit_all(root)
    approve_spec(root, store, spec)

    monkeypatch.setenv("OPENCODE_APPROVALS_DIR", str(store))
    record_file, record = spec_scope.find_valid_approval(root, spec)

    assert record is not None
    assert str(store) == str(spec_scope.approvals_dir_from())
    assert spec_scope.approvals_dir_from(tmp_path / "explicit") == tmp_path / "explicit"
    assert [item.path for item in spec_scope.spec_approval_records(root, spec)] == [record_file]
    assert spec_scope.classify_approval_records(root)["active"][0].path == record_file


# ---------------------------------------------------------------------------
# gate-integrity-p0: one state/evidence renderer (spec §3.8)
# ---------------------------------------------------------------------------


def test_evidence_state_parity_with_contract_state(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    index = write_spec(root, "ROADMAP", token="`roadmap`")
    undeclared = write_spec(root, "loose", status_line=False)
    archived = write_spec(root, "gone", subdir=Path("archive"))
    missing = root / ".slim" / "spec" / "absent.md"
    spec = write_spec(root, "alpha", dod=DOD_TWO)
    commit_all(root)
    head = git_head(root)
    spec_ref = ".slim/spec/alpha.md"

    def parity(target: Path, expected: str) -> dict:
        state = state_of(root, target, approvals)
        assert state["state"] == expected, (target, state)
        assert state["state"] == spec_scope.contract_state(root, target, approvals)
        assert {"state", "checks", "approval_record", "active"} <= set(state)
        for check in state["checks"]:
            assert set(check) == CHECK_FIELDS, check
        return state

    parity(missing, "INTAKE")
    for non_contract in (index, undeclared, archived):
        state = parity(non_contract, "INACTIVE")
        assert state["checks"] == []
    # `active` is the strict *location* predicate, so an index directly in
    # `.slim/spec` is location-active while its role still has no lifecycle;
    # only archive/** is inactive by location.
    assert state_of(root, archived, approvals)["active"] is False
    assert state_of(root, index, approvals)["active"] is True
    assert state_of(root, archived, approvals)["archived"] is True
    assert state_of(root, index, approvals)["archived"] is False

    draft = parity(spec, "SPEC_DESIGN")
    assert draft["active"] is True
    assert draft["approval_record"] is None
    assert [check["id"] for check in draft["checks"]] == ["a1", "a2"]
    assert all(check["present"] is False for check in draft["checks"])

    approve_spec(root, approvals, spec)
    approved = parity(spec, "APPROVED")
    assert approved["approval_record"] is not None
    assert [(check["id"], check["cmd"]) for check in approved["checks"]] == [
        ("a1", "true"),
        ("a2", "true"),
    ]
    assert all(check["present"] is False and check["passing"] is False for check in approved["checks"])

    digest = sha_file(spec)
    write_evidence(root, "a1", spec_ref=spec_ref, digest=digest, head=head)
    verify = parity(spec, "VERIFY")
    assert verify["checks"][0]["passing"] is True
    assert verify["checks"][1]["present"] is False

    write_evidence(root, "a2", spec_ref=spec_ref, digest=digest, head=head)
    done = parity(spec, "DONE")
    empty_scope_digest = spec_scope.scope_digest(root, spec_scope.Scope((), ()))
    check = done["checks"][0]
    assert check == {
        "id": "a1",
        "cmd": "true",
        "evidence": "verify/a1.json",
        "hash_matches": True,
        "exit_code": 0,
        "passing": True,
        "present": True,
        "stale": False,
        "stale_reason": [],
        "git_head": head,
        "tree_dirty": False,
        "scope_sha256": empty_scope_digest,
        "scope_digest_algo": "v2",
        "scope_dirty": False,
    }

    write_evidence(root, "a2", spec_ref=spec_ref, digest=digest, head="0" * 40)
    assert parity(spec, "VERIFY")["checks"][0]["passing"] is True

    write_evidence(root, "a1", spec_ref=spec_ref, digest="0" * 64, head=head)
    write_evidence(root, "a2", spec_ref=spec_ref, digest="0" * 64, head=head)
    parity(spec, "APPROVED")


def test_evidence_state_missing_dod_is_approved_not_invalid(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    spec = write_spec(root, "alpha", dod=None)
    commit_all(root)
    approve_spec(root, approvals, spec)

    state = state_of(root, spec, approvals)

    assert state["state"] == "APPROVED"
    assert state["errors"] == ()
    assert state["dod_present"] is False
    assert state["checks"] == []


def test_evidence_state_malformed_unsafe_and_duplicate_dod_are_invalid(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    broken = write_spec(root, "broken", dod="{not json")
    unsafe = write_spec(root, "unsafe", dod=dod_body(("../../escape", "true")))
    duplicate = write_spec(root, "dup", dod=dod_body(("x1", "true"), ("x1", "true")))
    commit_all(root)
    for spec in (broken, unsafe, duplicate):
        approve_spec(root, approvals, spec)

    for spec in (broken, unsafe, duplicate):
        state = state_of(root, spec, approvals)
        assert state["state"] == "INVALID", (spec.name, state)
        assert state["state"] == spec_scope.contract_state(root, spec, approvals)
        assert state["errors"], spec.name
        assert state["checks"] == []
        assert state["approval_record"] is not None  # the record itself is valid

    # A draft with a broken dod is an explicit error too, never a silent draft.
    draft_broken = write_spec(root, "draft-broken", dod="{not json")
    assert state_of(root, draft_broken, approvals)["state"] == "INVALID"


# ---------------------------------------------------------------------------
# gate-integrity-p0: conflict-check warnings (spec §3.9)
# ---------------------------------------------------------------------------


def test_conflicts_without_git_warn_when_an_approval_exists(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["src/**"]))
    new = write_spec(root, "new", scope=scope_json(allow=["src/**"]))
    approve_spec(root, approvals, old)

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(conflict.kind, conflict.severity) for conflict in conflicts] == [
        ("conflict-check-unavailable", "warning")
    ]
    assert "git ls-files" in conflicts[0].detail

    # With no valid approval there is nothing the unavailable check could have
    # contradicted; a fresh project must not warn on every approval.
    assert (
        spec_scope.approval_conflicts(
            root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), tmp_path / "empty"
        )
        == []
    )


def test_conflicts_pattern_shadow_for_untracked_paths(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(deny=["src/new/**"]))
    new = write_spec(root, "new", scope=scope_json(allow=["src/new/**"]))
    commit_all(root)
    approve_spec(root, approvals, old)
    assert not (root / "src" / "new").exists()

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(c.kind, c.severity, c.path, c.pattern, c.spec) for c in conflicts] == [
        ("pattern-shadow", "warning", "src/new/**", "src/new/**", ".slim/spec/old.md")
    ]
    assert "not proof" in conflicts[0].detail


def test_conflicts_pattern_shadow_candidate_deny_vs_existing_allow(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(allow=["src/new/**"]))
    new = write_spec(root, "new", scope=scope_json(deny=["src/new/**"]))
    commit_all(root)
    approve_spec(root, approvals, old)

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(c.kind, c.severity, c.path, c.pattern, c.spec) for c in conflicts] == [
        ("pattern-shadow", "warning", "src/new/**", "src/new/**", ".slim/spec/old.md")
    ]


def test_conflicts_tracked_deny_shadow_replaces_the_pattern_warning(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(root, "old", scope=scope_json(deny=["src/new/**"]))
    new = write_spec(root, "new", scope=scope_json(allow=["src/new/**"]))
    (root / "src" / "new").mkdir()
    (root / "src" / "new" / "feature.py").write_text("# feature\n", encoding="utf-8")
    commit_all(root)
    approve_spec(root, approvals, old)

    conflicts = spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    )

    assert [(c.kind, c.severity, c.path) for c in conflicts] == [
        ("deny-shadow", "error", "src/new/feature.py")
    ]


def test_pattern_shadow_static_prefix_is_conservative_and_zoned(tmp_path: Path) -> None:
    assert spec_scope.static_prefix("src/new/**") == "src/new/"
    assert spec_scope.static_prefix("config/*.py") == "config/"
    assert spec_scope.static_prefix("docs/adr/0001.md") == "docs/adr/0001.md"
    assert spec_scope.static_prefix("**/x") == ""
    assert spec_scope.static_prefix("[ab]/x") == ""

    root = make_repo(tmp_path)
    approvals = tmp_path / "approvals"
    old = write_spec(
        root, "old", scope=scope_json(allow=[".slim/spec/**", "verify/**"], deny=["docs/**"])
    )
    new = write_spec(
        root, "new", scope=scope_json(allow=["verify/**", ".slim/spec/**"], deny=[".slim/spec/**"])
    )
    commit_all(root)
    approve_spec(root, approvals, old)

    # Governance zones are conflict-exempt: no pattern-level noise there.
    assert spec_scope.approval_conflicts(
        root, new, spec_scope.parse_scope(new.read_text(encoding="utf-8")), approvals
    ) == []
