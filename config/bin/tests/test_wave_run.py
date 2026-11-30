"""Tests for config/bin/wave-run, driving the CLI as a subprocess.

Fixtures live under ``/tmp/opencode`` (``tempfile.mkdtemp``); each invocation
gets ``HOME`` pointed at a throwaway approvals store inside the fixture, so the
real ``~/.local/share/opencode`` is never read or written.  ``wave-run`` pins
that store (``OPENCODE_APPROVALS_DIR`` is ignored) and prefers the sibling
``dod-run`` over ``$PATH``, so ``--execute`` runs a *copy* of ``wave-run`` whose
sibling is the fake below -- a stand-in on ``$PATH`` is no longer enough (and
must not be used).  Stdlib only apart from pytest.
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

BIN = Path(__file__).resolve().parents[1]
CLI = BIN / "wave-run"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
STAMP = "2026-01-01T00:00:00+00:00"


def dod(*checks: tuple[str, str]) -> str:
    return json.dumps({"checks": [{"id": cid, "cmd": cmd} for cid, cmd in checks]})


#: A stand-in for bin/dod-run: writes evidence v3 for the requested --only id,
#: echoes the timeout into ``tail``, and honours two failure switches.  ``spec``
#: is root-relative, exactly like the real dod-run.
FAKE_DOD_RUN = r'''#!/usr/bin/env python3
import json
import os
import sys
from pathlib import Path

args = sys.argv[1:]


def opt(name, default=None):
    if name in args:
        return args[args.index(name) + 1]
    return default


spec = Path(opt("--spec")).resolve()
check_id = opt("--only")
timeout = opt("--timeout", "900")
root = spec.parents[2]
if os.environ.get("FAKE_DOD_FAIL") == "1":
    print("fake dod-run: injected failure", file=sys.stderr)
    sys.exit(3)
exit_code = int(os.environ.get("FAKE_DOD_EXIT", "0"))
out = root / "verify" / (check_id + ".json")
out.parent.mkdir(parents=True, exist_ok=True)
record = {
    "check": check_id,
    "cmd": "fake executed cmd",
    "exit_code": exit_code,
    "started_at": "2026-01-01T00:00:00+00:00",
    "finished_at": "2026-01-01T00:00:01+00:00",
    "duration_s": 1.234,
    "spec": spec.relative_to(root).as_posix(),
    "spec_sha256": "f" * 64,
    "tail": "fake tail timeout=" + str(timeout),
    "git_head": None,
    "tree_dirty": False,
    "scope_sha256": "e" * 64,
    "scope_digest_algo": "v2",
    "scope_dirty": False,
}
out.write_text(json.dumps(record) + "\n", encoding="utf-8")
print(check_id + ": exit=" + str(exit_code) + " -> verify/" + check_id + ".json")
sys.exit(exit_code)
'''

#: A ``dod-run`` planted on ``$PATH``: it must never be the one that executes.
PATH_DOD_RUN = r'''#!/usr/bin/env python3
import os
import sys
from pathlib import Path

Path(os.environ["FAKE_PATH_MARKER"]).write_text("path dod-run ran\n", encoding="utf-8")
print("path dod-run: should never run", file=sys.stderr)
sys.exit(99)
'''


@pytest.fixture
def ws() -> Path:
    base = Path(tempfile.mkdtemp(dir="/tmp/opencode", prefix="wave-run-"))
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def make_project(ws: Path) -> Path:
    """A gated project root; ``src/common.py`` is tracked so scope digests exist."""
    root = ws / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    git(root, "init", "-q")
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
    return root


def write_spec(
    root: Path,
    slug: str,
    *,
    scope: str | None = SCOPE_OK,
    dod_body: str | None = None,
) -> Path:
    lines = [f"# spec {slug}", "", "- **Статус спецификации:** `draft`", ""]
    if scope is not None:
        lines += ["```scope", scope, "```", ""]
    if dod_body is not None:
        lines += ["```dod", dod_body, "```", ""]
    path = root / ".slim" / "spec" / f"{slug}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def approvals_base(ws: Path) -> Path:
    """The pinned host store as seen by a child whose HOME is ``ws/home``."""
    return ws / "home" / ".local" / "share" / "opencode" / "approvals"


def write_record(root: Path, spec: Path, base: Path) -> Path:
    """Hand-craft the approval record ``spec-approve`` would write."""
    record = {
        "root": str(root.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": hashlib.sha256(spec.read_bytes()).hexdigest(),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    rec_dir = base / spec_scope.root_hash(root.resolve())
    rec_dir.mkdir(parents=True, exist_ok=True)
    rec_file = rec_dir / f"{spec.stem}.json"
    rec_file.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rec_file


def approve(root: Path, ws: Path, spec: Path) -> Path:
    """Flip a spec to approved and write its matching hand-crafted record."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace(
        "\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1
    )
    spec.write_text(text, encoding="utf-8")
    return write_record(root, spec, approvals_base(ws))


