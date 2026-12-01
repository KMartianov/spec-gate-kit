#!/usr/bin/env python3
r"""Portability checker for the spec-gate kit.

Usage:
    python3 <config>/tools/gov/check_portability.py {paths|config|install}
    python3 <config>/tools/gov/check_portability.py <mode> --help
    python3 <config>/tools/gov/check_portability.py --help

Exit status: 0 -- clean; 1 -- a violation was found (details on stdout);
2 -- usage error / environment error.

Modes
-----

``paths``
    Hard check: fail (exit 1) when any shipped source file contains the
    author's machine-specific absolute-home literal.  The second, doctrinal
    clause of contract §3.2 (``~/.config/opencode`` "outside a doctrinal
    explanation") is operationalised as an *informational* scan: every
    occurrence is printed as ``note: file:line [kind]`` with a coarse kind
    (``code`` | ``data`` | ``doctrine`` | ``other``) and never affects the
    exit code -- all such occurrences in the kit are legitimate (the
    canonical exempt-path in ``spec-gate.ts``, the canonical install target
    in ``spec-new``/``install.sh``, doctrine prose and ``skills/**``).  The
    scanned set is ``config/**`` plus ``README.md``, ``install.sh`` and
    ``VERSION`` (absent optional files are not an error); generated caches
    and undecodable binaries are skipped, and the checker skips itself as a
    note target because it holds the pattern as a checked sample.

    In addition (contract ``portable-evidence-paths-p0`` §3.1) the ``spec``
    field of every ``verify/**/*.json`` is inspected *as JSON* (never by
    substring, so a home-absolute path inside a ``tail``/``note`` string
    cannot raise a false positive).  A home-absolute ``spec`` that points at
    an *active* contract is hard (exit 1); archive/notes, missing/unreadable
    files and unparseable JSON are informational ``note:
    <file> [evidence-inactive]`` only.

``config``
    Validates the shipped JSON snapshots (contract §3.2/§3.3):

    * ``examples/legacy/opencode.json``: ``permission.external_directory``
      must not mention ``~/.config/opencode/**`` or
      ``~/.local/share/opencode/**``, neither as a key nor as a value (the live
      configuration of the author must not appear in the legacy example);
    * ``examples/legacy/oh-my-opencode-slim.json``: every agent's
      ``permission.bash`` (under ``presets.*`` and under ``agents.*``) must be
      an object map, never a ``"allow"``/``"deny"`` string; a key naming one of
      the human-only CLIs ``spec-approve``, ``spec-revoke``, ``gate-off``,
      ``gate-on`` must map to ``"deny"``; and a wildcard ``"*": "allow"`` must
      deny all four explicitly (the live global-allow-plus-denies shape),
      otherwise the human-only CLIs stay reachable through the wildcard.

    Model names, prompts and MCP lists are deliberately not checked.

``install``
    Runs ``bash install.sh --target <mktemp -d> --select core,skills --apply``
    (cwd = kit root) and then checks the result the way a receiving project
    would; ``agents``/``agents-custom``/``skills-local`` are separate pack
    smokes.

    * the default action is a read-only plan (exit 1, nothing written);
    * the target layout is ``plugins/``, ``bin/``, ``tools/gov/``, ``command/``,
      ``templates/`` and ``.spec-gate-kit/manifest.json``;
    * ``<target>/tools/gov/kit.py verify --target <target>`` exits 0, i.e. the
      deployed tree can verify itself against the installed manifest;
    * the installed manifest is loaded with the kit's own validator (schema v1
      legacy and schema v2 accepted; the writer is v2), the selected packs
      (core + skills) are **complete** -- every fresh-source path of a selected
      pack is recorded -- and its canonical receipt
      (``source_manifest_sha256``) equals the fresh source payload digest;
    * one file is hashed independently of the manifest and ``bin/spec-status``
      carries the executable bit (there is deliberately no third verifier of
      every hash: completeness + receipt + one spot check is the claim);
    * the installer never creates ``.slim/`` nor leaks the kit's
      contracts/approvals into the receiving project;
    * ``--verify``, ``--adopt`` and the one-shot ``--select core`` smoke runs
      still succeed and do not narrow the installed selection.

    A deployed tree without ``install.sh`` (the installer is not shipped in
    targets) reports ``not applicable`` and exits 0.  The temporary target is
    always removed.

Only the Python standard library is used.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Repository layout
# ---------------------------------------------------------------------------
#
# The checker must run in two layouts:
#
#   kit     <repo>/config/tools/gov/check_portability.py
#   golden  <gold>/tools/gov/check_portability.py
#
# In both, the directory holding ``tools/gov`` is ``__file__.parents[2]``; it
# is the *config tree* (the root of the shipped configuration).  The kit nests
# that tree one level deeper under a directory literally named ``config``; a
# deployed golden dir does not, so hardcoding the kit depth (``parents[3]`` +
# ``/ "config"``) points outside the tree once deployed.  Detect the wrap
# instead of assuming it.
_HERE = Path(__file__).resolve()
_CONFIG_TREE = _HERE.parents[2]  # <X>/tools/gov/check_portability.py -> X
if _CONFIG_TREE.name == "config":
    REPO_ROOT = _CONFIG_TREE.parent  # kit: the config tree is <repo>/config
    CONFIG_DIR = _CONFIG_TREE
else:
    REPO_ROOT = _CONFIG_TREE  # golden: the config tree IS the root
    CONFIG_DIR = _CONFIG_TREE

#: Root-level files of the shipped kit that are not under ``config/**``.
PATHS_ROOT_FILES = ("README.md", "install.sh", "VERSION")

#: Generated/binary artifacts excluded from the text scan.
SKIP_DIR_NAMES = frozenset({"__pycache__", ".pytest_cache", ".git"})
SKIP_SUFFIXES = frozenset({".pyc", ".pyo", ".so", ".o", ".a"})

# --- config mode ------------------------------------------------------------

LEGACY_DIR = REPO_ROOT / "examples" / "legacy"
OPENCODE_JSON = LEGACY_DIR / "opencode.json"
SLIM_JSON = LEGACY_DIR / "oh-my-opencode-slim.json"

#: Must NOT appear (as a key or as a value) in ``permission.external_directory``.
FORBIDDEN_EXTERNAL_DIRS = ("~/.config/opencode/**", "~/.local/share/opencode/**")

#: Human-only CLIs that must never appear as keys of an agent's ``bash`` map.
HUMAN_ONLY_CLIS = ("spec-approve", "spec-revoke", "gate-off", "gate-on")

# --- install mode -----------------------------------------------------------

INSTALL_SH = REPO_ROOT / "install.sh"
#: Packs the portability install smoke asserts completeness for (spec §3.6).
INSTALL_SELECTION = ("core", "skills")

# --- evidence scan (contract portable-evidence-paths-p0 §3.1) ---------------

#: Per-check evidence records; only their JSON ``spec`` field is scanned.
VERIFY_DIR = REPO_ROOT / "verify"
#: The vendored governance helpers live next to this kit's CLIs.
SPEC_SCOPE_BIN = CONFIG_DIR / "bin"

#: Entries that must exist in a fresh ``install.sh --target DIR --apply`` installation.
INSTALL_EXPECTED = (
    "plugins",
    "bin",
    "tools/gov",
    "command",
    "templates",
    ".spec-gate-kit",
    "plugins/spec-gate.ts",
    "bin/spec-status",
    "bin/spec_scope.py",
    "tools/gov/kit.py",
    "command/spec-approve.md",
    "templates/spec-template.md",
    ".spec-gate-kit/manifest.json",
)
#: Which of them must be directories (the rest must be files).
INSTALL_DIRS = ("plugins", "bin", "tools/gov", "command", "templates", ".spec-gate-kit")

# --- exit codes (normative, contract §3.2) ---------------------------------

EXIT_OK = 0
EXIT_VIOLATION = 1
EXIT_ENV_ERROR = 2

# --- needles and note classification ----------------------------------------

#: The forbidden author-home literal, assembled from fragments so this file --
#: which is scanned by its own ``paths`` mode -- does not contain it verbatim.
FORBIDDEN_HOME = "/home/asd" + "cxfrt"

#: Doctrinal-clause pattern: reported as an informational note, never fatal.
NOTE_NEEDLE = "~/.config/opencode"

CODE_SUFFIXES = frozenset({".py", ".ts", ".sh", ".bash", ".js", ".mjs", ".cjs"})
DATA_SUFFIXES = frozenset({".json", ".jsonc", ".yaml", ".yml", ".toml", ".ini"})
DOCTRINE_SUFFIXES = frozenset({".md", ".mdx", ".txt", ".rst"})

# ---------------------------------------------------------------------------
# Help texts
# ---------------------------------------------------------------------------

USAGE = """Usage:
    python3 <config>/tools/gov/check_portability.py {paths|config|install|agents|skills}
    python3 <config>/tools/gov/check_portability.py <mode> --help
    python3 <config>/tools/gov/check_portability.py --help

