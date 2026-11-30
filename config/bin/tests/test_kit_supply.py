"""Supply/recovery tests for ``kit.py`` (contract ``managed-supply-fix-p0`` §4).

Complements ``test_kit_install.py``: the installed-baseline half (schema v2,
selection, packaging) lives there; this module covers the truthfulness and
recovery paths of spec §3.3/§3.5/§3.6:

1. adopt selection is evidence-based (a pack is detected only by a matching
   fresh-source file, an unrelated empty ``skills/`` never detects, an empty
   target requires an explicit ``--select``);
2. an unknown installed pack is an explicit error whose exact recovery is
   ``adopt --select <known>``; the heal records the old files as local
   overrides and deletes nothing;
3. ``--manage`` restores an override (identical) or reclassifies it as a
   conflict (differing); ``--replace`` overwrites, ``--backup`` is opt-in, and
   the owning pack must be in the effective selection;
4. the plan is printed before any write and ``--json`` emits exactly one
   ``{plan, result}`` object;
5. state directory / ``target.path`` / ``kit.name`` are checked (and ``adopt``
   rebinds the target);
6. file -> directory restructures are refused explicitly;
7. completeness and the canonical receipt have negative controls;
8. ``.spec-gate-kit/.gitignore`` self-ignores the local state.

The CLI is driven as a subprocess against throwaway kits under ``tmp_path``;
stdlib + pytest only, nothing outside ``tmp_path`` is written.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

CONFIG = Path(__file__).resolve().parents[2]  # config/
KIT_CLI = CONFIG / "tools" / "gov" / "kit.py"
sys.path.insert(0, str(CONFIG / "tools" / "gov"))
sys.dont_write_bytecode = True

import kit_manifest as km  # noqa: E402

ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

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
            "target": "oh-my-opencode-slim",
            "include": ["*.md"],
            "exclude": [],
        },
    },
    "executable": ["bin/*"],
    "project_owned": [
        "AGENTS.md",
        "README.md",
        "VERSION",
        ".slim/**",
        ".gitignore",
        ".github/**",
        "docs/**",
        "verify/**",
    ],
}


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def make_kit(base: Path) -> Path:
    """A tiny kit checkout: three packs, one symlink, one nested library."""
    kit = base / "kit"
    (kit / "config" / "bin" / "tests").mkdir(parents=True)
    (kit / "config" / "bin" / "lib").mkdir(parents=True)
    (kit / "config" / "plugins").mkdir(parents=True)
    (kit / "config" / "tools" / "gov").mkdir(parents=True)
    (kit / "config" / "skills" / "alpha").mkdir(parents=True)
    (kit / "config" / "agents").mkdir(parents=True)
    (kit / "config" / "templates").mkdir(parents=True)

    (kit / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    (kit / "config" / "bin" / "cli").write_text("#!/bin/sh\necho cli\n", encoding="utf-8")
    (kit / "config" / "bin" / "tool").write_text("tool\n", encoding="utf-8")
    (kit / "config" / "bin" / "lib" / "helper.py").write_text("LIB = 1\n", encoding="utf-8")
    (kit / "config" / "bin" / "tests" / "test_cli.py").write_text("test\n", encoding="utf-8")
    (kit / "config" / "plugins" / "gate.ts").write_text(
        "export const gate = 1;\n", encoding="utf-8"
    )
    (kit / "config" / "tools" / "gov" / "helper.py").write_text("HELPER = 1\n", encoding="utf-8")
    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text("alpha\n", encoding="utf-8")
    (kit / "config" / "agents" / "agent.md").write_text("agent\n", encoding="utf-8")
    (kit / "config" / "templates" / "spec.md").write_text("template\n", encoding="utf-8")
    os.symlink("cli", kit / "config" / "bin" / "link")
    os.chmod(kit / "config" / "bin" / "cli", 0o644)
    os.chmod(kit / "config" / "bin" / "tool", 0o644)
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


def build(kit: Path) -> Path:
    result = run_kit("build", "--root", str(kit), cwd=kit)
    assert result.returncode == 0, result.stderr
    return kit / km.MANIFEST_NAME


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


def install(kit: Path, target: Path, *extra: str) -> dict:
    result = apply(kit, target, *extra)
    assert result.returncode == 0, result.stdout + result.stderr
    return manifest(target)


def without_state(target: Path, copy: Path) -> Path:
    """Copy an installed tree and drop its local state (no installed manifest)."""
    shutil.copytree(target, copy, symlinks=True)
    shutil.rmtree(copy / km.STATE_DIR)
    return copy


# ---------------------------------------------------------------------------
# 1. adopt: evidence-based selection
# ---------------------------------------------------------------------------


def test_adopt_core_only_copy_stays_core_only(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    copy = without_state(target, tmp_path / "copy")
    adopted = adopt(kit, copy)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    installed = manifest(copy)
    assert installed["selection"] == ["core"]
    assert not (copy / "skills").exists()
    assert not (copy / "oh-my-opencode-slim").exists()
    assert verify(copy).returncode == 0


def test_adopt_detects_a_pack_by_one_matching_file(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core,skills")

    copy = without_state(target, tmp_path / "copy")
    adopted = adopt(kit, copy)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    installed = manifest(copy)
    assert installed["selection"] == ["core", "skills"]
    assert "skills/alpha/SKILL.md" in installed["files"]

    # The agents pack was never installed: no evidence, no invention.
    assert not (copy / "oh-my-opencode-slim").exists()


def test_unrelated_empty_skills_directory_is_not_detection(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    copy = without_state(target, tmp_path / "copy")
    (copy / "skills").mkdir()  # empty, unrelated directory
    adopted = adopt(kit, copy)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    assert manifest(copy)["selection"] == ["core"]
    assert list((copy / "skills").iterdir()) == []


def test_adopt_detects_the_agents_pack_by_its_target_prefix(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core,agents")

    copy = without_state(target, tmp_path / "copy")
    adopted = adopt(kit, copy)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    installed = manifest(copy)
    assert installed["selection"] == ["agents", "core"]  # sorted pack names
    assert "oh-my-opencode-slim/agent.md" in installed["files"]


def test_adopt_without_evidence_requires_an_explicit_selection(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    target.mkdir()

    refused = adopt(kit, target)
    assert refused.returncode == 2
    assert "--select" in refused.stderr
    assert not (target / km.INSTALLED_MANIFEST_REL).exists()

    explicit = adopt(kit, target, "--select", "core")
    assert explicit.returncode == 0, explicit.stdout + explicit.stderr
    assert manifest(target)["selection"] == ["core"]
    assert not (target / "skills").exists()


# ---------------------------------------------------------------------------
# 2. unknown installed pack: explicit error, explicit heal
# ---------------------------------------------------------------------------


def test_unknown_installed_pack_is_an_error_then_healed_by_adopt(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core,skills")

    legacy = target / "bin" / "legacy"
    legacy.write_text("legacy tool\n", encoding="utf-8")
    doc = manifest(target)
    doc["files"]["bin/legacy"] = {
        "sha256": km.sha256_file(legacy),
        "type": "file",
        "mode": "0755",
        "pack": "legacy",
        "source": "config/bin/legacy",
    }
    doc["selection"] = sorted(set(doc["selection"]) | {"legacy"})
    km.write_manifest_file(target / km.INSTALLED_MANIFEST_REL, doc)

    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "legacy" in refused.stderr
    assert "adopt --select core,skills" in refused.stderr
    assert apply(kit, target).returncode == 2

    healed = adopt(kit, target, "--select", "core,skills")
    assert healed.returncode == 0, healed.stdout + healed.stderr
    assert "legacy" in healed.stderr  # the drop is announced, not silent
    assert legacy.read_text(encoding="utf-8") == "legacy tool\n"  # nothing deleted

    installed = manifest(target)
    assert installed["selection"] == ["core", "skills"]
    assert "bin/legacy" in installed["local_overrides"]
    assert "bin/legacy" not in installed["files"]
    assert verify(target).returncode == 0


def test_unknown_pack_in_select_is_refused(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    refused = apply(kit, target, "--select", "legacy")
    assert refused.returncode == 2
    assert "unknown pack(s) in --select" in refused.stderr


# ---------------------------------------------------------------------------
# 3. --manage / --replace / --backup
# ---------------------------------------------------------------------------


def test_manage_restores_an_identical_override(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    kept = apply(kit, target, "--keep-local", "bin/cli")
    assert kept.returncode == 0, kept.stdout + kept.stderr
    assert manifest(target)["local_overrides"] == ["bin/cli"]

    planned = plan(kit, target, "--manage", "bin/cli")
    assert planned.returncode == 1, planned.stdout
    assert "managed again" in planned.stdout

    managed = apply(kit, target, "--manage", "bin/cli")
    assert managed.returncode == 0, managed.stdout + managed.stderr
    installed = manifest(target)
    assert "bin/cli" in installed["files"]
    assert installed["local_overrides"] == []
    assert verify(target).returncode == 0


def test_manage_differing_override_conflicts_then_replace_wins(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")
    assert apply(kit, target, "--keep-local", "bin/cli").returncode == 0

    local = "#!/bin/sh\necho LOCAL\n"
    (target / "bin" / "cli").write_text(local, encoding="utf-8")

    planned = plan(kit, target, "--manage", "bin/cli")
    assert planned.returncode == 2
    assert "conflict-unmanaged" in planned.stdout

    replaced = apply(kit, target, "--manage", "bin/cli", "--replace", "bin/cli")
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == (
        (kit / "config" / "bin" / "cli").read_text(encoding="utf-8")
    )
    assert not (target / "bin" / "cli.bak").exists()  # --backup is opt-in
    installed = manifest(target)
    assert "bin/cli" in installed["files"]
    assert installed["local_overrides"] == []


def test_manage_replace_backup_is_written_only_with_backup(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")
    assert apply(kit, target, "--keep-local", "bin/cli").returncode == 0

    local = "#!/bin/sh\necho BACKED-UP\n"
    (target / "bin" / "cli").write_text(local, encoding="utf-8")
    replaced = apply(
        kit, target, "--manage", "bin/cli", "--replace", "bin/cli", "--backup"
    )
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert (target / "bin" / "cli.bak").read_text(encoding="utf-8") == local


def test_replace_alone_drops_a_local_override(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")
    assert apply(kit, target, "--keep-local", "bin/cli").returncode == 0
    (target / "bin" / "cli").write_text("local\n", encoding="utf-8")

    replaced = apply(kit, target, "--replace", "bin/cli")
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert (target / "bin" / "cli").read_text(encoding="utf-8") == (
        (kit / "config" / "bin" / "cli").read_text(encoding="utf-8")
    )
    assert manifest(target)["local_overrides"] == []


def test_replace_on_an_identical_override_needs_no_conflict(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")
    assert apply(kit, target, "--keep-local", "bin/cli").returncode == 0

    # The bytes already match the kit: --replace still means "drop the
    # override and keep the kit payload", so it must not demand a conflict.
    replaced = apply(kit, target, "--replace", "bin/cli")
    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
    assert "bin/cli" in manifest(target)["files"]
    assert manifest(target)["local_overrides"] == []
    assert verify(target).returncode == 0


def test_manage_requires_a_recorded_override(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    refused = plan(kit, target, "--manage", "bin/cli")
    assert refused.returncode == 2
    assert "not a local override" in refused.stderr

    contradictory = plan(
        kit, target, "--manage", "bin/cli", "--keep-local", "bin/cli"
    )
    assert contradictory.returncode == 2
    assert "same path" in contradictory.stderr


def test_manage_requires_the_owning_pack_in_the_selection(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core,skills")
    assert (
        apply(kit, target, "--keep-local", "skills/alpha/SKILL.md").returncode == 0
    )

    refused = plan(kit, target, "--manage", "skills/alpha/SKILL.md", "--select", "core")
    assert refused.returncode == 2
    assert "not in the effective selection" in refused.stderr
    assert "skills" in refused.stderr


# ---------------------------------------------------------------------------
# 4. plan before write; --json is one {plan, result} object
# ---------------------------------------------------------------------------


def test_apply_prints_the_plan_before_writing(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"

    applied = apply(kit, target)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    lines = applied.stdout.splitlines()
    header = next(
        index
        for index, line in enumerate(lines)
        if line.startswith("spec-gate-kit apply ->")
    )
    result = next(
        index for index, line in enumerate(lines) if line.startswith("apply: ")
    )
    assert header < result
    assert any(line.strip().startswith("add") for line in lines[header:result])
    assert any(line.startswith("manifest written:") for line in lines[result:])


def test_apply_json_is_exactly_one_plan_result_object(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"

    applied = apply(kit, target, "--json")
    assert applied.returncode == 0, applied.stderr
    payload = json.loads(applied.stdout)  # one document, not two
    assert set(payload) == {"plan", "result"}
    assert payload["result"]["exit_code"] == 0
    assert "bin/cli" in payload["result"]["written"]
    assert payload["result"]["manifest_written"] is True
    states = {item["state"] for item in payload["plan"]["plan"]}
    assert "add" in states

    (target / "bin" / "cli").write_text("local\n", encoding="utf-8")
    blocked = apply(kit, target, "--json")
    assert blocked.returncode == 2
    payload = json.loads(blocked.stdout)
    assert set(payload) == {"plan", "result"}
    assert payload["result"]["exit_code"] == 2
    assert payload["result"]["manifest_written"] is False
    assert payload["result"]["failures"]


# ---------------------------------------------------------------------------
# 5. state directory, target.path, kit.name
# ---------------------------------------------------------------------------


def test_state_directory_must_be_a_real_directory(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    state = target / km.STATE_DIR
    state.rename(target / "state-real")
    os.symlink("state-real", state)

    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "symlink" in refused.stderr
    assert verify(target).returncode == 2

    state.unlink()
    state.write_text("not a directory\n", encoding="utf-8")
    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "not a directory" in refused.stderr


def test_target_path_mismatch_exit_2_and_adopt_rebinds(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    moved = tmp_path / "moved"
    shutil.copytree(target, moved, symlinks=True)

    planned = plan(kit, moved)
    assert planned.returncode == 2
    assert "target.path mismatch" in planned.stderr
    assert verify(moved).returncode == 2

    adopted = adopt(kit, moved)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    assert manifest(moved)["target"]["path"] == str(moved.resolve())
    assert verify(moved).returncode == 0


def test_kit_name_mismatch_is_hard_but_verify_ignores_it(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    doc = manifest(target)
    doc["kit"]["name"] = "renamed-kit"
    km.write_manifest_file(target / km.INSTALLED_MANIFEST_REL, doc)

    refused = plan(kit, target)
    assert refused.returncode == 2
    assert "kit.name mismatch" in refused.stderr
    assert apply(kit, target).returncode == 2

    # verify is target <-> installed evidence only: no kit.json identity check.
    assert verify(target).returncode == 0


# ---------------------------------------------------------------------------
# 6. file -> directory is refused explicitly
# ---------------------------------------------------------------------------


def test_file_to_directory_restructure_is_refused(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    (target / "bin" / "tool").unlink()
    (target / "bin" / "tool").mkdir()

    planned = plan(kit, target)
    assert planned.returncode == 2
    assert "restructuring unsupported in 0.6.0" in planned.stdout
    refused = apply(kit, target)
    assert refused.returncode == 2
    assert (target / "bin" / "tool").is_dir()


# ---------------------------------------------------------------------------
# 7. completeness / receipt negatives
# ---------------------------------------------------------------------------


def test_completeness_and_receipt_have_negative_controls(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core,skills")

    source = km.build_source_manifest(kit)
    installed = km.load_installed(target)
    assert installed is not None
    assert installed["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert installed["source_manifest_sha256"] == km.source_manifest_digest(source)
    assert km.completeness_problems(source, installed, ["core", "skills"]) == []

    # Dropping one selected entry must be detected, not silently "clean".
    dropped = json.loads(json.dumps(installed))
    del dropped["files"]["skills/alpha/SKILL.md"]
    problems = km.completeness_problems(source, dropped, ["core", "skills"])
    assert any("skills/alpha/SKILL.md" in problem for problem in problems)

    # The receipt is a digest of the payload: a new source byte changes it.
    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text(
        "alpha v2\n", encoding="utf-8"
    )
    fresh = km.build_source_manifest(kit)
    assert km.source_manifest_digest(fresh) != installed["source_manifest_sha256"]


def test_plan_warns_on_a_stale_installed_receipt(tmp_path: Path) -> None:
    """§3.2: a stale receipt is a warning (stderr), never a blocked plan."""
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    # Upgrade the source and rebuild: MANIFEST.json is current, the installed
    # receipt is one payload behind.
    (kit / "config" / "bin" / "tool").write_text("tool v2\n", encoding="utf-8")
    build(kit)

    planned = plan(kit, target)
    assert planned.returncode == 1, planned.stdout  # upgrade planned, not blocked
    assert "upgrade" in planned.stdout
    assert "installed receipt differs" in planned.stderr
    assert "apply will update it" in planned.stderr
    assert "installed receipt differs" not in planned.stdout

    applied = apply(kit, target)
    assert applied.returncode == 0, applied.stdout + applied.stderr
    assert manifest(target)["source_manifest_sha256"] == km.source_manifest_digest(
        km.build_source_manifest(kit)
    )

    clean = plan(kit, target)
    assert clean.returncode == 0, clean.stdout
    assert "installed receipt differs" not in clean.stderr

    # `adopt` is the explicit rebind path: it never warns about the receipt.
    (kit / "config" / "bin" / "tool").write_text("tool v3\n", encoding="utf-8")
    build(kit)
    adopted = adopt(kit, target)
    assert adopted.returncode == 0, adopted.stdout + adopted.stderr
    assert "installed receipt differs" not in adopted.stderr


def test_v1_installed_manifest_has_no_receipt_warning(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    legacy = manifest(target)
    legacy["schema_version"] = km.LEGACY_MANIFEST_SCHEMA_VERSION
    legacy.pop("source_manifest_sha256", None)
    (target / km.INSTALLED_MANIFEST_REL).write_text(
        json.dumps(legacy, indent=2) + "\n", encoding="utf-8"
    )

    planned = plan(kit, target)
    assert planned.returncode == 0, planned.stdout
    assert "installed receipt differs" not in planned.stderr


# ---------------------------------------------------------------------------
# 8. state self-ignore
# ---------------------------------------------------------------------------


def test_state_gitignore_self_ignores_the_local_state(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    install(kit, target, "--select", "core")

    ignore = target / km.STATE_DIR / ".gitignore"
    assert ignore.is_file()
    assert ignore.read_text(encoding="utf-8") == "*\n"
    assert stat.S_IMODE(os.lstat(ignore).st_mode) == 0o644


def test_filtered_apply_is_explicit_and_converges(tmp_path: Path) -> None:
    """A one-shot filter is not a partial receipt; default apply converges."""
    kit = make_kit(tmp_path)
    build(kit)
    target = tmp_path / "target"
    installed = install(kit, target, "--select", "core,skills")
    assert installed["selection"] == ["core", "skills"]

    source_skill = kit / "config" / "skills" / "alpha" / "SKILL.md"
    target_skill = target / "skills" / "alpha" / "SKILL.md"
    old = target_skill.read_text(encoding="utf-8")
    source_skill.write_text("alpha v2\n", encoding="utf-8")
    build(kit)

    filtered = apply(kit, target, "--select", "core")
    assert filtered.returncode == 0, filtered.stdout + filtered.stderr
    assert "--select omits installed pack(s): skills" in filtered.stderr
    assert "one-shot filter" in filtered.stderr
    assert target_skill.read_text(encoding="utf-8") == old

    current = manifest(target)
    assert current["selection"] == ["core", "skills"]
    fresh = km.load_manifest(kit / km.MANIFEST_NAME, expect_kind="source")
    assert current["source_manifest_sha256"] == km.source_manifest_digest(fresh)

    converged = apply(kit, target)
    assert converged.returncode == 0, converged.stdout + converged.stderr
    assert target_skill.read_text(encoding="utf-8") == "alpha v2\n"
    assert manifest(target)["source_manifest_sha256"] == km.source_manifest_digest(fresh)
