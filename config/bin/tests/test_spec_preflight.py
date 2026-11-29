"""Tests for config/bin/spec-preflight, driving the CLI as a subprocess.

Every fixture lives under ``/tmp/opencode`` (``tempfile.mkdtemp``) and the real
``~/.local/share/opencode`` store is never touched: each invocation passes
``--approvals-dir <fixture>/../approvals`` (spec-preflight is read-only), so an
empty throwaway store is read.  Approval records for the conflict tests are
hand-crafted in that store.  Tests are stdlib-only apart from pytest.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.dont_write_bytecode = True

BIN = Path(__file__).resolve().parents[1]
CLI = BIN / "spec-preflight"

SCOPE_OK = '{"allow": ["src/**"], "deny": []}'
STAMP = "2026-01-01T00:00:00+00:00"


def dod(*checks: tuple[str, str]) -> str:
    return json.dumps({"checks": [{"id": cid, "cmd": cmd} for cid, cmd in checks]})


DOD_ONE = dod(("smoke", "true"))


@pytest.fixture
def ws() -> Path:
    """A throwaway workspace under /tmp/opencode, removed afterwards."""
    base = Path(tempfile.mkdtemp(dir="/tmp/opencode", prefix="spec-preflight-"))
    try:
        yield base
    finally:
        shutil.rmtree(base, ignore_errors=True)


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def make_project(ws: Path) -> Path:
    """A gated project root with a git-tracked ``src/common.py``."""
    root = ws / "proj"
    (root / ".slim" / "spec").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "src" / "common.py").write_text("# common\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    return root


def approvals_dir(root: Path) -> Path:
    """The throwaway store next to the fixture project (never the live one)."""
    return root.parent / "approvals"


def write_record(root: Path, spec: Path) -> Path:
    """A hand-crafted valid approval record for the spec's current bytes."""
    digest = hashlib.sha256(spec.read_bytes()).hexdigest()
    root_hash = hashlib.sha256(str(root.resolve()).encode("utf-8")).hexdigest()[:16]
    rec_dir = approvals_dir(root) / root_hash
    rec_dir.mkdir(parents=True, exist_ok=True)
    record = {
        "root": str(root.resolve()),
        "spec": spec.relative_to(root.resolve()).as_posix(),
        "spec_sha256": digest,
        "task": spec.stem,
        "approved_by": "human",
        "approved_at": STAMP,
    }
    path = rec_dir / f"{spec.stem}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def write_spec(
    root: Path,
    slug: str,
    *,
    status: str = "draft",
    scope: str | None = SCOPE_OK,
    dod_body: str | None = DOD_ONE,
    extra: str = "",
) -> Path:
    lines = [f"# spec {slug}", "", f"- **Статус спецификации:** `{status}`", ""]
    if scope is not None:
        lines += ["```scope", scope, "```", ""]
    if dod_body is not None:
        lines += ["```dod", dod_body, "```", ""]
    if extra:
        lines += [extra, ""]
    path = root / ".slim" / "spec" / f"{slug}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(CLI), *args, "--approvals-dir", str(approvals_dir(root))],
        cwd=root,
        capture_output=True,
        text=True,
    )


def report_of(result: subprocess.CompletedProcess[str]) -> dict:
    return json.loads(result.stdout)