Modes (all read-only; the kit itself is never modified):

  paths    Hard-fail (exit 1) on the author-specific absolute-home literal in
           config/**, README.md, install.sh, VERSION.  The doctrinal clause of
           contract §3.2 (~/.config/opencode "outside a doctrinal
           explanation") is executed as an INFORMATIONAL scan: such
           occurrences are printed as 'note: file:line [kind]' lines with a
           coarse kind (code|data|doctrine|other) and never affect the exit
           code.  Only the machine-specific literal is hard.
  config   Validate the shipped opencode.json / oh-my-opencode-slim.json
           snapshots (external_directory hardening; agent bash maps).
  install  Install core+skills into a temp target with install.sh, verify the
           deployed tree, and check completeness + the canonical receipt.
  agents   Validate built-in and custom agents packs: explicit includes,
           custom-agent example, prompt budget, and no machine-specific tokens.
  skills   Validate kit-specific skills and the optional local pack; reject
           vendored OMOS bundled skills and machine-specific tokens.

Exit status: 0 clean (or not applicable), 1 violation, 2 usage/environment error.
"""

PATHS_HELP = """Mode paths:
    python3 <config>/tools/gov/check_portability.py paths

  Hard failure (exit 1): the author's absolute-home literal in any scanned
  source file.  This is machine-specific and can never be portable.

  Doctrinal clause of contract §3.2, as interpreted: occurrences of
  '~/.config/opencode' are printed as informational
      note: <file>:<line> [kind]
  lines (kind: code | data | doctrine | other) and NEVER influence the exit
  code.  Rationale: every occurrence found in the kit is legitimate -- the
  canonical exempt path in spec-gate.ts, the canonical install target in
  spec-new/install.sh, doctrine prose and skills/**.  The checker skips
  itself as a note target (it holds the pattern as a checked sample).

  Scanned: config/** recursively plus README.md, install.sh, VERSION (absent
  optional files are not an error).  __pycache__/.pytest_cache/.git and
  undecodable binaries are skipped.

  Additionally the JSON 'spec' field of every verify/**/*.json is inspected
  (never a substring scan): a home-absolute 'spec' pointing at an ACTIVE
  contract is a hard violation (exit 1); inactive/archived evidence, a missing
  or non-string 'spec', and unparseable JSON are informational
      note: <file> [evidence-inactive]
  lines only and never change the exit code.
"""

CONFIG_HELP = """Mode config:
    python3 <config>/tools/gov/check_portability.py config

  Checks the legacy JSON examples (exit 1 on any violation, 'file: reason'
  lines on stdout):

    examples/legacy/opencode.json
        permission.external_directory must not mention
        '~/.config/opencode/**' or '~/.local/share/opencode/**', neither as a
        key nor as a value.
    examples/legacy/oh-my-opencode-slim.json
        every agent's permission.bash (under presets.* and under agents.*)
        must be an object map, never an "allow"/"deny" string; a key naming a
        human-only CLI (spec-approve, spec-revoke, gate-off, gate-on) must map
        to "deny"; a wildcard "*": "allow" must deny all four explicitly.

  Model names, prompts and MCP lists are not checked.  The legacy examples are
  not shipped into targets; an installed tree reports 'not applicable'.
