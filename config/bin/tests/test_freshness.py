r"""Freshness v3: policy, digest v2, scope dirty, ancestry, hybrid/scope/head.

The approved contract ``freshness-hybrid-p0`` (§3.1-§3.6) replaces the single
global HEAD rule with a project-selectable freshness model:

* ``ARCH.md`` ``freshness.model``: ``hybrid`` (default), ``scope`` (live
  ``optflow-seg`` compatibility) or ``head`` (legacy); invalid/unknown raises
  ``PolicyError``, absence means ``hybrid`` (§3.1);
* digest v2: ``scope_digest`` always excludes the governance zones
  (``.slim/spec/**``, ``.slim/drafts/**``, ``verify/**``), even for
  ``scope=None`` or ``allow: ["**"]`` (§3.2, invariant 5);
* ``scope_dirty`` reads ``git status --porcelain -z`` and checks both paths of
  a rename/copy; ignored files never count; no git fails closed (§3.2);
* ``is_ancestor``: ``git merge-base --is-ancestor`` over full 40/64-hex object
  names; equal commits short-circuit; invalid input is ``False`` (§3.3);
* hybrid: evidence is fresh only when it was captured on a clean tree and a
  clean scope, with the v2 algorithm marker, an ancestor ``git_head`` and the
  same current scope digest, and the scope is clean now (§3.3);
* ``scope``: compare ``scope_sha256`` only, legacy HEAD fallback when absent;
  ``head``: the exact pre-hybrid rule (§3.4).

Every case runs in a throwaway git repository; the approval store is redirected
to ``tmp_path`` and the host git config is suppressed.  Stdlib + pytest only.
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
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}
STAMP = "2026-01-01T00:00:00+00:00"
DOD_TWO = '{"checks": [{"id": "a1", "cmd": "true"}, {"id": "a2", "cmd": "true"}]}'
SCOPE_SRC = '{"allow": ["src/**"], "deny": []}'
SRC_SCOPE = spec_scope.Scope(("src/**",), ())

#: Sentinel for "leave the key out of the evidence file" (legacy/v2 shapes).
_OMIT = object()


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path_factory, monkeypatch) -> None:
    """No test may read the live approval store or the host git config."""
    monkeypatch.setattr(
        spec_scope, "APPROVALS_DIR", tmp_path_factory.mktemp("live-approvals")
    )
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )


def commit_all(root: Path, message: str = "fixture") -> str:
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
    head = spec_scope.git_head(root)
    assert head is not None
    return head


def make_repo(tmp_path: Path, *, name: str = "proj") -> Path:
    """Throwaway git repo with tracked files inside and outside ``src/``."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    files = {
        ".gitignore": "*.log\nbuild/\n",
        "src/app.py": "# app\n",
        "lib/util.py": "# util\n",
        "docs/readme.md": "# docs\n",
    }
    for rel, content in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    return root


def sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_policy(root: Path, policy: dict) -> Path:
    path = root / "ARCH.md"
    path.write_text(
        "```kit-policy\n" + json.dumps(policy, indent=2) + "\n```\n", encoding="utf-8"
    )
    return path


def write_spec(
    root: Path,
    slug: str = "alpha",
    *,
    scope: str = SCOPE_SRC,
    dod: str | None = DOD_TWO,
) -> Path:
    lines = [
        f"# spec {slug}",
        "",
        "- **Статус спецификации:** `draft`",
        "",
        "```scope",
        scope,
        "```",
        "",
    ]
    if dod is not None:
        lines += ["```dod", dod, "```", ""]
    path = root / ".slim" / "spec" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def write_record(root: Path, approvals: Path, spec: Path) -> None:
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


def contract_repo(
    tmp_path: Path, *, model: str | None = None, name: str = "proj"
) -> tuple[Path, Path, Path]:
    """Committed repo + approved contract; ``model`` writes ``ARCH.md`` first."""
    root = make_repo(tmp_path, name=name)
    approvals = tmp_path / "approvals"
    if model is not None:
        write_policy(root, {"freshness": {"model": model}})
    spec = write_spec(root)
    commit_all(root)
    approve_spec(root, approvals, spec)
    return root, approvals, spec


