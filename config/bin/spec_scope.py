#!/usr/bin/env python3
"""Shared scope/classification semantics for the Doc-Driven governance tools.

Single source of truth for the governance primitives used by ``bin/spec-status``,
``bin/dod-run`` and ``bin/docs-lint``.  The TypeScript mirror of the hot path
lives in ``plugins/spec-gate.ts``; both implementations are pinned to the common
vectors in ``<config>/tools/gov/scope_vectors.json`` (glob semantics, scope composition,
file classification).

Public surface (see the approved spec §3.8):

    parse_fences      -- fenced block bodies keyed by info string
    parse_scope       -- the ``scope`` fence (GOV-1), fail-closed
    glob_match        -- normative glob semantics (§3.2.2)
    scope_allows      -- allow/deny composition for one relative path
    active_specs      -- contracts directly in ``<root>/.slim/spec`` (GOV-3/7)
    is_active_spec    -- strict location predicate (GOV-3)
    INDEX_TOKENS      -- reserved status tokens ``{roadmap, index}`` (GOV-7)
    declared_token    -- status-line token or ``None``
    classify          -- ``spec`` | ``index`` | ``undeclared`` (fail-closed)
    specs_and_indexes -- (contracts, indexes, undeclared) split
    tracked_files     -- ``git ls-files`` relative POSIX paths
    scope_digest      -- digest of tracked files covered by a scope (GOV-4)
    approved_scopes   -- active valid contracts with their mandate (GOV-1/3/7)

Extra helpers used by the tools and the harness: ``scope_report``,
``find_valid_approval``, ``git_head``, ``tree_dirty``, ``worktree_snapshot``,
``dod_check_ids`` (tolerant ``dod`` id parser, ids **unvalidated**),
``dod_checks_strict`` / ``DodChecks`` / ``dod_id_problem`` / ``DOD_ID_RE`` /
``evidence_path`` (the central ``dod`` parser and DoD-id safety rule: evidence
is read only under ``verify/``), ``norm_spec_path`` and ``spec_rel`` (portable,
dual-accept spec-path provenance), ``fence_occurrences`` (every fenced block
with a given info string, with 1-based opener lines), ``canon_command``
(shell-string canonicalisation for duplicate detection), ``command_kind`` and
``is_heavy_command`` (command classification for the preflight/wave tools).

Lifecycle/conflict helpers (spec §3.2, §3.3, §3.6): ``read_kit_policy`` and
``PolicyError`` (project policy from the ``kit-policy`` fence of ``ARCH.md``),
``retention_for`` and ``retention_problem`` (the spec's ``Retention`` header),
``Conflict`` and ``approval_conflicts`` (candidate vs *valid* approvals:
deny-shadow, shared-writer, dod-history, invalid-check, plus the
``conflict-check-unavailable`` and ``pattern-shadow`` warnings) and
``evidence_state`` (the single state/evidence renderer;
``contract_state`` is its string view).  ``evidence_state`` returns
``INTAKE | INACTIVE | SPEC_DESIGN | APPROVED | VERIFY | DONE`` for valid input
and the explicit ``INVALID`` value when the ``dod`` block is malformed, an id
is unsafe or an id is duplicated -- the ``errors`` key carries the concrete
messages, so callers never have to treat a broken ``dod`` as ``APPROVED``.

Approval-store helpers: ``approvals_dir_from`` (one resolver: explicit
argument, then ``OPENCODE_APPROVALS_DIR``, then :data:`APPROVALS_DIR`),
``spec_approval_records`` (every record naming one spec, valid or stale, with
its digest and the additive §3.4 fields) and ``classify_approval_records``
(portfolio buckets ``active`` / ``retired`` / ``orphan``; ``retired`` means the
recorded spec exists under ``.slim/spec/archive/**``, GOV-6).

Filesystem helpers shared by the CLI writers: ``find_root`` (nearest project
root), ``slugify`` (a spec's stable slug) and ``atomic_write`` (same-directory
temp + ``fsync`` + ``os.replace`` + best-effort directory ``fsync``).

READ-ONLY by default: no governance *reader* writes to disk.  ``atomic_write`` is
the only writer in this module and it touches the filesystem only when a caller
explicitly invokes it.
"""

from __future__ import annotations

import functools
import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

HOME = Path(os.path.expanduser("~"))
APPROVALS_DIR = HOME / ".local" / "share" / "opencode" / "approvals"
SPEC_REL = Path(".slim") / "spec"
ARCHIVE_REL = SPEC_REL / "archive"
VERIFY_REL = Path("verify")

#: Reserved status tokens: a file declaring one of these is an index, not a
#: contract (GOV-7).  The set is closed; it grows only with a new spec.
INDEX_TOKENS = frozenset({"roadmap", "index"})

#: The status line is the class marker (the same line spec-approve relies on).
STATUS_RE = re.compile(
    r"^[ \t]*-[ \t]*\*\*Статус спецификации:\*\*[ \t]*(.*)$",
    re.MULTILINE,
)

_FENCE_OPEN_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*$")


# ---------------------------------------------------------------------------
# Small utilities
# ---------------------------------------------------------------------------


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def root_hash(root: Path) -> str:
    """Approval-directory key for a project root (same rule as the plugin)."""
    return sha256_hex(str(root).encode("utf-8"))[:16]


def now_iso() -> str:
    import datetime

    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Root discovery, slugs, atomic writes (shared by the CLI writers)
# ---------------------------------------------------------------------------


def find_root(start: Path) -> Path | None:
    """Nearest ancestor holding ``.slim/spec``; bounded by .git, $HOME and /.

    The walk starts at ``start`` itself when it is an existing directory (else
    at its parent), stops at a ``.git`` boundary, at ``$HOME`` and at the
    filesystem root.  Returns ``None`` when no bounded ancestor holds
    ``.slim/spec``.
    """
    directory = start if start.is_dir() else start.parent
    while True:
        if (directory / SPEC_REL).is_dir():
            return directory
        if (directory / ".git").exists():
            return None
        if directory == HOME or directory == directory.parent:
            return None
        directory = directory.parent


def slugify(spec: Path) -> str:
    """Stable slug for a spec path: lower ASCII alnum, runs collapse to ``-``.

    The stem is lower-cased; ASCII alphanumeric characters are kept, every other
    run becomes a single ``-``; leading/trailing dashes are stripped and the
    result is truncated to 64 characters.  Falls back to ``"spec"`` when empty.
    """
    base = spec.stem  # basename without the ".md" suffix
    out: list[str] = []
    prev_dash = False
    for ch in base.lower():
        if ch.isascii() and ch.isalnum():
            out.append(ch)
            prev_dash = False
        elif out and not prev_dash:
            out.append("-")
            prev_dash = True
    slug = "".join(out).strip("-")[:64]
    return slug or "spec"


def _fsync_directory(directory: Path) -> None:
    """Best-effort ``fsync`` of a directory (durability of the rename).

    Directory ``fsync`` is not portable (it fails on Windows and on some
    filesystems); a failure here never changes the caller-visible outcome.
    """
    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(descriptor)
    except OSError:
        pass
    finally:
        try:
            os.close(descriptor)
        except OSError:
            pass