"""

INSTALL_HELP = """Mode install:
    python3 <config>/tools/gov/check_portability.py install

  Runs, from the kit checkout:

      bash install.sh --target <mktemp -d>                  (read-only plan)
      bash install.sh --target <tmp> --select core,skills --apply

  and then checks the installed target the way a receiving project would:

    * layout: plugins/, bin/**, tools/gov/, command/, templates/ and
      .spec-gate-kit/manifest.json (the installer is not shipped in targets);
      optional packs add skills/** (skills and skills-local) and
      oh-my-opencode-slim/** (agents and agents-custom); the smoke selects
      core+skills;
    * `python3 <target>/tools/gov/kit.py verify --target <target>` exits 0;
    * the installed manifest loads through the kit's own validator (schema v1
      legacy and schema v2 are accepted; the writer is v2, kind=installed);
    * the selected packs (core + skills) are complete: every fresh-source path
      of a selected pack is recorded in the installed manifest;
    * the canonical receipt (source_manifest_sha256) equals the digest of the
      fresh source payload;
    * one file is hashed independently of the manifest and bin/spec-status is
      executable;
    * .slim/ is absent: the kit's contracts and approvals never leak into the
      receiving project;
    * the default plan writes nothing, and the --verify / --adopt /
      --select core smoke runs do not narrow the installed selection.

  There is deliberately no third verifier of every hash: completeness + the
  receipt + one independent spot check is the whole claim.

  A deployed tree without install.sh reports 'not applicable' and exits 0.
  The temporary target is always removed (success or failure).
"""

AGENTS_HELP = """Mode agents:
    python3 <config>/tools/gov/check_portability.py agents

  Validates the built-in and custom ``agents`` packs:

    * ``agents`` contains exactly the five built-in appends;
    * ``agents-custom`` contains exactly the five custom appends;
    * the packs do not overlap and ``docs-writer`` is absent from default;
    * ``custom-agents.example.json`` defines every custom agent and gives it
      ``model`` or ``inheritModelFrom``;
    * every included file exists in ``config/oh-my-opencode-slim/``;
    * ``orchestrator_append.md`` is at most the hard prompt budget;
    * ``librarian_append.md`` is absent and no machine-specific tokens
      (author home, ``uv-ml-base``, legacy preset, provider key names) appear.

  Model names, project-owned snapshots and the live ``AGENTS.md`` are not
  checked here; they are not installed by this pack.
"""

SKILLS_HELP = """Mode skills:
    python3 <config>/tools/gov/check_portability.py skills

  Validates the skill packs:

    * ``config/skills`` contains exactly the four kit-specific skills
      (communication, handoff, spec-gate, synthesis);
    * ``config/skills-local`` contains the nine optional local skills;
    * no OMOS bundled skill is vendored (it would shadow the current upstream
      registration);
    * every skill has ``SKILL.md`` and no machine-specific tokens;
    * ``spec-gate`` does not hardcode the live spec-approve path.
"""

MODE_USAGE = {
    "paths": PATHS_HELP,
    "config": CONFIG_HELP,
    "install": INSTALL_HELP,
    "agents": AGENTS_HELP,
    "skills": SKILLS_HELP,
}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def load_json(path: Path) -> object | None:
    """Parse a JSON file; ``None`` on any read/parse failure."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _is_skipped(path: Path) -> bool:
    if path.suffix in SKIP_SUFFIXES:
        return True
    return any(part in SKIP_DIR_NAMES for part in path.relative_to(REPO_ROOT).parts)


def iter_scan_targets() -> list[Path]:
    """Every source file ``paths`` must scan: ``config/**`` + optional root files."""
    targets: list[Path] = []
    if CONFIG_DIR.is_dir():
        targets.extend(
            path
            for path in sorted(CONFIG_DIR.rglob("*"))
            if path.is_file() and not _is_skipped(path)
        )
    for name in PATHS_ROOT_FILES:
        path = REPO_ROOT / name
        if path.is_file() and not _is_skipped(path):
            targets.append(path)
    return targets


def _lines_of(path: Path) -> list[str] | None:
    """Source lines of a text file; ``None`` for unreadable/binary files."""
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def find_needle(path: Path, needle: str) -> list[int]:
    """1-based line numbers containing ``needle``; [] for binaries."""
    lines = _lines_of(path)
    if lines is None:
        return []
    return [number for number, line in enumerate(lines, 1) if needle in line]


def classify_note(path: Path) -> str:
    """Coarse artifact kind for an informational ``~/.config/opencode`` note."""
    if path.suffix in CODE_SUFFIXES:
        return "code"
    if path.suffix in DATA_SUFFIXES:
        return "data"
    if path.suffix in DOCTRINE_SUFFIXES:
        return "doctrine"
    if path.parent == CONFIG_DIR / "bin":  # extensionless CLI scripts
        return "code"
    return "other"


def _string_values(node: object) -> list[str]:
    """Every string reachable from ``node`` through dict values / lists."""
    out: list[str] = []
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, list):
        for item in node:
            out.extend(_string_values(item))
    elif isinstance(node, dict):
        for item in node.values():
            out.extend(_string_values(item))
    return out


# ---------------------------------------------------------------------------
# Evidence scan (contract portable-evidence-paths-p0 §3.1)
# ---------------------------------------------------------------------------


def _spec_scope_module() -> object | None:
    """The vendored ``spec_scope`` helper, or ``None`` when unimportable.

    ``spec_scope.py`` is a stdlib-only sibling of this checker (in
    ``config/bin``); importing it keeps the activity predicate identical to
    the governance tools (dual-accept ``norm_spec_path`` + ``is_active_spec``).
    When the import is unavailable the scan degrades to the minimal vendored
    fallback of :func:`_evidence_spec_active`.
    """
    bin_dir = str(SPEC_SCOPE_BIN)
    if bin_dir not in sys.path:
        sys.path.insert(0, bin_dir)
    try:
        import spec_scope  # type: ignore[import-not-found]
    except ImportError:
        return None
    return spec_scope


def _evidence_spec_active(root: Path, recorded: object, scope_module: object | None) -> bool:
    """True iff ``recorded`` names an *existing active* contract (GOV-3).

    Active = the spec file exists and lies directly in ``<root>/.slim/spec``;
    ``archive/**``/``notes/**`` and missing files are inactive.  The primary
    path reuses the governance helpers (dual-accept); the fallback inlines the
    same predicate for a tree where ``config/bin/spec_scope.py`` is absent.
    """
    if scope_module is not None:
        spec = scope_module.norm_spec_path(root, recorded)
        try:
            if not spec.is_file():
                return False
        except OSError:
            return False
        return bool(scope_module.is_active_spec(root, spec))
    # Vendored fallback: parent == <root>/.slim/spec and the file exists.
    if not isinstance(recorded, str) or not recorded:
        return False
    try:
        candidate = Path(recorded).expanduser()
        if not candidate.is_absolute():
            candidate = root / candidate
        candidate = candidate.resolve()
        spec_dir = (root / ".slim" / "spec").resolve()
    except (OSError, RuntimeError, ValueError):
        return False
    try:
        if not candidate.is_file():
            return False
        return candidate.parent == spec_dir
    except OSError:
        return False


def scan_evidence() -> tuple[list[str], list[str]]:
    """Field-level scan of ``verify/**/*.json``; returns (violations, notes).

    Only the JSON ``spec`` value is inspected (never the raw bytes), so a
    home-absolute path inside a ``tail`` log or a ``note`` string cannot raise
    a false positive.  A home-absolute ``spec`` is hard **only** when it points
    at an active contract; every other case (inactive/archived, ``notes/**``,
    missing file, absent/non-string ``spec``, unparseable JSON) is a note.
    An active, portable record is clean: neither a violation nor a note.
    """
    violations: list[str] = []
    notes: list[str] = []
    if not VERIFY_DIR.is_dir():
        return violations, notes
    scope_module = _spec_scope_module()
    for path in sorted(VERIFY_DIR.rglob("*.json")):
        if not path.is_file() or _is_skipped(path):
            continue
        rel = path.relative_to(REPO_ROOT).as_posix()
        doc = load_json(path)
        if not isinstance(doc, dict) or not isinstance(doc.get("spec"), str):
            notes.append(f"note: {rel} [evidence-inactive]")
            continue
        recorded = doc["spec"]
        active = _evidence_spec_active(REPO_ROOT, recorded, scope_module)
        if active and FORBIDDEN_HOME in recorded:
            violations.append(f"{rel} [active-evidence]")
        elif not active:
            notes.append(f"note: {rel} [evidence-inactive]")
    return violations, notes


# ---------------------------------------------------------------------------
# Mode: paths
# ---------------------------------------------------------------------------


def mode_paths() -> int:
    """Hard-scan for the author-home literal; note-scan the doctrinal pattern."""
    checker = Path(__file__).resolve()
    violations: list[str] = []
    notes: list[str] = []
    for path in iter_scan_targets():
        rel = path.relative_to(REPO_ROOT).as_posix()
        violations.extend(f"{rel}:{number}" for number in find_needle(path, FORBIDDEN_HOME))
        if path.resolve() == checker:
            continue  # this file holds NOTE_NEEDLE as a checked sample
        notes.extend(
            f"note: {rel}:{number} [{classify_note(path)}]"
            for number in find_needle(path, NOTE_NEEDLE)
        )
    source_violations = len(violations)
    evidence_violations, evidence_notes = scan_evidence()
    violations.extend(evidence_violations)
    notes.extend(evidence_notes)
    for violation in violations:
        print(violation)
    for note in notes:
        print(note)
    if violations:
        print(
            f"check_portability: paths: FAIL ({source_violations} occurrence(s) of the "
            f"author-specific absolute-home literal in shipped sources; "
            f"{len(evidence_violations)} active evidence record(s) with a home-absolute "
            f"'spec' field; the kit must not reference the author's machine; "
            f"{len(notes)} note(s) are informational)"
        )
        return EXIT_VIOLATION
    print(
        f"check_portability: paths: clean ({len(notes)} informational note(s): "
        f"'{NOTE_NEEDLE}' occurrences and inactive/absent evidence)"
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# Mode: config
# ---------------------------------------------------------------------------


def _check_opencode(doc: object) -> list[str]:
    if not isinstance(doc, dict):
        return ["top-level JSON value is not an object"]
    permission = doc.get("permission")
    if not isinstance(permission, dict):
        return ["'permission' is missing or not an object"]
    external = permission.get("external_directory")
    if not isinstance(external, dict):
        return ["permission.external_directory is missing or not an object"]
    problems: list[str] = []
    for key, value in external.items():
        if key in FORBIDDEN_EXTERNAL_DIRS:
            problems.append(
                f"permission.external_directory contains the live-config directory "
                f"{key!r} as a key"
            )
        for found in _string_values(value):
            if found in FORBIDDEN_EXTERNAL_DIRS:
                problems.append(
                    f"permission.external_directory[{key!r}] contains the live-config "
                    f"directory {found!r} as a value (it must not appear at all)"
                )
    return problems


def _human_cli_in_key(key: str) -> str | None:
    """A human-only CLI name mentioned by a bash-map key (substring-safe)."""
    for name in HUMAN_ONLY_CLIS:
        if name in key:
            return name
    return None


def _denied_human_clis(bash: dict) -> set[str]:
    """Human-only CLIs explicitly mapped to ``deny`` by some key of a bash map."""
    return {
        name
        for key, value in bash.items()
        if value == "deny"
        for name in HUMAN_ONLY_CLIS
        if name in str(key)
    }


def _check_bash_map(json_path: str, bash: object) -> list[str]:
    if not isinstance(bash, dict):
        return [
            f"{json_path}.permission.bash is {type(bash).__name__} ({bash!r}); "
            f"an object map is required (a bare \"allow\"/\"deny\" string would "
            f"erase the global denies)"
        ]
    problems: list[str] = []
    denied = _denied_human_clis(bash)
    for key, value in bash.items():
        key_text = str(key)
        if key_text == "*" and value == "allow":
            # A global allow is the live-config shape (deny-list, not allow-list),
            # so it is acceptable only with an explicit deny for every human-only
            # CLI; otherwise the wildcard makes them reachable.
            missing = [name for name in HUMAN_ONLY_CLIS if name not in denied]
            if missing:
                problems.append(
                    f"{json_path}.permission.bash grants a wildcard allow without "
                    f"denying the human-only CLI(s) {', '.join(missing)}; "
                    "they are reachable"
                )
        name = _human_cli_in_key(key_text)
        if name is not None and value != "deny":
            problems.append(
                f"{json_path}.permission.bash grants the human-only CLI {name!r} "
                f"(key {key!r}, value {value!r})"
            )
    return problems


def _check_agent(json_path: str, node: object) -> list[str]:
    """Bash-shape checks for one agent-shaped node; [] when nothing is set."""
    if not isinstance(node, dict):
        return []
    permission = node.get("permission")
    if permission is None:
        return []
    if not isinstance(permission, dict):
        return [f"{json_path}.permission is {type(permission).__name__}; an object is required"]
    if "bash" not in permission:
        return []
    return _check_bash_map(json_path, permission["bash"])


def _check_slim(doc: object) -> list[str]:
    if not isinstance(doc, dict):
        return ["top-level JSON value is not an object"]
    problems: list[str] = []
    # Both spellings are accepted defensively: `presets` (plural container)
    # and a future object-shaped `preset`.
    for container_name in ("presets", "preset"):
        container = doc.get(container_name)
        if container is None:
            continue
        if not isinstance(container, dict):
            if container_name == "preset":
                continue  # `preset` is a selector string in the shipped schema
            problems.append(
                f"{container_name} is {type(container).__name__}; an object of agents is expected"
            )
            continue
        for preset_name, preset in container.items():
            if not isinstance(preset, dict):
                continue
            # A preset may carry a preset-wide permission.bash of its own ...
            problems.extend(_check_agent(f"{container_name}.{preset_name}", preset))
            # ... and every agent entry inside it is checked separately.
            for agent_name, agent in preset.items():
                problems.extend(
                    _check_agent(f"{container_name}.{preset_name}.{agent_name}", agent)
                )
    agents = doc.get("agents")
    if agents is not None:
        if not isinstance(agents, dict):
            problems.append(
                f"agents is {type(agents).__name__}; an object of agents is expected"
            )
        else:
            for agent_name, agent in agents.items():
                problems.extend(_check_agent(f"agents.{agent_name}", agent))
    return problems


def mode_config() -> int:
    """Validate the hardened legacy JSON examples (contract §3.2/§3.3)."""
    if not OPENCODE_JSON.is_file() and not SLIM_JSON.is_file():
        print("check_portability: config: not applicable (legacy examples are not shipped)")
        return EXIT_OK
    problems: list[str] = []
    for path, checker in ((OPENCODE_JSON, _check_opencode), (SLIM_JSON, _check_slim)):
        rel = path.relative_to(REPO_ROOT).as_posix()
        doc = load_json(path)
        if doc is None:
            problems.append(f"{rel}: cannot read or parse the legacy JSON example")
            continue
        problems.extend(f"{rel}: {reason}" for reason in checker(doc))
    for problem in problems:
        print(problem)
    if problems:
        print(f"check_portability: config: FAIL ({len(problems)} violation(s))")
        return EXIT_VIOLATION
    print("check_portability: config: clean")
    return EXIT_OK


# ---------------------------------------------------------------------------
# Mode: install
# ---------------------------------------------------------------------------


def _tail(text: str, limit: int = 1500) -> str:
    stripped = (text or "").strip()
    return stripped[-limit:]


def _kit_manifest():
    """The sibling ``kit_manifest`` module (stdlib only), imported lazily."""
    gov_dir = str(_HERE.parent)
    if gov_dir not in sys.path:
        sys.path.insert(0, gov_dir)
    import kit_manifest  # type: ignore[import-not-found]

    return kit_manifest


def _run_installer(target: Path, *action: str) -> tuple[int | None, str, str]:
    """Run ``bash install.sh --target target ...``; rc=None on an OSError."""
    try:
        proc = subprocess.run(
            ["bash", str(INSTALL_SH), "--target", str(target), *action],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return None, "", str(exc)
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def _installed_layout_problems(target: Path) -> list[str]:
    problems: list[str] = []
    for rel in INSTALL_EXPECTED:
        entry = target / rel
        if rel in INSTALL_DIRS:
            if not entry.is_dir():
                problems.append(f"missing directory {rel}/")
        elif not entry.is_file():
            problems.append(f"missing file {rel}")
    if (target / ".slim").exists():
        problems.append(
            ".slim/ was created; the installer must not leak the kit's "
            "contracts/approvals into the receiving project"
        )
    bin_status = target / "bin" / "spec-status"
    if bin_status.is_file() and not (bin_status.stat().st_mode & 0o111):
        problems.append("bin/spec-status is not executable")
    return problems


def _deployed_verify_problem(target: Path) -> str | None:
    """Run the deployed ``tools/gov/kit.py verify`` (spec §3.6)."""
    kit_py = target / "tools" / "gov" / "kit.py"
    if not kit_py.is_file():
        return "missing tools/gov/kit.py; the deployed tree cannot verify itself"
    try:
        proc = subprocess.run(
            [sys.executable, str(kit_py), "verify", "--target", str(target)],
            cwd=str(target),
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return f"cannot run the deployed kit.py: {exc}"
    if proc.returncode != 0:
        return (
            f"deployed kit.py verify exited {proc.returncode}: "
            f"{_tail((proc.stdout or '') + (proc.stderr or ''))!r}"
        )
    return None


def _manifest_problems(
    km, target: Path, source: dict, installed: dict | None
) -> list[str]:
    """Completeness + receipt + one independent hash, never a third verifier."""
    if installed is None:
        return ["installed manifest is missing"]
    problems: list[str] = []
    schema = installed.get("schema_version")
    if schema not in (1, 2):
        problems.append(f"installed manifest schema_version {schema!r} is not 1 or 2")
    if installed.get("kind") != "installed":
        problems.append("installed manifest kind is not 'installed'")
    if (
        not isinstance(installed.get("kit"), dict)
        or installed["kit"].get("name") != source.get("kit", {}).get("name")
    ):
        problems.append("installed manifest kit.name does not match the source kit")
    try:
        missing = km.completeness_problems(
            source, installed, list(INSTALL_SELECTION)
        )
    except km.KitError as exc:
        problems.append(f"cannot check completeness: {exc}")
    else:
        if missing:
            shown = "; ".join(missing[:3])
            more = f" (+{len(missing) - 3} more)" if len(missing) > 3 else ""
            problems.append(f"selected packs are incomplete: {shown}{more}")
    if schema == 2:
        receipt = installed.get("source_manifest_sha256")
        if receipt != km.source_manifest_digest(source):
            problems.append(
                "installed manifest source_manifest_sha256 does not match the "
                "fresh source payload"
            )
    # One independently hashed file: the manifest is not its own witness.
    rel = "plugins/spec-gate.ts"
    path = target / rel
    entry = installed.get("files", {}).get(rel)
    if not isinstance(entry, dict):
        problems.append(f"installed manifest has no entry for {rel}")
    elif not path.is_file():
        problems.append(f"missing {rel}")
    elif entry.get("sha256") != hashlib.sha256(path.read_bytes()).hexdigest():
        problems.append(f"independent hash mismatch for {rel}")
    return problems


def _install_smoke_problems(km, target: Path, installed: dict | None) -> list[str]:
    """``--verify`` / ``--adopt`` / one-shot ``--select core`` (spec §3.6)."""
    problems: list[str] = []
    for action in (("--verify",), ("--adopt",)):
        returncode, out, err = _run_installer(target, *action)
        if returncode != 0:
            problems.append(
                f"install.sh {' '.join(action)} exited {returncode}: "
                f"{_tail(out + err)!r}"
            )
    returncode, out, err = _run_installer(target, "--select", "core")
    if returncode != 0:
        problems.append(
            f"install.sh --select core exited {returncode}: {_tail(out + err)!r}"
        )
    if "one-shot" not in err:
        problems.append("--select core did not warn that it is a one-shot filter")
    try:
        after = km.load_installed(target)
    except km.KitError as exc:
        problems.append(f"installed manifest became unreadable after the smoke runs: {exc}")
    else:
        if (
            after is not None
            and installed is not None
            and after.get("selection") != installed.get("selection")
        ):
            problems.append(
                "--select core narrowed the installed selection; --select must be "
                "a one-shot filter"
            )
    return problems


def mode_install() -> int:
    """Install into a temp target and verify the result (spec §3.6)."""
    if not INSTALL_SH.is_file():
        print(
            "install: not applicable (install.sh is not shipped in a deployed "
            "tree; run this mode from the kit checkout)"
        )
        print("check_portability: install: not applicable")
        return EXIT_OK

    km = _kit_manifest()
    try:
        source = km.build_source_manifest(REPO_ROOT)
    except km.KitError as exc:
        print(f"install: cannot build the fresh source manifest: {exc}")
        print("check_portability: install: FAIL (1 violation(s))")
        return EXIT_VIOLATION

    try:
        workdir = Path(tempfile.mkdtemp(prefix="spec-gate-kit-install-"))
    except OSError as exc:
        print(
            f"check_portability: install: environment error: cannot create a temp "
            f"target: {exc}",
            file=sys.stderr,
        )
        return EXIT_ENV_ERROR

    target = workdir / "target"
    empty = workdir / "empty-target"
    problems: list[str] = []
    try:
        # The default action is a read-only plan: exit 1, no writes at all.
        returncode, out, err = _run_installer(empty)
        if returncode is None:
            print(
                f"check_portability: install: environment error: cannot run "
                f"'bash {INSTALL_SH}': {err}",
                file=sys.stderr,
            )
            return EXIT_ENV_ERROR
        if returncode != EXIT_VIOLATION:
            problems.append(
                f"default plan exited {returncode} (expected 1: changes planned); "
                f"output tail: {_tail(out + err)!r}"
            )
        if empty.exists():
            problems.append("the default plan wrote to the target; it must be read-only")

        selection = ",".join(INSTALL_SELECTION)
        returncode, out, err = _run_installer(target, "--select", selection, "--apply")
        if returncode != 0:
            problems.append(
                f"install.sh --select {selection} --apply exited {returncode}; "
                f"output tail: {_tail(out + err)!r}"
            )
        else:
            # Dependent assertions only make sense on a successful install.
            problems.extend(_installed_layout_problems(target))

            verify_problem = _deployed_verify_problem(target)
            if verify_problem:
                problems.append(verify_problem)

            try:
                installed = km.load_installed(target)
            except km.KitError as exc:
                problems.append(f"installed manifest is not valid: {exc}")
                installed = None
            problems.extend(_manifest_problems(km, target, source, installed))
            problems.extend(_install_smoke_problems(km, target, installed))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)

    for problem in problems:
        print(f"install: {problem}")
    if problems:
        print(f"check_portability: install: FAIL ({len(problems)} violation(s))")
        return EXIT_VIOLATION
    print(
        "check_portability: install: clean "
        f"(core+skills verified, receipt and completeness match; temp target removed)"
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# Mode: agents
# ---------------------------------------------------------------------------

AGENTS_DIR = CONFIG_DIR / "oh-my-opencode-slim"
AGENTS_PROMPT_BUDGET = 6144
AGENTS_BUILTIN = (
    "orchestrator_append.md",
    "explorer_append.md",
    "oracle_append.md",
    "fixer_append.md",
    "council_append.md",
)
AGENTS_CUSTOM = (
    "docs-writer_append.md",
    "cpp-expert_append.md",
    "python-expert_append.md",
    "math-verifier_append.md",
    "ml-expert_append.md",
)
AGENTS_FORBIDDEN_FILES = ("librarian_append.md",)
AGENTS_FORBIDDEN_TOKENS = (
    "big-pickle",
    "uv-ml-base",
    "OPENROUTER_API_KEY",
    "~/ml_base",
    "librarian",
)
CUSTOM_AGENTS_EXAMPLE = CONFIG_DIR / "templates" / "custom-agents.example.json"

SKILLS_DIR = CONFIG_DIR / "skills"
SKILLS_LOCAL_DIR = CONFIG_DIR / "skills-local"
SKILLS_REQUIRED = ("communication", "handoff", "spec-gate", "synthesis")
SKILLS_LOCAL_REQUIRED = (
    "cpp-profiling",
    "cpp-python-interop",
    "cpp-sanitizers",
    "ml-experiment",
    "modern-cmake",
    "notebook-verify",
    "project-brief",
    "scientific-python",
    "sympy-verify",
)
SKILLS_BUNDLED = (
    "ai-estimates",
    "clonedeps",
    "codemap",
    "deanchor",
    "deepwork",
    "oh-my-opencode-slim",
    "reflect",
    "simplify",
    "step-back",
    "verification-planning",
    "worktrees",
)
SKILLS_FORBIDDEN_TOKENS = (
    "librarian",
    "uv-ml-base",
    "~/ml_base",
    "big-pickle",
    "opencode-go",
)


def _pack_include(kit: object, name: str) -> list[object] | None:
    if not isinstance(kit, dict):
        return None
    packs = kit.get("packs")
    pack = packs.get(name) if isinstance(packs, dict) else None
    include = pack.get("include") if isinstance(pack, dict) else None
    return include if isinstance(include, list) else None


def _check_agent_pack(
    label: str,
    include: list[object] | None,
    expected: tuple[str, ...],
    problems: list[str],
    *,
    default: bool,
) -> None:
    if not include:
        problems.append(f"kit.json: packs.{label}.include must be a non-empty list")
        return
    if "*.md" in include:
        problems.append(f"kit.json: {label} include must be explicit, not '*.md'")
    names = [name for name in include if isinstance(name, str)]
    if len(names) != len(include):
        problems.append(f"kit.json: {label} include has non-string entries")
    missing = set(expected) - set(names)
    extra = set(names) - set(expected)
    for name in sorted(missing):
        problems.append(f"kit.json: {label} include is missing {name}")
    for name in sorted(extra):
        problems.append(f"kit.json: {label} include has unexpected entry {name!r}")
    for name in names:
        if not name.endswith("_append.md"):
            problems.append(f"kit.json: {label} include has non-append entry {name!r}")
            continue
        if "librarian" in name:
            problems.append(f"kit.json: retired agent entry {name}")
            continue
        path = AGENTS_DIR / name
        if not path.is_file():
            problems.append(f"{path.relative_to(REPO_ROOT).as_posix()}: missing")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{path.relative_to(REPO_ROOT).as_posix()}: unreadable: {exc}")
            continue
        for token in (FORBIDDEN_HOME, *AGENTS_FORBIDDEN_TOKENS):
            if token and token in text:
                problems.append(
                    f"{path.relative_to(REPO_ROOT).as_posix()}: forbidden token {token!r}"
                )
        if default and "docs-writer" in text:
            problems.append(
                f"{path.relative_to(REPO_ROOT).as_posix()}: default pack references custom agent docs-writer"
            )


def _check_custom_example(problems: list[str]) -> None:
    if not CUSTOM_AGENTS_EXAMPLE.is_file():
        problems.append(
            f"{CUSTOM_AGENTS_EXAMPLE.relative_to(REPO_ROOT).as_posix()}: missing"
        )
        return
    doc = load_json(CUSTOM_AGENTS_EXAMPLE)
    if not isinstance(doc, dict) or not isinstance(doc.get("agents"), dict):
        problems.append(
            f"{CUSTOM_AGENTS_EXAMPLE.relative_to(REPO_ROOT).as_posix()}: "
            "expected a top-level agents object"
        )
        return
    names = set(doc["agents"])
    expected = {name.removesuffix("_append.md") for name in AGENTS_CUSTOM}
    for name in sorted(expected - names):
        problems.append(f"custom-agents.example.json: missing {name}")
    for name in sorted(names - expected):
        problems.append(f"custom-agents.example.json: unexpected {name}")
    for name, node in doc["agents"].items():
        if not isinstance(node, dict):
            problems.append(f"custom-agents.example.json: agents.{name} is not an object")
            continue
        model = node.get("model")
        inherit = node.get("inheritModelFrom")
        if model is None and inherit is None:
            problems.append(
                f"custom-agents.example.json: agents.{name} needs model or inheritModelFrom"
            )
        if model is not None and (not isinstance(model, str) or not model.strip()):
            problems.append(
                f"custom-agents.example.json: agents.{name}.model must be a non-empty string"
            )
        if inherit is not None and inherit not in ("session", "orchestrator"):
            problems.append(
                f"custom-agents.example.json: agents.{name}.inheritModelFrom must be "
                "'session' or 'orchestrator'"
            )
        skills = node.get("skills")
        if skills is not None and (
            not isinstance(skills, list)
            or any(not isinstance(skill, str) or not skill for skill in skills)
        ):
            problems.append(
                f"custom-agents.example.json: agents.{name}.skills must be a list of names"
            )
        if not isinstance(node.get("orchestratorPrompt"), str) or not node["orchestratorPrompt"].strip():
            problems.append(
                f"custom-agents.example.json: agents.{name}.orchestratorPrompt is empty"
            )
        if name == "math-verifier":
            permission = node.get("permission")
            if not isinstance(permission, dict) or permission.get("edit") != "deny":
                problems.append(
                    "custom-agents.example.json: math-verifier.permission.edit must be 'deny'"
                )


def _check_custom_content(problems: list[str]) -> None:
    texts: list[str] = []
    for name in AGENTS_CUSTOM:
        path = AGENTS_DIR / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if len(text.strip()) < 300:
            problems.append(
                f"{path.relative_to(REPO_ROOT).as_posix()}: role append is too thin "
                "(<300 bytes); custom agent would be generic"
            )
        texts.append(text)
    if texts and len(set(texts)) != len(texts):
        problems.append("agents-custom: role appends must not be byte-identical")


def mode_agents() -> int:
    """Validate the built-in and custom ``agents`` packs."""
    kit_path = REPO_ROOT / "kit.json"
    if not kit_path.is_file():
        print("check_portability: agents: not applicable (kit.json is not shipped)")
        return EXIT_OK
    problems: list[str] = []
    kit = load_json(kit_path)
    if not isinstance(kit, dict):
        problems.append("kit.json: cannot read or parse")
    else:
        packs = kit.get("packs") if isinstance(kit.get("packs"), dict) else {}
        for label in ("agents", "agents-custom"):
            pack = packs.get(label) if isinstance(packs, dict) else None
            target = pack.get("target") if isinstance(pack, dict) else None
            if target != "oh-my-opencode-slim":
                problems.append(
                    f"kit.json: packs.{label}.target must be 'oh-my-opencode-slim'"
                )
        builtin = _pack_include(kit, "agents")
        custom = _pack_include(kit, "agents-custom")
        _check_agent_pack("agents", builtin, AGENTS_BUILTIN, problems, default=True)
        _check_agent_pack("agents-custom", custom, AGENTS_CUSTOM, problems, default=False)
        if builtin and custom:
            overlap = set(builtin) & set(custom)
            for name in sorted(overlap):
                problems.append(f"kit.json: {name!r} appears in both agents and agents-custom")

    for name in AGENTS_FORBIDDEN_FILES:
        path = AGENTS_DIR / name
        if path.exists():
            problems.append(f"{path.relative_to(REPO_ROOT).as_posix()}: retired file present")

    orchestrator = AGENTS_DIR / "orchestrator_append.md"
    if orchestrator.is_file():
        size = orchestrator.stat().st_size
        if size > AGENTS_PROMPT_BUDGET:
            problems.append(
                f"{orchestrator.relative_to(REPO_ROOT).as_posix()}: {size} bytes "
                f"exceeds budget {AGENTS_PROMPT_BUDGET}"
            )
    _check_custom_example(problems)
    _check_custom_content(problems)

    for problem in problems:
        print(problem)
    if problems:
        print(f"check_portability: agents: FAIL ({len(problems)} violation(s))")
        return EXIT_VIOLATION
    size = orchestrator.stat().st_size if orchestrator.is_file() else 0
    print(
        "check_portability: agents: clean "
        f"({len(AGENTS_BUILTIN)} built-in + {len(AGENTS_CUSTOM)} custom appends, "
        f"orchestrator={size} bytes)"
    )
    return EXIT_OK


def _skill_dirs(path: Path) -> list[str]:
    if not path.is_dir():
        return []
    return sorted(
        child.name
        for child in path.iterdir()
        if child.is_dir() and not child.name.startswith(".")
    )


def _check_skill_tree(path: Path, expected: tuple[str, ...], label: str, problems: list[str]) -> None:
    actual = _skill_dirs(path)
    for name in sorted(set(expected) - set(actual)):
        problems.append(f"{path.relative_to(REPO_ROOT).as_posix()}: missing skill {name}")
    for name in sorted(set(actual) - set(expected)):
        hint = " (OMOS bundled skill must not be vendored)" if name in SKILLS_BUNDLED else ""
        problems.append(
            f"{path.relative_to(REPO_ROOT).as_posix()}: unexpected skill {name}{hint}"
        )
    for name in actual:
        skill = path / name / "SKILL.md"
        if not skill.is_file():
            problems.append(f"{skill.relative_to(REPO_ROOT).as_posix()}: missing")
            continue
        try:
            text = skill.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{skill.relative_to(REPO_ROOT).as_posix()}: unreadable: {exc}")
            continue
        for token in (FORBIDDEN_HOME, *SKILLS_FORBIDDEN_TOKENS):
            if token and token in text:
                problems.append(
                    f"{skill.relative_to(REPO_ROOT).as_posix()}: forbidden token {token!r}"
                )
        front = text.split("---", 2)
        if len(front) < 3 or not re.search(rf"(?m)^name:\s*{re.escape(name)}\s*$", front[1]):
            problems.append(f"{skill.relative_to(REPO_ROOT).as_posix()}: frontmatter name mismatch")
        if len(front) >= 3 and not re.search(r"(?m)^description:\s*\S", front[1]):
            problems.append(f"{skill.relative_to(REPO_ROOT).as_posix()}: missing description")
        if label == "skills" and name == "spec-gate" and "~/.config/opencode/bin" in text:
            problems.append(
                f"{skill.relative_to(REPO_ROOT).as_posix()}: hardcodes the live spec-approve path"
            )


def mode_skills() -> int:
    """Validate the kit-specific and optional local skill packs."""
    kit_path = REPO_ROOT / "kit.json"
    if not kit_path.is_file():
        print("check_portability: skills: not applicable (kit.json is not shipped)")
        return EXIT_OK
    problems: list[str] = []
    kit = load_json(kit_path)
    if not isinstance(kit, dict):
        problems.append("kit.json: cannot read or parse")
    else:
        packs = kit.get("packs")
        for name, expected_source in (
            ("skills", "config/skills"),
            ("skills-local", "config/skills-local"),
        ):
            pack = packs.get(name) if isinstance(packs, dict) else None
            source = pack.get("source") if isinstance(pack, dict) else None
            target = pack.get("target") if isinstance(pack, dict) else None
            if source != expected_source:
                problems.append(f"kit.json: packs.{name}.source must be {expected_source!r}")
            if target != "skills":
                problems.append(f"kit.json: packs.{name}.target must be 'skills'")
    _check_skill_tree(SKILLS_DIR, SKILLS_REQUIRED, "skills", problems)
    _check_skill_tree(SKILLS_LOCAL_DIR, SKILLS_LOCAL_REQUIRED, "skills-local", problems)
    for name in SKILLS_BUNDLED:
        if (SKILLS_DIR / name).exists():
            problems.append(f"config/skills/{name}: OMOS bundled skill must not be vendored")

    for problem in problems:
        print(problem)
    if problems:
        print(f"check_portability: skills: FAIL ({len(problems)} violation(s))")
        return EXIT_VIOLATION
    print(
        "check_portability: skills: clean "
        f"({len(SKILLS_REQUIRED)} kit-specific + {len(SKILLS_LOCAL_REQUIRED)} local skills; "
        "no OMOS bundled shadowing)"
    )
    return EXIT_OK


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

MODES = {
    "paths": mode_paths,
    "config": mode_config,
    "install": mode_install,
    "agents": mode_agents,
    "skills": mode_skills,
}


def main(argv: list[str]) -> int:
    args = argv[1:]
    if args and args[0] in ("-h", "--help"):
        print(USAGE, end="")
        return EXIT_OK
    if len(args) == 1 and args[0] in MODES:
        return MODES[args[0]]()
    if len(args) == 2 and args[0] in MODES and args[1] in ("-h", "--help"):
        print(MODE_USAGE[args[0]], end="")
        return EXIT_OK
    print(USAGE, end="", file=sys.stderr)
    return EXIT_ENV_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv))
