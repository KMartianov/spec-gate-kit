"""Integration tests for ``kit.py`` (contract ``managed-supply-p0``, §4).

The CLI is driven as a subprocess against throwaway kit checkouts and targets
under ``tmp_path`` (the pattern of ``test_spec_approve.py``).  Nothing outside
``tmp_path`` is written: no real HOME, no approvals, no network.

Invariants covered (numbered as in the contract):

1. build is deterministic and ``--check`` catches divergence;
2. empty target -> add -> apply -> verify clean -> repeated apply clean;
3. local edit -> conflict-local, apply refuses;
4. upgrade replaces an unmodified installed file;
5. ``--keep-local`` records a local override and later updates ignore it;
6. ``--replace`` + ``--backup`` replace and keep a ``.bak``;
7. a missing managed file is restored;
8. file/dir/symlink mismatch is blocked;
9. ``../``, absolute paths and a symlink ancestor are blocked;
10. broken/unknown manifest is refused; ``adopt`` is explicit;
11. no manifest + existing files -> adopt/conflict-unmanaged, nothing overwritten;
12. remove-candidate is kept by default, ``--prune`` moves it to trash, modified is never deleted;
13. mode-drift (755 -> 644) is fixed;
14. an injected ``os.replace`` failure leaves no new manifest and reports partial;
15. ``--manifest`` is an assertion against a fresh build, not a second source;
16. an unselected pack is not installed;
17. the default selection is the installed manifest's selection (optional packs
    update without ``--select``); ``--select`` is a one-shot filter;
18. ``verify`` refuses a source manifest (exit 2), even a byte-identical copy;
19. ``--layout user`` is the default, ``--layout project`` requires
    ``<repo>/.opencode`` and installs there;
20. the ``install.sh`` frontend: project layout writes ``AGENTS.md`` to the
    parent, ``--init-agents`` never overwrites, ``--select`` warnings are
    accurate for repeated flags, and a filtered ``--strict`` plan does not call
    an installed-but-unselected pack's files ``extra`` on a shared root.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2]  # config/
REPO_ROOT = CONFIG.parent  # the kit checkout (install.sh lives here)
KIT_CLI = CONFIG / "tools" / "gov" / "kit.py"
GOV_DIR = CONFIG / "tools" / "gov"
INSTALL_SH = REPO_ROOT / "install.sh"
sys.path.insert(0, str(GOV_DIR))
sys.dont_write_bytecode = True

import kit_manifest as km  # noqa: E402

ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

AGENTS_SNIPPET = "# AGENTS.md — test snippet\n"

needs_installer = pytest.mark.skipif(
    not INSTALL_SH.is_file(), reason="install.sh is not part of this checkout"
)

KIT_JSON = {
    "schema_version": 1,
    "name": "spec-gate-kit",
    "packs": {
        "core": {
            "source": "config",
            "target": ".",
            "include": ["bin/**", "plugins/*", "tools/gov/**", "templates/**"],
            "exclude": [
                "bin/tests/**",
                "**/__pycache__/**",
                "**/*.pyc",
                "**/.pytest_cache/**",
            ],
        },
        "skills": {
            "source": "config/skills",
            "target": "skills",
            "include": ["**"],
            "exclude": ["**/__pycache__/**", "**/*.pyc"],
        },
        "agents": {
            "source": "config/agents",
            "target": "agents",
            "include": ["*.md"],
            "exclude": [],
        },
        # Same target root as `agents`: shared roots are where a filtered
        # --strict plan used to misreport an unselected pack's files as extras.
        "agents-custom": {
            "source": "config/agents-custom",
            "target": "agents",
            "include": ["*.md"],
            "exclude": [],
        },
    },
    "executable": ["bin/*"],
    "project_owned": [
        "AGENTS.md",
        "README.md",
        "VERSION",
        "docs/**",
        ".slim/spec/**",
        "verify/**",
    ],
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def make_kit(base: Path) -> Path:
    """A tiny kit checkout: three packs, a cache file and a symlink."""
    kit = base / "kit"
    (kit / "config" / "bin" / "tests").mkdir(parents=True)
    (kit / "config" / "bin" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "plugins").mkdir(parents=True)
    (kit / "config" / "tools" / "gov" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "skills" / "alpha").mkdir(parents=True)
    (kit / "config" / "agents").mkdir(parents=True)
    (kit / "config" / "agents-custom").mkdir(parents=True)
    (kit / "config" / "templates").mkdir(parents=True)

    (kit / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    (kit / "config" / "bin" / "cli").write_text("#!/bin/sh\necho cli\n", encoding="utf-8")
    (kit / "config" / "bin" / "tool").write_text("tool\n", encoding="utf-8")
    (kit / "config" / "bin" / "tests" / "test_cli.py").write_text("test\n", encoding="utf-8")
    (kit / "config" / "bin" / "__pycache__" / "cli.pyc").write_bytes(b"cache")
    (kit / "config" / "plugins" / "gate.ts").write_text("export const gate = 1;\n", encoding="utf-8")
    (kit / "config" / "tools" / "gov" / "helper.py").write_text("HELPER = 1\n", encoding="utf-8")
    (kit / "config" / "tools" / "gov" / "__pycache__" / "helper.pyc").write_bytes(b"cache")
    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text("alpha\n", encoding="utf-8")
    (kit / "config" / "agents" / "agent.md").write_text("agent\n", encoding="utf-8")
    (kit / "config" / "agents" / "notes.txt").write_text("not included\n", encoding="utf-8")
    (kit / "config" / "agents-custom" / "custom.md").write_text("custom\n", encoding="utf-8")
    (kit / "config" / "templates" / "spec.md").write_text("template\n", encoding="utf-8")
    (kit / "config" / "templates" / "AGENTS.snippet.md").write_text(
        AGENTS_SNIPPET, encoding="utf-8"
    )
    os.symlink("cli", kit / "config" / "bin" / "link")
    os.chmod(kit / "config" / "bin" / "cli", 0o644)
    os.chmod(kit / "config" / "bin" / "tool", 0o644)
    # The installer frontend resolves kit.py and the AGENTS snippet from its
    # own root, so a synthetic kit must carry both to be exercised by it.
    if INSTALL_SH.is_file():
        shutil.copy2(INSTALL_SH, kit / "install.sh")
        for name in ("kit.py", "kit_manifest.py"):
            shutil.copy2(GOV_DIR / name, kit / "config" / "tools" / "gov" / name)
        # kit_manifest imports spec_scope from <tree>/bin on sys.path.
        shutil.copy2(CONFIG / "bin" / "spec_scope.py", kit / "config" / "bin" / "spec_scope.py")
    (kit / "kit.json").write_text(json.dumps(KIT_JSON, indent=2) + "\n", encoding="utf-8")
    return kit


def run_kit(*args: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(KIT_CLI), *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env=ENV,
    )


def run_install(kit: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Drive the real ``install.sh`` copied into the synthetic kit checkout."""
    return subprocess.run(
        ["bash", str(kit / "install.sh"), *args],
        cwd=str(kit),
        capture_output=True,
        text=True,
        env=ENV,
    )