def install_cli(ws: Path) -> Path:
    """A copy of wave-run whose sibling ``dod-run`` is the fake above."""
    bin_dir = ws / "bin"
    bin_dir.mkdir()
    for name in ("wave-run", "spec_scope.py"):
        shutil.copy2(BIN / name, bin_dir / name)
    fake = bin_dir / "dod-run"
    fake.write_text(FAKE_DOD_RUN, encoding="utf-8")
    fake.chmod(0o755)
    return bin_dir / "wave-run"


def install_path_dod_run(ws: Path) -> Path:
    """A hostile ``dod-run`` earlier on ``$PATH``; returns its directory."""
    fakebin = ws / "fakebin"
    fakebin.mkdir(exist_ok=True)
    path = fakebin / "dod-run"
    path.write_text(PATH_DOD_RUN, encoding="utf-8")
    path.chmod(0o755)
    return fakebin


def cli_env(ws: Path, fakebin: Path | None = None, **extra: str) -> dict[str, str]:
    (ws / "home").mkdir(exist_ok=True)
    env = dict(os.environ)
    env["HOME"] = str(ws / "home")
    if fakebin is not None:
        env["PATH"] = str(fakebin) + os.pathsep + env.get("PATH", "")
    env.update(extra)
    return env


def run(
    root: Path,
    env: dict[str, str],
    *args: str,
    cli: Path = CLI,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(cli), *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


def snapshot(root: Path) -> dict[str, bytes | str]:
    out: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        out[rel] = "<dir>" if path.is_dir() else path.read_bytes()
    return out


# ---------------------------------------------------------------------------
# Dry run is the default and writes nothing
# ---------------------------------------------------------------------------


def test_dry_run_default_writes_nothing(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(
        root, "beta", dod_body=dod(("b1", "nice -n 19 nice -n 5 python -m pytest tests -q"))
    )
    approve(root, ws, alpha)
    approve(root, ws, beta)
    before = snapshot(ws)

    result = run(root, env, "--json")
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "dry-run"
    assert payload["warnings"] == []
    assert payload["results"] == []
    assert len(payload["plan"]) == 1
    group = payload["plan"][0]
    assert group["canon"] == "python -m pytest tests -q"
    assert group["kind"] == "pytest"
    assert group["heavy"] is True
    assert group["group_size"] == 2
    assert group["status"] == "planned"
    assert group["refusal"] is None
    assert [member["slug"] for member in group["members"]] == ["alpha", "beta"]
    # plan paths are root-relative, like dod-run evidence
    assert [member["spec"] for member in group["members"]] == [
        ".slim/spec/alpha.md",
        ".slim/spec/beta.md",
    ]
    assert group["representative"]["slug"] == "alpha"
    assert group["representative"]["id"] == "a1"

    assert not (root / "verify").exists()
    assert snapshot(ws) == before


# ---------------------------------------------------------------------------
# --execute: delegation to dod-run plus evidence fan-out
# ---------------------------------------------------------------------------


def test_execute_writes_member_evidence_with_provenance(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha_cmd = "OMP_NUM_THREADS=1 nice -n 19 taskset -c 0,1 ionice -c3 python3 -m pytest tests -q"
    beta_cmd = "python -m pytest tests -q"
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", alpha_cmd)))
    beta = write_spec(root, "beta", dod_body=dod(("b1", beta_cmd)))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    result = run(root, env, "--execute", "--json", "--timeout", "42", cli=wave_cli)
    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "execute"
    assert payload["wave_id"].startswith("wave-")
    assert payload["results"][0]["representative_spec"] == ".slim/spec/alpha.md"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["exit_code"] == 0
    assert payload["results"][0]["evidence_fresh"] is True
    assert payload["results"][0]["members_written"] == ["verify/b1.json"]
    assert payload["results"][0]["members_skipped"] == []
    assert payload["results"][0]["errors"] == []

    # the representative keeps the plain dod-run evidence (no provenance keys)
    representative = json.loads((root / "verify" / "a1.json").read_text(encoding="utf-8"))
    assert representative["check"] == "a1"
    assert "via" not in representative

    member = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))
    beta_text = beta.read_text(encoding="utf-8")
    assert member["check"] == "b1"
    assert member["cmd"] == beta_cmd
    # common fields copied verbatim from the representative's run
    assert member["exit_code"] == 0
    assert member["started_at"] == "2026-01-01T00:00:00+00:00"
    assert member["finished_at"] == "2026-01-01T00:00:01+00:00"
    assert member["duration_s"] == 1.234
    assert member["tail"] == "fake tail timeout=42"
    assert member["git_head"] is None
    assert member["tree_dirty"] is False
    # the member's own identity, with a root-relative portable spec path
    assert member["spec"] == ".slim/spec/beta.md"
    assert member["spec_sha256"] == hashlib.sha256(beta.read_bytes()).hexdigest()
    assert member["scope_sha256"] == spec_scope.scope_digest(
        root, spec_scope.parse_scope(beta_text)
    )
    # evidence v3: the member's own algorithm marker and scope-dirty attestation
    assert member["scope_digest_algo"] == "v2"
    assert member["scope_dirty"] is False
    # provenance is explicit about the substitution
    assert member["via"] == "wave-run"
    assert member["wave_id"] == payload["wave_id"]
    assert member["canon"] == "python -m pytest tests -q"
    assert member["executed_cmd"] == alpha_cmd
    assert member["executed_spec"] == ".slim/spec/alpha.md"
    assert member["representative_id"] == "a1"


def test_member_scope_dirty_is_member_specific(ws: Path) -> None:
    """A dirty member scope is attested per member and never refused.

    ``alpha`` declares ``src/**`` and ``beta`` declares ``lib/**``; the untracked
    file lives in ``lib/`` only.  The member evidence must carry ``beta``'s own
    ``scope_dirty`` (true), not the representative's clean view -- and the write
    must happen anyway (a dirty scope yields VERIFY later, never a skipped run).
    """
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    beta_scope = '{"allow": ["lib/**"], "deny": []}'
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest tests -q")))
    beta = write_spec(root, "beta", scope=beta_scope, dod_body=dod(("b1", "pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)
    (root / "lib").mkdir()
    (root / "lib" / "untracked.py").write_text("# new\n", encoding="utf-8")

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 0, result.stdout + result.stderr
    outcome = json.loads(result.stdout)["results"][0]
    assert outcome["members_written"] == ["verify/b1.json"]
    assert outcome["members_skipped"] == []

    member = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))
    assert member["scope_digest_algo"] == "v2"
    assert member["scope_dirty"] is True
    assert member["scope_sha256"] == spec_scope.scope_digest(
        root, spec_scope.parse_scope(beta.read_text(encoding="utf-8"))
    )


def test_execute_injected_dod_run_failure_writes_no_member_evidence(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws, FAKE_DOD_FAIL="1")
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["results"][0]["evidence_fresh"] is False
    assert payload["results"][0]["exit_code"] is None
    assert payload["results"][0]["members_written"] == []
    assert payload["results"][0]["errors"]
    assert not (root / "verify").exists()


def test_execute_failing_check_copies_exit_code(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws, FAKE_DOD_EXIT="1")
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert payload["results"][0]["exit_code"] == 1
    member = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))
    assert member["exit_code"] == 1  # the failure is copied, not laundered


