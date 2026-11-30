"""Tests for bin/dod-run: the approval gate, strict dod parsing and evidence.

Every test drives the CLI as a subprocess (``sys.executable`` + the ``dod-run``
path) against a throwaway git repository under pytest's ``tmp_path``; the real
project's ``verify/`` and the live ``~/.local/share/opencode`` store are never
touched.  Isolation is by ``HOME``: each invocation runs with
``HOME=<tmp>/home`` and hand-crafted records live under
``<HOME>/.local/share/opencode/approvals/<root_hash>/`` -- the store is the
fixed host-local ``spec_scope.APPROVALS_DIR`` and ``dod-run`` exposes no
override (a flag or env override would let a caller hand-craft a record in
scratch space and run a draft spec).  The ``project`` fixture is an **approved**
contract: the status line is flipped and a matching record over the post-flip
bytes is written by hand.  Gate-negative tests either skip the record (draft),
edit the spec after recording it (stale) or move it into ``archive/**``.  The
fixture checks are instant (``cmd: "true"``).  Stdlib + pytest only.
"""

from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]
CLI = BIN / "dod-run"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402  (shared approval-store semantics)

CHECK_ID = "smoke"
SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
DOD_OK = '{"checks": [{"id": "smoke", "cmd": "true"}]}'
STAMP = "2026-01-01T00:00:00+00:00"
EVIDENCE_KEYS = {
    "check",
    "cmd",
    "exit_code",
    "started_at",
    "finished_at",
    "duration_s",
    "spec",
    "spec_sha256",
    "tail",
    "git_head",
    "tree_dirty",
    "scope_sha256",
    "scope_digest_algo",
    "scope_dirty",
}


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def git(project: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(project), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def make_spec(
    project: Path,
    name: str,
    *,
    dod_body: str | None = DOD_OK,
) -> Path:
    spec_dir = project / ".slim" / "spec"
    spec_dir.mkdir(parents=True, exist_ok=True)
    spec = spec_dir / f"{name}.md"
    lines = [f"# {name}", "", "- **Статус спецификации:** `draft`", "", "```scope", SCOPE_OK, "```", ""]
    if dod_body is not None:
        lines += ["```dod", dod_body, "```", ""]
    spec.write_text("\n".join(lines), encoding="utf-8")
    return spec


def make_project(tmp_path: Path, *, dod_body: str | None = DOD_OK) -> Path:
    """A temp git repository with a real HEAD and one draft contract."""
    root = tmp_path / "proj"
    make_spec(root, "alpha", dod_body=dod_body)
    git(root, "init")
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
        "-m",
        "fixture",
    )
    return root


def home_dir(root: Path) -> Path:
    """The throwaway ``$HOME`` next to the fixture project."""
    return root.parent / "home"


def store_dir(root: Path) -> Path:
    """The host-local approval store a redirected ``HOME`` produces."""
    return home_dir(root) / ".local" / "share" / "opencode" / "approvals"


def write_record(root: Path, spec: Path, store: Path | None = None) -> Path:
    """A hand-crafted valid approval record for the spec's current bytes."""
    digest = hashlib.sha256(spec.read_bytes()).hexdigest()
    record_dir = (store or store_dir(root)) / spec_scope.root_hash(root.resolve())
    record_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "root": str(root.resolve()),
        "spec": spec.relative_to(root.resolve()).as_posix(),
        "spec_sha256": digest,
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    path = record_dir / f"{spec.stem}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def approve(root: Path, spec: Path) -> Path:
    """Flip the status to ``approved`` + stamp, then record the new bytes."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace("\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1)
    spec.write_text(text, encoding="utf-8")
    return write_record(root, spec)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A temp git repository with one **approved** contract."""
    root = make_project(tmp_path)
    approve(root, root / ".slim" / "spec" / "alpha.md")
    return root