def declared_digest(root: Path, spec: Path) -> str | None:
    """Current digest over the spec's own declared scope (as the renderer does)."""
    return spec_scope.scope_digest(
        root, spec_scope.parse_scope(spec.read_text(encoding="utf-8"))
    )


def evidence_fields(root: Path, spec: Path) -> dict[str, object]:
    """The v3 fields a fresh hybrid evidence file needs at capture time."""
    digest = declared_digest(root, spec)
    assert isinstance(digest, str), "fixtures always run inside a git repository"
    return {
        "spec_digest": sha_file(spec),
        "git_head": spec_scope.git_head(root),
        "scope_sha256": digest,
    }


def write_evidence(
    root: Path,
    check_id: str,
    *,
    spec_digest: str,
    git_head: str | None = None,
    tree_dirty: bool = False,
    scope_sha256: object = _OMIT,
    scope_digest_algo: object = spec_scope.scope_digest_algo,
    scope_dirty: object = False,
    exit_code: int = 0,
) -> Path:
    """Hand-crafted evidence; ``_OMIT`` leaves a key out (legacy/v2 shape)."""
    record: dict = {
        "check": check_id,
        "cmd": "true",
        "exit_code": exit_code,
        "spec_sha256": spec_digest,
        "tree_dirty": tree_dirty,
    }
    if git_head is not None:
        record["git_head"] = git_head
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


def write_pair(root: Path, spec: Path, **overrides: object) -> None:
    """Both DoD checks get identical evidence, with optional field overrides."""
    fields = {**evidence_fields(root, spec), **overrides}
    for check_id in ("a1", "a2"):
        write_evidence(root, check_id, **fields)  # type: ignore[arg-type]


def state_of(root: Path, spec: Path, approvals: Path) -> dict:
    """``evidence_state`` for the spec's current bytes and the real HEAD."""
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


# ---------------------------------------------------------------------------
# Policy: ARCH.md ``freshness`` (§3.1)
# ---------------------------------------------------------------------------


def test_policy_absent_defaults_to_hybrid(tmp_path: Path) -> None:
    assert spec_scope.read_kit_policy(tmp_path) == {
        "retention": {"default": "task"},
        "freshness": {"model": "hybrid"},
    }
    assert spec_scope.freshness_model(tmp_path) == "hybrid"
    assert spec_scope.FRESHNESS_MODELS == ("hybrid", "scope", "head")


def test_policy_freshness_partial_keeps_other_keys(tmp_path: Path) -> None:
    write_policy(
        tmp_path,
        {
            "retention": {"default": "standing"},
            "custom": {"note": "preserved"},
            "freshness": {"model": "scope", "note": "preserved too"},
        },
    )

    policy = spec_scope.read_kit_policy(tmp_path)

    assert policy["freshness"] == {"model": "scope", "note": "preserved too"}
    assert policy["retention"] == {"default": "standing"}
    assert policy["custom"] == {"note": "preserved"}
    assert spec_scope.freshness_model(tmp_path) == "scope"


def test_policy_freshness_without_model_defaults_to_hybrid(tmp_path: Path) -> None:
    write_policy(tmp_path, {"freshness": {}})

    assert spec_scope.read_kit_policy(tmp_path)["freshness"] == {"model": "hybrid"}
    assert spec_scope.freshness_model(tmp_path) == "hybrid"


def test_policy_without_freshness_defaults_to_hybrid(tmp_path: Path) -> None:
    write_policy(tmp_path, {"retention": {"default": "standing"}})

    assert spec_scope.read_kit_policy(tmp_path)["freshness"] == {"model": "hybrid"}
    assert spec_scope.freshness_model(tmp_path) == "hybrid"


@pytest.mark.parametrize("model", ["hybrid", "scope", "head"])
def test_policy_accepts_each_model(tmp_path: Path, model: str) -> None:
    write_policy(tmp_path, {"freshness": {"model": model}})

    assert spec_scope.freshness_model(tmp_path) == model


@pytest.mark.parametrize("freshness", [[], "hybrid", None, 3])
def test_policy_non_object_freshness_raises(tmp_path: Path, freshness: object) -> None:
    write_policy(tmp_path, {"freshness": freshness})

    with pytest.raises(spec_scope.PolicyError, match="freshness"):
        spec_scope.read_kit_policy(tmp_path)