def build(kit: Path) -> Path:
    result = run_kit("build", "--root", str(kit), cwd=kit)
    assert result.returncode == 0, result.stderr
    return kit / "MANIFEST.json"


def plan(kit: Path, target: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_kit(
        "plan", "--target", str(target), "--source-root", str(kit), *extra, cwd=kit
    )


def apply(kit: Path, target: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_kit(
        "apply", "--target", str(target), "--source-root", str(kit), *extra, cwd=kit
    )


def adopt(kit: Path, target: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_kit(
        "adopt", "--target", str(target), "--source-root", str(kit), *extra, cwd=kit
    )


def verify(target: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run_kit("verify", "--target", str(target), *extra, cwd=target.parent)


def manifest(target: Path) -> dict:
    return json.loads((target / km.INSTALLED_MANIFEST_REL).read_text(encoding="utf-8"))


def mode_of(path: Path) -> int:
    return stat.S_IMODE(os.lstat(path).st_mode)


def installed_copy(kit: Path, base: Path) -> tuple[Path, Path]:
    """Apply ``core`` once; return (target, kit)."""
    target = base / "target"
    result = apply(kit, target, "--select", "core")
    assert result.returncode == 0, result.stdout + result.stderr
    return target, kit


# ---------------------------------------------------------------------------
# 1. build determinism and --check
# ---------------------------------------------------------------------------


def test_build_is_deterministic_and_check_catches_drift(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    first = (kit / "MANIFEST.json").read_bytes()

    build(kit)
    assert (kit / "MANIFEST.json").read_bytes() == first

    check = run_kit("build", "--check", "--root", str(kit), cwd=kit)
    assert check.returncode == 0, check.stdout

    (kit / "config" / "bin" / "tool").write_text("tool v2\n", encoding="utf-8")
    check = run_kit("build", "--check", "--root", str(kit), cwd=kit)
    assert check.returncode == 1
    assert "bin/tool" in check.stdout
    build(kit)
    assert run_kit("build", "--check", "--root", str(kit), cwd=kit).returncode == 0


# ---------------------------------------------------------------------------
# 2. empty target: add -> apply -> verify -> repeated apply is clean
# ---------------------------------------------------------------------------


def test_empty_target_is_added_and_verify_is_clean(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"  # does not exist yet

    planned = plan(kit, target)
    assert planned.returncode == 1
    assert "add" in planned.stdout
    assert "bin/cli" in planned.stdout
    assert not target.exists()  # plan never writes

    applied = apply(kit, target)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert (target / "bin" / "cli").is_file()
    assert mode_of(target / "bin" / "cli") == 0o755  # forced by `executable`
    assert (target / "plugins" / "gate.ts").read_text(encoding="utf-8") == (
        "export const gate = 1;\n"
    )
    assert (target / "bin" / "link").is_symlink()
    assert os.readlink(target / "bin" / "link") == "cli"
    assert not (target / "skills").exists()  # default selection is core only

    verified = verify(target)
    assert verified.returncode == 0, verified.stdout

    clean = plan(kit, target)
    assert clean.returncode == 0, clean.stdout
    again = apply(kit, target)
    assert again.returncode == 0
    assert "already clean" in again.stdout
    installed = manifest(target)
    assert installed["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert installed["kind"] == "installed"
    assert installed["selection"] == ["core"]
    assert "source_manifest_sha256" in installed
    assert "source" not in installed  # payload-only: no v1 provenance block


# ---------------------------------------------------------------------------
# 3 + 6. local edit conflict; --replace + --backup
# ---------------------------------------------------------------------------


def test_local_edit_is_a_conflict_and_replace_backs_up(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    local = "#!/bin/sh\necho LOCAL\n"
    (target / "bin" / "cli").write_text(local, encoding="utf-8")

    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "conflict-local" in planned.stdout

    refused = apply(kit, target)
    assert refused.returncode == 2
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == local

    # --replace must name an actual conflict; a typo is a hard error.
    typo = apply(kit, target, "--replace", "plugins/gate.ts")
    assert typo.returncode == 2
    assert "not in conflict" in typo.stderr

    replaced = apply(kit, target, "--replace", "bin/cli", "--backup")
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == (
        (kit / "config" / "bin" / "cli").read_text(encoding="utf-8")
    )
    assert (target / "bin" / "cli.bak").read_text(encoding="utf-8") == local
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 4. upgrade
# ---------------------------------------------------------------------------


def test_upgrade_replaces_an_unmodified_installed_file(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (kit / "config" / "bin" / "tool").write_text("tool v2\n", encoding="utf-8")
    build(kit)

    planned = plan(kit, target)
    assert planned.returncode == 1
    assert "upgrade" in planned.stdout

    applied = apply(kit, target)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert (target / "bin" / "tool").read_text(encoding="utf-8") == "tool v2\n"
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 5. --keep-local
# ---------------------------------------------------------------------------


def test_keep_local_records_override_and_survives_updates(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    local = "#!/bin/sh\necho MINE\n"
    (target / "bin" / "cli").write_text(local, encoding="utf-8")
    assert plan(kit, target).returncode == 2

    kept = apply(kit, target, "--keep-local", "bin/cli")
    assert kept.returncode == 0, kept.stdout + kept.stderr
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == local

    installed = manifest(target)
    assert installed["local_overrides"] == ["bin/cli"]
    assert "bin/cli" not in installed["files"]

    (kit / "config" / "bin" / "cli").write_text("#!/bin/sh\necho v2\n", encoding="utf-8")
    build(kit)

    planned = plan(kit, target)
    assert planned.returncode == 0, planned.stdout
    assert "local-override" in planned.stdout

    applied = apply(kit, target)
    assert applied.returncode == 0
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == local
    assert manifest(target)["local_overrides"] == ["bin/cli"]


# ---------------------------------------------------------------------------
# 7. restore
# ---------------------------------------------------------------------------


def test_missing_managed_file_is_restored(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (target / "bin" / "tool").unlink()
    planned = plan(kit, target)
    assert planned.returncode == 1
    assert "restore" in planned.stdout

    applied = apply(kit, target)
    assert applied.returncode == 0
    assert (target / "bin" / "tool").read_text(encoding="utf-8") == "tool\n"
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 8. file/dir/symlink mismatch
# ---------------------------------------------------------------------------


def test_type_mismatch_is_blocked(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (target / "bin" / "tool").unlink()
    (target / "bin" / "tool").mkdir()
    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "type-mismatch" in planned.stdout
    assert apply(kit, target).returncode == 2
    assert (target / "bin" / "tool").is_dir()

    (target / "bin" / "tool").rmdir()
    (target / "bin" / "cli").unlink()
    os.symlink("tool", target / "bin" / "cli")
    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "type-mismatch" in planned.stdout
    assert apply(kit, target).returncode == 2


# ---------------------------------------------------------------------------
# 9. unsafe paths / symlink ancestor / broken manifest path
# ---------------------------------------------------------------------------


def test_symlink_ancestor_and_absolute_manifest_path_are_blocked(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (target / "realbin").mkdir()
    for name in os.listdir(target / "bin"):
        os.rename(target / "bin" / name, target / "realbin" / name)
    (target / "bin").rmdir()
    os.symlink("realbin", target / "bin")

    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "symlink ancestor" in planned.stdout
    assert apply(kit, target).returncode == 2

    # A hand-edited manifest with an absolute path must be refused outright.
    corrupt = json.loads((target / km.INSTALLED_MANIFEST_REL).read_text(encoding="utf-8"))
    corrupt["files"]["/etc/passwd"] = {
        "sha256": "0" * 64,
        "type": "file",
        "mode": "0644",
        "pack": "core",
        "source": "config/bin/tool",
    }
    (target / km.INSTALLED_MANIFEST_REL).write_text(
        json.dumps(corrupt), encoding="utf-8"
    )
    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "unsafe target path" in refused.stderr


# ---------------------------------------------------------------------------
# 10. broken manifest / explicit adopt
# ---------------------------------------------------------------------------


def test_broken_manifest_is_refused_until_adopt(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (target / km.INSTALLED_MANIFEST_REL).write_text(
        '{"schema_version": 99, "kind": "installed"}', encoding="utf-8"
    )
    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "schema_version" in refused.stderr
    assert verify(target).returncode == 2

    migrated = adopt(kit, target)
    assert migrated.returncode == 0, migrated.stdout + migrated.stderr
    assert "warning" in migrated.stderr  # the unusable baseline was reported
    assert manifest(target)["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert manifest(target)["selection"] == ["core"]
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 11. adopt without a manifest: nothing is overwritten silently
# ---------------------------------------------------------------------------


def test_adopt_existing_copy_without_manifest(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    original, _ = installed_copy(kit, tmp_path)

    copy = tmp_path / "copy"
    shutil.copytree(original, copy, symlinks=True)
    shutil.rmtree(copy / km.STATE_DIR)
    # Only one file loses its mode: the pack is still evidence-detected through
    # bin/cli (matching bytes and mode), and the drifted mode is fixed on adopt.
    os.chmod(copy / "bin" / "tool", 0o644)

    planned = plan(kit, copy)
    assert planned.returncode == 2
    assert "conflict-unmanaged" in planned.stdout
    assert apply(kit, copy).returncode == 2
    assert (copy / "bin" / "tool").read_text(encoding="utf-8") == "tool\n"

    local = "#!/bin/sh\necho ADOPTED-LOCAL\n"
    (copy / "bin" / "cli").write_text(local, encoding="utf-8")
    adopted = adopt(kit, copy, "--keep-local", "bin/cli")
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    assert (copy / "bin" / "cli").read_text(encoding="utf-8") == local  # untouched
    assert mode_of(copy / "bin" / "tool") == 0o755  # identical bytes: mode fixed
    installed = manifest(copy)
    assert installed["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert installed["selection"] == ["core"]  # no optional pack is added on adopt
    assert installed["local_overrides"] == ["bin/cli"]
    assert "bin/cli" not in installed["files"]

    # A later local divergence is a normal conflict; --replace resolves it.
    (copy / "bin" / "tool").write_text("local tool\n", encoding="utf-8")
    assert adopt(kit, copy, "--keep-local", "bin/cli").returncode == 2
    assert (copy / "bin" / "tool").read_text(encoding="utf-8") == "local tool\n"
    replaced = adopt(kit, copy, "--keep-local", "bin/cli", "--replace", "bin/tool")
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert (copy / "bin" / "tool").read_text(encoding="utf-8") == "tool\n"
    assert verify(copy).returncode == 0


# ---------------------------------------------------------------------------
# 12. remove-candidate: keep by default, --prune moves to trash, never delete modified
# ---------------------------------------------------------------------------


def test_remove_candidate_is_kept_by_default_and_pruned_to_trash(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (kit / "config" / "bin" / "tool").unlink()
    build(kit)

    planned = plan(kit, target)
    assert planned.returncode == 0
    assert "remove-candidate" in planned.stdout
    assert (target / "bin" / "tool").is_file()
    # A kept remove-candidate is still managed, not an `extra` for --strict.
    assert plan(kit, target, "--strict").returncode == 0

    # Default "keep": the file and its managed record both stay, so a later
    # --prune can still act; apply alone writes nothing.
    kept = apply(kit, target)
    assert kept.returncode == 0
    assert "bin/tool" in manifest(target)["files"]
    assert (target / "bin" / "tool").is_file()

    pruned = apply(kit, target, "--prune")
    assert pruned.returncode == 0, pruned.stdout + pruned.stderr
    assert not (target / "bin" / "tool").exists()
    trash = sorted((target / km.STATE_DIR / "trash").rglob("bin/tool"))
    assert trash, "the pruned file must be moved to trash, not deleted"
    assert trash[0].read_text(encoding="utf-8") == "tool\n"
    assert verify(target).returncode == 0


def test_remove_modified_is_blocked(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    (target / "bin" / "tool").write_text("local change\n", encoding="utf-8")
    (kit / "config" / "bin" / "tool").unlink()
    build(kit)

    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "remove-modified" in planned.stdout
    assert apply(kit, target, "--prune").returncode == 2
    assert (target / "bin" / "tool").read_text(encoding="utf-8") == "local change\n"


# ---------------------------------------------------------------------------
# 13. mode-drift
# ---------------------------------------------------------------------------


def test_mode_drift_is_fixed(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    os.chmod(target / "bin" / "tool", 0o644)
    planned = plan(kit, target)
    assert planned.returncode == 1
    assert "mode-drift" in planned.stdout

    applied = apply(kit, target)
    assert applied.returncode == 0
    assert mode_of(target / "bin" / "tool") == 0o755
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 14. injected os.replace failure: partial report, no new manifest
# ---------------------------------------------------------------------------


def test_apply_failure_writes_no_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    kit = make_kit(tmp_path)
    source = km.build_source_manifest(kit)
    target = tmp_path / "injtarget"
    classified = km.build_plan(
        source,
        None,
        target,
        selection=["core"],
        known_packs={"core", "skills", "agents"},
        project_owned=KIT_JSON["project_owned"],
    )

    real_replace = km.os.replace
    calls = {"count": 0}

    def flaky_replace(src, dst, *args, **kwargs):  # type: ignore[no-untyped-def]
        # The state self-ignore is written first; count only payload writes so
        # the injection still fails the second *file* replace.
        if Path(dst).name != ".gitignore":
            calls["count"] += 1
            if calls["count"] == 2:
                raise OSError("injected os.replace failure")
        return real_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr(km.os, "replace", flaky_replace)
    result = km.apply_plan(classified, kit)
    monkeypatch.undo()

    assert result.exit_code == 3
    assert result.manifest_written is False
    assert not (target / km.INSTALLED_MANIFEST_REL).exists()
    assert len(result.written) == 1  # the first write completed, then the abort
    assert result.failures
    assert not [
        path for path in target.rglob("*") if ".kit-tmp-" in path.name
    ], "temporary files must be cleaned up after a failed replace"


# ---------------------------------------------------------------------------
# 15. --manifest is an assertion against a fresh build, not a second source
# ---------------------------------------------------------------------------


def test_manifest_assertion_mismatch_is_refused(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    source = json.loads((kit / "MANIFEST.json").read_text(encoding="utf-8"))
    source["files"]["AGENTS.md"] = dict(source["files"]["bin/tool"])
    source["files"]["AGENTS.md"]["source"] = "config/bin/tool"
    bad_manifest = tmp_path / "bad-manifest.json"
    bad_manifest.write_text(json.dumps(source), encoding="utf-8")

    planned = run_kit(
        "plan",
        "--target",
        str(target),
        "--source-root",
        str(kit),
        "--manifest",
        str(bad_manifest),
        cwd=kit,
    )
    assert planned.returncode == 2
    assert "fresh build" in planned.stderr
    assert "AGENTS.md" in planned.stderr
    assert "project-owned" not in planned.stdout


# ---------------------------------------------------------------------------
# extra: informational unless --strict
# ---------------------------------------------------------------------------


def test_extra_is_informational_unless_strict(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    rogue = target / "bin" / "rogue"
    rogue.write_text("rogue\n", encoding="utf-8")

    relaxed = plan(kit, target)
    assert relaxed.returncode == 0, relaxed.stdout
    assert "extra" in relaxed.stdout
    assert rogue.is_file()

    strict = plan(kit, target, "--strict")
    assert strict.returncode == 2
    assert "extra" in strict.stdout
    assert apply(kit, target, "--strict").returncode == 2
    assert rogue.is_file()


# ---------------------------------------------------------------------------
# 16. selection
# ---------------------------------------------------------------------------


def test_selection_controls_which_packs_install(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"

    core_only = apply(kit, target, "--select", "core")
    assert core_only.returncode == 0, core_only.stdout + core_only.stderr
    assert not (target / "skills").exists()
    assert not (target / "agents").exists()
    assert manifest(target)["selection"] == ["core"]

    unknown = apply(kit, target, "--select", "nope")
    assert unknown.returncode == 2
    assert "unknown pack" in unknown.stderr

    with_skills = apply(kit, target, "--select", "core,skills")
    assert with_skills.returncode == 0, with_skills.stdout + with_skills.stderr
    assert (target / "skills" / "alpha" / "SKILL.md").is_file()
    assert not (target / "agents").exists()
    assert manifest(target)["selection"] == ["core", "skills"]

    # --select is a one-shot filter: it warns and must not narrow the record.
    narrowed = plan(kit, target, "--select", "core")
    assert narrowed.returncode == 0, narrowed.stdout
    assert "one-shot" in narrowed.stderr
    assert manifest(target)["selection"] == ["core", "skills"]

    # After a kit update the default selection is the installed one: a plain
    # apply (no --select) must update the optional pack (MS-01).
    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text(
        "alpha v2\n", encoding="utf-8"
    )
    build(kit)
    planned = plan(kit, target)
    assert planned.returncode == 1, planned.stdout
    assert "upgrade" in planned.stdout
    applied = apply(kit, target)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert (target / "skills" / "alpha" / "SKILL.md").read_text(encoding="utf-8") == (
        "alpha v2\n"
    )
    assert manifest(target)["selection"] == ["core", "skills"]


def test_one_shot_filter_does_not_update_but_the_default_later_does(
    tmp_path: Path,
) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    first = apply(kit, target, "--select", "core,skills")
    assert first.returncode == 0, first.stdout + first.stderr

    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text(
        "alpha v2\n", encoding="utf-8"
    )
    build(kit)

    # An explicit filter that omits skills must not touch it, and must warn.
    filtered = apply(kit, target, "--select", "core")
    assert filtered.returncode == 0, filtered.stdout + filtered.stderr
    assert "one-shot" in filtered.stderr
    assert (target / "skills" / "alpha" / "SKILL.md").read_text(encoding="utf-8") == "alpha\n"
    assert manifest(target)["selection"] == ["core", "skills"]

    # The very next default run (no --select) updates the stale optional pack.
    plain = apply(kit, target)
    assert plain.returncode == 0, plain.stdout + plain.stderr
    assert (target / "skills" / "alpha" / "SKILL.md").read_text(encoding="utf-8") == (
        "alpha v2\n"
    )


def test_verify_rejects_a_source_manifest(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target, _ = installed_copy(kit, tmp_path)

    # Byte-identical payload copy of the *source* manifest in a tree without an
    # installed manifest: verify must refuse it instead of reporting clean.
    copy = tmp_path / "copy"
    shutil.copytree(target, copy, symlinks=True)
    shutil.rmtree(copy / km.STATE_DIR)
    source_bytes = (kit / "MANIFEST.json").read_bytes()
    (copy / "MANIFEST.json").write_bytes(source_bytes)

    refused = verify(copy, "--manifest", str(copy / "MANIFEST.json"))
    assert refused.returncode == 2, refused.stdout
    assert "expected 'installed'" in refused.stderr
    assert (copy / "MANIFEST.json").read_bytes() == source_bytes

    # No installed manifest and no --manifest: a clean error, not a crash.
    missing = verify(copy)
    assert missing.returncode == 2
    assert "manifest not found" in missing.stderr


def test_cli_has_no_from_source_flag(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    # --from-source was removed in 0.6.0: argparse must reject it (exit 2).
    removed = run_kit(
        "plan", "--target", str(target), "--source-root", str(kit), "--from-source",
        cwd=kit,
    )
    assert removed.returncode == 2
    assert "unrecognized arguments" in removed.stderr


# ---------------------------------------------------------------------------
# CLI surface: --json, --help, target == source
# ---------------------------------------------------------------------------


def test_plan_json_shape(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"

    result = plan(kit, target, "--json")
    assert result.returncode == 1
    payload = json.loads(result.stdout)
    assert set(payload) == {"plan", "summary", "target", "manifest_kind"}
    assert payload["manifest_kind"] == "installed"
    assert payload["summary"]["selection"] == ["core"]
    states = {item["state"] for item in payload["plan"]}
    assert "add" in states
    assert all(
        set(item) == {"path", "state", "action", "pack", "reason", "blocked"}
        for item in payload["plan"]
    )


def test_help_and_target_relation(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)

    helped = run_kit("--help", cwd=kit)
    assert helped.returncode == 0
    assert "build" in helped.stdout and "plan" in helped.stdout

    inside = run_kit(
        "plan",
        "--target",
        str(kit / "inside"),
        "--source-root",
        str(kit),
        cwd=kit,
    )
    assert inside.returncode == 2
    assert "inside the kit source directory" in inside.stderr

    same = run_kit(
        "plan", "--target", str(kit), "--source-root", str(kit), cwd=kit
    )
    assert same.returncode == 2
    assert "equals the kit source directory" in same.stderr


# ---------------------------------------------------------------------------
# 19. layout: user (default) and project
# ---------------------------------------------------------------------------


def test_layout_user_is_the_default_and_unknown_is_rejected(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "user-config"  # does not exist yet

    default = plan(kit, target)
    explicit = plan(kit, target, "--layout", "user")
    assert default.returncode == 1, default.stdout
    assert explicit.returncode == 1, explicit.stdout
    assert "add" in default.stdout
    assert "add" in explicit.stdout
    assert "bin/cli" in explicit.stdout
    assert not target.exists()  # both are read-only

    bogus = plan(kit, target, "--layout", "floating")
    assert bogus.returncode == 2
    assert "invalid choice" in bogus.stderr
    assert "floating" in bogus.stderr


def test_layout_project_requires_a_dot_opencode_target(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    repo = tmp_path / "repo"  # basename is not `.opencode`

    refused = plan(kit, repo, "--layout", "project")
    assert refused.returncode == 2
    assert "--layout project requires --target <repo>/.opencode" in refused.stderr
    assert not repo.exists()

    refused_apply = apply(kit, repo, "--layout", "project")
    assert refused_apply.returncode == 2
    assert "--layout project requires" in refused_apply.stderr
    assert not repo.exists()


def test_layout_project_installs_into_dot_opencode(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    repo = tmp_path / "repo"
    target = repo / ".opencode"

    applied = apply(kit, target, "--layout", "project", "--select", "core")
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert (target / "bin" / "cli").is_file()
    assert not (repo / "bin").exists()  # nothing leaks to the repo root
    assert not (repo / "AGENTS.md").exists()  # --init-agents owns that file
    assert manifest(target)["target"]["path"] == str(target.resolve())
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 20. install.sh frontend: layout, --init-agents, --select warnings
# ---------------------------------------------------------------------------


@needs_installer
def test_install_sh_user_layout_init_agents(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "opencode-config"

    result = run_install(
        kit,
        "--target",
        str(target),
        "--apply",
        "--layout",
        "user",
        "--select",
        "core",
        "--init-agents",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (target / "AGENTS.md").read_text(encoding="utf-8") == AGENTS_SNIPPET
    assert "created" in result.stderr
    assert manifest(target)["target"]["path"] == str(target.resolve())


@needs_installer
def test_install_sh_project_layout_writes_agents_to_the_parent(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    repo = tmp_path / "repo"
    target = repo / ".opencode"

    result = run_install(
        kit,
        "--target",
        str(target),
        "--apply",
        "--layout",
        "project",
        "--select",
        "core",
        "--init-agents",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert (repo / "AGENTS.md").read_text(encoding="utf-8") == AGENTS_SNIPPET
    assert not (target / "AGENTS.md").exists()  # project AGENTS.md is one level up
    assert (target / "bin" / "cli").is_file()
    installed = json.loads(
        (target / km.INSTALLED_MANIFEST_REL).read_text(encoding="utf-8")
    )
    assert installed["target"]["path"] == str(target.resolve())


@needs_installer
def test_install_sh_project_layout_rejects_other_target_names(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "repo" / "opencode"  # not `.opencode`

    refused = run_install(
        kit, "--target", str(target), "--apply", "--layout", "project"
    )
    assert refused.returncode == 2
    assert "--layout project requires --target <repo>/.opencode" in refused.stderr
    assert not target.exists()

    bad_layout = run_install(
        kit, "--target", str(tmp_path / "x"), "--apply", "--layout", "floating"
    )
    assert bad_layout.returncode == 2
    assert "--layout must be user or project" in bad_layout.stderr


@needs_installer
@pytest.mark.parametrize("layout", ["user", "project"])
def test_install_sh_init_agents_never_overwrites(tmp_path: Path, layout: str) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    if layout == "project":
        target = tmp_path / "repo" / ".opencode"
        agents_md = target.parent / "AGENTS.md"
    else:
        target = tmp_path / "opencode-config"
        agents_md = target / "AGENTS.md"
    agents_md.parent.mkdir(parents=True, exist_ok=True)
    custom = "# custom AGENTS.md — must survive\n"
    agents_md.write_text(custom, encoding="utf-8")

    result = run_install(
        kit,
        "--target",
        str(target),
        "--apply",
        "--layout",
        layout,
        "--select",
        "core",
        "--init-agents",
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "exists; not overwriting" in result.stderr
    assert agents_md.read_text(encoding="utf-8") == custom
    if layout == "project":
        # The existing file is the repo-level one; no copy appears in .opencode.
        assert not (target / "AGENTS.md").exists()


@needs_installer
def test_install_sh_init_agents_requires_apply(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "opencode-config"

    refused = run_install(kit, "--target", str(target), "--init-agents")
    assert refused.returncode == 2
    assert "--init-agents requires --apply" in refused.stderr
    assert not target.exists()


@needs_installer
def test_install_sh_warns_on_select_warnings_and_combines_repeated_flags(
    tmp_path: Path,
) -> None:
    kit = make_kit(tmp_path)
    build(kit)

    # `agents` without `skills`: the informational dependency warning.
    agents_only = run_install(
        kit,
        "--target",
        str(tmp_path / "c1"),
        "--apply",
        "--select",
        "core,agents",
    )
    assert agents_only.returncode == 0, agents_only.stdout + agents_only.stderr
    assert "agents requires the skills pack" in agents_only.stderr
    assert (tmp_path / "c1" / "agents" / "agent.md").is_file()

    # Repeated --select flags are combined into one effective selection and
    # satisfy the skills dependency, so the warning disappears.
    repeated = run_install(
        kit,
        "--target",
        str(tmp_path / "c2"),
        "--apply",
        "--select",
        "core",
        "--select",
        "skills",
        "--select",
        "agents",
    )
    assert repeated.returncode == 0, repeated.stdout + repeated.stderr
    assert "requires the skills pack" not in repeated.stderr
    assert manifest(tmp_path / "c2")["selection"] == ["agents", "core", "skills"]

    # `agents-custom` shares the root but is not `agents`: its own warning is
    # printed, and it must NOT trigger the agents-requires-skills warning.
    custom = run_install(
        kit,
        "--target",
        str(tmp_path / "c3"),
        "--apply",
        "--select",
        "core,agents-custom",
    )
    assert custom.returncode == 0, custom.stdout + custom.stderr
    assert "agents-custom appends are inert" in custom.stderr
    assert "requires the skills pack" not in custom.stderr

    # kit.py strips whitespace around commas; the warning must agree with the
    # effective selection instead of silently missing `agents`.
    spaced = run_install(
        kit,
        "--target",
        str(tmp_path / "c4"),
        "--apply",
        "--select",
        "core, agents",
    )
    assert spaced.returncode == 0, spaced.stdout + spaced.stderr
    assert "agents requires the skills pack" in spaced.stderr
    assert manifest(tmp_path / "c4")["selection"] == ["agents", "core"]


@needs_installer
def test_install_sh_select_is_a_one_shot_filter(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "opencode-config"

    first = run_install(
        kit, "--target", str(target), "--apply", "--select", "core,skills"
    )
    assert first.returncode == 0, first.stdout + first.stderr
    assert manifest(target)["selection"] == ["core", "skills"]

    narrowed = run_install(kit, "--target", str(target), "--apply", "--select", "core")
    assert narrowed.returncode == 0, narrowed.stdout + narrowed.stderr
    assert "one-shot" in narrowed.stderr
    assert manifest(target)["selection"] == ["core", "skills"]  # not narrowed
    assert (target / "skills" / "alpha" / "SKILL.md").is_file()


@needs_installer
def test_install_sh_project_layout_points_the_missing_agents_warning_up(
    tmp_path: Path,
) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    repo = tmp_path / "repo"
    target = repo / ".opencode"

    result = run_install(
        kit, "--target", str(target), "--apply", "--layout", "project", "--select", "core"
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"{repo}/AGENTS.md is missing" in result.stderr
    assert f"{target}/AGENTS.md" not in result.stderr


def test_strict_filtered_selection_does_not_flag_installed_packs(tmp_path: Path) -> None:
    """A one-shot --select must not turn an unselected pack's files into extras."""
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"

    installed = apply(kit, target, "--select", "core,agents,agents-custom")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    assert (target / "agents" / "agent.md").is_file()
    assert (target / "agents" / "custom.md").is_file()
    assert manifest(target)["selection"] == ["agents", "agents-custom", "core"]

    # `agents` and `agents-custom` share the `agents/` root. Filtering the
    # selection to `agents` leaves `agents/custom.md` installed but unselected;
    # it is still managed by the kit and must not be an `extra`.
    filtered = plan(kit, target, "--select", "core,agents", "--strict")
    assert filtered.returncode == 0, filtered.stdout + filtered.stderr
    assert "one-shot" in filtered.stderr
    assert "agents/custom.md" not in filtered.stdout
    assert "extra" not in filtered.stdout

    # Genuinely unknown files under that same shared root are still extras.
    (target / "agents" / "rogue.md").write_text("rogue\n", encoding="utf-8")
    strict = plan(kit, target, "--select", "core,agents", "--strict")
    assert strict.returncode == 2
    assert "extra" in strict.stdout
    assert "agents/rogue.md" in strict.stdout
    assert apply(kit, target, "--select", "core,agents", "--strict").returncode == 2
    assert (target / "agents" / "rogue.md").is_file()
