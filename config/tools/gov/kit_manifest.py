#!/usr/bin/env python3
"""Managed-supply primitives for the spec-gate kit (contract ``managed-supply-p0``).

Library half of the installer; the CLI is ``kit.py`` next to this file.

The module owns:

* ``kit.json`` parsing and validation (packs, executable patterns, project-owned);
* the deterministic **source manifest** (``MANIFEST.json``) builder;
* manifest validation (schema v1, ``source`` / ``installed`` kinds);
* plan classification (the normative table of spec §3.4);
* the apply executor (preflight, precondition recheck, atomic writes,
  manifest last, trash instead of delete);
* the read-only ``verify`` (drift) check.

Path safety is lexical on purpose: target paths are POSIX-relative, must not be
absolute, must not contain ``..``/``.``/empty components or a backslash, and no
ancestor below the target root may be a symlink.  Hashes are a drift detector,
not an authenticity boundary (same honest limitation as the scope gate).

Only the Python standard library is used.  Glob semantics are the governance
ones (``spec_scope.glob_match``) so ``**`` means the same thing here as in the
``scope`` fence.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

_HERE = Path(__file__).resolve()
_TREE = _HERE.parents[2]  # <tree>/tools/gov/kit_manifest.py -> <tree>
_BIN = _TREE / "bin"
if str(_BIN) not in sys.path:
    sys.path.insert(0, str(_BIN))
from spec_scope import glob_match  # noqa: E402

# ---------------------------------------------------------------------------
# Constants (normative where the contract names them)
# ---------------------------------------------------------------------------

SCHEMA_VERSION = 1
KIT_NAME = "spec-gate-kit"
KIT_JSON = "kit.json"
VERSION_FILE = "VERSION"
MANIFEST_NAME = "MANIFEST.json"

STATE_DIR = ".spec-gate-kit"
INSTALLED_MANIFEST_REL = f"{STATE_DIR}/manifest.json"
TRASH_REL = f"{STATE_DIR}/trash"

MANIFEST_NOTE = "hashes confirm bytes, not authenticity"
MODE_FILE = "0644"
MODE_EXEC = "0755"

#: Every action that makes the plan "non-clean" (manifest-only included).
CHANGE_ACTIONS = frozenset({"write", "mode", "remove", "forget", "manifest"})
#: States that block an apply until the user names the path explicitly.
CONFLICT_STATES = frozenset({"conflict-local", "conflict-unmanaged"})

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
HEX_COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

#: Directory names never classified as ``extra`` and never descended into.
IGNORED_DIR_NAMES = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".spec-gate-kit",
        "node_modules",
        ".venv",
        "venv",
    }
)
IGNORED_FILE_SUFFIXES = (".pyc", ".pyo", ".bak")
_TEMP_NAME_MARKERS = (".kit-tmp-", ".tmp-")


class KitError(Exception):
    """Configuration or unsafe-state error (CLI exit code 2)."""


class ManifestError(KitError):
    """Broken, unknown or inconsistent manifest (never guessed around)."""


# ---------------------------------------------------------------------------
# Path safety
# ---------------------------------------------------------------------------


def is_safe_rel(rel: object) -> bool:
    """True for a normalized POSIX-relative target path.

    Rejects non-strings, empty strings, absolute paths, backslashes, NUL,
    ``.``/``..``/empty components and the kit's own state directory (which the
    manifest may never manage).
    """
    if not isinstance(rel, str) or not rel:
        return False
    if "\\" in rel or "\x00" in rel:
        return False
    if rel.startswith("/"):
        return False
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return False
    if parts[0] == STATE_DIR:
        return False
    # A Windows drive / UNC prefix is never a POSIX-relative target path.
    if ":" in parts[0]:
        return False
    return True


def path_problem(target_root: Path, rel: str) -> str | None:
    """Safety reason for writing ``rel`` below ``target_root``, or ``None``.

    Lexical containment is guaranteed by :func:`is_safe_rel`; this adds the
    filesystem half: no symlink ancestor and no non-directory ancestor.  A
    missing ancestor is fine (the rest cannot exist).  The final component is
    deliberately *not* inspected -- it is classified as the target object.
    """
    if not is_safe_rel(rel):
        return f"unsafe target path: {rel!r}"
    current = target_root
    for part in rel.split("/")[:-1]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return None
        except OSError as exc:
            return f"cannot stat {current}: {exc}"
        if stat.S_ISLNK(st.st_mode):
            return f"symlink ancestor: {current}"
        if not stat.S_ISDIR(st.st_mode):
            return f"not a directory: {current}"
    return None


def validate_pattern(pattern: object, where: str) -> str:
    """Validate one kit.json glob (same unsafe forms as the ``scope`` fence)."""
    if not isinstance(pattern, str) or not pattern:
        raise KitError(f"{where}: pattern must be a non-empty string")
    if pattern.startswith("/"):
        raise KitError(f"{where}: absolute pattern not allowed: {pattern!r}")
    if "~" in pattern:
        raise KitError(f"{where}: pattern must not contain '~': {pattern!r}")
    if "\\" in pattern:
        raise KitError(f"{where}: pattern must not contain backslashes: {pattern!r}")
    if any(segment == ".." for segment in pattern.split("/")):
        raise KitError(f"{where}: pattern must not contain '..' segments: {pattern!r}")
    return pattern


# ---------------------------------------------------------------------------
# Hashing and fingerprints
# ---------------------------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_symlink(path: Path) -> str:
    return sha256_hex(os.readlink(path).encode("utf-8"))


@dataclass(frozen=True)
class Fingerprint:
    """Observed object at a target path: type, byte hash, normalized mode."""

    type: str  # file | symlink | dir | missing | other
    sha256: str | None = None
    mode: str | None = None


def fingerprint(path: Path) -> Fingerprint:
    """``lstat``-based fingerprint used by the classification table."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return Fingerprint("missing")
    except OSError:
        return Fingerprint("other")
    if stat.S_ISLNK(st.st_mode):
        try:
            return Fingerprint("symlink", sha256_symlink(path), None)
        except OSError:
            return Fingerprint("other")
    if stat.S_ISREG(st.st_mode):
        try:
            digest = sha256_file(path)
        except OSError:
            return Fingerprint("other")
        return Fingerprint("file", digest, f"{stat.S_IMODE(st.st_mode):04o}")
    if stat.S_ISDIR(st.st_mode):
        return Fingerprint("dir")
    return Fingerprint("other")