def atomic_write(target: Path, payload: bytes) -> None:
    """Write ``payload`` to ``target`` via same-directory temp + ``os.replace``.

    ``<name>.tmp-<pid>`` lives next to ``target`` so the replace is atomic on the
    same filesystem.  The payload is ``flush``-ed and ``fsync``-ed before the
    rename, and the parent directory is ``fsync``-ed afterwards (best-effort), so
    a crash between the two does not resurrect an empty/partial file.  On any
    failure the temp file is removed and the original ``OSError`` propagates --
    the caller decides how to report it.
    """
    tmp = target.with_name(target.name + f".tmp-{os.getpid()}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    _fsync_directory(target.parent)


# ---------------------------------------------------------------------------
# Portable spec paths (dual-accept evidence/approval provenance)
# ---------------------------------------------------------------------------


def norm_spec_path(root: Path, recorded: object) -> Path:
    """Resolve a recorded spec path: legacy absolute or root-relative.

    A relative ``recorded`` path is anchored at ``root``, so a cloned tree
    resolves its recorded ``.slim/spec/<name>.md`` against its own root.  The
    input may be any JSON value: a non-string, empty or unresolvable value
    normalizes to the resolved ``root`` directory, which can never equal a spec
    *file*, so callers fail closed instead of raising.
    """
    if isinstance(recorded, str) and recorded:
        try:
            candidate = Path(recorded).expanduser()
            if not candidate.is_absolute():
                candidate = root / candidate
            return candidate.resolve()
        except (OSError, RuntimeError, ValueError):
            pass
    try:
        return root.resolve()
    except (OSError, RuntimeError):
        return root


def spec_rel(root: Path, spec: Path) -> str:
    """Root-relative POSIX path of a spec (e.g. ``.slim/spec/<name>.md``).

    ``root`` and ``spec`` are expected to be resolved paths (all callers pass
    resolved values); a spec outside ``root`` falls back to its absolute string
    so the helper stays total.
    """
    try:
        return spec.relative_to(root).as_posix()
    except ValueError:
        return str(spec)


# ---------------------------------------------------------------------------
# Fenced blocks
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FenceOccurrence:
    """One fenced block: exact info string, 1-based opener line, body text."""

    info: str
    line: int
    body: str


def _iter_fences(text: str) -> list[FenceOccurrence]:
    """Every fenced block with a non-empty info string, in document order.

    The opener/closer rules are the normative ones of :func:`parse_fences`
    (``{3,}``/``~{3,}`` opener, closer of the same character at least as long,
    info compared after ``strip()``).  An unclosed opener runs to EOF and is
    still listed: ``parse_fences`` already treats it as a block (first wins).
    """
    occurrences: list[FenceOccurrence] = []
    lines = text.splitlines()
    index = 0
    while index < len(lines):
        opener = _FENCE_OPEN_RE.match(lines[index])
        if not opener:
            index += 1
            continue
        fence = opener.group(1)
        info = opener.group(2).strip()
        body: list[str] = []
        cursor = index + 1
        closed = False
        while cursor < len(lines):
            closer = _FENCE_CLOSE_RE.match(lines[cursor])
            if closer and closer.group(1)[0] == fence[0] and len(closer.group(1)) >= len(fence):
                closed = True
                break
            body.append(lines[cursor])
            cursor += 1
        if info:
            occurrences.append(FenceOccurrence(info=info, line=index + 1, body="\n".join(body)))
        index = cursor + 1 if closed else cursor
    return occurrences


def parse_fences(text: str) -> dict[str, str]:
    """Map info string -> body for every fenced block; first occurrence wins.

    The algorithm matches the existing ``dod`` extraction: an opener is
    ``{3,}``/``~{3,}``, the info string is compared after ``strip()`` and the
    closer must use the same fence character and be at least as long.
    """
    result: dict[str, str] = {}
    for occurrence in _iter_fences(text):
        if occurrence.info not in result:
            result[occurrence.info] = occurrence.body
    return result


def fence_occurrences(text: str, info: str) -> list[FenceOccurrence]:
    """Every fenced block whose info string is exactly ``info``.

    ``parse_fences`` is first-wins, so a second ``scope``/``dod`` fence is
    silently ignored by every reader.  This helper exposes the occurrences
    (document order, 1-based line of the opening fence) so a writer can refuse
    a spec whose mandate/dod block is ambiguous: e.g. two ``dod`` fences mean
    the human reviewed one contract while the gate may read the other.
    """
    return [occurrence for occurrence in _iter_fences(text) if occurrence.info == info]


# ---------------------------------------------------------------------------
# scope fence (GOV-1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """Validated write-mandate: allow/deny glob patterns, both may be empty."""

    allow: tuple[str, ...] = ()
    deny: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScopeReport:
    """Parsing outcome of the ``scope`` fence, for the gate and for docs-lint."""

    present: bool = False
    scope: Scope | None = None
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def _pattern_error(pattern: object) -> str | None:
    """Return a validation error for one glob pattern, else None."""
    if not isinstance(pattern, str):
        return "pattern is not a string"
    if pattern == "":
        return "empty pattern"
    if pattern.startswith("/"):
        return f"absolute pattern not allowed: {pattern!r}"
    if "~" in pattern:
        return f"pattern must not contain '~': {pattern!r}"
    if "\\" in pattern:
        return f"pattern must not contain backslashes: {pattern!r}"
    if any(segment == ".." for segment in pattern.split("/")):
        return f"pattern must not contain '..' segments: {pattern!r}"
    # A character class must not contain the path separator (the domain of the
    # match is a POSIX-relative path; a class spanning '/' is ambiguous).
    in_class = False
    for char in pattern:
        if not in_class:
            in_class = char == "["
        elif char == "]":
            in_class = False
        elif char == "/":
            return f"'/' is not allowed inside a character class: {pattern!r}"
    return None


def _scope_list(body: object, key: str) -> tuple[list[str], list[str]]:
    """Validate one allow/deny list; return (patterns, messages)."""
    if body is None:
        return [], [f"missing required key {key!r} (treated as an empty list)"]
    if not isinstance(body, list):
        return [], [f"{key!r} must be a list of glob strings"]
    patterns: list[str] = []
    messages: list[str] = []
    for item in body:
        error = _pattern_error(item)
        if error is not None:
            messages.append(f"{key}: {error}")
        else:
            patterns.append(item)
    return patterns, messages


def scope_report(text: str) -> ScopeReport:
    """Parse the first fence whose info string is exactly ``scope``.

    Fail-closed: any JSON/type/pattern problem makes the mandate absent
    (``scope is None``) while the problems are reported for ``docs-lint``.
    A missing key or an empty ``allow`` is a warning, not an error.
    """
    body = parse_fences(text).get("scope")
    if body is None:
        return ScopeReport(present=False)
    warnings: list[str] = []
    errors: list[str] = []
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        return ScopeReport(present=True, scope=None, errors=(f"invalid JSON: {exc}",))
    if not isinstance(data, dict):
        return ScopeReport(present=True, scope=None, errors=("scope body must be a JSON object",))
    allow, allow_messages = _scope_list(data.get("allow"), "allow")
    deny, deny_messages = _scope_list(data.get("deny"), "deny")
    for message in allow_messages + deny_messages:
        if message.startswith("missing required key"):
            warnings.append(message)
        else:
            errors.append(message)
    for key in sorted(data):
        if key not in ("allow", "deny"):
            warnings.append(f"unknown key {key!r} is ignored")
    if not allow and not errors:
        warnings.append("empty 'allow': the fence grants nothing (no mandate)")
    if errors:
        return ScopeReport(present=True, scope=None, errors=tuple(errors), warnings=tuple(warnings))
    return ScopeReport(present=True, scope=Scope(tuple(allow), tuple(deny)), warnings=tuple(warnings))


def parse_scope(text: str) -> Scope | None:
    """The validated ``scope`` mandate of a spec, or None when absent/invalid."""
    report = scope_report(text)
    if not report.present or report.errors:
        return None
    return report.scope


# ---------------------------------------------------------------------------
# Glob semantics (§3.2.2, normative translation)
# ---------------------------------------------------------------------------


@functools.lru_cache(maxsize=1024)
def glob_regex(pattern: str) -> str:
    """Translate a glob pattern to a regex source (spec §3.2.2, verbatim rules)."""
    out: list[str] = []
    i = 0
    n = len(pattern)
    while i < n:
        char = pattern[i]
        if char == "*":
            if pattern.startswith("**/", i):
                out.append("(?:[^/]+/)*")
                i += 3
            elif pattern.startswith("**", i) and i + 2 == n and i > 0 and pattern[i - 1] == "/":
                # trailing '/**' -> optional suffix; the '/' is consumed too:
                # ``a/**`` matches ``a`` and everything under it, but not ``ax``.
                if out and out[-1] == "/":
                    out.pop()
                out.append("(?:/.*)?")
                i += 2
            elif pattern.startswith("**", i):
                out.append(".*")
                i += 2
            else:
                out.append("[^/]*")
                i += 1
        elif char == "?":
            out.append("[^/]")
            i += 1
        elif char == "[":
            start = i + 1
            negated = False
            if start < n and pattern[start] in "!^":
                negated = True
                start += 1
            close = start
            while close < n and pattern[close] != "]":
                close += 1
            if close >= n:
                out.append(re.escape(char))  # unmatched '[' is a literal
                i += 1
            else:
                out.append("[^" if negated else "[")
                for inner in pattern[start:close]:
                    out.append("\\" + inner if inner in "\\^[]" else inner)
                out.append("]")
                i = close + 1
        else:
            out.append(re.escape(char))
            i += 1
    return "".join(out)


@functools.lru_cache(maxsize=1024)
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(glob_regex(pattern))


def glob_match(rel: str, pattern: str) -> bool:
    """Full-match a POSIX-relative path against one glob pattern."""
    return _compiled(pattern).fullmatch(rel) is not None


def scope_allows(scope: Scope | None, rel: str) -> bool:
    """True iff ``rel`` is matched by some allow pattern and no deny pattern."""
    if scope is None:
        return False
    if not any(glob_match(rel, pattern) for pattern in scope.allow):
        return False
    return not any(glob_match(rel, pattern) for pattern in scope.deny)


# ---------------------------------------------------------------------------
# File classification (GOV-7) and activity (GOV-3)
# ---------------------------------------------------------------------------


def declared_token(text: str) -> str | None:
    """Status-line token (lower-cased, backticks/quotes stripped) or None."""
    match = STATUS_RE.search(text)
    if match is None:
        return None
    rest = match.group(1).strip()
    token = re.match(r"^`([^`]*)`", rest)
    if token is not None:
        value = token.group(1)
    else:
        value = rest.split("<!--", 1)[0].strip().strip("`'\"").strip()
    value = value.strip().lower()
    return value or None


def classify(text: str) -> str:
    """``spec`` | ``index`` | ``undeclared``; unknown cases fail closed."""
    token = declared_token(text)
    if token is None:
        return "undeclared"
    return "index" if token in INDEX_TOKENS else "spec"


def spec_dir(root: Path) -> Path:
    return root / SPEC_REL


def spec_files(root: Path) -> list[Path]:
    """``*.md`` files directly in ``<root>/.slim/spec`` (non-recursive, sorted).

    The explicit ``parent == spec_dir`` filter is the documented archive rule
    (GOV-6): ``archive/**`` is never touched by the governance tools.
    """
    directory = spec_dir(root)
    if not directory.is_dir():
        return []
    # `parent == directory` is explicit and normative: archive/** (a
    # subdirectory) is never returned, and the scan is strictly non-recursive.
    return sorted(
        (p for p in directory.iterdir() if p.is_file() and p.suffix == ".md" and p.parent == directory),
        key=lambda p: p.name,
    )


def read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def is_active_spec(root: Path, spec: Path) -> bool:
    """Strict location predicate: the spec lies directly in ``.slim/spec``.

    Recursive subdirectories (in particular ``archive/**``) are inactive,
    whatever the file's class (GOV-3).
    """
    try:
        return spec.resolve().parent == spec_dir(root).resolve()
    except OSError:
        return False


def is_archived_spec(root: Path, spec: Path) -> bool:
    """True when ``spec`` lies under ``<root>/.slim/spec/archive/**`` (GOV-6).

    Location only: the caller decides whether the file must also exist (an
    approval record whose archive path no longer exists is an *orphan*, not a
    *retired* record -- the spec was deleted, not retired).
    """
    try:
        Path(spec).resolve().relative_to((Path(root) / ARCHIVE_REL).resolve())
    except (OSError, ValueError):
        return False
    return True


def specs_and_indexes(root: Path) -> tuple[list[Path], list[Path], list[Path]]:
    """Split the active spec directory into (contracts, indexes, undeclared)."""
    contracts: list[Path] = []
    indexes: list[Path] = []
    undeclared: list[Path] = []
    for path in spec_files(root):
        text = read_text(path)
        kind = "undeclared" if text is None else classify(text)
        if kind == "spec":
            contracts.append(path)
        elif kind == "index":
            indexes.append(path)
        else:
            undeclared.append(path)
    return contracts, indexes, undeclared


def active_specs(root: Path) -> list[Path]:
    """The active contracts: class ``spec``, directly in ``.slim/spec``."""
    return specs_and_indexes(root)[0]


# ---------------------------------------------------------------------------
# Git state (GOV-4)
# ---------------------------------------------------------------------------


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return None


def git_head(root: Path) -> str | None:
    """``git rev-parse --verify HEAD`` or None (not a repo / no commits)."""
    proc = _git(root, "rev-parse", "--verify", "HEAD")
    if proc is None or proc.returncode != 0:
        return None
    head = proc.stdout.strip()
    return head or None


def tree_dirty(root: Path) -> bool:
    """True when tracked/untracked changes exist outside the lifecycle zones.

    ``.slim/spec/**`` (drafts are the lifecycle input), ``.slim/drafts/**``
    (non-authoritative agent scratch, gitignored by ``spec-new``) and
    ``verify/**`` (artifacts of the run itself) are excluded, exactly as in the
    spec (§3.7: drafts are symmetric with specs and never block ``DONE``).
    Unavailable git or a missing HEAD means "not dirty" (the field is then
    meaningless; staleness is decided by the missing ``git_head`` anyway).
    """
    if git_head(root) is None:
        return False
    proc = _git(
        root,
        "status",
        "--porcelain",
        "--untracked-files=normal",
        "--",
        ".",
        ":!.slim/spec",
        ":!.slim/drafts",
        ":!verify",
    )
    if proc is None or proc.returncode != 0:
        return False
    return bool(proc.stdout.strip())


def tracked_files(root: Path) -> list[str]:
    """Git-tracked files as POSIX-relative paths ([] when git is unavailable)."""
    proc = _git(root, "ls-files", "-z")
    if proc is None or proc.returncode != 0:
        return []
    return [name for name in proc.stdout.split("\0") if name]


def scope_digest(root: Path, scope: Scope | None) -> str | None:
    """``scope_sha256``: digest of tracked files covered by ``scope`` (GOV-4).

    $$

    \\operatorname{scope\\_sha256} = \\operatorname{SHA256}\\Bigl(
        \\operatorname{concat}_{p \\in S}
        \\bigl[\\ \\operatorname{SHA256}(\\operatorname{bytes}(p))
        \\;\\|\\; \\texttt{0x00} \\;\\|\\; p \\;\\|\\; \\texttt{0x0A}\\ \\bigr]\\Bigr)

    with $S = \\operatorname{sort}(\\operatorname{tracked}(r) \\cap
    \\operatorname{scope})$; ``None`` when git is unavailable.  A ``None`` scope
    means "all tracked files".
    """
    files = tracked_files(root)
    if not files:
        # Distinguish "no git" from "empty repository": an empty repo still
        # yields a valid (empty) digest of a digest over nothing.
        if git_head(root) is None:
            return None
    if scope is not None:
        files = [name for name in files if scope_allows(scope, name)]
    files.sort()
    digest = hashlib.sha256()
    for name in files:
        try:
            content = (root / name).read_bytes()
        except OSError:
            content = b""
        digest.update(hashlib.sha256(content).digest())
        digest.update(b"\x00")
        digest.update(name.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def worktree_snapshot(root: Path, scope: Scope | None) -> dict[str, object]:
    """Attestation triple captured once before a dod-run (GOV-4)."""
    return {
        "git_head": git_head(root),
        "tree_dirty": tree_dirty(root),
        "scope_sha256": scope_digest(root, scope),
    }


# ---------------------------------------------------------------------------
# Approvals (GOV-1/3/7)
# ---------------------------------------------------------------------------


def approvals_dir_from(approvals_dir: Path | None = None) -> Path:
    """Single approval-store resolver.

    Precedence: an explicit ``approvals_dir`` argument, then the environment
    variable ``OPENCODE_APPROVALS_DIR``, then the host-local default
    :data:`APPROVALS_DIR`.  Every reader and writer of the store goes through
    this helper, so ``--approvals-dir`` and the environment variable can never
    select different stores.
    """
    if approvals_dir is not None:
        return Path(approvals_dir).expanduser()
    env = os.environ.get("OPENCODE_APPROVALS_DIR")
    if env:
        return Path(env).expanduser()
    return APPROVALS_DIR


@dataclass(frozen=True)
class ApprovalRecord:
    """One parsed approval record of one project's store.

    ``spec`` is the recorded ``spec`` path normalized with
    :func:`norm_spec_path` (root-relative records are anchored at ``root``, so a
    clone resolves them against its own root) and ``path`` is the record file
    itself.  The additive fields of spec §3.4 (``previous_sha256``,
    ``scope_allow``, ``scope_deny``, ``dod_ids``, ``retention``) are ``None``
    when absent or of the wrong type -- readers ignore unknown fields, so a
    legacy record is readable and simply lacks them.

    ``valid`` is the approval identity: the recorded ``spec_sha256`` equals the
    current spec bytes, the spec is an active contract (directly in
    ``.slim/spec``, class ``spec``) and it matches :func:`find_valid_approval`.
    ``malformed`` marks a record file that cannot be attributed to any spec
    (unreadable JSON, a non-object body or a non-string ``spec``); such a
    record is always a portfolio *orphan*.
    """

    path: Path
    spec: Path
    recorded_spec: str | None = None
    sha256: str | None = None
    approved_at: str | None = None
    task: str | None = None
    previous_sha256: str | None = None
    retention: str | None = None
    scope_allow: tuple[str, ...] | None = None
    scope_deny: tuple[str, ...] | None = None
    dod_ids: tuple[str, ...] | None = None
    valid: bool = False
    malformed: bool = False


def _str_tuple(value: object) -> tuple[str, ...] | None:
    """Additive list field: a tuple of strings, else ``None`` (ignored)."""
    if not isinstance(value, list):
        return None
    if not all(isinstance(item, str) for item in value):
        return None
    return tuple(value)


def _str_field(value: object) -> str | None:
    """Additive scalar field: a non-empty string, else ``None`` (ignored)."""
    if isinstance(value, str) and value:
        return value
    return None


def _load_records(record_dir: Path) -> list[tuple[Path, dict]]:
    out: list[tuple[Path, dict]] = []
    if not record_dir.is_dir():
        return out
    for record_file in sorted(record_dir.glob("*.json")):
        try:
            record = json.loads(record_file.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(record, dict):
            out.append((record_file, record))
    return out


def _record_from_file(root: Path, record_file: Path) -> ApprovalRecord:
    """Parse one record file; unattributable files come back ``malformed``."""
    try:
        data = json.loads(record_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ApprovalRecord(path=record_file, spec=Path(root), malformed=True)
    if not isinstance(data, dict):
        return ApprovalRecord(path=record_file, spec=Path(root), malformed=True)
    recorded = data.get("spec")
    if not isinstance(recorded, str) or not recorded:
        return ApprovalRecord(path=record_file, spec=Path(root), malformed=True)
    return ApprovalRecord(
        path=record_file,
        spec=norm_spec_path(root, recorded),
        recorded_spec=recorded,
        sha256=_str_field(data.get("spec_sha256")),
        approved_at=_str_field(data.get("approved_at")),
        task=_str_field(data.get("task")),
        previous_sha256=_str_field(data.get("previous_sha256")),
        retention=_str_field(data.get("retention")),
        scope_allow=_str_tuple(data.get("scope_allow")),
        scope_deny=_str_tuple(data.get("scope_deny")),
        dod_ids=_str_tuple(data.get("dod_ids")),
    )


def _record_is_valid(root: Path, spec: Path, digest: str | None) -> bool:
    """Approval identity (GOV-1/3) of one record against the current bytes."""
    if digest is None or not is_active_spec(root, spec):
        return False
    try:
        payload = spec.read_bytes()
    except OSError:
        return False
    if sha256_hex(payload) != digest:
        return False
    try:
        return classify(payload.decode("utf-8")) == "spec"
    except UnicodeDecodeError:
        return False


def spec_approval_records(
    root: Path,
    spec: Path,
    approvals_dir: Path | None = None,
) -> list[ApprovalRecord]:
    """Every record naming one spec -- valid or stale -- in record-file order.

    This is the read model behind the truthfulness rules of spec §3.4: an
    ``unchanged`` approval needs a *valid* record, while a text-approved spec
    without one is merely ``recorded``; a stale record's digest is the
    ``previous_sha256`` of the next approval.  Records are matched by their
    ``spec`` field (never by filename), accepting both the legacy absolute and
    the root-relative form.  Unattributable record files are not "for this
    spec" and are omitted here (see :func:`classify_approval_records`).
    """
    root = Path(root)
    base = approvals_dir_from(approvals_dir)
    try:
        target = Path(spec).resolve()
    except OSError:
        target = Path(spec)
    records: list[ApprovalRecord] = []
    record_dir = base / root_hash(root)
    if not record_dir.is_dir():
        return records
    for record_file in sorted(record_dir.glob("*.json")):
        record = _record_from_file(root, record_file)
        if record.malformed or record.spec != target:
            continue
        records.append(replace(record, valid=_record_is_valid(root, record.spec, record.sha256)))
    return records


def _archived_counterpart(root: Path, missing: Path) -> Path | None:
    """Archive file for a retired spec whose record still names the old path.

    ``bin/spec-retire`` moves ``.slim/spec/<name>.md`` to
    ``.slim/spec/archive/<name>.md`` and deliberately leaves the record alone
    (spec §1.3: no slug/record cleanup).  A record therefore keeps naming a
    path that no longer exists; the file name under ``archive/**`` identifies
    the sanctioned retire.  The fallback applies only when the missing path was
    directly in ``.slim/spec`` (not an arbitrary outside path) and resolves
    only an unambiguous match.
    """
    try:
        if missing.resolve().parent != spec_dir(root).resolve():
            return None
    except OSError:
        return None
    archive = Path(root) / ARCHIVE_REL
    if not archive.is_dir():
        return None
    direct = archive / missing.name
    if direct.is_file():
        return direct
    matches = [path for path in sorted(archive.rglob(missing.name)) if path.is_file()]
    return matches[0] if len(matches) == 1 else None


def classify_approval_records(
    root: Path,
    approvals_dir: Path | None = None,
) -> dict[str, tuple[ApprovalRecord, ...]]:
    """Classify every record of the project's store into three buckets.

    ``active``
        the recorded spec is an active contract (directly in ``.slim/spec``,
        class ``spec``); its record may still be stale, which ``valid`` tells.
    ``retired``
        the recorded spec exists under ``.slim/spec/archive/**`` -- retire
        without delete (GOV-6): the record is dead by location, not an anomaly.
        ``bin/spec-retire`` does not rewrite the record, so a record that still
        names the removed active path is matched to its archive file name.
    ``orphan``
        everything else: a missing/deleted spec with no archive counterpart, an
        index/undeclared file, a path outside the spec tree, or an
        unattributable record file.

    Deterministic order (record-file name) within each bucket.  ``spec-status``
    uses this so a sanctioned retire is no longer reported as
    ``orphan-approval`` (spec §3.8).
    """
    root = Path(root)
    base = approvals_dir_from(approvals_dir)
    buckets: dict[str, list[ApprovalRecord]] = {"active": [], "retired": [], "orphan": []}
    record_dir = base / root_hash(root)
    if not record_dir.is_dir():
        return {name: tuple(items) for name, items in buckets.items()}
    for record_file in sorted(record_dir.glob("*.json")):
        record = _record_from_file(root, record_file)
        if record.malformed:
            buckets["orphan"].append(record)
            continue
        if record.spec.is_file():
            if is_archived_spec(root, record.spec):
                buckets["retired"].append(replace(record, valid=False))
                continue
            text = read_text(record.spec)
            if (
                is_active_spec(root, record.spec)
                and text is not None
                and classify(text) == "spec"
            ):
                buckets["active"].append(
                    replace(record, valid=_record_is_valid(root, record.spec, record.sha256))
                )
                continue
        elif _archived_counterpart(root, record.spec) is not None:
            # Sanctioned retire: the record still names the pre-retire path.
            buckets["retired"].append(replace(record, valid=False))
            continue
        buckets["orphan"].append(record)
    return {name: tuple(items) for name, items in buckets.items()}




def find_valid_approval(
    root: Path,
    spec: Path | None,
    approvals_dir: Path | None = None,
) -> tuple[Path | None, dict | None]:
    """Approval record bound to this spec, or (None, None).

    Requires the spec to be *active* (directly in ``.slim/spec``, GOV-3) and of
    class ``spec`` (GOV-7); the recorded sha256 must equal the current content.
    Archive and non-contract files never have an approval (retire без delete).
    The recorded ``spec`` is accepted both as a legacy absolute path and as a
    root-relative one (dual-accept, spec §3).
    """
    if spec is None:
        return None, None
    if not is_active_spec(root, spec):
        return None, None
    content = None
    try:
        content = spec.read_bytes()
    except OSError:
        return None, None
    text = None
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return None, None
    if classify(text) != "spec":
        return None, None
    digest = sha256_hex(content)
    base = approvals_dir_from(approvals_dir)
    for record_file, record in _load_records(base / root_hash(root)):
        spec_raw = record.get("spec")
        record_digest = record.get("spec_sha256")
        if not isinstance(spec_raw, str) or not isinstance(record_digest, str):
            continue
        # Dual-accept (spec §3.1): a legacy absolute record resolves as-is, a
        # root-relative one is anchored at ``root`` (portable across clones).
        if norm_spec_path(root, spec_raw) != spec.resolve():
            continue
        if record_digest == digest:
            return record_file, record
    return None, None


def approved_scopes(
    root: Path,
    approvals_dir: Path | None = None,
) -> list[tuple[Path, Scope | None]]:
    """Active valid contracts with their mandate, sorted by file name.

    One entry per spec: the first valid record wins.  A contract without a
    ``scope`` fence (or with an invalid one) is still listed with ``scope=None``
    — it simply grants nothing (fail-closed).  Index/undeclared files and
    ``archive/**`` are filtered out by class and by location (GOV-3/GOV-7).
    Records bind to a spec by digest; the recorded ``spec`` accepts both the
    legacy absolute and the root-relative form (dual-accept, spec §3).
    """
    base = approvals_dir_from(approvals_dir)
    out: dict[str, tuple[Path, Scope | None]] = {}
    for record_file, record in _load_records(base / root_hash(root)):
        del record_file  # deterministic order comes from the sorted spec list
        spec_raw = record.get("spec")
        record_digest = record.get("spec_sha256")
        if not isinstance(spec_raw, str) or not isinstance(record_digest, str):
            continue
        # Dual-accept (spec §3.1): drop the legacy try/resolve in favour of the
        # total normalizer; an unresolvable record just leaves ``root`` and is
        # filtered out below.
        spec = norm_spec_path(root, spec_raw)
        if not is_active_spec(root, spec):
            continue
        try:
            content = spec.read_bytes()
        except OSError:
            continue
        if sha256_hex(content) != record_digest:
            continue
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if classify(text) != "spec":
            continue
        key = str(spec)
        if key in out:
            continue
        out[key] = (spec, parse_scope(text))
    return sorted(out.values(), key=lambda item: item[0].name)


# ---------------------------------------------------------------------------
# dod parsing and command canonicalisation (SPEC §3.3, §3.5)
# ---------------------------------------------------------------------------

#: A DoD check id is a plain file name: ``verify/<id>.json`` is built from it,
#: so an id may not contain separators, ``.``/``..`` segments, NUL bytes, be
#: absolute or exceed 128 characters (spec §3.5).
DOD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")

#: Maximum accepted id length (the regex bound, named for error messages).
DOD_ID_MAX_LEN = 128

_DOD_ID_DRIVE_RE = re.compile(r"^[A-Za-z]:")

#: The one strict-parser message for a spec without a ``dod`` fence.
DOD_MISSING_ERROR = (
    "spec has no machine-readable 'dod' fence (a fenced block whose info string is 'dod')"
)


def dod_id_problem(cid: str) -> str | None:
    """Why ``cid`` is unsafe as a ``verify/<id>.json`` stem, or ``None``.

    The rule is the spec §3.5 invariant

    $$
    \\operatorname{safe}(id) \\iff id \\in [A-Za-z0-9]\\,[A-Za-z0-9._-]^{*}
    \\land |id| \\le 128 \\land \\text{no path separator}
    $$

    so an id is always a single plain file name inside ``verify/``.  The
    checker is total: a non-string, an empty id, a NUL byte, an absolute path,
    a ``/``/``\\`` separator, ``.``/``..`` and an over-long or exotic id all
    return a concrete message.  Callers that only need the verdict use
    ``dod_id_problem(cid) is None``; :func:`evidence_path` applies the same
    predicate before building a path.
    """
    if not isinstance(cid, str):
        return f"dod check id is not a string: {cid!r}"
    if cid == "":
        return "empty dod check id"
    if "\x00" in cid:
        return f"NUL byte in dod check id: {cid!r}"
    if os.path.isabs(cid) or _DOD_ID_DRIVE_RE.match(cid):
        return f"absolute dod check id: {cid!r}"
    if "/" in cid or "\\" in cid:
        return f"path separator in dod check id: {cid!r}"
    if cid in (".", ".."):
        return f"relative path segment as dod check id: {cid!r}"
    if len(cid) > DOD_ID_MAX_LEN:
        return f"dod check id longer than {DOD_ID_MAX_LEN} characters: {cid[:32]!r}..."
    if DOD_ID_RE.match(cid) is None:
        return (
            f"dod check id {cid!r} is not a plain file name "
            "(allowed: ASCII letters, digits, '.', '_', '-'; must start alphanumeric)"
        )
    return None


@dataclass(frozen=True)
class DodChecks:
    """Outcome of the strict ``dod`` parser (spec §3.5).

    * ``present`` -- a ``dod`` fence exists (``parse_fences`` is first-wins).
    * ``checks``  -- ``(id, cmd)`` pairs in declaration order; **empty whenever
      ``errors`` is non-empty** (fail-closed: no reader ever builds an evidence
      path from a partially valid block).
    * ``errors``  -- concrete messages; a missing fence yields exactly
      :data:`DOD_MISSING_ERROR`, a malformed body/entry, an unsafe id and a
      duplicate id each yield one message.

    A caller that needs the state semantics of an *absent* ``dod`` fence (a
    legal draft that simply can never reach ``DONE``) must look at
    ``present``: absence is reported as an error here because ``bin/dod-run``
    has nothing to execute, while :func:`evidence_state` treats an absent
    block as "no checks" (``APPROVED``), not as a malformed contract.
    """

    present: bool = False
    checks: tuple[tuple[str, str], ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def ids(self) -> tuple[str, ...]:
        """Declared ids of a valid block (empty when ``errors`` is non-empty)."""
        return tuple(check_id for check_id, _cmd in self.checks)


def dod_checks_strict(text: str) -> DodChecks:
    """The central strict parser of the ``dod`` fenced block.

    Unlike :func:`dod_check_ids`, every defect is reported instead of skipped:
    absent fence, invalid JSON, a non-object body, a missing/non-list
    ``checks``, a non-object entry, a non-string/empty ``id``, a non-string
    ``cmd``, an unsafe id (:func:`dod_id_problem`) and a duplicate id.  This is
    the single implementation ``bin/dod-run``, ``bin/spec-approve``,
    ``bin/spec-status`` and ``bin/spec-preflight`` are expected to share, so
    the ``verify/<id>.json`` path is built only from an id that passed
    :data:`DOD_ID_RE`.
    """
    body = parse_fences(text).get("dod")
    if body is None:
        return DodChecks(present=False, errors=(DOD_MISSING_ERROR,))
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        return DodChecks(present=True, errors=(f"invalid 'dod' block JSON: {exc}",))
    if not isinstance(data, dict) or not isinstance(data.get("checks"), list):
        return DodChecks(
            present=True, errors=("'dod' block must be an object with a 'checks' array",)
        )
    checks: list[tuple[str, str]] = []
    errors: list[str] = []
    seen: set[str] = set()
    for entry in data["checks"]:
        if not isinstance(entry, dict):
            errors.append(f"'dod' check entry is not an object: {entry!r}")
            continue
        check_id = entry.get("id")
        cmd = entry.get("cmd")
        if not isinstance(check_id, str) or not check_id:
            errors.append("each 'dod' check needs a non-empty string 'id'")
            continue
        problem = dod_id_problem(check_id)
        if problem is not None:
            errors.append(f"unsafe dod check id: {problem}")
            continue
        if check_id in seen:
            errors.append(f"duplicate 'dod' check id: {check_id!r}")
            continue
        seen.add(check_id)
        if not isinstance(cmd, str):
            errors.append(f"'dod' check {check_id!r} needs a string 'cmd'")
            continue
        checks.append((check_id, cmd))
    if errors:
        return DodChecks(present=True, checks=(), errors=tuple(errors))
    return DodChecks(present=True, checks=tuple(checks))


def evidence_path(root: Path, check_id: str) -> Path | None:
    """``<root>/verify/<id>.json`` for a safe id; ``None`` for an unsafe one.

    The only sanctioned way to turn a ``dod`` id into a filesystem path.  With
    a validated id the result can never leave ``verify/`` (``dod_id_problem``
    rejects every separator and the ``.``/``..`` segments), so an
    attacker-controlled id such as ``../../../../tmp/opencode/x`` cannot be
    used to read evidence from outside the project.
    """
    if dod_id_problem(check_id) is not None:
        return None
    return Path(root) / VERIFY_REL / f"{check_id}.json"


def dod_check_ids(text: str) -> list[str]:
    """All non-empty string ids of the ``dod`` fence, in declaration order.

    Tolerant by construction: a missing block, broken JSON, a non-dict root, a
    non-list ``checks`` or a malformed entry yields ``[]``/skips the entry
    instead of failing.  Kept for compatibility with the duplicate-id checks of
    ``bin/docs-lint``/``bin/spec-preflight`` and for diagnostics.

    .. warning::
       These ids are **unvalidated**.  Never build ``verify/<id>.json`` from
       them -- an id like ``../../x`` would read evidence outside the project.
       Use :func:`dod_checks_strict` (or :func:`evidence_path`, which applies
       :func:`dod_id_problem`) for anything that touches the filesystem.
    """
    body = parse_fences(text).get("dod")
    if body is None:
        return []
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, dict):
        return []
    checks = data.get("checks")
    if not isinstance(checks, list):
        return []
    ids: list[str] = []
    for check in checks:
        if not isinstance(check, dict):
            continue
        cid = check.get("id")
        if isinstance(cid, str) and cid:
            ids.append(cid)
    return ids


# ---------------------------------------------------------------------------
# Project policy: ARCH.md ``kit-policy`` (spec §3.2)
# ---------------------------------------------------------------------------

#: Info string of the one fenced block ``ARCH.md`` may carry for the kit.
POLICY_FENCE = "kit-policy"

#: The only two meaningful retention values (spec §3.3).
RETENTION_VALUES = ("task", "standing")

#: ``- **Retention:** `task``` header line; the key is case-insensitive, the
#: value is not (``Task`` is invalid and fails safe to ``standing``).
_RETENTION_RE = re.compile(
    r"^[ \t]*-[ \t]*\*\*retention:\*\*[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)


class PolicyError(ValueError):
    """Invalid or unreadable ``ARCH.md`` ``kit-policy``.

    The reader never guesses a value: the caller prints a WARNING and applies
    the safe default of its own domain -- ``standing`` before a retire,
    ``task`` for display (spec §3.2).
    """


def _policy_defaults() -> dict:
    """Fresh copy of the documented defaults (never a shared mutable value)."""
    return {"retention": {"default": "task"}}


def read_kit_policy(root: Path) -> dict:
    """The project's ``kit-policy`` object, or the documented defaults.

    ``<root>/ARCH.md`` is project-owned and optional: a missing file or a
    missing ``kit-policy`` fence yields ``{"retention": {"default": "task"}}``.
    The first fence whose info string is exactly ``kit-policy`` is parsed as
    JSON.  A missing ``retention``/``retention.default`` is filled with
    ``"task"``; unknown top-level keys (``delivery``/``lane``/``docs`` and any
    future ones) are preserved without validation.  Invalid JSON, a non-object
    body, a non-object ``retention`` or a ``retention.default`` outside
    :data:`RETENTION_VALUES` raise :class:`PolicyError` with a concrete
    message -- never a silent coercion.
    """
    path = Path(root) / "ARCH.md"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return _policy_defaults()
    except (OSError, UnicodeDecodeError) as exc:
        raise PolicyError(f"ARCH.md: cannot read {path}: {exc}") from exc
    body = parse_fences(text).get(POLICY_FENCE)
    if body is None:
        return _policy_defaults()
    try:
        data = json.loads(body)
    except json.JSONDecodeError as exc:
        raise PolicyError(
            f"ARCH.md: invalid 'kit-policy' JSON at line {exc.lineno} "
            f"column {exc.colno}: {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise PolicyError(
            f"ARCH.md: 'kit-policy' body must be a JSON object, got {type(data).__name__}"
        )
    errors: list[str] = []
    retention = data.get("retention")
    if retention is None:
        data["retention"] = {"default": "task"}
    elif not isinstance(retention, dict):
        errors.append(f"'retention' must be a JSON object, got {type(retention).__name__}")
    elif retention.get("default") is None:
        retention["default"] = "task"
    else:
        value = retention["default"]
        if not isinstance(value, str):
            errors.append(f"'retention.default' must be a string, got {type(value).__name__}")
        elif value not in RETENTION_VALUES:
            errors.append(
                f"'retention.default' must be one of {list(RETENTION_VALUES)}, got {value!r}"
            )
    if errors:
        raise PolicyError("ARCH.md: invalid 'kit-policy': " + "; ".join(errors))
    return data


# ---------------------------------------------------------------------------
# Spec retention header (spec §3.3)
# ---------------------------------------------------------------------------


def _retention_header(text: str) -> str | None:
    """Raw value of the ``Retention`` header ("" when empty), None when absent."""
    match = _RETENTION_RE.search(text)
    if match is None:
        return None
    rest = match.group(1).split("<!--", 1)[0].strip()
    token = re.match(r"^`([^`]*)`", rest)
    if token is not None:
        return token.group(1)
    return rest.strip().strip("`'\"").strip()


def retention_problem(text: str | None) -> str | None:
    """Why the declared ``Retention`` is unusable, or None when absent/valid."""
    if text is None:
        return None
    raw = _retention_header(text)
    if raw is None:
        return None
    if raw == "":
        return "empty 'Retention' value (expected `task` or `standing`)"
    if raw not in RETENTION_VALUES:
        return f"invalid 'Retention' value {raw!r} (expected exact `task` or `standing`)"
    return None


def retention_for(
    root: Path,
    text: str | None,
    *,
    on_policy_error: str = "task",
) -> str:
    """Effective retention of a spec: header, else ``ARCH.md`` default, else task.

    A declared value wins over the project policy.  A declared but invalid value
    is fail-safe ``standing`` (retire then needs a human, spec §3.3).  Without a
    header the policy default applies; an unreadable/invalid ``ARCH.md`` yields
    ``on_policy_error`` -- ``task`` for display by default, and a destructive
    caller (``spec-retire``) must pass ``"standing"`` or read the policy itself,
    because :func:`read_kit_policy` is the only place that raises.
    """
    if text is not None:
        raw = _retention_header(text)
        if raw is not None:
            return raw if raw in RETENTION_VALUES else "standing"
    try:
        policy = read_kit_policy(root)
    except PolicyError:
        return on_policy_error
    return policy["retention"]["default"]


# ---------------------------------------------------------------------------
# Approval conflicts (spec §3.6)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Conflict:
    """One candidate-vs-approval conflict (spec §3.6).

    ``path`` is the root-relative POSIX file whose mandate collides (for
    ``dod-history``: the evidence file; for ``pattern-shadow``: the candidate
    pattern, since no tracked file decided the pair; for
    ``conflict-check-unavailable``: empty).  ``pattern`` is the offending glob --
    the existing contract's deny for ``existing deny blocks candidate``, the
    candidate's otherwise.  ``spec`` names the *other* contract (empty when the
    finding is project-wide or a self-defect of the candidate).
    """

    kind: str
    severity: str
    path: str
    pattern: str | None = None
    spec: str = ""
    detail: str = ""


def _first_match(patterns: tuple[str, ...], rel: str) -> str | None:
    """First pattern of ``patterns`` matching ``rel`` (declaration order)."""
    for pattern in patterns:
        if glob_match(rel, pattern):
            return pattern
    return None


def _conflict_exempt(rel: str) -> bool:
    """``.slim/spec/**`` and ``verify/**`` never create a mandate conflict."""
    spec_prefix = SPEC_REL.as_posix()
    verify_prefix = VERIFY_REL.as_posix()
    return (
        rel == spec_prefix
        or rel.startswith(spec_prefix + "/")
        or rel == verify_prefix
        or rel.startswith(verify_prefix + "/")
    )


def static_prefix(pattern: str) -> str:
    """Literal leading prefix of a glob: the text before the first ``*?[``.

    The prefix is what a pattern *statically* pins down.  ``""`` means the
    pattern starts with a wildcard/class, so no prefix reasoning is possible and
    the conservative :func:`approval_conflicts` heuristic skips it.  Examples:
    ``src/new/**`` -> ``"src/new/"``, ``config/*.py`` -> ``"config/"``,
    ``docs/adr/0001.md`` -> the whole pattern.
    """
    for index, char in enumerate(pattern):
        if char in "*?[":
            return pattern[:index]
    return pattern


def _pattern_pair_shadow(candidate_pattern: str, existing_pattern: str) -> bool:
    """Conservative static-prefix overlap of a candidate and an existing glob.

    One prefix being a string prefix of the other means the two patterns may
    describe the same zone; both prefixes must be non-empty (a magic-first
    pattern matches anything, and skipping it keeps the heuristic quiet) and
    neither may live in a conflict-exempt zone (``.slim/spec/**``/``verify/**``).
    This is explicitly a *warning-grade heuristic*, not a proof: it exists to
    surface shadows on paths that are not tracked yet.
    """
    candidate_prefix = static_prefix(candidate_pattern)
    existing_prefix = static_prefix(existing_pattern)
    if not candidate_prefix or not existing_prefix:
        return False
    if _conflict_exempt(candidate_prefix) or _conflict_exempt(existing_prefix):
        return False
    return candidate_prefix.startswith(existing_prefix) or existing_prefix.startswith(
        candidate_prefix
    )


def approval_conflicts(
    root: Path,
    candidate_spec: Path,
    candidate_scope: Scope | None,
    approvals_dir: Path | None = None,
) -> list[Conflict]:
    """Conflicts a candidate mandate would create against valid approvals.

    Only *valid approvals* participate (``approved_scopes``: active contracts
    whose recorded digest matches the current bytes); draft specs and stale
    records are ignored, and so is the candidate's own record (re-approval
    never conflicts with itself).  For every tracked file except
    ``.slim/spec/**`` and ``verify/**``, per existing contract:

    * candidate ``allow`` and existing ``deny`` -> ``deny-shadow`` / error;
    * existing ``allow`` and candidate ``deny`` -> ``deny-shadow`` / error;
    * both allow                                  -> ``shared-writer`` / warning.

    A candidate ``dod`` id whose ``verify/<id>.json`` names *another* spec
    (active, archived or missing) is a ``dod-history`` / error: the flat
    evidence store would be overwritten, so the contract could never reach
    ``DONE``.  An **unsafe** id (:func:`dod_id_problem`) is an ``invalid-check``
    / error and its path is never built (spec §3.5: evidence is read only
    under ``verify/``).  Unreadable evidence is ignored.

    Two additive warnings close the gaps of a tracked-file-only check
    (spec §3.9):

    * ``conflict-check-unavailable`` -- ``git ls-files`` returned nothing
      (git unavailable or an empty index), so the tracked-file check compared
      nothing.  Emitted only when at least one valid approval exists: with no
      mandate to compare against the unavailable check cannot have hidden a
      conflict, and a warning on every fresh project would be noise;
    * ``pattern-shadow`` -- a candidate ``allow`` and an existing ``deny`` (or
      an existing ``allow`` and a candidate ``deny``) have overlapping static
      prefixes (:func:`static_prefix`) although no tracked file decided the
      pair.  This covers paths that are new or untracked; it is a conservative
      heuristic, **not** proof, and never blocks on its own.

    The result is sorted by ``(severity, kind, path, spec)``, so errors precede
    warnings and the order is stable across runs.
    """
    root = Path(root).resolve()
    candidate = Path(candidate_spec)
    try:
        candidate_resolved = candidate.resolve()
    except OSError:
        candidate_resolved = candidate
    cand_allow = candidate_scope.allow if candidate_scope is not None else ()
    cand_deny = candidate_scope.deny if candidate_scope is not None else ()

    conflicts: list[Conflict] = []
    tracked = tracked_files(root)
    files = [rel for rel in tracked if not _conflict_exempt(rel)]
    others = [
        (spec, scope)
        for spec, scope in approved_scopes(root, approvals_dir)
        if scope is not None and spec.resolve() != candidate_resolved
    ]

    if not tracked and others:
        conflicts.append(
            Conflict(
                "conflict-check-unavailable",
                "warning",
                "",
                None,
                "",
                "no git-tracked files (`git ls-files` returned nothing: git "
                "unavailable or an empty index); the tracked-file conflict check "
                "compared nothing",
            )
        )

    # (1) tracked-file checks: precise, and the only hard deny-shadow evidence.
    decided: set[tuple[str, str, str]] = set()
    for spec, scope in others:
        other = spec_rel(root, spec)
        for rel in files:
            existing_allow = _first_match(scope.allow, rel)
            existing_deny = _first_match(scope.deny, rel)
            candidate_allow = _first_match(cand_allow, rel)
            candidate_deny = _first_match(cand_deny, rel)
            if candidate_allow is not None and existing_deny is not None:
                decided.add((other, candidate_allow, existing_deny))
                conflicts.append(
                    Conflict(
                        "deny-shadow",
                        "error",
                        rel,
                        existing_deny,
                        other,
                        "existing deny blocks candidate",
                    )
                )
            if existing_allow is not None and candidate_deny is not None:
                decided.add((other, candidate_deny, existing_allow))
                conflicts.append(
                    Conflict(
                        "deny-shadow",
                        "error",
                        rel,
                        candidate_deny,
                        other,
                        "candidate deny blocks existing",
                    )
                )
            if candidate_allow is not None and existing_allow is not None:
                conflicts.append(
                    Conflict(
                        "shared-writer",
                        "warning",
                        rel,
                        candidate_allow,
                        other,
                        "both scopes allow the file",
                    )
                )

    # (2) pattern-level fallback for new/untracked paths: warning only, and
    # never a second report of a pair the tracked-file check already decided.
    for spec, scope in others:
        other = spec_rel(root, spec)
        for candidate_pattern in cand_allow:
            for existing_pattern in scope.deny:
                if (other, candidate_pattern, existing_pattern) in decided:
                    continue
                if not _pattern_pair_shadow(candidate_pattern, existing_pattern):
                    continue
                conflicts.append(
                    Conflict(
                        "pattern-shadow",
                        "warning",
                        candidate_pattern,
                        existing_pattern,
                        other,
                        f"candidate allow {candidate_pattern!r} and existing deny "
                        f"{existing_pattern!r} have overlapping static prefixes; no "
                        "tracked file decided this pair (static-prefix heuristic, not proof)",
                    )
                )
        for candidate_pattern in cand_deny:
            for existing_pattern in scope.allow:
                if (other, candidate_pattern, existing_pattern) in decided:
                    continue
                if not _pattern_pair_shadow(existing_pattern, candidate_pattern):
                    continue
                conflicts.append(
                    Conflict(
                        "pattern-shadow",
                        "warning",
                        candidate_pattern,
                        existing_pattern,
                        other,
                        f"candidate deny {candidate_pattern!r} and existing allow "
                        f"{existing_pattern!r} have overlapping static prefixes; no "
                        "tracked file decided this pair (static-prefix heuristic, not proof)",
                    )
                )

    text = read_text(candidate_resolved)
    if text is not None:
        candidate_rel = spec_rel(root, candidate_resolved)
        for check_id in dod_check_ids(text):
            problem = dod_id_problem(check_id)
            if problem is not None:
                # Never build a path from an unvalidated id (spec §3.5).
                conflicts.append(
                    Conflict(
                        "invalid-check",
                        "error",
                        candidate_rel,
                        None,
                        "",
                        f"unsafe dod check id: {problem}; evidence is read only "
                        f"under {VERIFY_REL.as_posix()}/",
                    )
                )
                continue
            evidence = evidence_path(root, check_id)
            assert evidence is not None  # dod_id_problem said the id is safe
            evidence_rel = (VERIFY_REL / f"{check_id}.json").as_posix()
            if not evidence.is_file():
                continue
            try:
                record = json.loads(evidence.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                continue
            if not isinstance(record, dict):
                continue
            owner_raw = record.get("spec")
            if isinstance(owner_raw, str) and owner_raw:
                owner = norm_spec_path(root, owner_raw)
                if owner == candidate_resolved:
                    continue  # the candidate's own evidence
                owner_name = spec_rel(root, owner)
            else:
                owner_name = "unknown"
            conflicts.append(
                Conflict(
                    "dod-history",
                    "error",
                    evidence_rel,
                    None,
                    owner_name,
                    f"{evidence_rel} already belongs to {owner_name}",
                )
            )

    conflicts.sort(key=lambda conflict: (conflict.severity, conflict.kind, conflict.path, conflict.spec))
    return conflicts


# ---------------------------------------------------------------------------
# Derived contract state: the single state/evidence renderer (spec §3.8)
# ---------------------------------------------------------------------------


def _render_check(
    root: Path,
    check_id: str,
    cmd: str,
    digest: str | None,
    head: str | None,
) -> dict[str, object]:
    """Evidence fields for one DoD check, including the GOV-4 staleness verdict.

    The field set is the one ``bin/spec-status`` renders (and the one frozen by
    spec §3.8): ``id``, ``cmd``, ``evidence``, ``hash_matches``, ``exit_code``,
    ``passing``, ``present``, ``stale``, ``git_head``, ``tree_dirty``,
    ``scope_sha256``.  ``present`` means the file exists and its
    ``spec_sha256`` matches; ``stale`` means the evidence cannot prove the
    current revision (missing/invalid ``git_head``, a different ``HEAD``, or
    ``tree_dirty`` not false); ``passing`` is ``present and exit_code == 0 and
    not stale``.  Unreadable/malformed JSON is "not present", never an
    exception.  The id is validated through :func:`evidence_path`, so no path
    outside ``verify/`` is ever touched.
    """
    rel = (VERIFY_REL / f"{check_id}.json").as_posix()
    result: dict[str, object] = {
        "id": check_id,
        "cmd": cmd,
        "evidence": None,
        "hash_matches": False,
        "exit_code": None,
        "passing": False,
        "present": False,
        "stale": True,
        "git_head": None,
        "tree_dirty": None,
        "scope_sha256": None,
    }
    path = evidence_path(root, check_id)
    if path is None or not path.is_file():
        return result
    result["evidence"] = rel
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return result
    if not isinstance(data, dict):
        return result
    record_digest = data.get("spec_sha256")
    exit_code = data.get("exit_code")
    if not isinstance(exit_code, int) or isinstance(exit_code, bool):
        exit_code = None
    evidence_head = data.get("git_head")
    evidence_dirty = data.get("tree_dirty")
    evidence_scope = data.get("scope_sha256")
    result["exit_code"] = exit_code
    result["git_head"] = evidence_head if isinstance(evidence_head, str) else None
    result["tree_dirty"] = evidence_dirty if isinstance(evidence_dirty, bool) else None
    result["scope_sha256"] = evidence_scope if isinstance(evidence_scope, str) else None
    hash_matches = (
        isinstance(record_digest, str) and digest is not None and record_digest == digest
    )
    # Missing field / different revision / dirty tree -> stale (the goal, not a bug).
    stale = (
        not isinstance(evidence_head, str)
        or head is None
        or evidence_head != head
        or evidence_dirty is not False
    )
    result["hash_matches"] = hash_matches
    result["present"] = hash_matches
    result["stale"] = stale
    result["passing"] = hash_matches and exit_code == 0 and not stale
    return result


def evidence_state(
    root: Path,
    spec: Path,
    text: str | None,
    digest: str | None,
    head: str | None,
    approvals_dir: Path | None = None,
) -> dict[str, object]:
    """The one state/evidence renderer shared by ``spec-status`` and callers.

    Inputs are the caller's read of the spec (``text`` is ``None`` when the file
    is unreadable/missing, ``digest`` is the sha256 of the same bytes, ``head``
    is the project ``HEAD``) -- so several reports can share one read and one
    ``git rev-parse``.  The result always carries:

    ``state``
        ``INTAKE`` (spec unreadable/missing), ``INACTIVE`` (index, undeclared,
        ``archive/**``, any non-active location), ``SPEC_DESIGN`` (no valid
        approval), ``APPROVED`` (valid approval, no checks or no evidence),
        ``VERIFY`` (some evidence present but not every check passing),
        ``DONE`` (every check passing), or ``INVALID`` (the ``dod`` block is
        malformed, an id is unsafe or an id is duplicated).
    ``checks``
        the rendered evidence rows (empty for non-contracts and for
        ``INVALID``: a broken block never produces a readable path).
    ``approval_record``
        ``str`` path of the valid record, else ``None``.
    ``active``
        strict location predicate (``is_active_spec``), independent of class.
    ``role``, ``archived``, ``dod_present``, ``spec_sha256``, ``errors``
        supporting fields.  ``errors`` is non-empty **iff** ``state ==
        "INVALID"``; a *missing* ``dod`` fence is not an error here (a draft
        without checks is legal and simply cannot reach ``DONE``), while a
        present-but-broken block is: callers must treat ``INVALID`` as a hard
        failure rather than as ``APPROVED`` (spec §3.8).

    The ``DONE``/staleness formula is unchanged (spec §3.11):

    $$
    \\text{DONE} \\iff \\forall c:\\ c.exit\\_code = 0
    \\land c.spec\\_sha256 = \\operatorname{sha256}(spec)
    \\land c.git\\_head = HEAD \\land c.tree\\_dirty = \\text{false}
    $$

    ``INACTIVE`` is the caller-facing answer for non-contracts: they have no
    lifecycle.  ``spec-status`` maps it to JSON ``state: null`` for
    non-contract roles and archived files, as its contract requires.
    """
    root = Path(root).resolve()
    raw_spec = Path(spec)
    try:
        resolved = raw_spec.resolve()
    except OSError:
        resolved = raw_spec
    result: dict[str, object] = {
        "state": "INTAKE",
        "role": "undeclared",
        "active": False,
        "archived": False,
        "approval_record": None,
        "checks": [],
        "dod_present": False,
        "errors": (),
        "spec_sha256": digest,
    }
    if text is None:
        return result
    role = classify(text)
    active = is_active_spec(root, resolved)
    result["role"] = role
    result["active"] = active
    result["archived"] = is_archived_spec(root, resolved)
    if role != "spec" or not active:
        result["state"] = "INACTIVE"
        return result

    parsed = dod_checks_strict(text)
    result["dod_present"] = parsed.present
    record_file, _record = find_valid_approval(root, resolved, approvals_dir)
    if record_file is not None:
        result["approval_record"] = str(record_file)
    if parsed.present and parsed.errors:
        result["state"] = "INVALID"
        result["errors"] = parsed.errors
        return result
    checks = [
        _render_check(root, check_id, cmd, digest, head)
        for check_id, cmd in parsed.checks
    ]
    result["checks"] = checks
    if record_file is None:
        result["state"] = "SPEC_DESIGN"
    elif not checks:
        result["state"] = "APPROVED"
    elif all(check["passing"] for check in checks):
        result["state"] = "DONE"
    elif any(check["present"] for check in checks):
        result["state"] = "VERIFY"
    else:
        result["state"] = "APPROVED"
    return result


def contract_state(root: Path, spec: Path, approvals_dir: Path | None = None) -> str:
    """Derived lifecycle state of one spec, read-only, without ``spec-status``.

    A thin string view over :func:`evidence_state` -- the single renderer, so
    ``bin/spec-status`` and ``bin/spec-retire``/``bin/spec-approve`` can never
    disagree about a state.  The derivation (first rule wins):

    $$
    \\begin{aligned}
    \\text{spec missing} &\\to \\text{INTAKE} \\\\
    \\text{index/undeclared/archive} &\\to \\text{INACTIVE} \\\\
    \\text{malformed/unsafe/duplicate dod} &\\to \\text{INVALID} \\\\
    \\text{no valid approval} &\\to \\text{SPEC\\_DESIGN} \\\\
    \\text{no dod checks} &\\to \\text{APPROVED} \\\\
    \\text{every check passing} &\\to \\text{DONE} \\\\
    \\text{some evidence present} &\\to \\text{VERIFY} \\\\
    \\text{otherwise} &\\to \\text{APPROVED}
    \\end{aligned}
    $$

    ``INVALID`` is the explicit answer for a contract whose ``dod`` block cannot
    be trusted (spec §3.8); it is never ``APPROVED`` and never ``DONE``, so a
    caller that only skips ``DONE`` (``spec-approve --all``) still sees the
    problem, and ``spec-status`` must report it as a hard error.  DONE requires
    the attested evidence (exit 0, matching digest, ``git_head == HEAD``,
    ``tree_dirty`` false), not a clean tree at read time.
    """
    root = Path(root).resolve()
    spec = Path(spec)
    try:
        payload = spec.read_bytes()
        text = payload.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return "INTAKE"
    state = evidence_state(
        root, spec, text, sha256_hex(payload), git_head(root), approvals_dir
    )
    return str(state["state"])


#: The exhaustive set of ENV prefixes ``canon_command`` may normalise away --
#: exactly the single-thread throttling variables of the compute policy
#: (config/AGENTS.md).  Any other ``VAR=value`` prefix is opaque and blocks
#: grouping: it stays verbatim in the canonical string.
CANON_ENV = frozenset(
    {
        "OMP_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "MKL_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
        "PYTHONDONTWRITEBYTECODE",
    }
)

_ENV_ASSIGN_RE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=(\S*)(?=[ \t]|$)")
_WRAPPER_RES = (
    re.compile(r"nice[ \t]+-n[ \t]*\d+(?=[ \t]|$)"),
    re.compile(r"taskset[ \t]+-c[ \t]*[0-9,\-]+(?=[ \t]|$)"),
    re.compile(r"ionice[ \t]+-c[ \t]*\d+(?=[ \t]|$)"),
)


def canon_command(cmd: str) -> str:
    r"""Canonical form of a DoD command for duplicate detection (SPEC §3.3).

    The transformation is deliberately narrow so that only provably equivalent
    shells collapse into one group:

    * whitespace runs are normalised to single spaces;
    * the throttle wrappers ``nice -n N``, ``taskset -c <list>`` and
      ``ionice -cN`` are removed from the command head, in any order and
      repeatedly (they change resources, not what is being run);
    * leading ENV assignments are recognised only for the exhaustive
      :data:`CANON_ENV` set: their policy value ``1`` is dropped, while any
      other value is preserved in sorted head position, so
      ``OMP_NUM_THREADS=1 ...`` and ``OMP_NUM_THREADS=8 ...`` stay distinct
      canons;
    * an unknown ``VAR=...`` prefix is **not** removed and stops the
      normalisation at that point, so it blocks grouping (two different
      unknown prefixes are two different canonical commands);
    * ``python3 -m`` at the head becomes ``python -m``.

    Keyword case is never changed.
    """
    text = " ".join(cmd.split())
    if not text:
        return text
    kept_env: list[str] = []
    while text:
        match = _ENV_ASSIGN_RE.match(text)
        if match is not None:
            name, value = match.group(1), match.group(2)
            if name not in CANON_ENV:
                break  # unknown prefix: opaque from here on, blocks grouping
            if value != "1":
                kept_env.append(f"{name}={value}")
            text = text[match.end() :].lstrip()
            continue
        wrapper_end: int | None = None
        for pattern in _WRAPPER_RES:
            wrapped = pattern.match(text)
            if wrapped is not None:
                wrapper_end = wrapped.end()
                break
        if wrapper_end is None:
            break
        text = text[wrapper_end:].lstrip()
    if text.startswith("python3 -m "):
        text = "python -m " + text[len("python3 -m ") :]
    if kept_env:
        text = " ".join(sorted(kept_env)) + (" " + text if text else "")
    return text


def command_kind(cmd: str) -> str:
    """Class of the canonical command: pytest/ctest/cmake/ruff/build/other."""
    tokens = canon_command(cmd).split()
    if not tokens:
        return "other"
    if "pytest" in tokens or "py.test" in tokens:
        return "pytest"
    if "ctest" in tokens:
        return "ctest"
    if "ruff" in tokens:
        return "ruff"
    if "cmake" in tokens:
        index = tokens.index("cmake")
        if "--build" in tokens or tokens[index + 1 : index + 2] == ["build"]:
            return "build"
        return "cmake"
    if tokens[0] in ("make", "ninja", "bazel", "meson"):
        return "build"
    if "cargo" in tokens and "build" in tokens:
        return "build"
    return "other"


def is_heavy_command(cmd: str) -> bool:
    """True for runs that must not overlap on this laptop (SPEC §3.3).

    Heavy classes are ``pytest``, ``ctest``, ``ruff``, ``build`` (cmake
    ``--build``/make/ninja/...) -- the commands the compute policy throttles.
    A plain ``cmake`` configure is classified ``cmake`` and stays light.
    """
    kind = command_kind(cmd)
    if kind in ("pytest", "ctest", "ruff", "build"):
        return True
    return False


__all__ = [
    "APPROVALS_DIR",
    "ARCHIVE_REL",
    "CANON_ENV",
    "DOD_ID_MAX_LEN",
    "DOD_ID_RE",
    "DOD_MISSING_ERROR",
    "HOME",
    "INDEX_TOKENS",
    "POLICY_FENCE",
    "RETENTION_VALUES",
    "SPEC_REL",
    "VERIFY_REL",
    "ApprovalRecord",
    "Conflict",
    "DodChecks",
    "FenceOccurrence",
    "PolicyError",
    "Scope",
    "ScopeReport",
    "active_specs",
    "approval_conflicts",
    "approvals_dir_from",
    "approved_scopes",
    "atomic_write",
    "canon_command",
    "classify",
    "classify_approval_records",
    "command_kind",
    "contract_state",
    "declared_token",
    "dod_check_ids",
    "dod_checks_strict",
    "dod_id_problem",
    "evidence_path",
    "evidence_state",
    "fence_occurrences",
    "find_root",
    "find_valid_approval",
    "git_head",
    "glob_match",
    "glob_regex",
    "is_active_spec",
    "is_archived_spec",
    "is_heavy_command",
    "norm_spec_path",
    "now_iso",
    "parse_fences",
    "parse_scope",
    "read_kit_policy",
    "read_text",
    "retention_for",
    "retention_problem",
    "root_hash",
    "scope_allows",
    "scope_digest",
    "scope_report",
    "sha256_hex",
    "slugify",
    "spec_approval_records",
    "spec_dir",
    "spec_files",
    "spec_rel",
    "specs_and_indexes",
    "static_prefix",
    "tracked_files",
    "tree_dirty",
    "worktree_snapshot",
]
