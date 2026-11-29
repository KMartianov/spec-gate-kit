"""Unit tests for ``tools/gov/kit_manifest.py`` (contract ``managed-supply-p0``).

Covers the build half of the contract on throwaway kit roots under
``tmp_path``: deterministic source manifest, include/exclude semantics, forced
modes, symlink hashing, ``build --check`` projection, project-owned rejection,
path safety and manifest validation (spec §3.1/§3.2/§4).

Stdlib + pytest only; nothing outside ``tmp_path`` is written.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

CONFIG = Path(__file__).resolve().parents[2]  # config/
sys.path.insert(0, str(CONFIG / "tools" / "gov"))
sys.dont_write_bytecode = True

import kit_manifest as km  # noqa: E402


# ---------------------------------------------------------------------------
# Fixture kit
# ---------------------------------------------------------------------------

KIT_JSON = {
    "schema_version": 1,
    "packs": {
        "core": {
            "source": "config",
            "target": ".",
            "include": ["bin/*", "plugins/*", "tools/gov/**", "templates/**"],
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


def make_kit(base: Path, kit_json: dict | None = None) -> Path:
    """A tiny kit checkout with all three packs, a cache and a symlink."""
    kit = base / "kit"
    (kit / "config" / "bin" / "tests").mkdir(parents=True)
    (kit / "config" / "bin" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "plugins").mkdir(parents=True)
    (kit / "config" / "tools" / "gov" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "skills" / "alpha").mkdir(parents=True)
    (kit / "config" / "agents").mkdir(parents=True)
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
    (kit / "config" / "templates" / "spec.md").write_text("template\n", encoding="utf-8")
    os.symlink("cli", kit / "config" / "bin" / "link")
    # Executable bit deliberately absent in the checkout: the manifest must
    # normalize it to 0755 from the `executable` patterns (755 -> 644 bug).
    os.chmod(kit / "config" / "bin" / "cli", 0o644)
    os.chmod(kit / "config" / "bin" / "tool", 0o644)
    (kit / "kit.json").write_text(
        json.dumps(KIT_JSON if kit_json is None else kit_json, indent=2) + "\n",
        encoding="utf-8",
    )
    return kit


# ---------------------------------------------------------------------------
# 1. Deterministic build
# ---------------------------------------------------------------------------


def test_build_is_deterministic_and_has_no_timestamp(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    first = km.build_source_manifest(kit)
    second = km.build_source_manifest(kit)

    assert km.manifest_json(first) == km.manifest_json(second)
    assert first["kind"] == "source"
    assert first["kit"] == {"name": "spec-gate-kit", "version": "9.9.9"}
    assert first["source"] == {"kind": "release", "version": "9.9.9"}
    assert "installed_at" not in first
    assert "target" not in first
    assert list(first["files"]) == sorted(first["files"])
    assert km.manifest_json(first).endswith("\n")


def test_build_include_exclude_modes_and_symlinks(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    files = manifest["files"]

    assert files["bin/cli"]["type"] == "file"
    assert files["bin/cli"]["mode"] == "0755"  # forced by `executable`
    assert files["bin/tool"]["mode"] == "0755"
    assert files["plugins/gate.ts"]["mode"] == "0644"
    assert "bin/tests/test_cli.py" not in files
    assert "bin/__pycache__/cli.pyc" not in files
    assert "tools/gov/__pycache__/helper.pyc" not in files
    assert "skills/alpha/SKILL.md" in files  # recursive skills pack
    assert "agents/agent.md" in files
    assert "agents/notes.txt" not in files  # include is `*.md`

    link = files["bin/link"]
    assert link["type"] == "symlink"
    assert "mode" not in link
    assert link["sha256"] == km.sha256_hex(b"cli")
    assert manifest["symlinks"]["bin/link"] == {"target": "cli", "pack": "core"}


# ---------------------------------------------------------------------------
# 2. build --check projection
# ---------------------------------------------------------------------------


def test_manifest_differences_and_provenance(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    out = kit / "MANIFEST.json"
    km.write_manifest_file(out, manifest)

    existing = km.load_manifest(out, expect_kind="source")
    assert km.manifest_differences(manifest, existing) == []

    # Provenance moves when the manifest is committed; --check must ignore it.
    moved = json.loads(json.dumps(existing))
    moved["source"]["commit"] = "0" * 40
    moved["source"]["dirty"] = True
    assert km.manifest_differences(manifest, moved) == []

    (kit / "config" / "bin" / "tool").write_text("tool v2\n", encoding="utf-8")
    rebuilt = km.build_source_manifest(kit)
    differences = km.manifest_differences(rebuilt, existing)
    assert "entry differs: bin/tool" in differences

    (kit / "config" / "bin" / "tool").unlink()
    rebuilt = km.build_source_manifest(kit)
    assert "stale entry in MANIFEST.json: bin/tool" in km.manifest_differences(
        rebuilt, existing
    )

    assert km.manifest_differences(manifest, None) == ["MANIFEST.json is missing"]


# ---------------------------------------------------------------------------
# 3. project-owned paths never enter the supply
# ---------------------------------------------------------------------------


def test_build_rejects_project_owned_path(tmp_path: Path) -> None:
    data = json.loads(json.dumps(KIT_JSON))
    data["packs"]["core"]["include"].append("AGENTS.md")
    kit = make_kit(tmp_path, data)
    (kit / "config" / "AGENTS.md").write_text("project-owned\n", encoding="utf-8")

    with pytest.raises(km.KitError, match="project-owned"):
        km.build_source_manifest(kit)


# ---------------------------------------------------------------------------
# 4. Path safety
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rel",
    [
        "",
        "/abs/path",
        "../escape",
        "a/../b",
        "a//b",
        "./a",
        "a\\b",
        ".spec-gate-kit/manifest.json",
        "C:/windows",
    ],
)
def test_is_safe_rel_rejects_unsafe_paths(rel: str) -> None:
    assert km.is_safe_rel(rel) is False


@pytest.mark.parametrize("rel", ["bin/cli", "skills/a/SKILL.md", "plugins/x.ts", "a-b_c.d"])
def test_is_safe_rel_accepts_normal_paths(rel: str) -> None:
    assert km.is_safe_rel(rel) is True


def test_path_problem_detects_symlink_ancestor(tmp_path: Path) -> None:
    target = tmp_path / "target"
    (target / "real").mkdir(parents=True)
    os.symlink("real", target / "bin")

    problem = km.path_problem(target, "bin/cli")
    assert problem is not None
    assert "symlink ancestor" in problem
    assert km.path_problem(target, "real/cli") is None


# ---------------------------------------------------------------------------
# 5. Manifest validation
# ---------------------------------------------------------------------------


def test_manifest_validation_refuses_unknown_schema(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["schema_version"] = 2
    with pytest.raises(km.ManifestError, match="schema_version"):
        km.validate_manifest(manifest)


def test_manifest_validation_refuses_unsafe_path(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["files"]["../escape"] = manifest["files"]["bin/tool"]
    with pytest.raises(km.ManifestError, match="unsafe target path"):
        km.validate_manifest(manifest)


def test_manifest_validation_requires_symlink_map(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["symlinks"].pop("bin/link")
    with pytest.raises(km.ManifestError, match="no symlinks entry"):
        km.validate_manifest(manifest)


def test_manifest_validation_rejects_source_with_target(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["target"] = {"path": "/tmp/x", "layout": "opencode"}
    with pytest.raises(km.ManifestError, match="must not contain target"):
        km.validate_manifest(manifest)


# ---------------------------------------------------------------------------
# 6. Source drift (a stale MANIFEST.json must not be silently applied)
# ---------------------------------------------------------------------------


def test_source_drift_detects_changed_bytes(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    assert km.source_drift(manifest, kit, ["core", "skills", "agents"]) == []

    (kit / "config" / "plugins" / "gate.ts").write_text("changed\n", encoding="utf-8")
    problems = km.source_drift(manifest, kit, ["core"])
    assert any("plugins/gate.ts" in problem for problem in problems)

    # A pack outside the selection is not checked.
    assert km.source_drift(manifest, kit, ["skills"]) == []