def run_dod(
    root: Path,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the CLI with ``HOME`` redirected to the fixture's throwaway home."""
    home = home_dir(root)
    home.mkdir(parents=True, exist_ok=True)
    child_env = {**os.environ, "HOME": str(home)}
    if env:
        child_env.update(env)
    return subprocess.run(
        [sys.executable, str(CLI), "--root", str(root), *args],
        capture_output=True,
        text=True,
        env=child_env,
    )


def evidence_file(root: Path, check_id: str = CHECK_ID) -> Path:
    return root / "verify" / f"{check_id}.json"


def temp_leftovers(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if ".tmp-" in p.name)


# ---------------------------------------------------------------------------
# Approval gate (spec §3.6): draft / stale / archived are refused
# ---------------------------------------------------------------------------


def test_draft_spec_without_approval_is_refused(tmp_path: Path) -> None:
    root = make_project(tmp_path)  # alpha stays draft, no record

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 2, result.stderr
    assert "no valid approval" in result.stderr
    assert ".slim/spec/alpha.md" in result.stderr
    assert not (root / "verify").exists()


def test_approved_spec_runs(project: Path) -> None:
    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 0, result.stderr
    assert evidence_file(project).is_file()


def test_stale_approval_after_edit_is_refused(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    approve(root, spec)
    spec.write_text(
        spec.read_text(encoding="utf-8") + "\n<!-- edited after approval -->\n",
        encoding="utf-8",
    )

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 2, result.stderr
    assert "no valid approval" in result.stderr
    assert not (root / "verify").exists()


def test_archived_spec_is_refused(tmp_path: Path) -> None:
    root = make_project(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    approve(root, spec)  # the record stays valid; archive location wins
    archive = root / ".slim" / "spec" / "archive"
    archive.mkdir()
    spec.rename(archive / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert "inactive spec" in result.stderr
    assert not (root / "verify").exists()


def test_wave_run_style_invocation_is_refused_without_approval(tmp_path: Path) -> None:
    """``wave-run`` delegates execution to ``dod-run --only``; the gate holds."""
    root = make_project(tmp_path)
    home = home_dir(root)
    home.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home)}

    result = subprocess.run(
        [
            sys.executable,
            str(CLI),
            "--spec",
            str(root / ".slim" / "spec" / "alpha.md"),
            "--only",
            "smoke",
            "--timeout",
            "30",
        ],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 2, result.stderr
    assert "no valid approval" in result.stderr
    assert not (root / "verify").exists()


def test_open_code_approvals_env_is_ignored(tmp_path: Path) -> None:
    """A record outside the fixed host-local store must not open the gate."""
    root = make_project(tmp_path)
    spec = root / ".slim" / "spec" / "alpha.md"
    # Flip the status and record the new bytes in a *bogus* store, the one the
    # env variable points at; the fixed store stays empty.
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace("\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1)
    spec.write_text(text, encoding="utf-8")
    bogus = tmp_path / "bogus-approvals"
    write_record(root, spec, store=bogus)

    result = run_dod(
        root, "--spec", "alpha", env={"OPENCODE_APPROVALS_DIR": str(bogus)}
    )

    assert result.returncode == 2, result.stderr
    assert "no valid approval" in result.stderr
    assert str(bogus) not in result.stderr  # the fixed store is named, not the env one
    assert not (root / "verify").exists()


@pytest.mark.parametrize("form", ["space", "equals"])
def test_approvals_dir_flag_is_not_supported(tmp_path: Path, form: str) -> None:
    """dod-run exposes no store override: both spellings are unknown options."""
    root = make_project(tmp_path)
    approve(root, root / ".slim" / "spec" / "alpha.md")
    bogus = tmp_path / "bogus"
    argv = (
        ["--approvals-dir", str(bogus)]
        if form == "space"
        else [f"--approvals-dir={bogus}"]
    )

    result = run_dod(root, *argv, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert "unknown option: --approvals-dir" in result.stderr
    assert not (root / "verify").exists()


def load_cli_module():
    """Import ``bin/dod-run`` (extensionless) as a module for hooked tests."""
    loader = importlib.machinery.SourceFileLoader("dod_run_cli", str(CLI))
    spec = importlib.util.spec_from_loader("dod_run_cli", loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_spec_swapped_between_gate_and_parse_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """TOCTOU (P2 review): bytes #1 approved must equal bytes #2 executed.

    The gate is hooked so the spec is rewritten *after* ``require_approval``
    validated the old bytes and *before* ``main`` re-reads them for the ``dod``
    parse.  The new ``cmd`` must never run: the digest comparison refuses with
    exit 2 and no evidence is written.
    """
    approved_cmd = '{"checks": [{"id": "race", "cmd": "true"}]}'
    root = make_project(tmp_path, dod_body=approved_cmd)
    spec_path = root / ".slim" / "spec" / "alpha.md"
    approve(root, spec_path)

    module = load_cli_module()
    monkeypatch.setattr(spec_scope, "APPROVALS_DIR", store_dir(root))
    real_require = module.require_approval

    def racing_require(root_arg: Path, spec_arg: Path) -> str:
        approved = real_require(root_arg, spec_arg)  # validated read (bytes #1)
        original = spec_path.read_text(encoding="utf-8")
        swapped = original.replace('"cmd": "true"', '"cmd": "touch swapped.txt"')
        assert swapped != original  # the swap really introduces a new command
        spec_path.write_text(swapped, encoding="utf-8")  # before main's re-read
        return approved

    monkeypatch.setattr(module, "require_approval", racing_require)

    with pytest.raises(SystemExit) as excinfo:
        module.main(["dod-run", "--root", str(root), "--spec", "alpha"])

    assert excinfo.value.code == 2
    stderr = capsys.readouterr().err
    assert "changed between the approval check and the execution read" in stderr
    assert "no evidence was written" in stderr
    assert not (root / "swapped.txt").exists()  # the unapproved cmd never ran
    assert not (root / "verify").exists()  # nothing was recorded


def test_list_is_gated_and_prints_for_approved(tmp_path: Path) -> None:
    root = make_project(tmp_path)

    refused = run_dod(root, "--spec", "alpha", "--list")
    assert refused.returncode == 2, refused.stderr
    assert "no valid approval" in refused.stderr
    assert refused.stdout == ""

    approve(root, root / ".slim" / "spec" / "alpha.md")
    listed = run_dod(root, "--spec", "alpha", "--list")
    assert listed.returncode == 0, listed.stderr
    assert listed.stdout == "smoke\ttrue\n"
    assert not (root / "verify").exists()


def test_help_mentions_the_approval_gate(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(CLI), "--help"], capture_output=True, text=True
    )

    assert result.returncode == 0
    assert "no valid approval" in result.stdout
    assert "no flag or environment" in result.stdout
    assert "--approvals-dir" not in result.stdout  # no store override


# ---------------------------------------------------------------------------
# Atomic write + readback
# ---------------------------------------------------------------------------


def test_atomic_write_and_readback(project: Path) -> None:
    result = run_dod(project, "--spec", "alpha")
    assert result.returncode == 0, result.stderr

    out = evidence_file(project)
    record = json.loads(out.read_text(encoding="utf-8"))
    assert set(record) == EVIDENCE_KEYS
    assert record["check"] == CHECK_ID
    assert record["cmd"] == "true"
    assert record["exit_code"] == 0
    assert record["spec"] == ".slim/spec/alpha.md"  # root-relative since §3.1 (portable evidence)
    assert len(record["spec_sha256"]) == 64
    assert record["git_head"] is not None
    # Evidence v3: the algorithm marker and the mandate-specific dirty flag.
    assert record["scope_digest_algo"] == "v2"
    assert record["scope_dirty"] is False
    assert record["tree_dirty"] is False
    scope = spec_scope.parse_scope(
        (project / ".slim" / "spec" / "alpha.md").read_text(encoding="utf-8")
    )
    assert record["scope_sha256"] == spec_scope.scope_digest(project, scope)
    assert temp_leftovers(project / "verify") == []


def test_clean_v3_evidence_reaches_done(project: Path) -> None:
    """A clean run writes the five v3 attestation fields and the state is DONE."""
    result = run_dod(project, "--spec", "alpha")
    assert result.returncode == 0, result.stderr

    spec = project / ".slim" / "spec" / "alpha.md"
    assert spec_scope.contract_state(project, spec, store_dir(project)) == "DONE"


def test_dirty_scope_is_attested_not_refused(project: Path) -> None:
    """A dirty scope never blocks the run: the flag is recorded truthfully and
    the contract becomes VERIFY (hybrid), not DONE -- and never a refusal."""
    (project / "src").mkdir()
    (project / "src" / "untracked.py").write_text("# new\n", encoding="utf-8")

    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 0, result.stderr  # the check itself passed
    record = json.loads(evidence_file(project).read_text(encoding="utf-8"))
    assert set(record) == EVIDENCE_KEYS
    assert record["scope_digest_algo"] == "v2"
    assert record["scope_dirty"] is True  # untracked non-ignored file in src/**
    assert record["tree_dirty"] is True  # and it is outside the governance zones
    # The digests still describe the tracked content (an untracked file is not
    # part of ``scope_sha256``); the dirty flag is what protects the verdict.
    scope = spec_scope.parse_scope(
        (project / ".slim" / "spec" / "alpha.md").read_text(encoding="utf-8")
    )
    assert record["scope_sha256"] == spec_scope.scope_digest(project, scope)

    spec = project / ".slim" / "spec" / "alpha.md"
    assert spec_scope.contract_state(project, spec, store_dir(project)) == "VERIFY"


def test_dirty_outside_scope_keeps_scope_dirty_false(project: Path) -> None:
    """The scope view is mandate-specific: a dirty file outside ``src/**`` makes
    the tree dirty but leaves ``scope_dirty`` false."""
    (project / "lib").mkdir()
    (project / "lib" / "untracked.py").write_text("# new\n", encoding="utf-8")

    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 0, result.stderr
    record = json.loads(evidence_file(project).read_text(encoding="utf-8"))
    assert record["tree_dirty"] is True
    assert record["scope_dirty"] is False
    assert record["scope_digest_algo"] == "v2"


def test_same_spec_rerun_overwrites_cleanly(project: Path) -> None:
    first = run_dod(project, "--spec", "alpha")
    assert first.returncode == 0, first.stderr
    out = evidence_file(project)

    # Same spec path but a stale digest (the spec was edited): the record is
    # still our own evidence, so a re-run overwrites it -- the sentinel key
    # must disappear, the record is a fresh v3 one, and no temp file may
    # survive.
    spec_path = str((project / ".slim" / "spec" / "alpha.md").resolve())
    out.write_text(
        json.dumps({"spec": spec_path, "spec_sha256": "0" * 64, "sentinel": True}) + "\n",
        encoding="utf-8",
    )

    second = run_dod(project, "--spec", "alpha")
    assert second.returncode == 0, second.stderr
    record = json.loads(out.read_text(encoding="utf-8"))
    assert set(record) == EVIDENCE_KEYS
    assert "sentinel" not in record
    assert record["scope_digest_algo"] == "v2"
    assert record["scope_dirty"] is False
    assert temp_leftovers(project / "verify") == []


def test_same_spec_rerun_with_unchanged_digest(project: Path) -> None:
    first = run_dod(project, "--spec", "alpha")
    assert first.returncode == 0, first.stderr
    out = evidence_file(project)
    first_record = json.loads(out.read_text(encoding="utf-8"))

    # Deterministic replacement probe: age the file to the epoch; a re-run that
    # overwrites it (the guard's spec_sha256 branch, spec unchanged) must leave
    # a fresh mtime instead of refusing.
    os.utime(out, (0, 0))

    second = run_dod(project, "--spec", "alpha")

    assert second.returncode == 0, second.stderr
    second_record = json.loads(out.read_text(encoding="utf-8"))
    assert second_record["spec"] == first_record["spec"]
    assert second_record["spec_sha256"] == first_record["spec_sha256"]
    assert out.stat().st_mtime_ns != 0  # the file was replaced by the fresh run
    assert set(second_record) == EVIDENCE_KEYS
    assert temp_leftovers(project / "verify") == []


def test_json_payload_keeps_shape(project: Path) -> None:
    result = run_dod(project, "--spec", "alpha", "--json")

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert set(payload) == {"spec", "spec_sha256", "worktree", "results"}
    assert payload["spec"] == ".slim/spec/alpha.md"
    assert payload["results"] == [
        {
            "check": CHECK_ID,
            "cmd": "true",
            "exit_code": 0,
            "duration_s": payload["results"][0]["duration_s"],
            "evidence": "verify/smoke.json",
            "timeout": False,
            "passing": True,
        }
    ]
    assert set(payload["worktree"]) == {
        "git_head",
        "tree_dirty",
        "scope_sha256",
        "scope_digest_algo",
        "scope_dirty",
    }
    assert payload["worktree"]["scope_digest_algo"] == "v2"
    assert payload["worktree"]["scope_dirty"] is False


# ---------------------------------------------------------------------------
# Foreign-record and corrupt-record guard (flat verify/ store)
# ---------------------------------------------------------------------------


def test_foreign_record_refused_and_untouched(project: Path) -> None:
    other = make_spec(project, "other")  # another contract reusing the same dod.id
    out = evidence_file(project)
    out.parent.mkdir(parents=True, exist_ok=True)
    before = (
        json.dumps(
            {
                "check": CHECK_ID,
                "cmd": "true",
                "exit_code": 0,
                "spec": str(other.resolve()),
                "spec_sha256": "f" * 64,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    out.write_bytes(before)

    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 3, result.stderr
    assert out.read_bytes() == before
    assert "another spec" in result.stderr
    assert "collision" in result.stderr
    assert temp_leftovers(project / "verify") == []


def test_corrupt_record_refused_and_untouched(project: Path) -> None:
    out = evidence_file(project)
    out.parent.mkdir(parents=True, exist_ok=True)
    before = b"{ this is not json\n"
    out.write_bytes(before)

    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 3, result.stderr
    assert out.read_bytes() == before
    assert "unparseable" in result.stderr
    assert temp_leftovers(project / "verify") == []


def test_non_object_record_refused_and_untouched(project: Path) -> None:
    out = evidence_file(project)
    out.parent.mkdir(parents=True, exist_ok=True)
    before = b"[1, 2]\n"
    out.write_bytes(before)

    result = run_dod(project, "--spec", "alpha")

    assert result.returncode == 3, result.stderr
    assert out.read_bytes() == before
    assert "not an object" in result.stderr
    assert temp_leftovers(project / "verify") == []


# ---------------------------------------------------------------------------
# Strict dod parsing (spec §3.5): unsafe, duplicate and malformed ids
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("check_id", ["../escape", "a/b", "a\\b", "..", ".", "a b"])
def test_unsafe_id_is_refused_without_evidence(tmp_path: Path, check_id: str) -> None:
    body = json.dumps({"checks": [{"id": check_id, "cmd": "true"}]})
    root = make_project(tmp_path, dod_body=body)
    approve(root, root / ".slim" / "spec" / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert "unsafe dod check id" in result.stderr
    assert "no valid approval" not in result.stderr
    assert not (root / "verify").exists()
    assert not (root / "escape.json").exists()


def test_empty_id_is_refused(tmp_path: Path) -> None:
    body = json.dumps({"checks": [{"id": "", "cmd": "true"}]})
    root = make_project(tmp_path, dod_body=body)
    approve(root, root / ".slim" / "spec" / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert "non-empty string 'id'" in result.stderr
    assert not (root / "verify").exists()


def test_duplicate_id_is_refused(tmp_path: Path) -> None:
    body = json.dumps(
        {"checks": [{"id": "twice", "cmd": "true"}, {"id": "twice", "cmd": "true"}]}
    )
    root = make_project(tmp_path, dod_body=body)
    approve(root, root / ".slim" / "spec" / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert "duplicate 'dod' check id" in result.stderr
    assert not (root / "verify").exists()


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        ("{broken json", "invalid 'dod' block JSON"),
        ('{"checks": {"x": 1}}', "'checks' array"),
        ('{"checks": ["not-an-object"]}', "not an object"),
        ('{"checks": [{"id": 1, "cmd": "true"}]}', "non-empty string 'id'"),
        ('{"checks": [{"id": "smoke"}]}', "needs a string 'cmd'"),
        ('{"checks": [{"id": "smoke", "cmd": 3}]}', "needs a string 'cmd'"),
    ],
)
def test_malformed_dod_is_refused(tmp_path: Path, body: str, fragment: str) -> None:
    root = make_project(tmp_path, dod_body=body)
    approve(root, root / ".slim" / "spec" / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert fragment in result.stderr
    assert not (root / "verify").exists()


def test_missing_dod_message_is_unchanged(tmp_path: Path) -> None:
    root = make_project(tmp_path, dod_body=None)
    approve(root, root / ".slim" / "spec" / "alpha.md")

    result = run_dod(root, "--spec", "alpha")

    assert result.returncode == 1, result.stderr
    assert (
        "spec has no machine-readable 'dod' block (a fenced code block with the "
        "info string 'dod'); nothing to run" in result.stderr
    )
    assert not (root / "verify").exists()


def test_only_filters_by_validated_ids(project: Path) -> None:
    result = run_dod(project, "--spec", "alpha", "--only", "smoke")
    assert result.returncode == 0, result.stderr

    unknown = run_dod(project, "--spec", "alpha", "--only", "../escape")
    assert unknown.returncode == 1
    assert "no such check id" in unknown.stderr
