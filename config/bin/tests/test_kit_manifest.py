"""Unit tests for ``tools/gov/kit_manifest.py`` (contract ``managed-supply-fix-p0``).

Covers the manifest core of spec §3.1/§3.2/§3.4/§3.5 on throwaway kit roots
under ``tmp_path``: deterministic payload-only schema v2, ``kit.json.name`` as
the single identity, include zero-match refusal, recursive ``bin/**``, forced
modes, symlinks, v1 legacy read rules, the canonical source receipt, fresh-build
equality, completeness, identity/state helpers and the installed-manifest shape.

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
    },
    "executable": ["bin/*"],
    "project_owned": [
        "AGENTS.md",
        "README.md",
        "VERSION",
        "docs/**",
        ".slim/**",
        ".gitignore",
        ".github/**",
        "verify/**",
    ],
}


def deepcopy(doc: dict) -> dict:
    return json.loads(json.dumps(doc))


def make_kit(base: Path, kit_json: dict | None = None) -> Path:
    """A tiny kit checkout with all three packs, a cache, a nested lib and a symlink."""
    kit = base / "kit"
    (kit / "config" / "bin" / "tests").mkdir(parents=True)
    (kit / "config" / "bin" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "bin" / "lib").mkdir(parents=True)
    (kit / "config" / "plugins").mkdir(parents=True)
    (kit / "config" / "tools" / "gov" / "__pycache__").mkdir(parents=True)
    (kit / "config" / "skills" / "alpha").mkdir(parents=True)
    (kit / "config" / "agents").mkdir(parents=True)
    (kit / "config" / "templates").mkdir(parents=True)

    (kit / "VERSION").write_text("9.9.9\n", encoding="utf-8")
    (kit / "config" / "bin" / "cli").write_text("#!/bin/sh\necho cli\n", encoding="utf-8")
    (kit / "config" / "bin" / "tool").write_text("tool\n", encoding="utf-8")
    (kit / "config" / "bin" / "lib" / "helper.py").write_text("LIB = 1\n", encoding="utf-8")
    (kit / "config" / "bin" / "tests" / "test_cli.py").write_text("test\n", encoding="utf-8")
    (kit / "config" / "bin" / "__pycache__" / "cli.pyc").write_bytes(b"cache")
    (kit / "config" / "plugins" / "gate.ts").write_text(
        "export const gate = 1;\n", encoding="utf-8"
    )
    (kit / "config" / "tools" / "gov" / "helper.py").write_text("HELPER = 1\n", encoding="utf-8")
    (kit / "config" / "tools" / "gov" / "__pycache__" / "helper.pyc").write_bytes(b"cache")
    (kit / "config" / "skills" / "alpha" / "SKILL.md").write_text("alpha\n", encoding="utf-8")
    (kit / "config" / "agents" / "agent.md").write_text("agent\n", encoding="utf-8")
    (kit / "config" / "agents" / "notes.txt").write_text("not included\n", encoding="utf-8")
    (kit / "config" / "templates" / "spec.md").write_text("template\n", encoding="utf-8")
    (kit / "config" / "templates" / "extra.md").write_text("extra\n", encoding="utf-8")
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


def install_core(kit: Path, target: Path) -> tuple[dict, dict]:
    """Build, plan and apply ``core``; return (source manifest, installed manifest)."""
    source = km.build_source_manifest(kit)
    plan = km.build_plan(
        source,
        None,
        target,
        selection=["core"],
        known_packs=set(KIT_JSON["packs"]),
        project_owned=KIT_JSON["project_owned"],
    )
    result = km.apply_plan(plan, kit)
    assert result.exit_code == 0, result.failures
    installed = km.load_installed(target)
    assert installed is not None
    return source, installed


def legacy_v1_source(manifest: dict) -> dict:
    """The pre-0.6.0 source shape: schema 1 plus provenance and a note."""
    doc = deepcopy(manifest)
    doc["schema_version"] = 1
    doc["source"] = {"kind": "checkout", "commit": None, "dirty": True}
    doc["manifest_note"] = "hashes confirm bytes, not authenticity"
    return doc


def legacy_v1_installed(manifest: dict) -> dict:
    """The pre-0.6.0 installed shape: schema 1, provenance and target.layout."""
    doc = deepcopy(manifest)
    doc["schema_version"] = 1
    doc["source"] = {"kind": "release", "version": doc["kit"]["version"]}
    doc["target"]["layout"] = "opencode"
    return doc


# ---------------------------------------------------------------------------
# 1. Deterministic, payload-only schema v2
# ---------------------------------------------------------------------------


def test_schema_constants_are_distinct() -> None:
    assert km.KIT_JSON_SCHEMA_VERSION == 1  # kit.json stays schema 1
    assert km.MANIFEST_SCHEMA_VERSION == 2  # manifests use their own version
    assert km.LEGACY_MANIFEST_SCHEMA_VERSION == 1


def test_repository_kit_json_matches_the_contract() -> None:
    repo = CONFIG.parent  # project root next to config/
    kit = km.load_kit_json(repo)

    assert kit["name"] == "spec-gate-kit"
    assert kit["schema_version"] == km.KIT_JSON_SCHEMA_VERSION
    assert "bin/**" in kit["packs"]["core"]["include"]
    assert "bin/*" not in kit["packs"]["core"]["include"]
    assert kit["executable"] == ["bin/*"]  # nested bin/lib/** stays 0644

    owned = set(kit["project_owned"])
    assert {".slim/**", ".gitignore", ".github/**"} <= owned
    assert ".slim/spec/**" not in owned
    assert ".slim/drafts/**" not in owned
    assert ".spec-gate-kit/**" not in owned  # safety check rejects it
    # Existing project-owned entries are retained.
    assert {"AGENTS.md", "README.md", "VERSION", "verify/**", "docs/**"} <= owned


def test_build_is_deterministic_payload_only(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    first = km.build_source_manifest(kit)
    second = km.build_source_manifest(kit)

    assert km.manifest_json(first) == km.manifest_json(second)
    assert set(first) == {"schema_version", "kind", "kit", "files", "symlinks"}
    assert first["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert first["kind"] == "source"
    assert first["kit"] == {"name": "spec-gate-kit", "version": "9.9.9"}
    assert "target" not in first
    assert "installed_at" not in first
    assert "selection" not in first
    assert "local_overrides" not in first
    assert "source_manifest_sha256" not in first
    # no provenance, no note, no layout: the payload is the receipt input
    assert "source" not in first
    assert "manifest_note" not in first
    assert "_provenance" not in first
    text = km.manifest_json(first)
    assert '"layout"' not in text
    assert '"_provenance"' not in text
    assert list(first["files"]) == sorted(first["files"])
    assert list(first["symlinks"]) == sorted(first["symlinks"])
    assert text.endswith("\n")
    assert km.validate_manifest(first, expect_kind="source") is first


def test_kit_name_comes_from_kit_json(tmp_path: Path) -> None:
    data = deepcopy(KIT_JSON)
    data["name"] = "another-kit"
    kit = make_kit(tmp_path, data)

    assert km.load_kit_json(kit)["name"] == "another-kit"
    assert km.build_source_manifest(kit)["kit"]["name"] == "another-kit"


@pytest.mark.parametrize(
    "name",
    [pytest.param(None, id="missing"), "", "   ", "bad name", "a/b", "a\\b"],
)
def test_kit_name_must_be_valid(tmp_path: Path, name: str | None) -> None:
    data = deepcopy(KIT_JSON)
    if name is None:
        del data["name"]
    else:
        data["name"] = name
    kit = make_kit(tmp_path, data)

    with pytest.raises(km.KitError, match="name"):
        km.load_kit_json(kit)


# ---------------------------------------------------------------------------
# 2. Include/exclude, modes, symlinks and recursive `bin/**`
# ---------------------------------------------------------------------------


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


def test_bin_globstar_recurses(tmp_path: Path) -> None:
    kit = make_kit(tmp_path / "recursive")
    files = km.build_source_manifest(kit)["files"]
    assert "bin/lib/helper.py" in files  # `bin/**` descends
    assert files["bin/lib/helper.py"]["mode"] == "0644"  # `bin/*` is not executable
    assert files["bin/lib/helper.py"]["pack"] == "core"

    flat = deepcopy(KIT_JSON)
    flat["packs"]["core"]["include"][0] = "bin/*"  # the old, non-recursive form
    flat_kit = make_kit(tmp_path / "flat", flat)
    flat_files = km.build_source_manifest(flat_kit)["files"]
    assert "bin/cli" in flat_files
    assert "bin/lib/helper.py" not in flat_files


def test_include_zero_match_is_an_error(tmp_path: Path) -> None:
    data = deepcopy(KIT_JSON)
    data["packs"]["core"]["include"].append("missing/**")
    kit = make_kit(tmp_path, data)

    with pytest.raises(km.KitError, match="include pattern matched no files") as excinfo:
        km.build_source_manifest(kit)
    assert "missing/**" in str(excinfo.value)
    assert "core" in str(excinfo.value)


def test_include_zero_match_after_excludes_is_an_error(tmp_path: Path) -> None:
    data = deepcopy(KIT_JSON)
    data["packs"]["core"]["include"] = ["bin/**", "bin/tool"]
    data["packs"]["core"]["exclude"] = ["bin/tool"]
    kit = make_kit(tmp_path, data)

    with pytest.raises(km.KitError, match="include pattern matched no files") as excinfo:
        km.build_source_manifest(kit)
    assert "bin/tool" in str(excinfo.value)


@pytest.mark.parametrize("rel", ["AGENTS.md", ".gitignore", ".github/workflows/ci.yml"])
def test_build_rejects_project_owned_path(tmp_path: Path, rel: str) -> None:
    data = deepcopy(KIT_JSON)
    data["packs"]["core"]["include"].append(rel)
    kit = make_kit(tmp_path, data)
    path = kit / "config" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("project-owned\n", encoding="utf-8")

    with pytest.raises(km.KitError, match="project-owned"):
        km.build_source_manifest(kit)


def test_build_rejects_project_owned_slim_tree(tmp_path: Path) -> None:
    data = deepcopy(KIT_JSON)
    data["packs"]["core"]["include"].append(".slim/**")
    kit = make_kit(tmp_path, data)
    (kit / "config" / ".slim" / "notes").mkdir(parents=True)
    (kit / "config" / ".slim" / "notes" / "x.md").write_text("x\n", encoding="utf-8")

    with pytest.raises(km.KitError, match="project-owned"):
        km.build_source_manifest(kit)


# ---------------------------------------------------------------------------
# 3. Path safety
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
# 4. Manifest validation: schema v2 is closed and payload-only
# ---------------------------------------------------------------------------


def test_manifest_validation_refuses_unknown_schema(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["schema_version"] = 99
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


def test_v2_source_rejects_provenance_source_and_layout(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)

    with_provenance = deepcopy(manifest)
    with_provenance["source"] = {"kind": "release", "version": "9.9.9"}
    with pytest.raises(km.ManifestError, match="'source' is not allowed"):
        km.validate_manifest(with_provenance)

    with_target = deepcopy(manifest)
    with_target["target"] = {"path": "/tmp/x", "layout": "opencode"}
    with pytest.raises(km.ManifestError, match="target"):
        km.validate_manifest(with_target)

    with_note = deepcopy(manifest)
    with_note["manifest_note"] = "hashes confirm bytes, not authenticity"
    with pytest.raises(km.ManifestError, match="unknown field"):
        km.validate_manifest(with_note)

    with_provenance_block = deepcopy(manifest)
    with_provenance_block["_provenance"] = {"commit": "0" * 40}
    with pytest.raises(km.ManifestError, match="_provenance"):
        km.validate_manifest(with_provenance_block)

    with_kit_provenance = deepcopy(manifest)
    with_kit_provenance["kit"]["commit"] = "0" * 40
    with pytest.raises(km.ManifestError, match="manifest.kit"):
        km.validate_manifest(with_kit_provenance)


def test_v2_source_rejects_unknown_entry_field(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["files"]["bin/tool"]["extra"] = 1
    with pytest.raises(km.ManifestError, match="unknown field"):
        km.validate_manifest(manifest)


def test_manifest_validation_kind_rules(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)

    with pytest.raises(km.ManifestError, match="target"):
        km.validate_manifest({**deepcopy(manifest), "target": {"path": "/tmp/x"}})
    legacy = legacy_v1_source(manifest)
    with pytest.raises(km.ManifestError, match="must not contain installed_at"):
        km.validate_manifest({**legacy, "installed_at": "now"})
    with pytest.raises(km.ManifestError, match="must not contain selection"):
        km.validate_manifest({**legacy, "selection": ["core"]})
    with pytest.raises(km.ManifestError, match="expected 'installed'"):
        km.validate_manifest(manifest, expect_kind="installed")


# ---------------------------------------------------------------------------
# 5. v1 legacy: installed loads, source is readable but not a fresh build
# ---------------------------------------------------------------------------


def test_v1_source_is_readable_but_not_fresh(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    legacy = legacy_v1_source(manifest)

    assert km.validate_manifest(legacy, expect_kind="source") is legacy
    assert km.is_fresh_source(legacy) is False
    with pytest.raises(km.ManifestError, match="run 'kit.py build'"):
        km.require_source_v2(legacy)

    assert km.is_fresh_source(manifest) is True
    assert km.require_source_v2(manifest) is manifest
    with pytest.raises(km.ManifestError, match="run 'kit.py build'"):
        km.source_payload(legacy)


def test_v1_installed_legacy_source_and_layout_are_ignored(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    _, installed = install_core(kit, target)
    legacy = legacy_v1_installed(installed)

    assert km.validate_manifest(legacy, expect_kind="installed") is legacy
    assert km.require_installed_manifest(legacy) is legacy
    km.check_target_path(legacy, target)  # legacy target.path is still honoured
    km.check_kit_name(legacy, "spec-gate-kit")

    plan = km.verify_installed(target, legacy)
    assert km.verify_exit_code(plan) == 0

    with pytest.raises(km.ManifestError, match="expected 'installed'"):
        km.require_installed_manifest(legacy_v1_source(km.build_source_manifest(kit)))


def test_v2_source_with_legacy_source_block_is_refused(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    manifest["source"] = {"kind": "checkout", "commit": None, "dirty": False}
    with pytest.raises(km.ManifestError, match="'source' is not allowed"):
        km.require_source_v2(manifest)


# ---------------------------------------------------------------------------
# 6. Canonical source payload and receipt
# ---------------------------------------------------------------------------


def test_source_payload_and_digest_are_canonical(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)

    payload = km.source_payload(manifest)
    assert set(payload) == set(km.SOURCE_PAYLOAD_KEYS)
    assert payload == {key: manifest[key] for key in km.SOURCE_PAYLOAD_KEYS}

    digest = km.source_manifest_digest(manifest)
    assert km.SHA256_RE.match(digest) is not None
    # Key insertion order never changes the receipt.
    reordered = dict(reversed(list(manifest.items())))
    assert km.source_manifest_digest(reordered) == digest

    text = km.canonical_json(payload)
    assert ": " not in text and ", " not in text and "\n" not in text

    changed = deepcopy(manifest)
    changed["files"]["bin/tool"]["sha256"] = "0" * 64
    assert km.source_manifest_digest(changed) != digest


# ---------------------------------------------------------------------------
# 7. manifest_differences / fresh-build equality
# ---------------------------------------------------------------------------


def test_manifest_differences_payload_only_and_legacy(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    out = kit / "MANIFEST.json"
    km.write_manifest_file(out, manifest)
    existing = km.load_manifest(out, expect_kind="source")

    assert km.manifest_differences(manifest, existing) == []
    assert km.manifest_differences(manifest, None) == ["MANIFEST.json is missing"]

    changed = deepcopy(existing)
    changed["files"]["bin/tool"]["sha256"] = "0" * 64
    assert "entry differs: bin/tool" in km.manifest_differences(manifest, changed)

    missing = deepcopy(existing)
    missing["files"].pop("bin/tool")
    assert "missing entry in MANIFEST.json: bin/tool" in km.manifest_differences(
        manifest, missing
    )
    missing["files"]["bin/gone"] = existing["files"]["bin/tool"]
    assert "stale entry in MANIFEST.json: bin/gone" in km.manifest_differences(
        manifest, missing
    )
    missing["kit"] = {"name": "spec-gate-kit", "version": "0.0.1"}
    assert any(
        problem.startswith("kit differs")
        for problem in km.manifest_differences(manifest, missing)
    )

    # A schema v2 manifest that still carries the v1 provenance block is not clean.
    with_provenance = deepcopy(existing)
    with_provenance["source"] = {"kind": "release", "version": "9.9.9"}
    differences = km.manifest_differences(manifest, with_provenance)
    assert len(differences) == 1 and "source" in differences[0]

    with_layout = deepcopy(existing)
    with_layout["target"] = {"path": "/tmp/x", "layout": "opencode"}
    differences = km.manifest_differences(manifest, with_layout)
    assert len(differences) == 1 and "target" in differences[0]

    # A schema v1 source manifest is readable but never clean: rebuild required.
    legacy = legacy_v1_source(existing)
    differences = km.manifest_differences(manifest, legacy)
    assert len(differences) == 1
    assert "legacy" in differences[0]
    assert "run 'kit.py build'" in differences[0]


def test_fresh_build_differences_is_bidirectional(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    assert km.fresh_build_differences(kit, manifest) == []

    (kit / "config" / "plugins" / "gate.ts").write_text("changed\n", encoding="utf-8")
    problems = km.fresh_build_differences(kit, manifest)
    assert any("plugins/gate.ts" in problem for problem in problems)

    rebuilt = km.build_source_manifest(kit)
    assert km.fresh_build_differences(kit, rebuilt) == []

    # A NEW source file that never reached the recorded manifest is invisible to
    # the old one-way check; the fresh comparison must report it.
    (kit / "config" / "bin" / "new-tool").write_text("new\n", encoding="utf-8")
    problems = km.fresh_build_differences(kit, rebuilt)
    assert "missing entry in MANIFEST.json: bin/new-tool" in problems

    (kit / "config" / "templates" / "spec.md").unlink()
    problems = km.fresh_build_differences(kit, rebuilt)
    assert "stale entry in MANIFEST.json: templates/spec.md" in problems

    # A v1 recording is a rebuild request, never "clean".
    assert km.fresh_build_differences(kit, legacy_v1_source(rebuilt)) == [
        "MANIFEST.json is schema v1 (legacy); run 'kit.py build' to write schema v2"
    ]


def test_fresh_build_differences_surfaces_build_errors(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    manifest = km.build_source_manifest(kit)
    data = deepcopy(KIT_JSON)
    data["packs"]["core"]["include"].append("bin/lib/*")  # zero-match after the unlink
    broken = make_kit(tmp_path / "broken", data)
    (broken / "config" / "bin" / "lib" / "helper.py").unlink()

    with pytest.raises(km.KitError, match="include pattern matched no files"):
        km.fresh_build_differences(broken, manifest)


# ---------------------------------------------------------------------------
# 8. Installed manifest shape, selection union and receipt
# ---------------------------------------------------------------------------


def test_installed_manifest_is_v2_payload_plus_state(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    source, installed = install_core(kit, target)

    assert set(installed) == {
        "schema_version",
        "kind",
        "kit",
        "target",
        "installed_at",
        "selection",
        "files",
        "symlinks",
        "local_overrides",
        "source_manifest_sha256",
    }
    assert installed["schema_version"] == km.MANIFEST_SCHEMA_VERSION
    assert installed["kind"] == "installed"
    assert installed["kit"] == source["kit"]
    assert installed["target"] == {"path": str(Path(os.path.realpath(target)))}
    assert installed["selection"] == ["core"]
    assert installed["local_overrides"] == []
    assert installed["source_manifest_sha256"] == km.source_manifest_digest(source)
    assert "source" not in installed
    assert "layout" not in installed["target"]
    assert "manifest_note" not in installed

    assert km.validate_manifest(installed, expect_kind="installed") is installed
    assert km.require_installed_manifest(installed) is installed
    assert km.load_installed(target) == installed

    plan = km.verify_installed(target, installed, expect_kind="installed")
    assert km.verify_exit_code(plan) == 0
    with pytest.raises(km.ManifestError, match="expected 'installed'"):
        km.verify_installed(target, source, expect_kind="installed")


def test_v2_installed_required_fields_and_realpath(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    _, installed = install_core(kit, target)

    for key in ("installed_at", "selection", "local_overrides", "source_manifest_sha256"):
        broken = deepcopy(installed)
        del broken[key]
        with pytest.raises(km.ManifestError):
            km.validate_manifest(broken, expect_kind="installed")

    relative = deepcopy(installed)
    relative["target"]["path"] = "relative/path"
    with pytest.raises(km.ManifestError, match="absolute path"):
        km.validate_manifest(relative, expect_kind="installed")

    trailing = deepcopy(installed)
    trailing["target"]["path"] = str(target) + "/"
    with pytest.raises(km.ManifestError, match="realpath"):
        km.validate_manifest(trailing, expect_kind="installed")

    with_layout = deepcopy(installed)
    with_layout["target"]["layout"] = "opencode"
    with pytest.raises(km.ManifestError, match="layout"):
        km.validate_manifest(with_layout, expect_kind="installed")

    with_provenance = deepcopy(installed)
    with_provenance["source"] = {"kind": "release", "version": "9.9.9"}
    with pytest.raises(km.ManifestError, match="'source' is not allowed"):
        km.validate_manifest(with_provenance, expect_kind="installed")

    bad_receipt = deepcopy(installed)
    bad_receipt["source_manifest_sha256"] = "not-a-digest"
    with pytest.raises(km.ManifestError, match="source_manifest_sha256"):
        km.validate_manifest(bad_receipt, expect_kind="installed")

    empty_selection = deepcopy(installed)
    empty_selection["selection"] = []
    with pytest.raises(km.ManifestError, match="selection"):
        km.validate_manifest(empty_selection, expect_kind="installed")


def test_selection_union_never_narrows_installed_packs(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    source, installed = install_core(kit, target)
    assert installed["selection"] == ["core"]
    assert not (target / "skills").exists()

    plan = km.build_plan(
        source,
        installed,
        target,
        selection=["core", "skills"],
        known_packs=set(KIT_JSON["packs"]),
        project_owned=KIT_JSON["project_owned"],
    )
    result = km.apply_plan(plan, kit)
    assert result.exit_code == 0, result.failures
    with_skills = km.load_installed(target)
    assert with_skills is not None
    assert with_skills["selection"] == ["core", "skills"]
    assert "skills/alpha/SKILL.md" in with_skills["files"]

    # A later one-shot --select filter must not narrow the recorded selection.
    narrowed = km.build_plan(
        source,
        with_skills,
        target,
        selection=["core"],
        known_packs=set(KIT_JSON["packs"]),
        project_owned=KIT_JSON["project_owned"],
    )
    result = km.apply_plan(narrowed, kit)
    assert result.exit_code == 0, result.failures
    assert result.manifest_written is False  # nothing changed
    still = km.load_installed(target)
    assert still is not None
    assert still["selection"] == ["core", "skills"]
    assert "skills/alpha/SKILL.md" in still["files"]


# ---------------------------------------------------------------------------
# 9. Completeness
# ---------------------------------------------------------------------------


def test_completeness_positive_and_negative(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    source, installed = install_core(kit, target)

    assert km.completeness_problems(source, installed, ["core"]) == []
    # An unselected pack is not required to be installed ...
    assert "skills/alpha/SKILL.md" not in installed["files"]
    # ... but selecting it makes the missing payload visible.
    assert km.completeness_problems(source, installed, ["core", "skills"]) == [
        "missing from the installed manifest: skills/alpha/SKILL.md"
    ]

    dropped = deepcopy(installed)
    dropped["files"].pop("bin/tool")
    problems = km.completeness_problems(source, dropped, ["core"])
    assert problems == ["missing from the installed manifest: bin/tool"]

    changed = deepcopy(installed)
    changed["files"]["bin/tool"]["sha256"] = "0" * 64
    problems = km.completeness_problems(source, changed, ["core"])
    assert problems == ["installed entry differs from the source payload: bin/tool"]

    overridden = deepcopy(installed)
    overridden["files"].pop("bin/tool")
    overridden["local_overrides"] = ["bin/tool"]
    assert km.validate_manifest(overridden, expect_kind="installed")
    assert km.completeness_problems(source, overridden, ["core"]) == []

    with pytest.raises(km.KitError, match="selection is empty"):
        km.completeness_problems(source, installed, [])

    with pytest.raises(km.ManifestError, match="expected 'installed'"):
        km.completeness_problems(source, source, ["core"])


# ---------------------------------------------------------------------------
# 10. State, identity and target checks
# ---------------------------------------------------------------------------


def test_check_state_dir(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()

    assert km.check_state_dir(target) is None

    (target / km.STATE_DIR).mkdir()
    assert km.check_state_dir(target) is None

    (target / km.STATE_DIR).rmdir()
    (target / km.STATE_DIR).write_text("not a dir\n", encoding="utf-8")
    problem = km.check_state_dir(target)
    assert problem is not None and "not a directory" in problem

    (target / km.STATE_DIR).unlink()
    os.symlink("missing-state", target / km.STATE_DIR)
    problem = km.check_state_dir(target)
    assert problem is not None and "must not be a symlink" in problem


def test_load_installed_rejects_non_regular_paths(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    assert km.load_installed(target) is None

    state = target / km.STATE_DIR
    state.mkdir()
    manifest_path = target / km.INSTALLED_MANIFEST_REL
    manifest_path.mkdir()
    with pytest.raises(km.ManifestError, match="not a regular file") as excinfo:
        km.load_installed(target)
    assert "directory" in str(excinfo.value)
    manifest_path.rmdir()

    good = tmp_path / "good-manifest.json"
    good.write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
    os.symlink(good, manifest_path)
    with pytest.raises(km.ManifestError, match="not a regular file") as excinfo:
        km.load_installed(target)
    assert "symlink" in str(excinfo.value)
    with pytest.raises(km.ManifestError, match="not a regular file"):
        km.load_manifest(manifest_path)
    manifest_path.unlink()

    os.symlink(tmp_path / "dangling.json", manifest_path)
    with pytest.raises(km.ManifestError, match="not a regular file"):
        km.load_installed(target)


def test_target_path_and_kit_name_checks(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    _, installed = install_core(kit, target)

    km.check_target_path(installed, target)
    other = tmp_path / "other"
    with pytest.raises(km.KitError, match="target.path"):
        km.check_target_path(installed, other)
    assert km.check_target_path(installed, other, adopt=True) is None

    km.check_kit_name(installed, "spec-gate-kit")
    km.check_kit_identity(installed, {"name": "spec-gate-kit"}, version="9.9.9")
    with pytest.raises(km.KitError, match="kit.name"):
        km.check_kit_name(installed, "renamed-kit")
    with pytest.raises(km.KitError, match="kit.version"):
        km.check_kit_identity(installed, {"name": "spec-gate-kit"}, version="0.0.1")


def test_apply_refuses_a_source_tree_that_changed_after_the_plan(tmp_path: Path) -> None:
    kit = make_kit(tmp_path)
    target = tmp_path / "target"
    source = km.build_source_manifest(kit)
    plan = km.build_plan(
        source,
        None,
        target,
        selection=["core"],
        known_packs=set(KIT_JSON["packs"]),
        project_owned=KIT_JSON["project_owned"],
    )

    (kit / "config" / "bin" / "tool").write_text("changed after build\n", encoding="utf-8")
    result = km.apply_plan(plan, kit)

    assert result.exit_code == 2
    assert not target.exists() or not (target / "bin" / "tool").exists()
    assert not (target / km.INSTALLED_MANIFEST_REL).exists()
    assert any("bin/tool" in failure["reason"] for failure in result.failures)