@pytest.mark.parametrize("model", [None, 1, ["scope"], True])
def test_policy_non_string_model_raises(tmp_path: Path, model: object) -> None:
    write_policy(tmp_path, {"freshness": {"model": model}})

    with pytest.raises(spec_scope.PolicyError, match=r"freshness\.model"):
        spec_scope.read_kit_policy(tmp_path)


def test_policy_unknown_model_raises(tmp_path: Path) -> None:
    write_policy(tmp_path, {"freshness": {"model": "legacy"}})

    with pytest.raises(spec_scope.PolicyError, match="one of"):
        spec_scope.freshness_model(tmp_path)


def test_evidence_state_surfaces_an_invalid_policy(tmp_path: Path) -> None:
    """Never a silent default: the renderer raises PolicyError (spec §3.1)."""
    root = make_repo(tmp_path)
    write_policy(root, {"freshness": {"model": "unknown"}})
    spec = write_spec(root)

    with pytest.raises(spec_scope.PolicyError):
        state_of(root, spec, tmp_path / "approvals")


# ---------------------------------------------------------------------------
# Digest v2: governance zones are always excluded (§3.2)
# ---------------------------------------------------------------------------


def test_scope_digest_algo_marker() -> None:
    assert spec_scope.scope_digest_algo == "v2"


def test_scope_digest_excludes_governance_zones(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".slim" / "spec" / "note.md").write_text("spec\n", encoding="utf-8")
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "draft.md").write_text("draft\n", encoding="utf-8")
    (root / "verify").mkdir()
    (root / "verify" / "a1.json").write_text("{}\n", encoding="utf-8")
    commit_all(root)

    before = spec_scope.scope_digest(root, None)

    (root / ".slim" / "spec" / "note.md").write_text("changed\n", encoding="utf-8")
    (root / ".slim" / "drafts" / "draft.md").write_text("changed\n", encoding="utf-8")
    (root / "verify" / "a1.json").write_text('{"changed": true}\n', encoding="utf-8")

    assert spec_scope.scope_digest(root, None) == before


def test_scope_digest_excludes_governance_even_for_allow_all(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".slim" / "spec" / "note.md").write_text("spec\n", encoding="utf-8")
    (root / "verify").mkdir()
    (root / "verify" / "a1.json").write_text("{}\n", encoding="utf-8")
    commit_all(root)
    allow_all = spec_scope.Scope(("**",), ())

    before = spec_scope.scope_digest(root, allow_all)
    (root / ".slim" / "spec" / "note.md").write_text("changed\n", encoding="utf-8")
    (root / "verify" / "a1.json").write_text('{"changed": true}\n', encoding="utf-8")

    assert spec_scope.scope_digest(root, allow_all) == before
    assert before == spec_scope.scope_digest(root, None)


def test_scope_digest_follows_scope_content_only(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    src_before = spec_scope.scope_digest(root, SRC_SCOPE)
    all_before = spec_scope.scope_digest(root, None)

    (root / "docs" / "readme.md").write_text("# changed\n", encoding="utf-8")
    assert spec_scope.scope_digest(root, SRC_SCOPE) == src_before
    assert spec_scope.scope_digest(root, None) != all_before

    (root / "src" / "app.py").write_text("# changed\n", encoding="utf-8")
    assert spec_scope.scope_digest(root, SRC_SCOPE) != src_before


def test_scope_digest_of_empty_mandate_is_the_empty_hash(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    assert (
        spec_scope.scope_digest(root, spec_scope.Scope((), ()))
        == hashlib.sha256(b"").hexdigest()
    )


def test_scope_digest_without_git_is_none(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("# app\n", encoding="utf-8")

    assert spec_scope.scope_digest(tmp_path, None) is None
    assert spec_scope.scope_digest(tmp_path, SRC_SCOPE) is None


# ---------------------------------------------------------------------------
# scope_dirty (§3.2): tracked/untracked/ignored/rename/governance/no git
# ---------------------------------------------------------------------------


def test_scope_dirty_clean_repository(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    assert spec_scope.scope_dirty(root, SRC_SCOPE) is False
    assert spec_scope.scope_dirty(root, None) is False


def test_scope_dirty_tracked_change_inside_and_outside_scope(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / "src" / "app.py").write_text("# changed\n", encoding="utf-8")

    assert spec_scope.scope_dirty(root, SRC_SCOPE) is True
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("lib/**",), ())) is False
    assert spec_scope.scope_dirty(root, None) is True


def test_scope_dirty_untracked_and_ignored(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / "src" / "debug.log").write_text("noise\n", encoding="utf-8")

    # ``*.log`` is gitignored: git does not report it, so it is not dirty.
    assert spec_scope.scope_dirty(root, SRC_SCOPE) is False

    (root / "src" / "new.py").write_text("# new\n", encoding="utf-8")
    assert spec_scope.scope_dirty(root, SRC_SCOPE) is True

    (root / "src" / "new.py").unlink()
    (root / "docs" / "new.md").write_text("# untracked outside scope\n", encoding="utf-8")
    assert spec_scope.scope_dirty(root, SRC_SCOPE) is False
    assert spec_scope.scope_dirty(root, None) is True


def test_scope_dirty_checks_both_paths_of_a_rename(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    git(root, "mv", "src/app.py", "src/moved.py")

    # ``git status -z`` reports ``R  <to>\0<from>``: both paths count.
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("src/app.py",), ())) is True
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("src/moved.py",), ())) is True
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("lib/**",), ())) is False


