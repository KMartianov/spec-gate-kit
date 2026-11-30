r"""wave-run --execute against the REAL bin/dod-run (no stand-in on ``$PATH``).

The fake-dod-run harness (``test_wave_run.py``) covers grouping and failure
semantics; this file closes the integration gap.  A throwaway git project with
two approved contracts sharing one canonical command is executed through the
shipped ``dod-run``, which writes genuine evidence v3 for the deterministic
representative; ``wave-run`` then fans that run out to the other member with
explicit provenance.  In symbols, with $G$ one group and $r$ its representative:

$$
\text{execute}(G) \Rightarrow
\texttt{verify}/\langle r.id\rangle.json \ \text{(plain dod-run evidence v3)}
\;\land\;
\forall m \in G\setminus\{r\}:\ \texttt{verify}/\langle m.id\rangle.json
\ \text{(v3 fields + } \texttt{via}=\text{wave-run)}
$$

Both the representative and every member carry the v3 attestation
``scope_digest_algo = "v2"``; ``scope_dirty`` is sampled per contract before any
group runs, so a dirty member scope is recorded truthfully (VERIFY under
``hybrid``), never refused.

The default (dry-run) invocation must write nothing at all.  ``HOME`` is
redirected to a fixture directory, so the real approvals store is never read or
written, and ``wave-run`` pins that host store (``OPENCODE_APPROVALS_DIR`` is
ignored).  ``dod-run`` is the sibling shipped next to ``wave-run``; a stray
``dod-run`` earlier on ``$PATH`` must never be the one that executes.  Stdlib +
pytest only.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]  # config/bin (repo-local, never the live machine)
WAVE = BIN / "wave-run"
sys.path.insert(0, str(BIN))
import spec_scope  # noqa: E402

STAMP = "2026-01-01T00:00:00+00:00"
SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
GIT_ENV = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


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


def sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_spec(root: Path, slug: str, check_id: str, *, scope: str = SCOPE_OK) -> Path:
    lines = [
        f"# spec {slug}",
        "",
        "- **Статус спецификации:** `draft`",
        "",
        "```scope",
        scope,
        "```",
        "",
        "```dod",
        json.dumps({"checks": [{"id": check_id, "cmd": "true"}]}),
        "```",
        "",
    ]
    path = root / ".slim" / "spec" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def approve_fixture(root: Path, home: Path, spec: Path) -> None:
    """Flip a spec to approved and write its matching hand-crafted record."""
    text = spec.read_text(encoding="utf-8")
    text = text.replace("`draft`", "`approved`", 1)
    text = text.replace("\n\n```scope", f"\n- **Утверждено:** {STAMP} (human)\n\n```scope", 1)
    spec.write_text(text, encoding="utf-8")

    record = {
        "root": str(root.resolve()),
        "spec": str(spec.resolve()),
        "spec_sha256": sha_file(spec),
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    rec_dir = (
        home
        / ".local"
        / "share"
        / "opencode"
        / "approvals"
        / spec_scope.root_hash(root.resolve())
    )
    rec_dir.mkdir(parents=True, exist_ok=True)
    (rec_dir / f"{spec.stem}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def make_project_with(tmp_path: Path, specs: dict[str, str]) -> tuple[Path, Path, dict[str, Path]]:
    """One committed repo with one approved contract per ``{slug: check_id}``."""
    root = tmp_path / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    paths = {slug: write_spec(root, slug, check_id) for slug, check_id in specs.items()}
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
    home = tmp_path / "home"
    for path in paths.values():
        approve_fixture(root, home, path)
    return root, home, paths


def make_project(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """One committed repo, two approved contracts with one canonical command."""
    root, home, paths = make_project_with(tmp_path, {"alpha": "a1", "beta": "b1"})
    return root, home, paths["alpha"], paths["beta"]


def path_with_a_stray_dod_run(tmp_path: Path) -> Path:
    """A ``dod-run`` earlier on ``$PATH`` that must never be executed."""
    fakebin = tmp_path / "fakebin"
    fakebin.mkdir()
    fake = fakebin / "dod-run"
    fake.write_text(
        "#!/usr/bin/env python3\n"
        "import os\n"
        "import sys\n"
        "from pathlib import Path\n"
        "\n"
        "Path(os.environ['FAKE_PATH_MARKER']).write_text('path dod-run ran\\n', encoding='utf-8')\n"
        "print('path dod-run: should never run', file=sys.stderr)\n"
        "sys.exit(99)\n",
        encoding="utf-8",
    )
    fake.chmod(0o755)
    return fakebin


def run(
    root: Path,
    home: Path,
    *args: str,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    home.mkdir(parents=True, exist_ok=True)
    env = {
        **os.environ,
        "HOME": str(home),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.update(env_extra or {})
    return subprocess.run(
        [sys.executable, str(WAVE), *args],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
    )


def snapshot(root: Path) -> dict[str, bytes | str]:
    """Everything under the project except git-internal state (read-only noise)."""
    out: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        if ".git" in path.relative_to(root).parts:
            continue
        rel = path.relative_to(root).as_posix()
        out[rel] = "<dir>" if path.is_dir() else path.read_bytes()
    return out


# ---------------------------------------------------------------------------
# Default dry-run writes nothing
# ---------------------------------------------------------------------------


def test_default_dry_run_plans_and_writes_nothing(tmp_path: Path) -> None:
    root, home, _alpha, _beta = make_project(tmp_path)
    before = snapshot(root)

    result = run(root, home, "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "dry-run"
    assert len(payload["plan"]) == 1
    group = payload["plan"][0]
    assert group["canon"] == "true"
    assert group["group_size"] == 2
    assert [member["id"] for member in group["members"]] == ["a1", "b1"]
    assert group["representative"]["id"] == "a1"  # min(slug, id): alpha wins

    assert not (root / "verify").exists()
    assert snapshot(root) == before


# ---------------------------------------------------------------------------
# --execute through the real dod-run
# ---------------------------------------------------------------------------


def test_execute_through_real_dod_run_writes_fresh_evidence(tmp_path: Path) -> None:
    root, home, alpha, beta = make_project(tmp_path)

    result = run(root, home, "--execute", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["mode"] == "execute"
    assert len(payload["results"]) == 1
    outcome = payload["results"][0]
    assert outcome["representative"] == "a1"
    assert outcome["exit_code"] == 0
    assert outcome["evidence_fresh"] is True
    assert outcome["members_written"] == ["verify/b1.json"]
    assert outcome["errors"] == []

    a1 = json.loads((root / "verify" / "a1.json").read_text(encoding="utf-8"))
    b1 = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))

    head = git_head(root)
    # Representative: plain dod-run evidence v3, attested to the current revision.
    assert a1["check"] == "a1" and a1["exit_code"] == 0
    assert a1["git_head"] == head and a1["tree_dirty"] is False
    assert a1["spec"] == ".slim/spec/alpha.md"
    assert a1["spec_sha256"] == sha_file(alpha)
    assert a1["scope_digest_algo"] == "v2"
    assert a1["scope_dirty"] is False
    assert a1["scope_sha256"] == spec_scope.scope_digest(
        root, spec_scope.parse_scope(alpha.read_text(encoding="utf-8"))
    )
    assert "via" not in a1
    # Member: its own identity plus explicit provenance for the substitution.
    assert b1["check"] == "b1" and b1["exit_code"] == 0
    assert b1["spec"] == ".slim/spec/beta.md"
    assert b1["spec_sha256"] == sha_file(beta)
    assert b1["scope_digest_algo"] == "v2"
    assert b1["scope_dirty"] is False
    assert b1["scope_sha256"] == spec_scope.scope_digest(
        root, spec_scope.parse_scope(beta.read_text(encoding="utf-8"))
    )
    assert b1["via"] == "wave-run"
    assert b1["canon"] == "true"
    assert b1["executed_spec"] == ".slim/spec/alpha.md"
    assert b1["representative_id"] == "a1"
    assert b1["git_head"] == head and b1["tree_dirty"] is False


def test_dirty_member_scope_is_attested_not_refused(tmp_path: Path) -> None:
    """Real dod-run + wave-run: a dirty member scope is recorded, never refused.

    ``alpha`` declares ``src/**`` and ``beta`` declares ``lib/**``; an untracked
    non-ignored file lives in ``lib/`` only.  Both evidence files are written
    (exit 0), the shared ``tree_dirty`` view is true for both, and only the
    member whose own scope is dirty carries ``scope_dirty: true`` -- which makes
    that contract ``VERIFY`` under the default ``hybrid`` policy.
    """
    root = tmp_path / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    (root / "lib").mkdir()
    (root / "lib" / "base.py").write_text("# lib\n", encoding="utf-8")
    alpha = write_spec(root, "alpha", "a1")
    beta = write_spec(root, "beta", "b1", scope='{"allow": ["lib/**"], "deny": []}')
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
    home = tmp_path / "home"
    approve_fixture(root, home, alpha)
    approve_fixture(root, home, beta)
    (root / "lib" / "untracked.py").write_text("# new\n", encoding="utf-8")

    result = run(root, home, "--execute", "--json")

    assert result.returncode == 0, result.stdout + result.stderr
    outcome = json.loads(result.stdout)["results"][0]
    assert outcome["members_written"] == ["verify/b1.json"]
    assert outcome["members_skipped"] == []

    a1 = json.loads((root / "verify" / "a1.json").read_text(encoding="utf-8"))
    b1 = json.loads((root / "verify" / "b1.json").read_text(encoding="utf-8"))
    assert a1["exit_code"] == 0 and b1["exit_code"] == 0  # never refused
    assert a1["tree_dirty"] is True and b1["tree_dirty"] is True  # shared revision
    assert a1["scope_dirty"] is False  # alpha's src/** is clean
    assert b1["scope_dirty"] is True  # beta's lib/** holds the untracked file
    assert a1["scope_digest_algo"] == "v2" and b1["scope_digest_algo"] == "v2"

    approvals = home / ".local" / "share" / "opencode" / "approvals"
    assert spec_scope.contract_state(root, beta, approvals) == "VERIFY"


# ---------------------------------------------------------------------------
# Pinned approvals, sibling dod-run, and the flat evidence store
# ---------------------------------------------------------------------------


def test_path_dod_run_is_never_used(tmp_path: Path) -> None:
    root, home, _alpha, _beta = make_project(tmp_path)
    fakebin = path_with_a_stray_dod_run(tmp_path)
    marker = tmp_path / "path-dod-run-ran"

    result = run(
        root,
        home,
        "--execute",
        "--json",
        env_extra={
            "PATH": str(fakebin) + os.pathsep + os.environ.get("PATH", ""),
            "FAKE_PATH_MARKER": str(marker),
        },
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert not marker.exists(), "the $PATH dod-run must not be used"
    assert (root / "verify" / "a1.json").is_file()
    assert (root / "verify" / "b1.json").is_file()


def test_env_approval_store_is_ignored(tmp_path: Path) -> None:
    root, home, _alpha, _beta = make_project(tmp_path)
    bogus = tmp_path / "bogus-approvals"  # empty: must not hide the host records

    result = run(root, home, "--execute", "--json", env_extra={"OPENCODE_APPPROVALS_DIR": str(bogus)})

    assert result.returncode == 0, result.stdout + result.stderr
    payload = json.loads(result.stdout)
    assert payload["warnings"] == []
    assert len(payload["plan"]) == 1
    assert (root / "verify" / "a1.json").is_file()
    assert not bogus.exists(), "the override must not be read or created"


def test_duplicate_check_id_refuses_the_group(tmp_path: Path) -> None:
    root, home, _paths = make_project_with(tmp_path, {"alpha": "shared", "beta": "shared"})

    result = run(root, home, "--execute", "--json")

    assert result.returncode == 1, result.stdout
    payload = json.loads(result.stdout)
    assert [group["status"] for group in payload["plan"]] == ["refused"]
    assert payload["results"][0]["dod_run_exit"] is None
    assert payload["results"][0]["exit_code"] is None
    assert not (root / "verify").exists()


def test_foreign_member_evidence_is_not_overwritten(tmp_path: Path) -> None:
    root, home, _alpha, _beta = make_project(tmp_path)
    (root / "verify").mkdir()
    target = root / "verify" / "b1.json"
    target.write_text(
        json.dumps({"check": "b1", "spec": ".slim/spec/gamma.md", "spec_sha256": "0" * 64})
        + "\n",
        encoding="utf-8",
    )
    before = target.read_bytes()

    result = run(root, home, "--execute", "--json")

    assert result.returncode == 1, result.stdout
    outcome = json.loads(result.stdout)["results"][0]
    assert outcome["members_written"] == []
    assert outcome["members_skipped"] == ["b1"]
    assert any("refusing to overwrite" in message for message in outcome["errors"])
    assert target.read_bytes() == before
    assert (root / "verify" / "a1.json").is_file()
