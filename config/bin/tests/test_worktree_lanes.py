r"""Core of ``worktree-lanes-p0``: identity, stores, readers, lane policy.

The contract (§3.1/§3.2/§3.4/§3.6/§3.8) makes an approval a **repository**
artefact: the store key is the git common dir plus the project subpath inside
its worktree, records are content-addressed and root-relative, and the readers
accept both the repo-key and the legacy root-hash store.  This module pins the
``spec_scope`` half of that:

* git identity with a scrubbed ``GIT_DIR``/``GIT_COMMON_DIR``/``GIT_WORK_TREE``/
  ``GIT_INDEX_FILE``, realpath'd answers and the ``root_hash`` fallback:
  main and a linked worktree share ``repo_key``; a clone and two gated
  subprojects do not; submodules and ``--separate-git-dir`` are not "linked";
* ``approval_dirs`` (repo-key first, legacy second) and
  ``legacy_approval_dirs`` (every existing worktree of the clone);
* readers: relative and legacy absolute ``spec``, the shared store across
  main/lane, dedupe with the repo-key copy winning, content-addressed
  coexistence of two byte versions;
* ``classify_approval_records``: ``other_worktree`` vs ``orphan`` vs
  ``retired`` (including a spec archived in another worktree);
* ``lane_policy``: off by default, lazy validation, legacy ``mode: "branch"``
  alias, safe path/branch rules, strict/non-strict behaviour and independence
  from the frozen ``read_kit_policy`` shape;
* writer helpers ``approval_record_name``/``approval_target_path``.

Everything runs on throwaway repositories; the approval store is redirected so
no test can read or write the host's real records.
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

STAMP = "2026-01-01T00:00:00+00:00"

#: The four variables ``repo_key``/``is_linked_worktree`` must ignore, plus a
#: hermetic git configuration (no host user/global config influences fixtures).
_SCRUBBED = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
GIT_ENV = {key: value for key, value in os.environ.items() if key not in _SCRUBBED}
GIT_ENV.update(
    {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }
)


@pytest.fixture(autouse=True)
def _isolated_approvals(tmp_path_factory, monkeypatch) -> None:
    """No test may fall back to the live ``~/.local/share/opencode`` store."""
    monkeypatch.setattr(
        spec_scope, "APPROVALS_DIR", tmp_path_factory.mktemp("live-approvals")
    )


# ---------------------------------------------------------------------------
# Fixtures: throwaway repositories, worktrees and approval stores
# ---------------------------------------------------------------------------


def git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        env=GIT_ENV,
    )


def sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def commit_all(root: Path, message: str = "fixture") -> None:
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_repo(tmp_path: Path, *, name: str = "repo") -> Path:
    """A committed git repository with one tracked source file."""
    root = tmp_path / name
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "app.py").write_text("# app\n", encoding="utf-8")
    git(root, "init", "-q")
    commit_all(root)
    return root


def add_lane(root: Path, path: Path, *, branch: str = "lane/one") -> Path:
    """A real linked worktree of ``root`` at ``path`` (branch created here)."""
    git(root, "worktree", "add", "-q", "-b", branch, str(path))
    return path


def spec_text(slug: str, token: str = "`approved`") -> str:
    return (
        f"# spec {slug}\n\n"
        f"- **Статус спецификации:** {token}\n\n"
        '```scope\n{"allow": [], "deny": []}\n```\n'
    )


def write_spec(root: Path, slug: str, token: str = "`approved`") -> Path:
    path = Path(root) / ".slim" / "spec" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(spec_text(slug, token), encoding="utf-8")
    return path


def record_payload(
    root: Path,
    spec: Path,
    *,
    recorded_spec: str | None = None,
    digest: str | None = None,
) -> dict:
    """A minimal record: relative ``spec`` unless overridden, current digest."""
    resolved_root = Path(root).resolve()
    return {
        "root": str(resolved_root),
        "spec": recorded_spec
        if recorded_spec is not None
        else spec_scope.spec_rel(resolved_root, Path(spec).resolve()),
        "spec_sha256": digest if digest is not None else sha_file(spec),
        "task": Path(spec).stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }


def write_payload(directory: Path, name: str, payload: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return path


def store_repo(base: Path, root: Path) -> Path:
    return Path(base) / spec_scope.repo_key(root)


def store_legacy(base: Path, root: Path) -> Path:
    return Path(base) / spec_scope.root_hash(Path(root).resolve())


def write_repo_record(root: Path, base: Path, spec: Path, **payload_kw) -> Path:
    """Write the content-addressed record a repo-key store writer would produce."""
    digest = sha_file(spec)
    target = spec_scope.approval_target_path(root, spec, digest, base)
    write_payload(target.parent, target.name, record_payload(root, spec, **payload_kw))
    return target


def write_kit_policy(root: Path, body: dict | str) -> None:
    text = body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)
    (Path(root) / "ARCH.md").write_text(
        f"# ARCH.md\n\n```kit-policy\n{text}\n```\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# §3.1 git identity
# ---------------------------------------------------------------------------


def test_repo_key_same_for_main_and_lane_and_linked_detection(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")

    assert spec_scope.git_top_level(root) == root.resolve()
    assert spec_scope.git_top_level(lane) == lane.resolve()
    assert spec_scope.git_common_dir(root) == spec_scope.git_common_dir(lane)
    assert spec_scope.git_dir(root) != spec_scope.git_dir(lane)
    assert spec_scope.is_linked_worktree(root) is False
    assert spec_scope.is_linked_worktree(lane) is True
    assert spec_scope.repo_key(root) == spec_scope.repo_key(lane)

    tops = spec_scope.git_worktrees(lane)
    assert tops[0] == root.resolve(), "porcelain lists the main worktree first"
    assert lane.resolve() in tops
    assert spec_scope.project_roots(root) == [root.resolve(), lane.resolve()]
    assert spec_scope.project_roots(lane) == [root.resolve(), lane.resolve()]

    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    assert lane_spec.read_bytes() == spec.read_bytes()


def test_repo_key_differs_for_a_clone(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", str(root), str(clone))

    assert spec_scope.repo_key(clone) != spec_scope.repo_key(root)
    assert spec_scope.git_common_dir(clone) != spec_scope.git_common_dir(root)
    assert spec_scope.is_linked_worktree(clone) is False
    assert spec_scope.repo_key(clone) == (
        spec_scope.sha256_hex(
            os.fspath(spec_scope.git_common_dir(clone)).encode("utf-8") + b"\x00"
        )[:16]
    )


def test_repo_key_distinguishes_gated_subprojects_but_not_their_lanes(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    for name in ("sub-a", "sub-b"):
        write_spec(root / name, "alpha")
        (root / name / "src").mkdir(parents=True)
        (root / name / "src" / "app.py").write_text(f"# {name}\n", encoding="utf-8")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")

    key_a = spec_scope.repo_key(root / "sub-a")
    key_b = spec_scope.repo_key(root / "sub-b")
    expected = spec_scope.sha256_hex(
        os.fspath(spec_scope.git_common_dir(root)).encode("utf-8") + b"\x00" + b"sub-a"
    )[:16]
    assert key_a == expected
    assert key_a != key_b
    assert key_a != spec_scope.repo_key(root), "the subpath is part of the key"
    assert spec_scope.repo_key(lane / "sub-a") == key_a
    assert spec_scope.repo_key(lane / "sub-b") == key_b
    assert spec_scope.project_roots(root / "sub-a") == [
        (root / "sub-a").resolve(),
        (lane / "sub-a").resolve(),
    ]


def test_non_git_root_falls_back_to_root_hash(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()

    assert spec_scope.git_common_dir(plain) is None
    assert spec_scope.git_dir(plain) is None
    assert spec_scope.git_top_level(plain) is None
    assert spec_scope.git_worktrees(plain) == []
    assert spec_scope.project_roots(plain) == []
    assert spec_scope.is_linked_worktree(plain) is False
    assert spec_scope.repo_key(plain) == spec_scope.root_hash(plain)
    base = tmp_path / "approvals"
    assert spec_scope.approval_dirs(plain, base) == [store_legacy(base, plain)]
    assert spec_scope.legacy_approval_dirs(plain, base) == [store_legacy(base, plain)]


def test_submodule_and_separate_git_dir_are_not_linked(tmp_path: Path) -> None:
    sub_origin = make_repo(tmp_path, name="sub-origin")
    super_root = make_repo(tmp_path, name="super")
    (super_root / "vendor").mkdir()
    git(
        super_root,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "add",
        "-q",
        str(sub_origin),
        "vendor/sub",
    )
    commit_all(super_root)
    submodule = super_root / "vendor" / "sub"

    assert spec_scope.git_common_dir(submodule) == spec_scope.git_dir(submodule)
    assert spec_scope.is_linked_worktree(submodule) is False

    lane = add_lane(super_root, tmp_path / "super-lane", branch="lane/super")
    git(
        lane,
        "-c",
        "protocol.file.allow=always",
        "submodule",
        "update",
        "--init",
        "-q",
    )
    lane_submodule = lane / "vendor" / "sub"
    assert lane_submodule.is_dir()
    assert spec_scope.git_common_dir(lane_submodule) == spec_scope.git_dir(lane_submodule)
    assert spec_scope.is_linked_worktree(lane_submodule) is False

    separate = tmp_path / "separate"
    git(tmp_path, "init", "-q", f"--separate-git-dir={tmp_path / 'external.git'}", str(separate))
    (separate / "file.txt").write_text("x\n", encoding="utf-8")
    commit_all(separate)
    assert spec_scope.git_common_dir(separate) == spec_scope.git_dir(separate)
    assert spec_scope.is_linked_worktree(separate) is False


def test_identity_calls_scrub_the_git_environment(tmp_path: Path, monkeypatch) -> None:
    root = make_repo(tmp_path)
    lane = add_lane(root, tmp_path / "lane")
    expected = {
        "common": spec_scope.git_common_dir(lane),
        "dir": spec_scope.git_dir(lane),
        "top": spec_scope.git_top_level(lane),
        "key": spec_scope.repo_key(lane),
        "linked": spec_scope.is_linked_worktree(lane),
        "tops": spec_scope.git_worktrees(lane),
    }
    bogus = tmp_path / "bogus.git"
    monkeypatch.setenv("GIT_DIR", str(bogus))
    monkeypatch.setenv("GIT_COMMON_DIR", str(bogus))
    monkeypatch.setenv("GIT_WORK_TREE", str(tmp_path / "elsewhere"))
    monkeypatch.setenv("GIT_INDEX_FILE", str(bogus / "index"))

    assert spec_scope.git_common_dir(lane) == expected["common"]
    assert spec_scope.git_dir(lane) == expected["dir"]
    assert spec_scope.git_top_level(lane) == expected["top"]
    assert spec_scope.repo_key(lane) == expected["key"]
    assert spec_scope.is_linked_worktree(lane) is expected["linked"]
    assert spec_scope.git_worktrees(lane) == expected["tops"]


# ---------------------------------------------------------------------------
# §3.1 stores and §3.2 writer helpers
# ---------------------------------------------------------------------------


def test_approval_dirs_repo_first_then_legacy(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    lane = add_lane(root, tmp_path / "lane")
    base = tmp_path / "approvals"

    main_dirs = spec_scope.approval_dirs(root, base)
    lane_dirs = spec_scope.approval_dirs(lane, base)
    assert main_dirs == [store_repo(base, root), store_legacy(base, root)]
    assert lane_dirs == [store_repo(base, root), store_legacy(base, lane)]
    assert main_dirs[0] == lane_dirs[0]
    assert len(set(main_dirs)) == 2

    legacy = spec_scope.legacy_approval_dirs(lane, base)
    assert legacy == [store_legacy(base, root), store_legacy(base, lane)]
    assert spec_scope.legacy_approval_dirs(root, base) == [
        store_legacy(base, root),
        store_legacy(base, lane),
    ]


def test_record_name_is_content_addressed(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    spec = write_spec(root, "alpha")
    digest = sha_file(spec)
    name = spec_scope.approval_record_name(root, spec, digest)

    rel_hash = hashlib.sha256(b".slim/spec/alpha.md").hexdigest()[:16]
    assert name == f"{rel_hash}-{digest[:16]}-alpha.json"
    assert name == spec_scope.approval_record_name(root, spec, digest)

    spec.write_text(spec_text("alpha", "`draft`"), encoding="utf-8")
    assert spec_scope.approval_record_name(root, spec, sha_file(spec)) != name

    hyphenated = write_spec(root, "multi-part")
    hyphenated_name = spec_scope.approval_record_name(
        root, hyphenated, sha_file(hyphenated)
    )
    assert hyphenated_name.endswith("-multi-part.json")

    base = tmp_path / "approvals"
    target = spec_scope.approval_target_path(root, spec, digest, base)
    assert target == store_repo(base, root) / name

    with pytest.raises(ValueError):
        spec_scope.approval_record_name(root, spec, "not-a-digest")


# ---------------------------------------------------------------------------
# §3.1/§3.2 readers: shared store, dual accept, content-addressed versions
# ---------------------------------------------------------------------------


def test_approval_written_on_main_is_valid_in_the_lane(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")
    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    base = tmp_path / "approvals"

    assert lane_spec.read_bytes() == spec.read_bytes()
    assert spec_scope.find_valid_approval(lane, lane_spec, base) == (None, None)
    assert spec_scope.spec_approval_records(lane, lane_spec, base) == []

    target = write_repo_record(root, base, spec)
    found, payload = spec_scope.find_valid_approval(lane, lane_spec, base)
    assert found == target
    assert payload is not None and payload["spec"] == ".slim/spec/alpha.md"
    assert spec_scope.find_valid_approval(root, spec, base)[0] == target
    assert spec_scope.spec_approval_records(lane, lane_spec, base)[0].path == target

    # A lane edit changes the bytes: the shared record stops being valid.
    lane_spec.write_text(lane_spec.read_text(encoding="utf-8") + "\nedit\n", encoding="utf-8")
    assert spec_scope.find_valid_approval(lane, lane_spec, base) == (None, None)
    assert spec_scope.find_valid_approval(root, spec, base)[0] == target


def test_record_written_from_the_lane_is_valid_on_main(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")
    lane_spec = lane / ".slim" / "spec" / "alpha.md"
    base = tmp_path / "approvals"

    target = write_repo_record(lane, base, lane_spec)
    assert target.parent == store_repo(base, root), "main and lane share the store"
    assert spec_scope.find_valid_approval(root, spec, base)[0] == target
    assert spec_scope.find_valid_approval(lane, lane_spec, base)[0] == target


def test_readers_accept_relative_and_legacy_absolute_records(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    relative = write_spec(root, "relative")
    absolute = write_spec(root, "absolute")
    legacy_absolute = write_spec(root, "legacy-absolute")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")
    base = tmp_path / "approvals"

    relative_target = write_repo_record(root, base, relative)
    # A legacy record stores an absolute path (pre-contract writer).
    absolute_target = write_payload(
        store_repo(base, root),
        "absolute-abs.json",
        record_payload(root, absolute, recorded_spec=str(absolute.resolve())),
    )
    # A legacy *store* (root-hash directory) is read only for its own root.
    legacy_target = write_payload(
        store_legacy(base, root),
        "legacy-abs.json",
        record_payload(root, legacy_absolute, recorded_spec=str(legacy_absolute.resolve())),
    )

    assert spec_scope.find_valid_approval(root, relative, base)[0] == relative_target
    assert (
        spec_scope.find_valid_approval(lane, lane / ".slim" / "spec" / "relative.md", base)[0]
        == relative_target
    )

    assert spec_scope.find_valid_approval(root, absolute, base)[0] == absolute_target
    assert spec_scope.find_valid_approval(
        lane, lane / ".slim" / "spec" / "absolute.md", base
    ) == (None, None), "an absolute record is anchored to the root it names"

    assert spec_scope.find_valid_approval(root, legacy_absolute, base)[0] == legacy_target
    assert spec_scope.find_valid_approval(
        lane, lane / ".slim" / "spec" / "legacy-absolute.md", base
    ) == (None, None), "main's legacy store is not in the lane's read set"


def test_two_versions_coexist_in_the_repo_key_store(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha", "`draft`")
    commit_all(root)
    base = tmp_path / "approvals"

    first = write_repo_record(root, base, spec)
    spec.write_text(spec_text("alpha", "`approved`"), encoding="utf-8")
    second = write_repo_record(root, base, spec)
    assert first != second
    assert first.exists() and second.exists()

    records = spec_scope.spec_approval_records(root, spec, base)
    assert {record.path for record in records} == {first, second}
    valid = {record.path: record.valid for record in records}
    assert valid == {first: False, second: True}
    assert spec_scope.find_valid_approval(root, spec, base)[0] == second


def test_duplicate_in_both_stores_collapses_to_the_repo_key_copy(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha")
    commit_all(root)
    base = tmp_path / "approvals"

    repo_target = write_repo_record(root, base, spec)
    legacy_target = write_payload(
        store_legacy(base, root), "same.json", record_payload(root, spec)
    )

    records = spec_scope.spec_approval_records(root, spec, base)
    assert [record.path for record in records] == [repo_target]
    assert repo_target != legacy_target and legacy_target.exists()
    assert spec_scope.find_valid_approval(root, spec, base)[0] == repo_target
    assert spec_scope.approved_scopes(root, base) == [
        (spec.resolve(), spec_scope.parse_scope(spec.read_text(encoding="utf-8")))
    ]


def test_cleaner_repo_key_record_does_not_mask_a_valid_legacy_one(tmp_path: Path) -> None:
    root = make_repo(tmp_path)
    spec = write_spec(root, "alpha")
    commit_all(root)
    base = tmp_path / "approvals"

    stale = write_repo_record(root, base, spec)
    spec.write_text(spec_text("alpha", "`draft`"), encoding="utf-8")
    legacy = write_payload(store_legacy(base, root), "current.json", record_payload(root, spec))

    assert spec_scope.find_valid_approval(root, spec, base)[0] == legacy
    assert spec_scope.approved_scopes(root, base)[0][0] == spec.resolve()
    records = {
        record.path: record.valid
        for record in spec_scope.spec_approval_records(root, spec, base)
    }
    assert records == {stale: False, legacy: True}


# ---------------------------------------------------------------------------
# §3.1/§3.6 classify: other_worktree, retired-in-other, orphan
# ---------------------------------------------------------------------------


def test_classify_reports_lane_records_as_other_worktree_and_retired(
    tmp_path: Path,
) -> None:
    root = make_repo(tmp_path)
    write_spec(root, "shared")
    commit_all(root)
    lane = add_lane(root, tmp_path / "lane")
    base = tmp_path / "approvals"

    lane_live = write_spec(lane, "lane-live")
    archived = write_spec(lane, "lane-gone")
    mismatch = write_spec(lane, "lane-mismatch")

    live_target = write_repo_record(lane, base, lane_live)
    gone_target = write_repo_record(lane, base, archived)
    # Sanctioned retire inside the lane: move the bytes, keep the record.
    archive = lane / ".slim" / "spec" / "archive"
    archive.mkdir(parents=True)
    (archive / "lane-gone.md").write_bytes(archived.read_bytes())
    archived.unlink()

    mismatch_target = write_payload(
        store_repo(base, root),
        "mismatch.json",
        record_payload(lane, mismatch, digest="0" * 64),
    )

    buckets = spec_scope.classify_approval_records(root, base)
    assert set(buckets) == {"active", "retired", "orphan", "other_worktree"}
    assert [record.path for record in buckets["other_worktree"]] == [live_target]
    assert [record.path for record in buckets["retired"]] == [gone_target]
    assert [record.path for record in buckets["orphan"]] == [mismatch_target]

    # The lane itself sees its live record as active and mismatch as stale.
    lane_buckets = spec_scope.classify_approval_records(lane, base)
    assert [record.path for record in lane_buckets["active"]] == [
        live_target,
        mismatch_target,
    ]
    assert lane_buckets["active"][1].valid is False

    # The caller-supplied project-root list is honoured: without other roots
    # the lane-only record is merely an orphan.
    explicit = spec_scope.classify_approval_records(root, base, project_roots=[lane])
    assert [record.path for record in explicit["other_worktree"]] == [live_target]
    isolated = spec_scope.classify_approval_records(root, base, project_roots=[])
    assert live_target in {record.path for record in isolated["orphan"]}


# ---------------------------------------------------------------------------
# §3.8 lane policy (lazy, additive to the frozen ``read_kit_policy`` shape)
# ---------------------------------------------------------------------------

LANE_DEFAULTS = {"mode": "none", "path": ".slim/worktrees", "branch": "spec/{slug}"}


def test_lane_policy_defaults_when_absent_or_unrelated(tmp_path: Path) -> None:
    assert spec_scope.lane_policy(tmp_path) == LANE_DEFAULTS

    (tmp_path / "ARCH.md").write_text("# ARCH.md\n\nno fence here\n", encoding="utf-8")
    assert spec_scope.lane_policy(tmp_path) == LANE_DEFAULTS

    write_kit_policy(tmp_path, {"retention": {"default": "task"}})
    assert spec_scope.lane_policy(tmp_path) == LANE_DEFAULTS

    write_kit_policy(tmp_path, {"lane": {"mode": "worktree"}})
    assert spec_scope.lane_policy(tmp_path) == {
        "mode": "worktree",
        "path": ".slim/worktrees",
        "branch": "spec/{slug}",
    }


def test_lane_policy_reads_worktree_and_custom_path_branch(tmp_path: Path) -> None:
    write_kit_policy(
        tmp_path,
        {"lane": {"mode": "worktree", "path": "lanes", "branch": "feat/{slug}-lane"}},
    )
    assert spec_scope.lane_policy(tmp_path) == {
        "mode": "worktree",
        "path": "lanes",
        "branch": "feat/{slug}-lane",
    }

    write_kit_policy(tmp_path, {"lane": {"mode": "none", "path": ".slim/worktrees"}})
    assert spec_scope.lane_policy(tmp_path)["mode"] == "none"


def test_lane_policy_accepts_legacy_branch_mode_with_a_warning(tmp_path: Path) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "branch"}})
    policy = spec_scope.lane_policy(tmp_path)
    assert policy["mode"] == "worktree"
    assert "deprecated" in policy["warning"]
    assert spec_scope.lane_policy(tmp_path, strict=True)["mode"] == "worktree"


def test_lane_policy_invalid_mode_is_lazy_but_strict_raises(tmp_path: Path) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "parallel"}})
    policy = spec_scope.lane_policy(tmp_path)
    assert policy["mode"] == "invalid"
    assert "lane.mode" in policy["invalid"]
    assert policy["path"] == ".slim/worktrees"
    assert policy["branch"] == "spec/{slug}"
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.lane_policy(tmp_path, strict=True)

    write_kit_policy(tmp_path, {"lane": "worktree"})
    assert spec_scope.lane_policy(tmp_path)["mode"] == "invalid"
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.lane_policy(tmp_path, strict=True)

    (tmp_path / "ARCH.md").write_text(
        "# ARCH.md\n\n```kit-policy\n{broken\n```\n", encoding="utf-8"
    )
    assert spec_scope.lane_policy(tmp_path)["mode"] == "invalid"
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.lane_policy(tmp_path, strict=True)


@pytest.mark.parametrize(
    "bad_path",
    [
        "/absolute/lanes",
        "~/lanes",
        "..",
        "../lanes",
        "lanes/../elsewhere",
        "lanes\\win",
        "",
        ".",
        "lanes//nested",
        "./lanes",
        "lanes/./nested",
        "lanes\x00nested",
        ".slim/spec",
        ".slim/spec/worktrees",
        "verify",
        "verify/lanes",
        ".git",
        ".git/lanes",
        "docs",
        "docs/lanes",
    ],
)
def test_lane_policy_rejects_unsafe_paths(tmp_path: Path, bad_path: str) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "worktree", "path": bad_path}})
    policy = spec_scope.lane_policy(tmp_path)
    assert policy["mode"] == "invalid", bad_path
    assert "lane.path" in policy["invalid"]
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.lane_policy(tmp_path, strict=True)


@pytest.mark.parametrize(
    "good_path",
    [".slim/worktrees", "lanes", "build/worktrees", ".worktrees"],
)
def test_lane_policy_accepts_safe_paths(tmp_path: Path, good_path: str) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "worktree", "path": good_path}})
    assert spec_scope.lane_policy(tmp_path)["path"] == good_path


@pytest.mark.parametrize(
    "bad_branch",
    [
        "",
        "spec",
        "spec/lane",
        "-spec/{slug}",
        "spec/../{slug}",
        "spec/@{slug}",
        "spec/{slug}.lock",
        "spec/{slug} with space",
        "spec/{slug}\t",
        "spec/{slug}:",
        "spec/{slug}?",
        "spec/{slug}[",
        "spec/{slug}~",
        "spec//{slug}",
        "/spec/{slug}",
        "spec/{slug}/",
        "a.lock/{slug}",
        "spec/.{slug}",
        "spec/{slug}.",
    ],
)
def test_lane_policy_rejects_unsafe_branches(tmp_path: Path, bad_branch: str) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "worktree", "branch": bad_branch}})
    policy = spec_scope.lane_policy(tmp_path)
    assert policy["mode"] == "invalid", bad_branch
    assert "lane.branch" in policy["invalid"]
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.lane_policy(tmp_path, strict=True)


@pytest.mark.parametrize(
    "good_branch",
    ["spec/{slug}", "feat/{slug}-lane", "spec/{slug}/nested"],
)
def test_lane_policy_accepts_safe_branches(tmp_path: Path, good_branch: str) -> None:
    write_kit_policy(tmp_path, {"lane": {"mode": "worktree", "branch": good_branch}})
    assert spec_scope.lane_policy(tmp_path)["branch"] == good_branch


def test_lane_policy_is_independent_of_retention_and_freshness(tmp_path: Path) -> None:
    # A broken retention must not poison the lane report...
    write_kit_policy(
        tmp_path, {"retention": {"default": "weekly"}, "lane": {"mode": "worktree"}}
    )
    assert spec_scope.lane_policy(tmp_path)["mode"] == "worktree"
    with pytest.raises(spec_scope.PolicyError):
        spec_scope.read_kit_policy(tmp_path)

    # ...and a broken lane must not poison retention/freshness.
    write_kit_policy(
        tmp_path, {"retention": {"default": "task"}, "lane": {"mode": "bogus"}}
    )
    assert spec_scope.read_kit_policy(tmp_path)["retention"] == {"default": "task"}
    assert spec_scope.read_kit_policy(tmp_path)["freshness"] == {"model": "hybrid"}
    assert spec_scope.lane_policy(tmp_path)["mode"] == "invalid"