def test_scope_dirty_deleted_tracked_file(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / "src" / "app.py").unlink()

    assert spec_scope.scope_dirty(root, SRC_SCOPE) is True
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("lib/**",), ())) is False


def test_scope_dirty_ignores_governance_zones(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".slim" / "spec" / "alpha.md").write_text("# spec\n", encoding="utf-8")
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "note.md").write_text("scratch\n", encoding="utf-8")
    (root / "verify").mkdir()
    (root / "verify" / "a1.json").write_text("{}\n", encoding="utf-8")
    commit_all(root)
    (root / ".slim" / "spec" / "alpha.md").write_text("# spec v2\n", encoding="utf-8")
    (root / "verify" / "a1.json").write_text('{"changed": true}\n', encoding="utf-8")

    allow_all = spec_scope.Scope(("**",), ())
    assert spec_scope.scope_dirty(root, allow_all) is False
    assert spec_scope.scope_dirty(root, None) is False


def test_scope_dirty_expands_a_wholly_untracked_governance_tree(tmp_path: Path) -> None:
    """A collapsed ``?? .slim/`` must not read as a non-governance change.

    ``git status -unormal`` reports a wholly untracked ``.slim/`` as one entry
    (and the same for ``verify/``); ``scope_dirty`` therefore asks for
    ``--untracked-files=all`` so every child is classified per zone.
    """
    root = make_repo(tmp_path)
    (root / ".slim" / "spec" / "x.md").write_text("# spec\n", encoding="utf-8")
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "x.md").write_text("scratch\n", encoding="utf-8")
    (root / "verify").mkdir()
    (root / "verify" / "x.json").write_text("{}\n", encoding="utf-8")

    collapsed = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "-z", "--untracked-files=normal"],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    ).stdout
    assert "?? .slim/" in collapsed, "fixture must reproduce the collapsed entry"

    for scope in (None, spec_scope.Scope(("**",), ())):
        assert spec_scope.scope_dirty(root, scope) is False
    assert spec_scope.tree_dirty(root) is False