def _desired_fingerprint(entry: dict) -> Fingerprint:
    return Fingerprint(entry["type"], entry["sha256"], entry.get("mode"))


def _fingerprint_matches(entry: dict, observed: Fingerprint) -> bool:
    if entry["type"] != observed.type or entry["sha256"] != observed.sha256:
        return False
    if entry["type"] == "file" and entry["mode"] != observed.mode:
        return False
    return True


# ---------------------------------------------------------------------------
# kit.json
# ---------------------------------------------------------------------------


def read_version(root: Path) -> str:
    path = root / VERSION_FILE
    try:
        text = path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise KitError(f"cannot read {VERSION_FILE} in {root}: {exc}") from exc
    if not text:
        raise KitError(f"{VERSION_FILE} in {root} is empty")
    return text


def _pattern_list(value: object, where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise KitError(f"{where} must be a list of glob strings")
    return [validate_pattern(item, where) for item in value]


def validate_kit_json(data: object) -> dict:
    """Validate and normalize ``kit.json``; raises :class:`KitError`."""
    if not isinstance(data, dict):
        raise KitError("kit.json must be a JSON object")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise KitError(
            f"kit.json: unsupported schema_version {data.get('schema_version')!r}; "
            f"expected {SCHEMA_VERSION} (explicit migration required)"
        )
    packs = data.get("packs")
    if not isinstance(packs, dict) or not packs:
        raise KitError("kit.json: 'packs' must be a non-empty object")
    normalized_packs: dict[str, dict] = {}
    for name in sorted(packs):
        pack = packs[name]
        if not isinstance(name, str) or not name:
            raise KitError("kit.json: pack names must be non-empty strings")
        if not isinstance(pack, dict):
            raise KitError(f"kit.json: pack {name!r} must be an object")
        source = pack.get("source")
        if not isinstance(source, str) or not is_safe_rel(source):
            raise KitError(f"kit.json: pack {name!r}: 'source' must be a relative directory")
        target = pack.get("target")
        if not isinstance(target, str) or not target:
            raise KitError(f"kit.json: pack {name!r}: 'target' must be a directory prefix")
        if target != ".":
            if not is_safe_rel(target.rstrip("/")) or target.endswith("/"):
                raise KitError(f"kit.json: pack {name!r}: unsafe target {target!r}")
        normalized_packs[name] = {
            "source": source.rstrip("/"),
            "target": target,
            "include": _pattern_list(pack.get("include"), f"kit.json: pack {name!r}.include"),
            "exclude": _pattern_list(pack.get("exclude"), f"kit.json: pack {name!r}.exclude"),
        }
    executable = _pattern_list(data.get("executable"), "kit.json: executable")
    project_owned = _pattern_list(data.get("project_owned"), "kit.json: project_owned")
    return {
        "schema_version": SCHEMA_VERSION,
        "packs": normalized_packs,
        "executable": executable,
        "project_owned": project_owned,
    }


def load_kit_json(root: Path) -> dict:
    path = root / KIT_JSON
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise KitError(f"kit.json not found in {root}") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KitError(f"cannot read {path}: {exc}") from exc
    return validate_kit_json(data)


# ---------------------------------------------------------------------------
# Source manifest: walking the packs
# ---------------------------------------------------------------------------


def _has_magic(pattern: str) -> bool:
    return any(char in pattern for char in "*?[")


def _expand_include(source_dir: Path, pattern: str) -> str:
    """A bare directory in ``include`` includes its whole subtree (§3.1)."""
    if _has_magic(pattern):
        return pattern
    candidate = source_dir / pattern
    try:
        if candidate.is_dir() and not candidate.is_symlink():
            return pattern.rstrip("/") + "/**"
    except OSError:
        pass
    return pattern


def _pack_entries(source_dir: Path, includes: list[str], excludes: list[str]) -> list[tuple[str, Path]]:
    """All included files/symlinks below ``source_dir`` as (rel, absolute)."""
    expanded = [_expand_include(source_dir, pattern) for pattern in includes]
    found: list[tuple[str, Path]] = []

    def visit(directory: Path, rel_dir: str) -> None:
        try:
            children = sorted(os.scandir(directory), key=lambda entry: entry.name)
        except OSError as exc:
            raise KitError(f"cannot read {directory}: {exc}") from exc
        for child in children:
            rel = f"{rel_dir}/{child.name}" if rel_dir else child.name
            if any(glob_match(rel, pattern) for pattern in excludes):
                continue
            try:
                is_dir = child.is_dir(follow_symlinks=False)
            except OSError as exc:
                raise KitError(f"cannot stat {child.path}: {exc}") from exc
            if is_dir:
                visit(Path(child.path), rel)
                continue
            if any(glob_match(rel, pattern) for pattern in expanded):
                found.append((rel, Path(child.path)))

    visit(source_dir, "")
    return found


def _provenance(root: Path, kit: dict, version: str) -> dict:
    """``source`` block: git checkout provenance or a versioned release."""
    if not (root / ".git").exists():
        return {"kind": "release", "version": version}
    head = _git_output(root, "rev-parse", "--verify", "HEAD")
    commit = head.strip() if head and HEX_COMMIT_RE.match(head.strip()) else None
    sources = sorted({pack["source"] for pack in kit["packs"].values()})
    status = _git_output(root, "status", "--porcelain", "-z", "--", *sources)
    dirty = True if status is None else bool(status.strip())
    return {"kind": "checkout", "commit": commit, "dirty": dirty}


def _git_output(root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def build_source_manifest(root: Path, kit: dict | None = None, *, version: str | None = None) -> dict:
    """Build the deterministic source manifest from ``kit.json``.

    No timestamp is written.  ``files``/``symlinks`` are sorted by target path
    and the JSON dump uses ``sort_keys=True`` (see :func:`manifest_json`).
    """
    root = Path(root).resolve()
    kit = load_kit_json(root) if kit is None else validate_kit_json(kit)
    version = read_version(root) if version is None else version
    files: dict[str, dict] = {}
    symlinks: dict[str, dict] = {}
    for name in sorted(kit["packs"]):
        pack = kit["packs"][name]
        source_dir = root / pack["source"]
        if not source_dir.is_dir():
            raise KitError(f"pack {name!r}: source directory {pack['source']!r} not found")
        for rel, absolute in _pack_entries(source_dir, pack["include"], pack["exclude"]):
            target = rel if pack["target"] == "." else f"{pack['target']}/{rel}"
            if not is_safe_rel(target):
                raise KitError(f"pack {name!r}: unsafe target path {target!r}")
            if any(glob_match(target, pattern) for pattern in kit["project_owned"]):
                raise KitError(
                    f"pack {name!r}: project-owned path in the managed set: {target!r} "
                    f"(the kit must not supply project-owned files)"
                )
            if target in files:
                raise KitError(
                    f"target path {target!r} is claimed by packs "
                    f"{files[target]['pack']!r} and {name!r}"
                )
            source_rel = f"{pack['source']}/{rel}"
            try:
                st = os.lstat(absolute)
            except OSError as exc:
                raise KitError(f"cannot stat {absolute}: {exc}") from exc
            if stat.S_ISLNK(st.st_mode):
                try:
                    link_target = os.readlink(absolute)
                except OSError as exc:
                    raise KitError(f"cannot read symlink {absolute}: {exc}") from exc
                files[target] = {
                    "sha256": sha256_hex(link_target.encode("utf-8")),
                    "type": "symlink",
                    "pack": name,
                    "source": source_rel,
                }
                symlinks[target] = {"target": link_target, "pack": name}
            elif stat.S_ISREG(st.st_mode):
                executable = any(
                    glob_match(target, pattern) for pattern in kit["executable"]
                )
                try:
                    digest = sha256_file(absolute)
                except OSError as exc:
                    raise KitError(f"cannot read {absolute}: {exc}") from exc
                files[target] = {
                    "sha256": digest,
                    "type": "file",
                    "mode": MODE_EXEC if executable else MODE_FILE,
                    "pack": name,
                    "source": source_rel,
                }
            else:
                raise KitError(f"unsupported file type in pack {name!r}: {absolute}")
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "source",
        "kit": {"name": KIT_NAME, "version": version},
        "source": _provenance(root, kit, version),
        "files": {path: files[path] for path in sorted(files)},
        "symlinks": {path: symlinks[path] for path in sorted(symlinks)},
        "manifest_note": MANIFEST_NOTE,
    }


# ---------------------------------------------------------------------------
# Manifest validation and serialization
# ---------------------------------------------------------------------------


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ManifestError(message)


def _validate_entry(path: str, entry: object) -> None:
    where = f"manifest: files[{path!r}]"
    _require(isinstance(entry, dict), f"{where} must be an object")
    sha = entry.get("sha256")
    _require(
        isinstance(sha, str) and SHA256_RE.match(sha) is not None,
        f"{where}.sha256 must be 64 lowercase hex characters",
    )
    entry_type = entry.get("type")
    _require(entry_type in ("file", "symlink"), f"{where}.type must be file|symlink")
    _require(
        isinstance(entry.get("pack"), str) and bool(entry.get("pack")),
        f"{where}.pack must be a non-empty string",
    )
    source = entry.get("source")
    _require(
        isinstance(source, str) and is_safe_rel(source),
        f"{where}.source must be a relative source path",
    )
    if entry_type == "file":
        _require(
            entry.get("mode") in (MODE_FILE, MODE_EXEC),
            f"{where}.mode must be {MODE_FILE} or {MODE_EXEC}",
        )
    else:
        _require(
            entry.get("mode") in (None,),
            f"{where}.mode must be absent for a symlink",
        )


def validate_manifest(doc: object, *, expect_kind: str | None = None) -> dict:
    """Validate a manifest against schema v1; raises :class:`ManifestError`."""
    _require(isinstance(doc, dict), "manifest must be a JSON object")
    schema_version = doc.get("schema_version")
    _require(
        schema_version == SCHEMA_VERSION,
        f"unsupported manifest schema_version {schema_version!r}; "
        f"expected {SCHEMA_VERSION} (explicit migration required, never guessed)",
    )
    kind = doc.get("kind")
    _require(kind in ("source", "installed"), "manifest.kind must be source|installed")
    if expect_kind is not None:
        _require(kind == expect_kind, f"manifest.kind is {kind!r}, expected {expect_kind!r}")
    kit = doc.get("kit")
    _require(isinstance(kit, dict), "manifest.kit must be an object")
    _require(
        isinstance(kit.get("name"), str) and bool(kit.get("name")),
        "manifest.kit.name must be a non-empty string",
    )
    _require(
        isinstance(kit.get("version"), str) and bool(kit.get("version")),
        "manifest.kit.version must be a non-empty string",
    )
    source = doc.get("source")
    _require(isinstance(source, dict), "manifest.source must be an object")
    _require(source.get("kind") in ("checkout", "release"), "manifest.source.kind is invalid")

    files = doc.get("files")
    _require(isinstance(files, dict), "manifest.files must be an object")
    for path, entry in files.items():
        _require(isinstance(path, str) and is_safe_rel(path), f"manifest: unsafe target path {path!r}")
        _validate_entry(path, entry)

    symlinks = doc.get("symlinks", {})
    _require(isinstance(symlinks, dict), "manifest.symlinks must be an object")
    for path, entry in symlinks.items():
        _require(isinstance(path, str) and is_safe_rel(path), f"manifest: unsafe symlink path {path!r}")
        _require(isinstance(entry, dict), f"manifest: symlinks[{path!r}] must be an object")
        _require(
            isinstance(entry.get("target"), str) and bool(entry.get("target")),
            f"manifest: symlinks[{path!r}].target must be a non-empty string",
        )
        _require(
            isinstance(entry.get("pack"), str) and bool(entry.get("pack")),
            f"manifest: symlinks[{path!r}].pack must be a non-empty string",
        )
        _require(path in files, f"manifest: symlink {path!r} has no files entry")
        _require(files[path]["type"] == "symlink", f"manifest: {path!r} is not a symlink entry")
    for path, entry in files.items():
        if entry["type"] == "symlink":
            _require(path in symlinks, f"manifest: symlink {path!r} has no symlinks entry")
            _require(
                sha256_hex(symlinks[path]["target"].encode("utf-8")) == entry["sha256"],
                f"manifest: symlink {path!r} hash does not match its target string",
            )

    overrides = doc.get("local_overrides", [])
    _require(isinstance(overrides, list), "manifest.local_overrides must be a list")
    for path in overrides:
        _require(isinstance(path, str) and is_safe_rel(path), f"manifest: unsafe local override {path!r}")

    if kind == "installed":
        target = doc.get("target")
        _require(isinstance(target, dict), "installed manifest.target must be an object")
        _require(isinstance(target.get("path"), str) and bool(target.get("path")), "target.path is required")
        _require(isinstance(target.get("layout"), str) and bool(target.get("layout")), "target.layout is required")
        _require(
            isinstance(doc.get("installed_at"), str) and bool(doc.get("installed_at")),
            "installed manifest.installed_at is required",
        )
        selection = doc.get("selection")
        _require(
            isinstance(selection, list) and all(isinstance(item, str) for item in selection),
            "installed manifest.selection must be a list of pack names",
        )
    else:
        _require("target" not in doc, "a source manifest must not contain target")
        _require("installed_at" not in doc, "a source manifest must not contain installed_at")
        _require("selection" not in doc, "a source manifest must not contain selection")
    return doc


def load_manifest(path: Path, *, expect_kind: str | None = None) -> dict:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ManifestError(f"manifest not found: {path}") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestError(f"cannot read manifest {path}: {exc}") from exc
    return validate_manifest(doc, expect_kind=expect_kind)


def manifest_json(manifest: dict) -> str:
    """Canonical serialization: sorted keys, 2-space indent, trailing newline."""
    return json.dumps(manifest, sort_keys=True, indent=2) + "\n"


def write_manifest_file(path: Path, manifest: dict) -> None:
    """Atomically write a manifest (temp in the same directory + fsync + replace)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = manifest_json(manifest).encode("utf-8")
    _atomic_write_bytes(path, payload, 0o644)


# ---------------------------------------------------------------------------
# Comparison for ``build --check``
# ---------------------------------------------------------------------------


def manifest_differences(generated: dict, existing: dict | None) -> list[str]:
    """Human-readable differences between two manifests (provenance excluded).

    ``source.commit``/``source.dirty`` cannot be self-consistent in a committed
    ``MANIFEST.json`` (HEAD moves after the commit), so ``--check`` compares the
    payload -- schema, kit, files, symlinks -- not the provenance block.
    """
    if existing is None:
        return [f"{MANIFEST_NAME} is missing"]
    try:
        validate_manifest(existing, expect_kind="source")
    except ManifestError as exc:
        return [str(exc)]
    problems: list[str] = []
    if existing.get("schema_version") != generated.get("schema_version"):
        problems.append("schema_version differs")
    if existing.get("kit") != generated.get("kit"):
        problems.append(
            f"kit differs: manifest={existing.get('kit')!r} generated={generated.get('kit')!r}"
        )
    old_files = existing.get("files", {})
    new_files = generated.get("files", {})
    for path in sorted(set(old_files) - set(new_files)):
        problems.append(f"stale entry in {MANIFEST_NAME}: {path}")
    for path in sorted(set(new_files) - set(old_files)):
        problems.append(f"missing entry in {MANIFEST_NAME}: {path}")
    for path in sorted(set(old_files) & set(new_files)):
        if old_files[path] != new_files[path]:
            problems.append(f"entry differs: {path}")
    old_links = existing.get("symlinks", {})
    new_links = generated.get("symlinks", {})
    for path in sorted(set(old_links) - set(new_links)):
        problems.append(f"stale symlink in {MANIFEST_NAME}: {path}")
    for path in sorted(set(new_links) - set(old_links)):
        problems.append(f"missing symlink in {MANIFEST_NAME}: {path}")
    for path in sorted(set(old_links) & set(new_links)):
        if old_links[path] != new_links[path]:
            problems.append(f"symlink differs: {path}")
    return problems


# ---------------------------------------------------------------------------
# Plan classification (spec §3.4)
# ---------------------------------------------------------------------------


@dataclass
class PlanItem:
    path: str
    state: str
    action: str = "none"
    pack: str | None = None
    reason: str | None = None
    blocked: bool = False
    src: dict | None = None
    inst: dict | None = None
    current: Fingerprint = field(default_factory=lambda: Fingerprint("missing"))
    link_target: str | None = None

    def to_json(self) -> dict:
        return {
            "path": self.path,
            "state": self.state,
            "action": self.action,
            "pack": self.pack,
            "reason": self.reason,
            "blocked": self.blocked,
        }


@dataclass
class Plan:
    target: Path
    manifest_kind: str
    items: list[PlanItem]
    selection: list[str]
    source_manifest: dict
    installed_manifest: dict | None
    keep_local: set[str] = field(default_factory=set)
    replace: set[str] = field(default_factory=set)
    overrides: set[str] = field(default_factory=set)
    adopt: bool = False

    def summary(self) -> dict:
        counts: dict[str, int] = {}
        for item in self.items:
            counts[item.state] = counts.get(item.state, 0) + 1
        counts["blocked"] = sum(1 for item in self.items if item.blocked)
        counts["changes"] = sum(1 for item in self.items if item.action in CHANGE_ACTIONS)
        counts["selection"] = list(self.selection)
        return counts

    def has_blocked(self) -> bool:
        return any(item.blocked for item in self.items)

    def has_unresolved(self) -> bool:
        return any(
            item.state in CONFLICT_STATES and item.action == "none" for item in self.items
        )

    def is_blocked(self) -> bool:
        return self.has_blocked() or self.has_unresolved()

    def exit_code(self) -> int:
        if self.is_blocked():
            return 2
        if any(item.action in CHANGE_ACTIONS for item in self.items):
            return 1
        return 0

    def to_json(self) -> dict:
        return {
            "plan": [item.to_json() for item in self.items],
            "summary": self.summary(),
            "target": str(self.target),
            "manifest_kind": self.manifest_kind,
        }


def _blocked_item(path: str, reason: str, *, src=None, inst=None) -> PlanItem:
    return PlanItem(
        path=path,
        state="blocked",
        reason=reason,
        blocked=True,
        src=src,
        inst=inst,
    )


def _classify(
    src: dict | None,
    inst: dict | None,
    current: Fingerprint,
    *,
    adopt: bool,
    prune: bool,
) -> tuple[str, str, str | None, bool]:
    """Return ``(state, action, reason, blocked)`` for one target path."""
    if src is None:
        # Installed but no longer supplied: removal is opt-in via --prune.
        if current.type == "missing":
            return ("remove-candidate", "forget", "removed from the kit source; already absent", False)
        assert inst is not None
        if current.type != inst["type"]:
            return (
                "type-mismatch",
                "none",
                f"installed {inst['type']}, found {current.type}",
                True,
            )
        if current.sha256 != inst["sha256"]:
            return (
                "remove-modified",
                "none",
                "removed from the kit source but modified locally; refusing to delete",
                True,
            )
        if prune:
            return ("remove-candidate", "remove", "removed from the kit source; moving to trash", False)
        return ("remove-candidate", "none", "removed from the kit source; kept (use --prune)", False)

    desired = _desired_fingerprint(src)

    if inst is None:
        if current.type == "missing":
            return ("add", "write", "not installed", False)
        if current.type != desired.type:
            return ("type-mismatch", "none", f"expected {desired.type}, found {current.type}", True)
        same_bytes = current.sha256 == desired.sha256
        same_mode = desired.type != "file" or current.mode == desired.mode
        if adopt and same_bytes and same_mode:
            return ("clean", "none", "adopted (identical bytes and mode)", False)
        if adopt and same_bytes and not same_mode:
            return ("mode-drift", "mode", f"adopted; fixing mode {current.mode} -> {desired.mode}", False)
        return (
            "conflict-unmanaged",
            "none",
            "file exists but is not in the installed manifest; refusing to overwrite",
            False,
        )

    if current.type == "missing":
        return ("restore", "write", "managed file is missing", False)
    if current.type != desired.type or current.type != inst["type"]:
        return ("type-mismatch", "none", f"expected {desired.type}, found {current.type}", True)

    if current.sha256 == inst["sha256"]:
        if src["sha256"] == inst["sha256"]:
            if desired.type == "file" and current.mode != desired.mode:
                return ("mode-drift", "mode", f"mode {current.mode} -> {desired.mode}", False)
            return ("clean", "none", None, False)
        return ("upgrade", "write", "kit update", False)

    if current.sha256 == src["sha256"]:
        if desired.type == "file" and current.mode != desired.mode:
            return ("mode-drift", "mode", "bytes already match the kit; fixing the mode", False)
        return ("clean", "manifest", "bytes already match the kit; refreshing the record", False)

    return (
        "conflict-local",
        "none",
        "modified locally (differs from both the installed record and the kit); "
        "use --replace PATH or --keep-local PATH",
        False,
    )


def _managed_roots(source_manifest: dict, selection: list[str]) -> set[str]:
    """Top-level target components the selected packs actually supply.

    For a pack rooted at ``"."`` the managed root cannot be the whole target
    (that would call every project file ``extra``); the roots are the first
    components of the supplied paths instead.  A pack with its own target
    prefix (``skills``, ``agents``) uses that prefix as the root.
    """
    roots: set[str] = set()
    for path, entry in source_manifest["files"].items():
        if entry["pack"] in selection:
            roots.add(path.split("/", 1)[0])
    return roots


def _is_ignored_extra(rel: str, name: str) -> bool:
    if name in IGNORED_DIR_NAMES:
        return True
    if any(marker in name for marker in _TEMP_NAME_MARKERS):
        return True
    return name.endswith(IGNORED_FILE_SUFFIXES)


def find_extras(
    target: Path,
    source_manifest: dict,
    selection: list[str],
    overrides: set[str],
    project_owned: list[str],
    installed_paths: set[str] | None = None,
) -> list[str]:
    """Files under a managed root that neither the manifest nor the kit knows."""
    known = {
        path
        for path, entry in source_manifest["files"].items()
        if entry["pack"] in selection
    }
    known |= overrides
    known |= set(installed_paths or ())
    extras: list[str] = []
    for root in sorted(_managed_roots(source_manifest, selection)):
        base = target / root
        try:
            if not os.path.lexists(base) or os.path.islink(base) or not base.is_dir():
                continue
            for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
                directory = Path(dirpath)
                try:
                    rel_dir = directory.relative_to(target).as_posix()
                except ValueError:
                    continue
                keep_dirs: list[str] = []
                for name in sorted(dirnames):
                    rel = f"{rel_dir}/{name}"
                    if name in IGNORED_DIR_NAMES:
                        continue
                    if os.path.islink(directory / name):
                        if rel not in known:
                            extras.append(rel)
                        continue
                    keep_dirs.append(name)
                dirnames[:] = keep_dirs
                for name in sorted(filenames):
                    rel = f"{rel_dir}/{name}"
                    if rel in known or _is_ignored_extra(rel, name):
                        continue
                    if any(glob_match(rel, pattern) for pattern in project_owned):
                        continue
                    extras.append(rel)
        except OSError:
            continue
    return sorted(set(extras))


def build_plan(
    source_manifest: dict,
    installed_manifest: dict | None,
    target: Path,
    *,
    selection: list[str],
    known_packs: set[str] | None = None,
    project_owned: list[str] | None = None,
    replace: set[str] | None = None,
    keep_local: set[str] | None = None,
    prune: bool = False,
    strict: bool = False,
    adopt: bool = False,
) -> Plan:
    """Classify every managed/known path; pure read-only (no writes)."""
    validate_manifest(source_manifest, expect_kind="source")
    if installed_manifest is not None:
        validate_manifest(installed_manifest, expect_kind="installed")
    target = Path(os.path.realpath(target))
    selection = sorted(set(selection))
    if not selection:
        raise KitError("selection is empty; pass at least one pack")
    if known_packs is not None:
        unknown = sorted(set(selection) - known_packs)
        if unknown:
            raise KitError(f"unknown pack(s) in --select: {', '.join(unknown)}")
    replace = {path for path in (replace or set())}
    keep_local = {path for path in (keep_local or set())}
    for path in replace | keep_local:
        if not isinstance(path, str) or not is_safe_rel(path):
            raise KitError(f"unsafe path argument: {path!r}")
    both = replace & keep_local
    if both:
        raise KitError(f"--replace and --keep-local name the same path: {sorted(both)[0]}")
    overrides: set[str] = set()
    if installed_manifest is not None:
        overrides = set(installed_manifest.get("local_overrides", []))

    source_files = source_manifest["files"]
    installed_files = installed_manifest["files"] if installed_manifest else {}
    selected_src = {
        path: entry for path, entry in source_files.items() if entry["pack"] in selection
    }
    selected_inst = {
        path: entry for path, entry in installed_files.items() if entry["pack"] in selection
    }

    universe = set(selected_src) | set(selected_inst) | keep_local
    universe |= {path for path in overrides if path in selected_src or path in selected_inst}

    items: list[PlanItem] = []
    for path in sorted(universe):
        src = selected_src.get(path)
        inst = selected_inst.get(path)
        pack = (src or inst or {}).get("pack")
        link_target = None
        if src is not None and src["type"] == "symlink":
            link_target = source_manifest.get("symlinks", {}).get(path, {}).get("target")
        if path in keep_local:
            if path not in selected_src and path not in selected_inst and path not in overrides:
                items.append(
                    _blocked_item(path, "--keep-local path is not managed by this kit", src=src, inst=inst)
                )
                continue
            already = path in overrides
            items.append(
                PlanItem(
                    path=path,
                    state="local-override",
                    action="none" if already else "manifest",
                    pack=pack,
                    reason="kept local by --keep-local",
                    src=src,
                    inst=inst,
                )
            )
            continue
        if path in overrides:
            action = "manifest" if inst is not None else "none"
            items.append(
                PlanItem(
                    path=path,
                    state="local-override",
                    action=action,
                    pack=pack,
                    reason="local override (kept out of the managed supply)",
                    src=src,
                    inst=inst,
                )
            )
            continue

        problem = path_problem(target, path)
        if problem is not None:
            items.append(_blocked_item(path, problem, src=src, inst=inst))
            continue
        if any(glob_match(path, pattern) for pattern in (project_owned or [])):
            items.append(
                _blocked_item(
                    path,
                    "project-owned target path in the managed-set plan",
                    src=src,
                    inst=inst,
                )
            )
            continue

        current = fingerprint(target / path)
        state, action, reason, blocked = _classify(
            src, inst, current, adopt=adopt, prune=prune
        )
        if state in CONFLICT_STATES and path in replace:
            action = "write"
            reason = f"{reason}; resolved by --replace"
        items.append(
            PlanItem(
                path=path,
                state=state,
                action=action,
                pack=pack,
                reason=reason,
                blocked=blocked,
                src=src,
                inst=inst,
                current=current,
                link_target=link_target,
            )
        )

    conflicted = {item.path for item in items if item.state in CONFLICT_STATES}
    unknown_replace = sorted(replace - conflicted)
    if unknown_replace:
        raise KitError(
            f"--replace path is not in conflict: {', '.join(unknown_replace)}"
        )

    if any(
        item.action == "write"
        and item.src is not None
        and item.src["type"] == "symlink"
        and item.link_target is None
        for item in items
    ):
        raise KitError("source manifest is missing a symlink target string")

    project_owned_list: list[str] = list(project_owned or [])
    extras = find_extras(
        target,
        source_manifest,
        selection,
        overrides | keep_local,
        project_owned_list,
        installed_paths=set(selected_inst),
    )
    for path in extras:
        items.append(
            PlanItem(
                path=path,
                state="extra",
                reason="not managed by the kit" + (" (--strict)" if strict else ""),
                blocked=strict,
            )
        )
    items.sort(key=lambda item: item.path)
    return Plan(
        target=target,
        manifest_kind="installed",
        items=items,
        selection=selection,
        source_manifest=source_manifest,
        installed_manifest=installed_manifest,
        keep_local=keep_local,
        replace=replace,
        overrides=overrides,
        adopt=adopt,
    )


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------


@dataclass
class ApplyResult:
    plan: Plan
    exit_code: int = 0
    written: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    failures: list[dict] = field(default_factory=list)
    manifest_path: Path | None = None
    manifest_written: bool = False

    def to_json(self) -> dict:
        payload = self.plan.to_json()
        payload["result"] = {
            "exit_code": self.exit_code,
            "written": self.written,
            "removed": self.removed,
            "failures": self.failures,
            "manifest": str(self.manifest_path) if self.manifest_path else None,
            "manifest_written": self.manifest_written,
        }
        return payload


def _unique_stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _temp_path(dest: Path) -> Path:
    counter = 0
    while True:
        candidate = dest.with_name(f".{dest.name}.kit-tmp-{os.getpid()}-{counter}")
        if not os.path.lexists(candidate):
            return candidate
        counter += 1


def _fsync_dir(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _atomic_write_bytes(dest: Path, payload: bytes, mode: int) -> None:
    tmp = _temp_path(dest)
    try:
        with open(tmp, "xb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, dest)
        _fsync_dir(dest.parent)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _atomic_symlink(dest: Path, link_target: str) -> None:
    tmp = _temp_path(dest)
    try:
        os.symlink(link_target, tmp)
        os.replace(tmp, dest)
        _fsync_dir(dest.parent)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _backup(dest: Path, observed: Fingerprint) -> None:
    backup = dest.with_name(dest.name + ".bak")
    if observed.type == "symlink":
        _atomic_symlink(backup, os.readlink(dest))
        return
    tmp = _temp_path(backup)
    try:
        shutil.copy2(dest, tmp)
        os.replace(tmp, backup)
        _fsync_dir(backup.parent)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _ensure_parents(target_root: Path, rel: str) -> None:
    """Create the parent chain of ``rel``, refusing symlink/non-dir ancestors."""
    current = target_root
    for part in rel.split("/")[:-1]:
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            os.mkdir(current, 0o755)
            continue
        if stat.S_ISLNK(st.st_mode):
            raise KitError(f"symlink ancestor: {current}")
        if not stat.S_ISDIR(st.st_mode):
            raise KitError(f"not a directory: {current}")


def _move_to_trash(target_root: Path, rel: str, stamp: str) -> Path:
    trash_root = target_root / TRASH_REL / stamp
    relative = f"{TRASH_REL}/{stamp}/{rel}"
    _ensure_parents(target_root, relative)
    dest = trash_root / rel
    counter = 0
    while os.path.lexists(dest):
        counter += 1
        dest = trash_root / f"{rel}.{counter}"
    os.replace(target_root / rel, dest)
    _fsync_dir(dest.parent)
    return dest


def _check_state_dir(target: Path) -> str | None:
    state = target / STATE_DIR
    try:
        st = os.lstat(state)
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"cannot stat {state}: {exc}"
    if stat.S_ISLNK(st.st_mode):
        return f"{STATE_DIR} must not be a symlink"
    if not stat.S_ISDIR(st.st_mode):
        return f"{STATE_DIR} exists but is not a directory"
    return None


def _desired_installed_manifest(plan: Plan, target: Path) -> dict:
    source = plan.source_manifest
    installed = plan.installed_manifest
    overrides = set(plan.overrides) | set(plan.keep_local)
    # A remove-candidate with the default "keep" action stays in the manifest so
    # a later `--prune` can still act on it; only "remove" (trash) and "forget"
    # (already absent) drop the record.
    kept_removed = {
        item.path
        for item in plan.items
        if item.state == "remove-candidate" and item.action == "none"
    }
    files: dict[str, dict] = {}
    symlinks: dict[str, dict] = {}
    if installed is not None:
        for path, entry in installed.get("files", {}).items():
            preserve = entry["pack"] not in plan.selection
            if not preserve and path not in source["files"] and path in kept_removed:
                preserve = path not in overrides
            if preserve and path not in overrides:
                files[path] = entry
        for path, entry in installed.get("symlinks", {}).items():
            if path in files and files[path]["type"] == "symlink":
                symlinks[path] = entry
    for path, entry in source["files"].items():
        if entry["pack"] not in plan.selection or path in overrides:
            continue
        files[path] = entry
        if entry["type"] == "symlink":
            symlinks[path] = source["symlinks"][path]
    packs = sorted({entry["pack"] for entry in files.values()} | set(plan.selection))
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "installed",
        "kit": source["kit"],
        "source": source["source"],
        "target": {"path": str(target), "layout": "opencode"},
        "installed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "selection": packs,
        "files": {path: files[path] for path in sorted(files)},
        "symlinks": {path: symlinks[path] for path in sorted(symlinks)},
        "local_overrides": sorted(overrides),
        "manifest_note": MANIFEST_NOTE,
    }


def _semantic_view(manifest: dict) -> dict:
    view = dict(manifest)
    view.pop("installed_at", None)
    return view


def _verify_desired(plan: Plan, target: Path) -> list[dict]:
    problems: list[dict] = []
    overrides = plan.overrides | plan.keep_local
    for path, entry in plan.source_manifest["files"].items():
        if entry["pack"] not in plan.selection or path in overrides:
            continue
        observed = fingerprint(target / path)
        if not _fingerprint_matches(entry, observed):
            problems.append(
                {
                    "path": path,
                    "action": "verify",
                    "reason": (
                        f"readback mismatch: expected {entry['type']} "
                        f"{entry['sha256'][:12]}, found {observed.type} "
                        f"{observed.sha256[:12] if observed.sha256 else '-'}"
                    ),
                }
            )
    return problems


def _source_entry_bytes(entry: dict, source_root: Path) -> bytes:
    path = source_root / entry["source"]
    if os.path.islink(path):
        raise KitError(f"source type changed since the manifest was built: {entry['source']}")
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise KitError(f"cannot read source file {path}: {exc}") from exc
    if sha256_hex(data) != entry["sha256"]:
        raise KitError(f"source bytes changed since the manifest was built: {entry['source']}")
    return data


def apply_plan(
    plan: Plan,
    source_root: Path,
    *,
    backup: bool = False,
) -> ApplyResult:
    """Execute a classified plan; the installed manifest is always written last."""
    source_root = Path(source_root).resolve()
    result = ApplyResult(plan=plan)
    if plan.is_blocked():
        result.exit_code = 2
        return result
    target = plan.target
    if not target.exists():
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            result.failures.append({"path": str(target), "reason": f"cannot create target: {exc}"})
            result.exit_code = 2
            return result
    if not target.is_dir():
        result.failures.append({"path": str(target), "reason": "target is not a directory"})
        result.exit_code = 2
        return result
    state_problem = _check_state_dir(target)
    if state_problem is not None:
        result.failures.append({"path": STATE_DIR, "reason": state_problem})
        result.exit_code = 2
        return result

    stamp = _unique_stamp()
    source = plan.source_manifest
    for item in plan.items:
        if item.action not in CHANGE_ACTIONS:
            continue
        dest = target / item.path
        problem = path_problem(target, item.path)
        if problem is not None:
            result.failures.append({"path": item.path, "action": item.action, "reason": problem})
            result.exit_code = 3
            return result
        if item.action in ("write", "mode", "remove"):
            observed = fingerprint(dest)
            if observed != item.current:
                result.failures.append(
                    {
                        "path": item.path,
                        "action": item.action,
                        "reason": "target changed since the plan was built (precondition failed)",
                    }
                )
                result.exit_code = 3
                return result
        try:
            if item.action == "write":
                assert item.src is not None
                _ensure_parents(target, item.path)
                if backup and item.current.type in ("file", "symlink"):
                    _backup(dest, item.current)
                if item.src["type"] == "file":
                    data = _source_entry_bytes(item.src, source_root)
                    _atomic_write_bytes(dest, data, int(item.src["mode"], 8))
                    if sha256_file(dest) != item.src["sha256"]:
                        raise KitError("readback hash mismatch after write")
                else:
                    if not item.link_target:
                        raise KitError("missing symlink target in the source manifest")
                    _atomic_symlink(dest, item.link_target)
                    if os.readlink(dest) != item.link_target:
                        raise KitError("readback symlink mismatch after write")
                result.written.append(item.path)
            elif item.action == "mode":
                assert item.src is not None
                os.chmod(dest, int(item.src["mode"], 8))
                if fingerprint(dest).mode != item.src["mode"]:
                    raise KitError("readback mode mismatch after chmod")
                result.written.append(item.path)
            elif item.action == "remove":
                _move_to_trash(target, item.path, stamp)
                result.removed.append(item.path)
            # "forget" and "manifest" have no filesystem action.
        except (OSError, KitError) as exc:
            result.failures.append(
                {"path": item.path, "action": item.action, "reason": str(exc)}
            )
            result.exit_code = 3
            return result

    problems = _verify_desired(plan, target)
    if problems:
        result.failures.extend(problems)
        result.exit_code = 3
        return result

    desired = _desired_installed_manifest(plan, target)
    result.manifest_path = target / INSTALLED_MANIFEST_REL
    changed = plan.installed_manifest is None or any(
        item.action in CHANGE_ACTIONS for item in plan.items
    )
    if not changed:
        changed = _semantic_view(plan.installed_manifest or {}) != _semantic_view(desired)
    if changed:
        state_problem = _check_state_dir(target)
        if state_problem is not None:
            result.failures.append({"path": STATE_DIR, "reason": state_problem})
            result.exit_code = 3
            return result
        try:
            write_manifest_file(result.manifest_path, desired)
            result.manifest_written = True
        except OSError as exc:
            result.failures.append(
                {
                    "path": INSTALLED_MANIFEST_REL,
                    "action": "manifest",
                    "reason": f"manifest write failed: {exc}",
                }
            )
            result.exit_code = 3
            return result
    result.exit_code = 0
    return result


# ---------------------------------------------------------------------------
# verify (drift against the installed manifest)
# ---------------------------------------------------------------------------


def verify_installed(target: Path, manifest: dict) -> Plan:
    """Classify the target against a manifest without writing anything."""
    validate_manifest(manifest)
    target = Path(os.path.realpath(target))
    items: list[PlanItem] = []
    for path in sorted(manifest["files"]):
        entry = manifest["files"][path]
        problem = path_problem(target, path)
        if problem is not None:
            items.append(_blocked_item(path, problem, inst=entry))
            continue
        observed = fingerprint(target / path)
        if observed.type == "missing":
            state = "missing"
            blocked = False
        elif observed.type != entry["type"]:
            state = "type-mismatch"
            blocked = False
        elif observed.sha256 != entry["sha256"]:
            state = "modified"
            blocked = False
        elif entry["type"] == "file" and observed.mode != entry["mode"]:
            state = "mode-drift"
            blocked = False
        else:
            state = "clean"
            blocked = False
        items.append(
            PlanItem(
                path=path,
                state=state,
                action="none",
                pack=entry.get("pack"),
                reason=None,
                blocked=blocked,
                inst=entry,
                current=observed,
            )
        )
    for path in manifest.get("local_overrides", []):
        items.append(
            PlanItem(
                path=path,
                state="local-override",
                reason="explicitly kept local",
            )
        )
    items.sort(key=lambda item: item.path)
    return Plan(
        target=target,
        manifest_kind=manifest["kind"],
        items=items,
        selection=list(manifest.get("selection", [])),
        source_manifest={},
        installed_manifest=manifest,
    )


def verify_exit_code(plan: Plan) -> int:
    if any(item.blocked for item in plan.items):
        return 2
    if any(item.state in ("missing", "modified", "type-mismatch", "mode-drift") for item in plan.items):
        return 1
    return 0


# ---------------------------------------------------------------------------
# Source-manifest integrity (apply must not trust a stale MANIFEST.json)
# ---------------------------------------------------------------------------


def source_drift(source_manifest: dict, source_root: Path, selection: list[str]) -> list[str]:
    """Problems where the source tree no longer matches the source manifest."""
    problems: list[str] = []
    for path, entry in source_manifest["files"].items():
        if entry["pack"] not in selection:
            continue
        source_path = source_root / entry["source"]
        try:
            if entry["type"] == "symlink":
                if not os.path.islink(source_path):
                    problems.append(f"{path}: source is no longer a symlink")
                    continue
                actual = sha256_hex(os.readlink(source_path).encode("utf-8"))
            else:
                if os.path.islink(source_path):
                    problems.append(f"{path}: source became a symlink")
                    continue
                actual = sha256_file(source_path)
        except OSError as exc:
            problems.append(f"{path}: cannot read source {entry['source']}: {exc}")
            continue
        if actual != entry["sha256"]:
            problems.append(f"{path}: source bytes differ from MANIFEST.json")
    return problems


__all__ = [
    "ApplyResult",
    "CHANGE_ACTIONS",
    "CONFLICT_STATES",
    "Fingerprint",
    "INSTALLED_MANIFEST_REL",
    "KIT_NAME",
    "KitError",
    "MANIFEST_NAME",
    "MANIFEST_NOTE",
    "ManifestError",
    "Plan",
    "PlanItem",
    "SCHEMA_VERSION",
    "STATE_DIR",
    "TRASH_REL",
    "apply_plan",
    "build_plan",
    "build_source_manifest",
    "find_extras",
    "fingerprint",
    "is_safe_rel",
    "load_kit_json",
    "load_manifest",
    "manifest_differences",
    "manifest_json",
    "path_problem",
    "read_version",
    "sha256_file",
    "sha256_hex",
    "source_drift",
    "validate_kit_json",
    "validate_manifest",
    "verify_exit_code",
    "verify_installed",
    "write_manifest_file",
]