def snapshot(root: Path) -> dict[str, bytes | str]:
    out: dict[str, bytes | str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        out[rel] = "<dir>" if path.is_dir() else path.read_bytes()
    return out


# ---------------------------------------------------------------------------
# Happy path, JSON shape, quiet mode
# ---------------------------------------------------------------------------


def test_clean_project_exit_0(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")

    result = run(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""

    result = run(root, "--json")
    assert result.returncode == 0
    payload = report_of(result)
    assert set(payload) == {"root", "errors", "warnings", "report"}
    assert payload["root"] == str(root.resolve())
    assert payload["errors"] == []
    assert payload["warnings"] == []
    assert set(payload["report"]) == {"contracts", "owners", "heavy_duplicates"}
    assert payload["report"]["contracts"] == ["alpha"]
    assert payload["report"]["owners"] == []
    assert payload["report"]["heavy_duplicates"] == []


def test_quiet_suppresses_only_without_errors(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    quiet = run(root, "--quiet")
    assert quiet.returncode == 0
    assert quiet.stdout == ""

    write_spec(root, "broken", dod_body='{"checks": []}')
    loud = run(root, "--quiet")
    assert loud.returncode == 1
    assert "ERROR:" in loud.stdout


def test_help_exit_0(ws: Path) -> None:
    result = run(ws, "--help")
    assert result.returncode == 0
    assert "spec-preflight" in result.stdout


def test_read_only_snapshot(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    write_spec(root, "beta", scope=None)
    before = snapshot(root)

    for args in ((), ("--json",), ("--spec", "alpha"), ("--all-owners",)):
        run(root, *args)

    assert snapshot(root) == before


# ---------------------------------------------------------------------------
# E2 -- scope mandate: missing/empty is a WARNING, broken form is an ERROR
# ---------------------------------------------------------------------------


def test_missing_scope_is_warning_not_error(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", scope=None)

    result = run(root)
    assert result.returncode == 0, result.stdout
    assert "WARN: .slim/spec/alpha.md: [preflight-scope]" in result.stdout
    assert "ERROR:" not in result.stdout

    payload = report_of(run(root, "--json"))
    assert payload["errors"] == []
    assert [w["check"] for w in payload["warnings"]] == ["preflight-scope"]


def test_empty_scope_is_warning(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", scope='{"allow": [], "deny": []}')
    result = run(root)
    assert result.returncode == 0, result.stdout
    assert "[preflight-scope]" in result.stdout
    assert "ERROR:" not in result.stdout


@pytest.mark.parametrize(
    "scope",
    [
        "{not json",
        '["not", "an", "object"]',
        '{"allow": ["/absolute/**"], "deny": []}',
        '{"allow": ["src/**"], "deny": ["../escape"]}',
        '{"allow": "src/**", "deny": []}',
    ],
)
def test_broken_scope_form_is_error(ws: Path, scope: str) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", scope=scope)

    result = run(root)
    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-scope"]
    assert "invalid scope fence" in payload["errors"][0]["message"]


# ---------------------------------------------------------------------------
# E3 -- dod block shape and the id rule (spec_scope.dod_checks_strict)
# ---------------------------------------------------------------------------


def test_missing_dod_is_error(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=None)
    result = run(root)
    assert result.returncode == 1
    assert "[preflight-dod]" in result.stdout


@pytest.mark.parametrize(
    "dod_body",
    [
        "{broken json",
        '{"checks": {"x": 1}}',
        '{"checks": []}',
        '{"checks": ["not-an-object"]}',
        '{"checks": [{"id": 1, "cmd": "true"}]}',
        '{"checks": [{"id": "", "cmd": "true"}]}',
        '{"checks": [{"id": "x"}]}',
        '{"checks": [{"id": "x", "cmd": 3}]}',
    ],
)
def test_malformed_dod_is_error(ws: Path, dod_body: str) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod_body)

    result = run(root)
    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-dod"]


@pytest.mark.parametrize(
    ("check_id", "ok"),
    [
        ("smoke", True),
        ("a.b", True),  # a dot INSIDE an id is legal (DOD_ID_RE)
        ("a-b_c.d", True),
        (".", False),
        ("..", False),
        ("a/b", False),
        ("a\\b", False),
        ("", False),
    ],
)
def test_id_rule(ws: Path, check_id: str, ok: bool) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod((check_id, "true")))

    result = run(root)
    if ok:
        assert result.returncode == 0, result.stdout + result.stderr
        assert "preflight-dod" not in result.stdout
    else:
        assert result.returncode == 1, result.stdout
        assert "[preflight-dod]" in result.stdout


# ---------------------------------------------------------------------------
# E4 -- duplicate dod ids within and across contracts
# ---------------------------------------------------------------------------


def test_duplicate_id_within_contract(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod(("smoke", "true"), ("smoke", "false")))

    result = run(root)
    assert result.returncode == 1
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-dod-duplicate"]
    assert "2 times" in payload["errors"][0]["message"]


def test_duplicate_id_across_contracts(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod(("shared", "true")))
    write_spec(root, "beta", dod_body=dod(("shared", "false")))

    result = run(root)
    assert result.returncode == 1
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-dod-duplicate"]
    message = payload["errors"][0]["message"]
    assert "alpha.md" in message and "beta.md" in message
    assert "verify/shared.json" in message
    assert "P1-10" in message  # namespaced-migration sunset caveat


# ---------------------------------------------------------------------------
# E1 -- --spec selection, resolution and non-contracts
# ---------------------------------------------------------------------------


def test_spec_filter_isolates_contract(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    write_spec(root, "beta", dod_body='{"checks": []}')

    clean = run(root, "--spec", "alpha")
    assert clean.returncode == 0, clean.stdout
    assert "beta" not in clean.stdout

    targeted = run(root, "--spec", "beta")
    assert targeted.returncode == 1
    assert "[preflight-dod]" in targeted.stdout

    by_path = run(root, "--spec", "beta.md")
    assert by_path.returncode == 1

    by_eq = run(root, "--spec=beta")
    assert by_eq.returncode == 1


def test_spec_miss_exit_2_lists_slugs(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    result = run(root, "--spec", "nope")
    assert result.returncode == 2
    assert "available" in result.stderr and "alpha" in result.stderr


def test_non_contract_selection_is_error(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "ROADMAP", status="roadmap", dod_body=None)
    (root / ".slim" / "spec" / "stray.md").write_text("# no status line\n", encoding="utf-8")

    # Default mode: index/undeclared files are simply not part of C.
    default = run(root)
    assert default.returncode == 0, default.stdout

    for selector in ("ROADMAP", "stray"):
        result = run(root, "--spec", selector)
        assert result.returncode == 1, selector
        assert "[preflight-status]" in result.stdout


# ---------------------------------------------------------------------------
# W1 -- single-writer map
# ---------------------------------------------------------------------------


def test_w1_owner_intersections_only_by_default(ws: Path) -> None:
    root = make_project(ws)
    (root / "src" / "beta").mkdir()
    (root / "src" / "beta" / "only.py").write_text("# beta\n", encoding="utf-8")
    (root / "src" / "alpha_only.py").write_text("# alpha\n", encoding="utf-8")
    git(root, "add", "-A")

    write_spec(root, "alpha", scope='{"allow": ["src/**"], "deny": []}', dod_body=dod(("a1", "true")))
    write_spec(root, "beta", scope='{"allow": ["src/beta/**"], "deny": []}', dod_body=dod(("b1", "true")))

    result = run(root)
    assert result.returncode == 0, result.stdout
    assert "WARN: src/beta/only.py: [preflight-owner]" in result.stdout
    assert "src/common.py: [preflight-owner]" not in result.stdout

    payload = report_of(run(root, "--json"))
    assert payload["report"]["owners"] == [
        {"path": "src/beta/only.py", "contracts": ["alpha", "beta"]}
    ]

    everything = report_of(run(root, "--all-owners", "--json"))
    assert [row["path"] for row in everything["report"]["owners"]] == [
        "src/alpha_only.py",
        "src/beta/only.py",
        "src/common.py",
    ]
    assert everything["report"]["owners"][2]["contracts"] == ["alpha"]
    # --all-owners widens the report only; warnings still flag intersections only
    assert [w["check"] for w in everything["warnings"]] == ["preflight-owner"]


# ---------------------------------------------------------------------------
# W2 -- heavy duplicates across contracts, canon semantics
# ---------------------------------------------------------------------------


def test_w2_heavy_duplicate_across_contracts(ws: Path) -> None:
    root = make_project(ws)
    wrapped = (
        "OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 nice -n 19 taskset -c 0,1 "
        "ionice -c3 python3 -m pytest tests -q"
    )
    bare = "python -m pytest tests -q"
    write_spec(root, "alpha", dod_body=dod(("a-suite", wrapped)))
    write_spec(root, "beta", dod_body=dod(("b-suite", bare)))

    result = run(root)
    assert result.returncode == 0, result.stdout
    assert "[preflight-heavy-duplicate]" in result.stdout

    payload = report_of(run(root, "--json"))
    assert payload["report"]["heavy_duplicates"] == [
        {
            "canon": "python -m pytest tests -q",
            "kind": "pytest",
            "contracts": ["alpha", "beta"],
            "suggested_owner": "alpha",
        }
    ]


def test_w2_omp_1_and_8_are_different_canons(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod(("a-suite", "OMP_NUM_THREADS=1 pytest tests -q")))
    write_spec(root, "beta", dod_body=dod(("b-suite", "OMP_NUM_THREADS=8 pytest tests -q")))

    payload = report_of(run(root, "--json"))
    assert payload["report"]["heavy_duplicates"] == []
    assert "[preflight-heavy-duplicate]" not in run(root).stdout


def test_w2_unknown_env_blocks_grouping(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod(("a-suite", "FOO=1 pytest tests -q")))
    write_spec(root, "beta", dod_body=dod(("b-suite", "pytest tests -q")))

    payload = report_of(run(root, "--json"))
    assert payload["report"]["heavy_duplicates"] == []

    # two *different* unknown prefixes are two different canons, too
    root2 = ws / "proj2"
    (root2 / ".slim" / "spec").mkdir(parents=True)
    write_spec(root2, "alpha", dod_body=dod(("a-suite", "FOO=1 pytest tests -q")))
    write_spec(root2, "beta", dod_body=dod(("b-suite", "BAR=1 pytest tests -q")))
    payload2 = report_of(run(root2, "--json"))
    assert payload2["report"]["heavy_duplicates"] == []


# ---------------------------------------------------------------------------
# W3 -- non-canonical command forms
# ---------------------------------------------------------------------------


def test_w3_runner_wrapper_warns(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", dod_body=dod(("a-suite", "uv run python -m pytest tests -q")))
    result = run(root)
    assert result.returncode == 0, result.stdout
    assert "[preflight-canon]" in result.stdout
    payload = report_of(run(root, "--json"))
    assert [w["check"] for w in payload["warnings"]] == ["preflight-canon"]

    # the bare command is canonical: no warning
    root2 = ws / "proj2"
    (root2 / ".slim" / "spec").mkdir(parents=True)
    write_spec(root2, "alpha", dod_body=dod(("a-suite", "python -m pytest tests -q")))
    assert report_of(run(root2, "--json"))["warnings"] == []


# ---------------------------------------------------------------------------
# Output order, usage errors, snapshot of the read-only contract
# ---------------------------------------------------------------------------


def test_errors_before_warnings_and_sorted(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "b1", dod_body='{"checks": []}')
    write_spec(root, "b2", dod_body="{broken")
    write_spec(root, "c1", scope=None, dod_body=dod(("c1-check", "true")))
    write_spec(root, "c2", scope=None, dod_body=dod(("c2-check", "true")))

    result = run(root)
    assert result.returncode == 1
    lines = result.stdout.splitlines()
    error_positions = [i for i, line in enumerate(lines) if line.startswith("ERROR:")]
    warn_positions = [i for i, line in enumerate(lines) if line.startswith("WARN:")]
    assert error_positions and warn_positions
    assert max(error_positions) < min(warn_positions)

    payload = report_of(run(root, "--json"))
    assert [e["file"] for e in payload["errors"]] == [
        ".slim/spec/b1.md",
        ".slim/spec/b2.md",
    ]
    assert [w["file"] for w in payload["warnings"]] == [
        ".slim/spec/c1.md",
        ".slim/spec/c2.md",
        "src/common.py",  # b1/b2 overlap on src/** -> W1 intersection warning
    ]


def test_usage_errors_exit_2(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")

    assert run(root, "--unknown").returncode == 2
    assert run(root, "--spec").returncode == 2
    missing_value = subprocess.run(
        [sys.executable, str(CLI), "--approvals-dir"], capture_output=True, text=True
    )
    assert missing_value.returncode == 2
    assert "requires a value" in missing_value.stderr
    assert run(root, "a", "b").returncode == 2
    assert run(root, str(ws / "nowhere")).returncode == 2

    sandbox = ws / "sandbox"
    (sandbox / ".git").mkdir(parents=True)
    missing_root = run(sandbox)
    assert missing_root.returncode == 2
    assert "no project root" in missing_root.stderr


# ---------------------------------------------------------------------------
# Approval conflicts against valid approvals (spec §3.6)
# ---------------------------------------------------------------------------


def test_conflict_candidate_allow_vs_existing_deny(ws: Path) -> None:
    root = make_project(ws)
    (root / "config").mkdir()
    (root / "config" / "app.py").write_text("# config\n", encoding="utf-8")
    git(root, "add", "-A")
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": ["config/**"]}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["config/app.py"], "deny": []}',
        dod_body=dod(("new-check", "true")),
    )
    write_record(root, old)

    result = run(root)

    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    shadows = [e for e in payload["errors"] if e["check"] == "preflight-deny-shadow"]
    assert len(shadows) == 1
    assert shadows[0]["file"] == "config/app.py"
    assert ".slim/spec/old.md" in shadows[0]["message"]
    assert "config/**" in shadows[0]["message"]
    assert "spec-retire" in shadows[0]["message"]


def test_conflict_candidate_deny_vs_existing_allow(ws: Path) -> None:
    root = make_project(ws)
    (root / "config").mkdir()
    (root / "config" / "app.py").write_text("# config\n", encoding="utf-8")
    git(root, "add", "-A")
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["config/**"], "deny": []}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["src/**"], "deny": ["config/**"]}',
        dod_body=dod(("new-check", "true")),
    )
    write_record(root, old)

    payload = report_of(run(root, "--json"))

    shadows = [e for e in payload["errors"] if e["check"] == "preflight-deny-shadow"]
    assert len(shadows) == 1
    assert shadows[0]["file"] == "config/app.py"
    assert "new denies" in shadows[0]["message"]
    assert "shadow" in shadows[0]["message"]


def test_conflicts_compare_valid_approvals_only(ws: Path) -> None:
    root = make_project(ws)
    (root / "config").mkdir()
    (root / "config" / "app.py").write_text("# config\n", encoding="utf-8")
    git(root, "add", "-A")
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": ["config/**"]}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["config/app.py"], "deny": []}',
        dod_body=dod(("new-check", "true")),
    )

    # Declared ``approved`` but never recorded: a draft, not a valid approval.
    payload = report_of(run(root, "--json"))
    assert [e for e in payload["errors"] if e["check"] == "preflight-deny-shadow"] == []
    assert run(root).returncode == 0

    # A record for *different* bytes is stale and equally ignored.
    write_record(root, old)
    old.write_text(old.read_text(encoding="utf-8") + "\nstale edit\n", encoding="utf-8")
    payload = report_of(run(root, "--json"))
    assert [e for e in payload["errors"] if e["check"] == "preflight-deny-shadow"] == []
    assert run(root).returncode == 0


def test_shared_writer_dedupes_with_owner_map(ws: Path) -> None:
    root = make_project(ws)
    alpha = write_spec(
        root,
        "alpha",
        status="approved",
        scope='{"allow": ["src/common.py"], "deny": []}',
        dod_body=dod(("a1", "true")),
    )
    beta = write_spec(
        root,
        "beta",
        status="approved",
        scope='{"allow": ["src/common.py"], "deny": []}',
        dod_body=dod(("b1", "true")),
    )
    write_record(root, alpha)
    write_record(root, beta)

    result = run(root)

    assert result.returncode == 0, result.stdout
    payload = report_of(run(root, "--json"))
    rows = [w for w in payload["warnings"] if w["file"] == "src/common.py"]
    assert [row["check"] for row in rows] == ["preflight-owner"]


def test_shared_writer_reported_when_owner_map_is_silent(ws: Path) -> None:
    root = make_project(ws)
    alpha = write_spec(
        root,
        "alpha",
        status="approved",
        scope='{"allow": ["src/common.py"], "deny": []}',
        dod_body=dod(("a1", "true")),
    )
    beta = write_spec(
        root,
        "beta",
        status="approved",
        scope='{"allow": ["src/common.py"], "deny": []}',
        dod_body=dod(("b1", "true")),
    )
    write_record(root, alpha)
    write_record(root, beta)

    payload = report_of(run(root, "--spec", "beta", "--json"))

    assert [w["check"] for w in payload["warnings"]] == ["preflight-shared-writer"]
    assert payload["warnings"][0]["file"] == "src/common.py"
    assert "alpha" in payload["warnings"][0]["message"]
    assert "beta" in payload["warnings"][0]["message"]


def test_conflict_dod_history_is_error(ws: Path) -> None:
    root = make_project(ws)
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": []}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["src/**"], "deny": []}',
        dod_body=dod(("shared", "true")),
    )
    write_record(root, old)
    verify = root / "verify"
    verify.mkdir()
    (verify / "shared.json").write_text(
        json.dumps({"spec": ".slim/spec/old.md"}), encoding="utf-8"
    )

    result = run(root)

    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    history = [e for e in payload["errors"] if e["check"] == "preflight-dod-history"]
    assert len(history) == 1
    assert history[0]["file"] == "verify/shared.json"
    assert ".slim/spec/old.md" in history[0]["message"]
    assert "verify/<id>.json" in history[0]["message"]


def test_invalid_policy_is_warning(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"retention": {"default": "forever"}}\n```\n', encoding="utf-8"
    )

    result = run(root)

    assert result.returncode == 0, result.stdout
    payload = report_of(run(root, "--json"))
    assert [w["check"] for w in payload["warnings"]] == ["preflight-policy"]
    assert payload["warnings"][0]["file"] == "ARCH.md"
    assert "retention.default" in payload["warnings"][0]["message"]


# ---------------------------------------------------------------------------
# gate-integrity-p0: invalid-check / pattern-shadow / no-git (spec §3.5, §3.9)
# ---------------------------------------------------------------------------


def test_unsafe_id_is_one_error(ws: Path) -> None:
    """E3 and the conflict scan share the id rule: one defect, one finding."""
    root = make_project(ws)
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": []}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["src/**"], "deny": []}',
        dod_body=dod(("../escape", "true")),
    )
    write_record(root, old)

    result = run(root)

    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-dod"]
    message = payload["errors"][0]["message"]
    assert "unsafe dod check id" in message
    assert "path separator" in message
    assert payload["errors"][0]["file"] == ".slim/spec/new.md"


def test_pattern_shadow_warning_for_untracked_path(ws: Path) -> None:
    root = make_project(ws)
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": ["src/new/**"]}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["src/new/**"], "deny": []}',
        dod_body=dod(("new-check", "true")),
    )
    write_record(root, old)
    assert not (root / "src" / "new").exists()

    result = run(root)

    assert result.returncode == 0, result.stdout
    payload = report_of(run(root, "--json"))
    assert payload["errors"] == []
    shadows = [w for w in payload["warnings"] if w["check"] == "preflight-pattern-shadow"]
    assert len(shadows) == 1
    assert shadows[0]["file"] == "src/new/**"
    assert "src/new/**" in shadows[0]["message"]
    assert "not proof" in shadows[0]["message"]
    assert ".slim/spec/old.md" in shadows[0]["message"]


def test_pattern_shadow_yields_to_tracked_deny_shadow(ws: Path) -> None:
    root = make_project(ws)
    (root / "src" / "new").mkdir()
    (root / "src" / "new" / "feature.py").write_text("# feature\n", encoding="utf-8")
    git(root, "add", "-A")
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["lib/**"], "deny": ["src/new/**"]}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root,
        "new",
        scope='{"allow": ["src/new/**"], "deny": []}',
        dod_body=dod(("new-check", "true")),
    )
    write_record(root, old)

    result = run(root)

    assert result.returncode == 1, result.stdout
    payload = report_of(run(root, "--json"))
    assert [e["check"] for e in payload["errors"]] == ["preflight-deny-shadow"]
    assert payload["errors"][0]["file"] == "src/new/feature.py"
    assert [w for w in payload["warnings"] if w["check"] == "preflight-pattern-shadow"] == []


def test_conflict_check_unavailable_warning_without_git(ws: Path) -> None:
    root = ws / "nogit"
    (root / ".slim" / "spec").mkdir(parents=True)
    old = write_spec(
        root,
        "old",
        status="approved",
        scope='{"allow": ["src/**"], "deny": []}',
        dod_body=dod(("old-check", "true")),
    )
    write_spec(
        root, "new", scope='{"allow": ["src/**"], "deny": []}', dod_body=dod(("new-check", "true"))
    )
    write_record(root, old)

    result = run(root)

    assert result.returncode == 0, result.stdout
    payload = report_of(run(root, "--json"))
    assert payload["errors"] == []
    unavailable = [w for w in payload["warnings"] if w["check"] == "preflight-conflict-check"]
    assert len(unavailable) == 1  # project-wide: reported once, not per candidate
    assert unavailable[0]["file"] == "."
    assert "git ls-files" in unavailable[0]["message"]


def test_no_git_without_approval_does_not_warn(ws: Path) -> None:
    root = ws / "nogit"
    (root / ".slim" / "spec").mkdir(parents=True)
    write_spec(root, "alpha", scope='{"allow": ["src/**"], "deny": []}')

    payload = report_of(run(root, "--json"))

    assert payload["errors"] == []
    assert payload["warnings"] == []


# ---------------------------------------------------------------------------
# W -- the drafts zone must be gitignored (spec §3.7)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("draft_name", [None, "scratch.md"])
def test_drafts_zone_without_ignore_warns(ws: Path, draft_name: str | None) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    drafts = root / ".slim" / "drafts"
    drafts.mkdir()
    if draft_name is not None:
        (drafts / draft_name).write_text("# draft\n", encoding="utf-8")
    before = snapshot(root)

    result = run(root)

    assert result.returncode == 0, result.stdout  # WARNING, never an ERROR
    assert "WARN: .slim/drafts: [preflight-drafts-ignore]" in result.stdout
    payload = report_of(run(root, "--json"))
    assert payload["errors"] == []
    drafts_warnings = [w for w in payload["warnings"] if w["check"] == "preflight-drafts-ignore"]
    assert len(drafts_warnings) == 1
    assert drafts_warnings[0]["file"] == ".slim/drafts"
    assert "tree dirty" in drafts_warnings[0]["message"]
    assert ".gitignore" in drafts_warnings[0]["message"]

    # Project-level: also present when linting a single contract.
    selected = report_of(run(root, "--spec", "alpha", "--json"))
    assert [w["check"] for w in selected["warnings"]] == ["preflight-drafts-ignore"]

    # The `git check-ignore` probe is read-only: not a byte under the root moved.
    assert snapshot(root) == before


def test_drafts_zone_ignored_is_quiet(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    (root / ".gitignore").write_text(".slim/drafts/\n", encoding="utf-8")
    drafts = root / ".slim" / "drafts"
    drafts.mkdir()
    (drafts / "scratch.md").write_text("# draft\n", encoding="utf-8")

    payload = report_of(run(root, "--json"))

    assert payload["errors"] == []
    assert payload["warnings"] == []
    assert run(root).returncode == 0


def test_drafts_zone_file_glob_ignore_is_quiet(ws: Path) -> None:
    """`.slim/drafts/*` ignores draft files even though the dir itself is not."""
    root = make_project(ws)
    write_spec(root, "alpha")
    (root / ".gitignore").write_text(".slim/drafts/*\n", encoding="utf-8")
    drafts = root / ".slim" / "drafts"
    drafts.mkdir()
    (drafts / "scratch.md").write_text("# draft\n", encoding="utf-8")

    payload = report_of(run(root, "--json"))

    assert payload["warnings"] == []


def test_drafts_zone_without_git_does_not_warn(ws: Path) -> None:
    root = ws / "nogit"
    (root / ".slim" / "spec").mkdir(parents=True)
    write_spec(root, "alpha")
    (root / ".slim" / "drafts").mkdir()

    payload = report_of(run(root, "--json"))

    assert payload["errors"] == []
    assert payload["warnings"] == []  # cannot verify without git: no guess
    assert run(root).returncode == 0


def test_drafts_warning_is_once_per_project(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha", scope=None)
    write_spec(root, "beta", scope=None)
    (root / ".slim" / "drafts").mkdir()
    (root / ".slim" / "drafts" / "scratch.md").write_text("# draft\n", encoding="utf-8")

    payload = report_of(run(root, "--json"))

    checks = [w["check"] for w in payload["warnings"]]
    assert checks.count("preflight-drafts-ignore") == 1  # project-level, not per contract
    assert checks.count("preflight-scope") == 2  # per-contract warnings still repeat


def test_valid_policy_has_no_warning(ws: Path) -> None:
    root = make_project(ws)
    write_spec(root, "alpha")
    (root / "ARCH.md").write_text(
        '```kit-policy\n{"retention": {"default": "standing"}}\n```\n', encoding="utf-8"
    )

    payload = report_of(run(root, "--json"))

    assert payload["warnings"] == []


def test_help_mentions_approvals_dir(ws: Path) -> None:
    result = run(ws, "--help")

    assert result.returncode == 0
    assert "--approvals-dir" in result.stdout
    assert "preflight-deny-shadow" in result.stdout