def test_scope_dirty_expands_untracked_scope_directories(tmp_path: Path) -> None:
    """A collapsed ``?? src/`` would not match ``src/*.py``; expansion does."""
    root = tmp_path / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "docs" / "readme.md").write_text("# docs\n", encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    (root / "src").mkdir()
    (root / "src" / "new.py").write_text("# new\n", encoding="utf-8")

    collapsed = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain", "-z", "--untracked-files=normal"],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    ).stdout
    assert "?? src/" in collapsed, "fixture must reproduce the collapsed entry"

    assert spec_scope.scope_dirty(root, spec_scope.Scope(("src/*.py",), ())) is True


@pytest.mark.parametrize("rel", [".slim/GATE-OFF", ".slim/other"])
def test_scope_dirty_does_not_ignore_the_rest_of_dot_slim(
    tmp_path: Path, rel: str
) -> None:
    """Only ``.slim/spec``/``.slim/drafts`` are governance, never all of ``.slim``."""
    root = make_repo(tmp_path)
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x\n", encoding="utf-8")
    allow_all = spec_scope.Scope(("**",), ())

    assert spec_scope.scope_dirty(root, allow_all) is True
    assert spec_scope.scope_dirty(root, None) is True
    # Out of a ``src/**`` mandate: still classified, just not this scope's business.
    assert spec_scope.scope_dirty(root, SRC_SCOPE) is False


def test_scope_dirty_sees_gate_off_beside_untracked_governance(tmp_path: Path) -> None:
    """The collapsed ``.slim/`` tree may mix governance and gate-control files."""
    root = make_repo(tmp_path)
    (root / ".slim" / "spec" / "x.md").write_text("# spec\n", encoding="utf-8")
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "x.md").write_text("scratch\n", encoding="utf-8")
    (root / "verify").mkdir()
    (root / "verify" / "x.json").write_text("{}\n", encoding="utf-8")
    (root / ".slim" / "GATE-OFF").write_text("", encoding="utf-8")

    assert spec_scope.scope_dirty(root, spec_scope.Scope(("**",), ())) is True
    assert spec_scope.scope_dirty(root, None) is True


def test_scope_dirty_ignores_gitignored_drafts(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    (root / ".gitignore").write_text(
        "*.log\nbuild/\n.slim/drafts/\n", encoding="utf-8"
    )
    commit_all(root)
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "x.md").write_text("scratch\n", encoding="utf-8")

    assert spec_scope.scope_dirty(root, None) is False
    assert spec_scope.scope_dirty(root, spec_scope.Scope(("**",), ())) is False


def test_scope_dirty_without_git_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("# app\n", encoding="utf-8")

    assert spec_scope.scope_dirty(tmp_path, None) is True
    assert spec_scope.scope_dirty(tmp_path, spec_scope.Scope((), ())) is True


# ---------------------------------------------------------------------------
# Ancestry (§3.3)
# ---------------------------------------------------------------------------