def test_sibling_dod_run_is_preferred_over_path(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    marker = ws / "path-dod-run-ran"
    fakebin = install_path_dod_run(ws)
    env = cli_env(ws, fakebin, FAKE_PATH_MARKER=str(marker))
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    approve(root, ws, alpha)

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists(), "the $PATH dod-run must not be used"
    assert (root / "verify" / "a1.json").is_file()


def test_non_executable_sibling_is_a_clear_error(ws: Path) -> None:
    """A broken sibling is not silently replaced by a $PATH dod-run."""
    root = make_project(ws)
    wave_cli = install_cli(ws)
    marker = ws / "path-dod-run-ran"
    fakebin = install_path_dod_run(ws)
    env = cli_env(ws, fakebin, FAKE_PATH_MARKER=str(marker))
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    (wave_cli.parent / "dod-run").chmod(0o644)

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 2, result.stdout + result.stderr
    assert "not executable" in result.stderr
    assert not marker.exists(), "the $PATH fallback is for a missing sibling only"


def test_path_dod_run_is_a_fallback_only_when_the_sibling_is_missing(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    marker = ws / "path-dod-run-ran"
    fakebin = install_path_dod_run(ws)
    env = cli_env(ws, fakebin, FAKE_PATH_MARKER=str(marker))
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    (wave_cli.parent / "dod-run").unlink()

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout + result.stderr
    assert marker.exists(), "the $PATH dod-run is the documented fallback"
    payload = json.loads(result.stdout)
    assert payload["results"][0]["evidence_fresh"] is False


# ---------------------------------------------------------------------------
# Member evidence is never overwritten by another spec/digest
# ---------------------------------------------------------------------------


def test_foreign_member_evidence_is_never_overwritten(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    (root / "verify").mkdir()
    foreign = {
        "check": "b1",
        "cmd": "someone else's check",
        "exit_code": 0,
        "spec": ".slim/spec/gamma.md",
        "spec_sha256": "0" * 64,
    }
    target = root / "verify" / "b1.json"
    target.write_text(json.dumps(foreign) + "\n", encoding="utf-8")
    before = target.read_bytes()

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    outcome = payload["results"][0]
    assert outcome["members_written"] == []
    assert outcome["members_skipped"] == ["b1"]
    assert any("refusing to overwrite" in message for message in outcome["errors"])
    assert target.read_bytes() == before


def test_unparseable_member_evidence_is_never_overwritten(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    (root / "verify").mkdir()
    target = root / "verify" / "b1.json"
    target.write_bytes(b"{not json at all")
    before = target.read_bytes()

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    outcome = json.loads(result.stdout)["results"][0]
    assert outcome["members_written"] == []
    assert outcome["members_skipped"] == ["b1"]
    assert target.read_bytes() == before


def test_same_spec_member_evidence_is_replaced(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "python -m pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "python -m pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    (root / "verify").mkdir()
    previous = {
        "check": "b1",
        "spec": ".slim/spec/beta.md",
        "spec_sha256": hashlib.sha256(beta.read_bytes()).hexdigest(),
        "exit_code": 1,
    }
    (root / "verify" / "b1.json").write_text(json.dumps(previous) + "\n", encoding="utf-8")

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 0, result.stdout + result.stderr
    outcome = json.loads(result.stdout)["results"][0]
    assert outcome["members_written"] == ["verify/b1.json"]
    member = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))
    assert member["via"] == "wave-run"
    assert member["exit_code"] == 0


# ---------------------------------------------------------------------------
# Duplicate check ids are refused (flat verify/ store)
# ---------------------------------------------------------------------------


def test_duplicate_check_id_refuses_group(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("shared", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("shared", "pytest tests -q")))
    gamma = write_spec(root, "gamma", dod_body=dod(("g1", "ruff check .")))
    for spec in (alpha, beta, gamma):
        approve(root, ws, spec)

    plan_payload = json.loads(run(root, env, "--json").stdout)
    plan = {group["canon"]: group for group in plan_payload["plan"]}
    assert plan["pytest tests -q"]["status"] == "refused"
    assert "duplicate" in plan["pytest tests -q"]["refusal"]
    assert plan["ruff check ."]["status"] == "planned"
    warnings = [w for w in plan_payload["warnings"] if w["check"] == "wave-duplicate-id"]
    assert len(warnings) == 1
    assert "'shared'" in warnings[0]["message"]

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    outcomes = {outcome["canon"]: outcome for outcome in payload["results"]}
    refused = outcomes["pytest tests -q"]
    assert refused["dod_run_exit"] is None
    assert refused["exit_code"] is None
    assert refused["members_written"] == []
    assert refused["members_skipped"] == ["shared", "shared"]
    assert refused["errors"] and "duplicate" in refused["errors"][0]
    clean = outcomes["ruff check ."]
    assert clean["exit_code"] == 0
    # the refused group was neither executed nor given evidence
    assert not (root / "verify" / "shared.json").exists()
    assert (root / "verify" / "g1.json").is_file()


def test_duplicate_check_id_across_groups_refuses_both(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("shared", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("shared", "ruff check .")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert {group["status"] for group in payload["plan"]} == {"refused"}
    assert all(outcome["dod_run_exit"] is None for outcome in payload["results"])
    assert not (root / "verify").exists()


# ---------------------------------------------------------------------------
# Canonical grouping
# ---------------------------------------------------------------------------


def test_grouping_canon_omp_and_unknown_env(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    specs = {
        "alpha": ("a-suite", "OMP_NUM_THREADS=1 nice -n 19 taskset -c 0,1 ionice -c3 python3 -m pytest tests -q"),
        "beta": ("b-suite", "python -m pytest tests -q"),
        "gamma": ("g-suite", "OMP_NUM_THREADS=8 python -m pytest tests -q"),
        "delta": ("d-suite", "FOO=1 python -m pytest tests -q"),
    }
    for slug, (check_id, cmd) in specs.items():
        approve(root, ws, write_spec(root, slug, dod_body=dod((check_id, cmd))))

    payload = json.loads(run(root, env, "--json").stdout)
    groups = {group["canon"]: group for group in payload["plan"]}
    assert set(groups) == {
        "python -m pytest tests -q",
        "OMP_NUM_THREADS=8 python -m pytest tests -q",
        "FOO=1 python -m pytest tests -q",
    }
    assert [member["slug"] for member in groups["python -m pytest tests -q"]["members"]] == [
        "alpha",
        "beta",
    ]
    assert groups["OMP_NUM_THREADS=8 python -m pytest tests -q"]["group_size"] == 1
    assert groups["FOO=1 python -m pytest tests -q"]["group_size"] == 1


def test_representative_is_min_slug_then_id(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    # same canonical command in two contracts: min slug wins over smaller id
    alpha = write_spec(root, "alpha", dod_body=dod(("z9", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("a1", "pytest tests -q")))
    # same canonical command twice inside one contract: min id wins
    gamma = write_spec(
        root, "gamma", dod_body=dod(("b2", "ctest --test-dir build -j1"), ("a1", "ctest --test-dir build -j1"))
    )
    for spec in (alpha, beta, gamma):
        approve(root, ws, spec)

    payload = json.loads(run(root, env, "--json").stdout)
    groups = {group["canon"]: group for group in payload["plan"]}
    assert groups["pytest tests -q"]["representative"]["slug"] == "alpha"
    assert groups["pytest tests -q"]["representative"]["id"] == "z9"
    assert groups["ctest --test-dir build -j1"]["representative"]["id"] == "a1"
    assert groups["ctest --test-dir build -j1"]["group_size"] == 2


def test_plan_is_deterministic(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    for slug, cmd in (
        ("alpha", "pytest tests -q"),
        ("beta", "ctest --test-dir build -j1"),
        ("gamma", "ruff check ."),
    ):
        approve(root, ws, write_spec(root, slug, dod_body=dod(("run", cmd))))

    first = run(root, env, "--json")
    second = run(root, env, "--json")
    assert first.returncode == second.returncode == 0
    assert first.stdout == second.stdout


# ---------------------------------------------------------------------------
# Approval gate: pinned store, drafts, --spec/--only filters, usage errors
# ---------------------------------------------------------------------------


def test_unapproved_contract_excluded_with_warning(ws: Path) -> None:
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest tests -q")))
    write_spec(root, "beta", dod_body=dod(("b1", "pytest tests -q")))
    approve(root, ws, alpha)

    human = run(root, env)
    assert human.returncode == 0, human.stdout
    assert "WARN: .slim/spec/beta.md: [wave-unapproved]" in human.stdout
    plan_part = human.stdout.split("plan:", 1)[1]
    assert "alpha#a1" in plan_part
    assert "beta" not in plan_part

    payload = json.loads(run(root, env, "--execute", "--json", cli=wave_cli).stdout)
    assert len(payload["plan"]) == 1
    assert payload["warnings"] == [
        {
            "file": ".slim/spec/beta.md",
            "check": "wave-unapproved",
            "message": payload["warnings"][0]["message"],
        }
    ]
    assert payload["results"][0]["exit_code"] == 0
    assert not (root / "verify" / "b1.json").exists()

    # explicitly selecting the unapproved contract plans nothing and runs nothing
    selected = run(root, env, "--spec", "beta", "--json")
    assert selected.returncode == 0
    selected_payload = json.loads(selected.stdout)
    assert selected_payload["plan"] == []
    assert [w["check"] for w in selected_payload["warnings"]] == ["wave-unapproved"]


def test_env_approval_store_is_ignored(ws: Path) -> None:
    """A record planted under OPENCODE_APPPROVALS_DIR grants nothing (and hides
    nothing): the store is pinned exactly like dod-run's."""
    root = make_project(ws)
    wave_cli = install_cli(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "pytest tests -q")))
    delta = write_spec(root, "delta", dod_body=dod(("d1", "pytest tests -q")))
    approve(root, ws, alpha)
    fake_store = ws / "alt-approvals"
    write_record(root, beta, fake_store)  # draft with a record in the WRONG store
    env = cli_env(ws, OPENCODE_APPPROVALS_DIR=str(fake_store))

    payload = json.loads(run(root, env, "--json").stdout)
    planned = [member["slug"] for group in payload["plan"] for member in group["members"]]
    assert planned == ["alpha"]
    assert sorted(w["file"] for w in payload["warnings"] if w["check"] == "wave-unapproved") == [
        ".slim/spec/beta.md",
        ".slim/spec/delta.md",
    ]

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 0, result.stdout
    assert (root / "verify" / "a1.json").is_file()
    assert not (root / "verify" / "b1.json").exists()

    # the override cannot hide a genuine host-store approval either
    empty_store = ws / "empty-approvals"
    empty_store.mkdir()
    hidden_env = cli_env(ws, OPENCODE_APPPROVALS_DIR=str(empty_store))
    hidden = json.loads(run(root, hidden_env, "--json").stdout)
    assert [member["slug"] for group in hidden["plan"] for member in group["members"]] == ["alpha"]


def test_draft_with_crafted_host_record_is_still_not_a_member(ws: Path) -> None:
    """Even a hand-crafted record matching a draft's bytes cannot join the wave."""
    root = make_project(ws)
    wave_cli = install_cli(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "pytest tests -q")))
    approve(root, ws, alpha)
    write_record(root, beta, approvals_base(ws))  # only bash could write this

    payload = json.loads(run(root, env, "--json").stdout)
    planned = [member["slug"] for group in payload["plan"] for member in group["members"]]
    assert planned == ["alpha"]
    assert [w["check"] for w in payload["warnings"]] == ["wave-draft"]
    assert payload["warnings"][0]["file"] == ".slim/spec/beta.md"

    result = run(root, env, "--execute", "--json", cli=wave_cli)
    assert result.returncode == 0, result.stdout
    assert not (root / "verify" / "b1.json").exists()


def test_only_filter(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest one -q"), ("a2", "pytest two -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "pytest two -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    payload = json.loads(run(root, env, "--only", "a2", "--only=b1", "--json").stdout)
    assert len(payload["plan"]) == 1
    group = payload["plan"][0]
    assert group["canon"] == "pytest two -q"
    assert group["representative"]["slug"] == "alpha"
    assert group["representative"]["id"] == "a2"
    assert [member["id"] for member in group["members"]] == ["a2", "b1"]

    single = json.loads(run(root, env, "--only=a1", "--json").stdout)
    assert [group["group_size"] for group in single["plan"]] == [1]

    unknown = run(root, env, "--only", "nope")
    assert unknown.returncode == 2
    assert "no such check id" in unknown.stderr


def test_only_filter_resolves_duplicate_ambiguity(ws: Path) -> None:
    """Selecting a single check id leaves no ambiguity in the planned wave."""
    root = make_project(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("shared", "pytest tests -q")))
    beta = write_spec(root, "beta", dod_body=dod(("shared", "pytest tests -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    payload = json.loads(run(root, env, "--only", "shared", "--spec", "alpha", "--json").stdout)
    assert payload["warnings"] == []
    assert [group["status"] for group in payload["plan"]] == ["planned"]


def test_spec_filter_slug_and_path(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=dod(("a1", "pytest one -q")))
    beta = write_spec(root, "beta", dod_body=dod(("b1", "pytest two -q")))
    approve(root, ws, alpha)
    approve(root, ws, beta)

    for selector in ("beta", "beta.md"):
        payload = json.loads(run(root, env, "--spec", selector, "--json").stdout)
        assert [group["representative"]["slug"] for group in payload["plan"]] == ["beta"]

    missing = run(root, env, "--spec", "nope")
    assert missing.returncode == 2
    assert "available" in missing.stderr and "alpha" in missing.stderr


def test_missing_dod_refuses_to_plan(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    alpha = write_spec(root, "alpha", dod_body=None)
    approve(root, ws, alpha)

    result = run(root, env, "--json")
    assert result.returncode == 2
    assert "dod" in result.stderr


def test_no_contracts_plan_empty(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    payload = json.loads(run(root, env, "--json").stdout)
    assert payload["plan"] == []
    assert payload["warnings"] == []


def test_usage_errors_exit_2(ws: Path) -> None:
    root = make_project(ws)
    env = cli_env(ws)
    assert run(root, env, "--unknown").returncode == 2
    assert run(root, env, "--spec").returncode == 2
    assert run(root, env, "--timeout", "abc").returncode == 2
    assert run(root, env, "--timeout", "0").returncode == 2
    assert run(root, env, "a", "b").returncode == 2

    sandbox = ws / "sandbox"
    (sandbox / ".git").mkdir(parents=True)
    missing_root = run(sandbox, env)
    assert missing_root.returncode == 2
    assert "no project root" in missing_root.stderr


def test_help_exit_0(ws: Path) -> None:
    result = run(ws, cli_env(ws), "--help")
    assert result.returncode == 0
    assert "wave-run" in result.stdout