def test_is_ancestor_equal_commit(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    head = spec_scope.git_head(root)

    assert head is not None
    assert spec_scope.is_ancestor(root, head, head) is True


def test_is_ancestor_accepts_full_64_hex_equality(tmp_path: Path) -> None:
    digest = "a" * 64

    # A SHA-256 object name is a valid full hash; equality needs no repository.
    assert spec_scope.is_ancestor(tmp_path, digest, digest) is True


def test_is_ancestor_ancestor_and_diverged(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    first = spec_scope.git_head(root)
    (root / "docs" / "readme.md").write_text("# two\n", encoding="utf-8")
    second = commit_all(root, "two")

    assert spec_scope.is_ancestor(root, first, second) is True
    assert spec_scope.is_ancestor(root, second, first) is False

    git(root, "checkout", "-q", "-b", "side", first)
    (root / "docs" / "side.md").write_text("side\n", encoding="utf-8")
    side = commit_all(root, "side")
    assert spec_scope.is_ancestor(root, side, second) is False


def test_is_ancestor_rejects_invalid_arguments(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    head = spec_scope.git_head(root)
    assert head is not None

    for bad in (None, "", "abc", head[:7], "0" * 39, "g" * 40, head + "0"):
        assert spec_scope.is_ancestor(root, bad, head) is False
        assert spec_scope.is_ancestor(root, head, bad) is False
    assert spec_scope.is_ancestor(root, None, None) is False


def test_is_ancestor_unknown_commit_is_false_not_an_error(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    head = spec_scope.git_head(root)

    assert spec_scope.is_ancestor(root, "0" * 40, head) is False


# ---------------------------------------------------------------------------
# worktree_snapshot: evidence v3 fields (§3.2)
# ---------------------------------------------------------------------------


def test_worktree_snapshot_v3_fields(tmp_path: Path) -> None:
    root = make_repo(tmp_path)

    snapshot = spec_scope.worktree_snapshot(root, SRC_SCOPE)

    assert set(snapshot) == {
        "git_head",
        "tree_dirty",
        "scope_sha256",
        "scope_digest_algo",
        "scope_dirty",
    }
    assert snapshot["scope_digest_algo"] == "v2"
    assert snapshot["scope_dirty"] is False
    assert snapshot["tree_dirty"] is False
    assert snapshot["git_head"] == spec_scope.git_head(root)
    assert snapshot["scope_sha256"] == spec_scope.scope_digest(root, SRC_SCOPE)

    (root / "src" / "new.py").write_text("# new\n", encoding="utf-8")
    dirty = spec_scope.worktree_snapshot(root, SRC_SCOPE)
    assert dirty["tree_dirty"] is True
    assert dirty["scope_dirty"] is True


# ---------------------------------------------------------------------------
# hybrid (default): ancestry-certified DONE (§3.3)
# ---------------------------------------------------------------------------


def test_hybrid_done_at_the_evidence_commit(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)

    state = state_of(root, spec, approvals)

    assert state["state"] == "DONE"
    assert state["freshness"] == "hybrid"
    assert all(check["stale_reason"] == [] for check in state["checks"])
    assert all(check["passing"] is True for check in state["checks"])
    assert spec_scope.contract_state(root, spec, approvals) == "DONE"


def test_hybrid_done_survives_the_evidence_commit(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)
    x = spec_scope.git_head(root)

    y = commit_all(root, "evidence")
    assert y != x
    assert spec_scope.is_ancestor(root, x, y) is True

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_hybrid_done_survives_an_unrelated_commit(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)
    commit_all(root, "evidence")

    (root / "docs" / "readme.md").write_text("# more docs\n", encoding="utf-8")
    commit_all(root, "docs")

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_hybrid_done_ignores_governance_worktree_changes(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)

    (root / ".slim" / "drafts").mkdir(exist_ok=True)
    (root / ".slim" / "drafts" / "scratch.md").write_text("scratch\n", encoding="utf-8")
    (root / "verify" / "extra.json").write_text("{}\n", encoding="utf-8")

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_hybrid_scope_change_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)
    commit_all(root, "evidence")

    (root / "src" / "app.py").write_text("# changed\n", encoding="utf-8")
    commit_all(root, "scope change")

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert check["stale"] is True
        assert "scope-changed" in check["stale_reason"]


def test_hybrid_untracked_file_in_scope_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)
    commit_all(root, "evidence")

    (root / "src" / "untracked.py").write_text("# new\n", encoding="utf-8")

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "scope-dirty" in check["stale_reason"]
        assert "scope-changed" not in check["stale_reason"]


def test_hybrid_untracked_file_outside_scope_keeps_done(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)

    (root / "docs" / "new.md").write_text("# new\n", encoding="utf-8")

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_hybrid_ignored_file_in_scope_keeps_done(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec)

    (root / "src" / "debug.log").write_text("noise\n", encoding="utf-8")

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_hybrid_tree_dirty_at_capture_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec, tree_dirty=True)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "tree-dirty" in check["stale_reason"]


def test_hybrid_scope_dirty_at_capture_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec, scope_dirty=True)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "scope-dirty-at-evidence" in check["stale_reason"]


def test_hybrid_legacy_evidence_without_algo_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec, scope_digest_algo=_OMIT)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "missing-scope-digest-algo" in check["stale_reason"]


def test_hybrid_wrong_digest_algo_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec, scope_digest_algo="v1")

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "scope-digest-algo-mismatch" in check["stale_reason"]


def test_hybrid_evidence_without_scope_sha_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path)
    write_pair(root, spec, scope_sha256=_OMIT)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "missing-scope-sha256" in check["stale_reason"]


def test_hybrid_amended_head_is_verify(tmp_path: Path) -> None:
    """A rewritten evidence commit is not its own descendant (rebase/squash)."""
    root, approvals, spec = contract_repo(tmp_path)
    (root / "docs" / "readme.md").write_text("# docs v2\n", encoding="utf-8")
    x = commit_all(root, "evidence commit")
    write_pair(root, spec)  # evidence names X
    assert spec_scope.git_head(root) == x

    git(
        root,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "--amend",
        "-q",
        "-m",
        "rewritten",
    )
    y = spec_scope.git_head(root)
    assert y != x
    assert spec_scope.is_ancestor(root, x, y) is False

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "not-an-ancestor" in check["stale_reason"]


def test_hybrid_without_git_is_verify(tmp_path: Path) -> None:
    root = tmp_path / "plain"
    (root / ".slim" / "spec").mkdir(parents=True)
    approvals = tmp_path / "approvals"
    spec = write_spec(root)
    approve_spec(root, approvals, spec)
    for check_id in ("a1", "a2"):
        write_evidence(
            root,
            check_id,
            spec_digest=sha_file(spec),
            scope_sha256="0" * 64,
        )

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    assert all(check["present"] is True for check in state["checks"])
    assert all(check["stale"] is True for check in state["checks"])
    for check in state["checks"]:
        assert "missing-git-head" in check["stale_reason"]
        assert "missing-scope-digest" in check["stale_reason"]


# ---------------------------------------------------------------------------
# scope model: live ``optflow-seg`` compatibility (§3.4)
# ---------------------------------------------------------------------------


def test_scope_model_done_after_head_moves(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="scope")
    write_pair(root, spec)
    assert state_of(root, spec, approvals)["state"] == "DONE"

    commit_all(root, "evidence")
    (root / "docs" / "readme.md").write_text("# more docs\n", encoding="utf-8")
    commit_all(root, "docs")

    state = state_of(root, spec, approvals)
    assert state["state"] == "DONE"
    assert state["freshness"] == "scope"


def test_scope_model_ignores_ancestry_tree_dirty_and_algo(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="scope")
    write_pair(
        root,
        spec,
        git_head="0" * 40,  # no ancestry at all
        tree_dirty=True,  # ignored by the scope model
        scope_digest_algo=_OMIT,  # legacy v2 evidence is fine
        scope_dirty=True,  # ignored by the scope model
    )

    state = state_of(root, spec, approvals)

    assert state["state"] == "DONE"
    for check in state["checks"]:
        assert check["stale_reason"] == []


def test_scope_model_scope_change_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="scope")
    write_pair(root, spec)

    (root / "src" / "app.py").write_text("# changed\n", encoding="utf-8")

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert check["stale_reason"] == ["scope-changed"]


def test_scope_model_missing_scope_sha_falls_back_to_head(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="scope")
    write_pair(root, spec, scope_sha256=_OMIT)
    assert state_of(root, spec, approvals)["state"] == "DONE"

    commit_all(root, "evidence")

    state = state_of(root, spec, approvals)
    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "head-mismatch" in check["stale_reason"]


# ---------------------------------------------------------------------------
# head model: the exact legacy rule (§3.4)
# ---------------------------------------------------------------------------


def test_head_model_legacy_evidence_is_done(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="head")
    head = spec_scope.git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(
            root,
            check_id,
            spec_digest=sha_file(spec),
            git_head=head,
            scope_sha256=_OMIT,
            scope_digest_algo=_OMIT,
            scope_dirty=_OMIT,
        )

    state = state_of(root, spec, approvals)

    assert state["state"] == "DONE"
    assert state["freshness"] == "head"


def test_head_model_ignores_the_current_scope_dirty(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="head")
    head = spec_scope.git_head(root)
    for check_id in ("a1", "a2"):
        write_evidence(root, check_id, spec_digest=sha_file(spec), git_head=head)

    (root / "src" / "untracked.py").write_text("# new\n", encoding="utf-8")

    assert state_of(root, spec, approvals)["state"] == "DONE"


def test_head_model_requires_a_clean_attested_tree(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="head")
    write_pair(root, spec, tree_dirty=True)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "tree-dirty" in check["stale_reason"]


def test_head_model_different_head_is_verify(tmp_path: Path) -> None:
    root, approvals, spec = contract_repo(tmp_path, model="head")
    write_pair(root, spec, git_head="0" * 40)

    state = state_of(root, spec, approvals)

    assert state["state"] == "VERIFY"
    for check in state["checks"]:
        assert "head-mismatch" in check["stale_reason"]


# ---------------------------------------------------------------------------
# The model reaches the renderer unchanged (§3.5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("model", ["hybrid", "scope", "head"])
def test_evidence_state_reports_the_policy_model(tmp_path: Path, model: str) -> None:
    root, approvals, spec = contract_repo(tmp_path, model=model)

    assert state_of(root, spec, approvals)["freshness"] == model
    assert spec_scope.contract_state(root, spec, approvals) == "APPROVED"
