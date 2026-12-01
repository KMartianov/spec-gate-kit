#!/usr/bin/env python3
"""``kit.py`` -- managed-supply CLI for the spec-gate kit (managed-supply-fix-p0).

Commands::

    kit.py build [--root DIR] [--out PATH] [--check] [--json]
    kit.py plan  --target DIR [--source-root DIR] [--manifest PATH]
                 [--select PACKS] [--manage PATH] [--replace PATH]
                 [--keep-local PATH] [--backup] [--prune] [--strict] [--json]
    kit.py apply --target DIR ... (same options as plan)
    kit.py verify --target DIR [--manifest PATH] [--strict] [--json]
    kit.py adopt  --target DIR ... (same options as plan)

Exit codes (normative, spec §3.3)::

    0  clean, nothing to change (or apply succeeded)
    1  the plan contains changes; nothing was written
    2  blocked / conflict / unsafe state
    3  apply failed partially; the installed manifest was not written

Selection (spec §3.3): the default is the **installed** manifest's
``selection`` (``core`` on a fresh target).  ``--select`` is a one-shot
*filter* for this invocation only: it never narrows what the installed manifest
records, a pack it omits keeps its installed record (a warning is printed), and
a pack the installed manifest names that no longer exists in ``kit.json`` is an
explicit error whose recovery is ``adopt --select <known>``.

``verify`` compares the target with an **installed** manifest only (a source
manifest is refused, exit 2); ``plan``/``apply``/``adopt`` additionally compare
the kit identity (``kit.json.name``) and, except for ``adopt``, ``target.path``.

There is no "--force": every conflicted path is named with ``--replace`` or
``--keep-local``.  ``--manage PATH`` is the return path of a ``--keep-local``
override: the path is dropped from ``local_overrides`` and classified again.

Only the Python standard library is used.  The logic lives in
``kit_manifest.py`` next to this file.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit_manifest as km  # noqa: E402

EXIT_CLEAN = 0
EXIT_CHANGES = 1
EXIT_BLOCKED = 2
EXIT_PARTIAL = 3

DEFAULT_SELECTION = ("core",)
CORE_PACK = DEFAULT_SELECTION[0]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _error(message: str) -> int:
    print(f"kit.py: error: {message}", file=sys.stderr)
    return EXIT_BLOCKED


def _warn(message: str) -> None:
    print(f"kit.py: warning: {message}", file=sys.stderr)


def _find_kit(start: Path) -> Path | None:
    current = start if start.is_dir() else start.parent
    while True:
        if (current / km.KIT_JSON).is_file():
            return current
        if current == current.parent:
            return None
        current = current.parent


def _resolve_source_root(value: str | None) -> Path:
    if value:
        root = Path(value).expanduser().resolve()
        if not (root / km.KIT_JSON).is_file():
            raise km.KitError(f"kit.json not found in {root}")
        return root
    for start in (Path.cwd(), Path(__file__).resolve().parent):
        found = _find_kit(start)
        if found is not None:
            return found
    return Path.cwd()


def _parse_selection(values: list[str] | None) -> list[str] | None:
    """Explicit ``--select`` as a sorted list, or ``None`` when it was not given.

    ``None`` is meaningful: it keeps the default selection (the installed
    manifest's selection) distinguishable from an explicit one-shot filter.
    """
    if values is None:
        return None
    names: list[str] = []
    for value in values:
        names.extend(part.strip() for part in value.split(",") if part.strip())
    if not names:
        raise km.KitError("--select is empty; pass at least one pack")
    return sorted(set(names))


def _recorded_selection(installed: dict | None) -> list[str]:
    """Pack names the installed manifest records (sorted, duplicates removed)."""
    names = installed.get("selection") if installed else None
    if not isinstance(names, list):
        return []
    return sorted({name for name in names if isinstance(name, str) and name})


def _recovery_selection(recorded: list[str], known: set[str]) -> list[str]:
    """A concrete ``--select`` value that keeps every known installed pack."""
    suggested = (set(recorded) & known) | ({CORE_PACK} & known)
    return sorted(suggested) or sorted(known)


def _unknown_installed_error(recorded: list[str], known: set[str]) -> km.KitError:
    unknown = sorted(set(recorded) - known)
    hint = ",".join(_recovery_selection(recorded, known))
    return km.KitError(
        f"installed manifest selects pack(s) unknown to kit.json: {', '.join(unknown)}; "
        f"recover with 'adopt --select {hint}' (drops them from the selection and "
        f"records their target files as local overrides, nothing is deleted)"
    )


def _detected_packs(kit: dict, source_manifest: dict, target: Path) -> list[str]:
    """Packs proven on disk by at least one fresh-source file (spec §3.5).

    A pack is detected iff one of its fresh-source paths exists at the target
    with the same type and SHA-256 (and the same mode for a regular file).  The
    pack's ``kit.json`` target prefix bounds the search, so an unrelated empty
    ``skills/`` never detects the ``skills`` pack: an empty directory holds no
    matching file.
    """
    detected: list[str] = []
    for name in sorted(kit["packs"]):
        prefix = kit["packs"][name]["target"]
        if prefix != ".":
            try:
                if not (target / prefix).is_dir():
                    continue
            except OSError:
                continue
        for path, entry in source_manifest["files"].items():
            if entry["pack"] != name:
                continue
            observed = km.fingerprint(target / path)
            if observed.type != entry["type"] or observed.sha256 != entry["sha256"]:
                continue
            if entry["type"] == "file" and observed.mode != entry["mode"]:
                continue
            detected.append(name)
            break
    return detected


def _adopt_selection(
    kit: dict, source_manifest: dict, target: Path, installed: dict | None
) -> list[str]:
    """Selection for ``adopt`` when ``--select`` was not given (spec §3.3/§3.5)."""
    recorded = _recorded_selection(installed)
    if recorded:
        if set(recorded) - set(kit["packs"]):
            raise _unknown_installed_error(recorded, set(kit["packs"]))
        return recorded
    detected = _detected_packs(kit, source_manifest, target)
    if detected:
        return detected
    known = ",".join(sorted(kit["packs"]))
    raise km.KitError(
        "adopt cannot infer the installed pack selection: no fresh-source file of "
        f"any pack matches the target (pass --select PACKS; known: {known})"
    )


def _heal_unknown_packs(
    installed: dict, known: set[str], selection: list[str]
) -> tuple[dict, set[str]]:
    """Drop unknown installed packs and record their files as local overrides.

    Only reachable through an explicit ``adopt --select``: the paths are never
    deleted, only re-labelled as ``local_overrides`` (spec §3.5).
    """
    unknown = sorted(set(_recorded_selection(installed)) - known)
    if not unknown:
        return installed, set()
    healed = json.loads(json.dumps(installed))
    moved = sorted(
        path
        for path, entry in healed.get("files", {}).items()
        if entry.get("pack") in unknown
    )
    overrides = set(healed.get("local_overrides", [])) | set(moved)
    healed["local_overrides"] = sorted(overrides)
    healed["selection"] = sorted(
        (set(healed.get("selection", [])) - set(unknown)) | set(selection)
    )
    _warn(
        f"dropping installed pack(s) unknown to kit.json: {', '.join(unknown)}; "
        f"{len(moved)} target file(s) recorded as local_overrides (nothing deleted)"
    )
    return healed, set(moved)


def _amend_adopted_reasons(plan: km.Plan, moved: set[str]) -> None:
    for item in plan.items:
        if item.path in moved:
            item.reason = (
                "adopted: its pack is no longer in kit.json; the file is recorded "
                "as a local override (nothing deleted)"
            )


def _refuse_restructuring(plan: km.Plan) -> None:
    """file<->directory restructures are refused explicitly (spec §3.3, MS-05)."""
    for item in plan.items:
        if item.state != "type-mismatch":
            continue
        found = item.current.type
        wanted = (item.src or item.inst or {}).get("type")
        if found != "dir" and wanted != "dir":
            continue
        item.blocked = True
        item.reason = (
            f"restructuring unsupported in 0.6.0: {item.path} is a {found} where the "
            f"kit supplies a {wanted}; remove the old {found} manually"
        )


LAYOUTS = ("user", "project")


def _check_layout(target: Path, layout: str) -> None:
    """Validate the declared OpenCode layout before touching the target.

    ``user`` is the OpenCode config root (the historical target). ``project``
    is ``<repo>/.opencode``; the project's ``AGENTS.md`` lives one level up.
    """
    if layout not in LAYOUTS:
        raise km.KitError(f"unknown --layout {layout!r}; expected one of {', '.join(LAYOUTS)}")
    if layout == "project" and target.name != ".opencode":
        raise km.KitError(
            "--layout project requires --target <repo>/.opencode "
            f"(got {target})"
        )


def _check_target_relation(source_root: Path, target: Path) -> None:
    source = source_root.resolve()
    resolved = Path(os.path.realpath(target))
    if resolved == source:
        raise km.KitError("--target equals the kit source directory; choose another DIR")
    if source in resolved.parents:
        raise km.KitError("--target is inside the kit source directory; choose another DIR")


def _load_source_manifest(source_root: Path, manifest_arg: str | None) -> dict:
    path = (
        Path(manifest_arg).expanduser()
        if manifest_arg
        else source_root / km.MANIFEST_NAME
    )
    if not path.is_file():
        raise km.KitError(f"source manifest not found: {path}; run 'kit.py build' first")
    manifest = km.load_manifest(path, expect_kind="source")
    try:
        return km.require_source_v2(manifest)
    except km.ManifestError as exc:
        raise km.ManifestError(f"{path}: {exc}") from exc


def _load_installed(target: Path, *, adopt: bool) -> dict | None:
    """Installed manifest or ``None`` (empty baseline: every path is ``add``).

    A *missing* manifest is a legitimate empty baseline.  A *present but
    unreadable/unknown/non-regular* manifest is not: it is refused unless this
    is the explicit ``adopt`` path, which may rebuild the baseline from the
    files (spec §3.3).
    """
    try:
        return km.load_installed(target)
    except km.ManifestError as exc:
        if adopt:
            _warn(f"ignoring the unusable installed manifest: {exc}")
            return None
        raise km.ManifestError(
            f"{exc}; refusing to guess an unknown baseline -- use 'adopt' to "
            f"migrate explicitly"
        ) from exc


def _print_plan(plan: km.Plan, *, header: str = "plan") -> None:
    print(f"spec-gate-kit {header} -> {plan.target}")
    for item in plan.items:
        marker = "!" if item.blocked else " "
        line = f" {marker} {item.state:<18} {item.path}"
        if item.reason:
            line += f"  # {item.reason}"
        print(line)
    summary = plan.summary()
    parts = [f"{key}={value}" for key, value in sorted(summary.items()) if key != "selection"]
    print(f"summary: {' '.join(parts)}")
    print(f"selection: {', '.join(plan.selection)}")


def _print_apply(result: km.ApplyResult) -> None:
    if result.exit_code == EXIT_BLOCKED:
        print("apply: blocked; nothing was written")
        for failure in result.failures:
            print(f"  blocked: {failure['path']}: {failure['reason']}")
        return
    if result.exit_code != EXIT_CLEAN:
        print("apply: FAILED (partial); the installed manifest was NOT written")
        for path in result.written:
            print(f"  written before the failure: {path}")
        for path in result.removed:
            print(f"  moved to trash before the failure: {path}")
        for failure in result.failures:
            print(f"  failed: {failure['path']}: {failure['reason']}")
        print("  next 'plan' will show the remaining difference; nothing was silently forced")
        return
    if result.written or result.removed:
        print(
            f"apply: {len(result.written)} file(s) written, "
            f"{len(result.removed)} moved to trash"
        )
    else:
        print("apply: nothing to write (already clean)")
    if result.manifest_written and result.manifest_path is not None:
        print(f"manifest written: {result.manifest_path}")
    elif result.manifest_path is not None:
        print(f"manifest unchanged: {result.manifest_path}")


def _apply_result_json(result: km.ApplyResult) -> dict:
    return {
        "exit_code": result.exit_code,
        "written": list(result.written),
        "removed": list(result.removed),
        "failures": list(result.failures),
        "manifest": str(result.manifest_path) if result.manifest_path else None,
        "manifest_written": result.manifest_written,
    }


def _blocked_result_json(plan: km.Plan) -> dict:
    return {
        "exit_code": EXIT_BLOCKED,
        "written": [],
        "removed": [],
        "failures": [
            {"path": item.path, "reason": item.reason or item.state}
            for item in plan.items
            if item.blocked or item.state in km.CONFLICT_STATES
        ],
        "manifest": None,
        "manifest_written": False,
    }


def _emit(payload: dict) -> None:
    print(json.dumps(payload, sort_keys=True, indent=2))


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------


def cmd_build(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser().resolve()
    try:
        kit = km.load_kit_json(root)
        manifest = km.build_source_manifest(root, kit)
    except km.KitError as exc:
        return _error(str(exc))
    out = Path(args.out).expanduser() if args.out else root / km.MANIFEST_NAME
    out = out.resolve() if out.is_absolute() else (Path.cwd() / out).resolve()

    if args.check:
        existing = None
        read_problem: str | None = None
        try:
            payload = json.loads(out.read_text(encoding="utf-8"))
            existing = payload if isinstance(payload, dict) else None
            if existing is None:
                read_problem = f"{out} is not a JSON object"
        except FileNotFoundError:
            read_problem = f"{km.MANIFEST_NAME} is missing: {out}"
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            read_problem = f"cannot read {out}: {exc}"
        differences = [read_problem] if read_problem else km.manifest_differences(manifest, existing)
        if args.json:
            _emit({"ok": not differences, "manifest": str(out), "differences": differences})
        elif differences:
            for difference in differences:
                print(difference)
            print(f"build --check: FAIL ({len(differences)} difference(s))")
        else:
            print(f"build --check: clean ({out})")
        return EXIT_CLEAN if not differences else EXIT_CHANGES

    try:
        km.write_manifest_file(out, manifest)
    except OSError as exc:
        return _error(f"cannot write {out}: {exc}")
    if args.json:
        print(km.manifest_json(manifest), end="")
    else:
        count = len(manifest["files"])
        links = len(manifest["symlinks"])
        print(
            f"manifest written: {out} "
            f"({count} file(s), {links} symlink(s), kit {manifest['kit']['version']})"
        )
    return EXIT_CLEAN


# ---------------------------------------------------------------------------
# plan / apply / adopt
# ---------------------------------------------------------------------------


def _plan_from_args(
    args: argparse.Namespace, *, adopt: bool, source_root: Path
) -> km.Plan:
    """Classify the target: installed first, then selection, then fresh build.

    Order matters and is normative (spec §3.3): the installed manifest is
    loaded **before** the selection is resolved, so a fresh-target default is
    ``core`` while an existing install keeps its recorded packs.
    """
    target = Path(os.path.realpath(Path(args.target).expanduser()))
    source_root = source_root or _resolve_source_root(args.source_root)
    _check_layout(target, getattr(args, "layout", "user"))
    _check_target_relation(source_root, target)
    kit = km.load_kit_json(source_root)
    version = km.read_version(source_root)
    source_manifest = _load_source_manifest(source_root, args.manifest)
    km.check_kit_identity(source_manifest, kit, version=version)

    state_problem = km.check_state_dir(target)
    if state_problem is not None:
        raise km.KitError(f"{state_problem}; it must be a real directory")

    installed = _load_installed(target, adopt=adopt)
    if installed is not None:
        km.check_kit_identity(installed, kit)
        km.check_target_path(installed, target, adopt=adopt)
        # §3.2: a supplied source root is compared against the installed
        # receipt.  Non-blocking on purpose -- a stale receipt is the normal
        # pre-upgrade state, and `apply` rewrites it; a v1 manifest has none.
        if (
            not adopt
            and installed.get("schema_version") == km.MANIFEST_SCHEMA_VERSION
            and installed.get("source_manifest_sha256")
            != km.source_manifest_digest(source_manifest)
        ):
            _warn(
                "installed receipt differs from the current source manifest; "
                "apply will update it"
            )

    known = set(kit["packs"])
    recorded = _recorded_selection(installed)
    explicit = _parse_selection(args.select)

    if explicit is not None:
        unknown = sorted(set(explicit) - known)
        if unknown:
            raise km.KitError(f"unknown pack(s) in --select: {', '.join(unknown)}")
        selection = explicit
        unknown_installed = sorted(set(recorded) - known)
        if unknown_installed and not adopt:
            raise _unknown_installed_error(recorded, known)
        omitted = sorted(set(recorded) - set(selection))
        if omitted:
            _warn(
                f"--select omits installed pack(s): {', '.join(omitted)}; this is a "
                f"one-shot filter, the installed selection is unchanged"
            )
    elif adopt:
        selection = _adopt_selection(kit, source_manifest, target, installed)
    else:
        if set(recorded) - known:
            raise _unknown_installed_error(recorded, known)
        selection = recorded or list(DEFAULT_SELECTION)

    moved: set[str] = set()
    if adopt and explicit is not None and installed is not None:
        installed, moved = _heal_unknown_packs(installed, known, selection)

    keep_local = set(args.keep_local or []) | moved
    manage = set(args.manage or [])
    both = manage & keep_local
    if both:
        raise km.KitError(
            f"--manage and --keep-local name the same path: {sorted(both)[0]}"
        )

    problems = km.fresh_build_differences(source_root, source_manifest)
    if problems:
        where = (
            "the supplied --manifest does not match"
            if args.manifest
            else "MANIFEST.json does not match"
        )
        raise km.KitError(
            f"{where} a fresh build of the source tree (--manifest is an assertion, "
            f"not a second source; run 'kit.py build' first):\n  "
            + "\n  ".join(problems)
        )

    plan = km.build_plan(
        source_manifest,
        installed,
        target,
        selection=selection,
        known_packs=known,
        project_owned=kit["project_owned"],
        replace=set(args.replace or []),
        keep_local=keep_local,
        manage=manage,
        prune=args.prune,
        strict=args.strict,
        adopt=adopt,
    )
    _refuse_restructuring(plan)
    if moved:
        _amend_adopted_reasons(plan, moved)
    return plan


def cmd_plan(args: argparse.Namespace) -> int:
    try:
        source_root = _resolve_source_root(args.source_root)
        plan = _plan_from_args(args, adopt=False, source_root=source_root)
    except km.KitError as exc:
        return _error(str(exc))
    if args.json:
        _emit(plan.to_json())
    else:
        _print_plan(plan)
    return plan.exit_code()


def _run_apply(args: argparse.Namespace, *, adopt: bool) -> int:
    header = "adopt" if adopt else "apply"
    try:
        source_root = _resolve_source_root(args.source_root)
        plan = _plan_from_args(args, adopt=adopt, source_root=source_root)
    except km.KitError as exc:
        return _error(str(exc))
    if args.json:
        if plan.is_blocked():
            _emit({"plan": plan.to_json(), "result": _blocked_result_json(plan)})
            return EXIT_BLOCKED
    else:
        # The plan is printed BEFORE any write (spec §3.5).
        _print_plan(plan, header=header)
    if plan.is_blocked():
        print("apply: blocked; nothing was written")
        return EXIT_BLOCKED
    result = km.apply_plan(plan, source_root, backup=args.backup)
    if args.json:
        _emit({"plan": plan.to_json(), "result": _apply_result_json(result)})
    else:
        _print_apply(result)
    if result.exit_code == 0:
        print(
            "kit.py: reminder: register plugins/spec-gate.ts in the target's "
            "opencode.json (project-owned; the installer does not edit it)",
            file=sys.stderr,
        )
    return result.exit_code


def cmd_apply(args: argparse.Namespace) -> int:
    return _run_apply(args, adopt=False)


def cmd_adopt(args: argparse.Namespace) -> int:
    return _run_apply(args, adopt=True)


# ---------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------


def cmd_verify(args: argparse.Namespace) -> int:
    target = Path(os.path.realpath(Path(args.target).expanduser()))
    path = (
        Path(args.manifest).expanduser()
        if args.manifest
        else target / km.INSTALLED_MANIFEST_REL
    )
    try:
        state_problem = km.check_state_dir(target)
        if state_problem is not None:
            raise km.KitError(f"{state_problem}; it must be a real directory")
        # verify is evidence about an installation: a source manifest (even a
        # byte-identical payload copy) is refused here (spec §3.3).
        manifest = km.load_manifest(path, expect_kind="installed")
        km.check_target_path(manifest, target)
    except km.KitError as exc:
        return _error(str(exc))
    plan = km.verify_installed(target, manifest, expect_kind="installed")
    code = km.verify_exit_code(plan)
    if args.json:
        _emit(plan.to_json())
    else:
        _print_plan(plan, header="verify")
        if code == EXIT_CLEAN:
            print("verify: clean (no drift)")
        elif code == EXIT_BLOCKED:
            print("verify: unsafe state; resolve the blocked path(s)")
        else:
            print("verify: drift detected")
    return code


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def _add_install_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--target", required=True, help="destination directory")
    parser.add_argument(
        "--layout",
        choices=LAYOUTS,
        default="user",
        help=(
            "target layout: user = OpenCode config root (default); "
            "project = <repo>/.opencode, with <repo>/AGENTS.md"
        ),
    )
    parser.add_argument(
        "--source-root",
        default=None,
        help="kit checkout root (default: nearest ancestor with kit.json, else cwd)",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help=(
            "source manifest asserted against a fresh build (default: "
            "<source-root>/MANIFEST.json); it is an assertion, not a second source"
        ),
    )
    parser.add_argument(
        "--select",
        action="append",
        default=None,
        metavar="PACKS",
        help=(
            "one-shot comma-separated pack filter for this invocation only "
            "(default: the installed manifest's selection, else core)"
        ),
    )
    parser.add_argument(
        "--manage",
        action="append",
        default=None,
        metavar="PATH",
        help=(
            "drop one --keep-local path from local_overrides and classify it again; "
            "combine with --replace PATH to overwrite the local file"
        ),
    )
    parser.add_argument(
        "--replace",
        action="append",
        default=None,
        metavar="PATH",
        help=(
            "allow overwriting one conflicted path; on a local override this drops "
            "the override and writes the kit payload"
        ),
    )
    parser.add_argument(
        "--keep-local",
        action="append",
        default=None,
        metavar="PATH",
        help="drop one path from the managed set and record it as a local override",
    )
    parser.add_argument("--backup", action="store_true", help="write <file>.bak before overwriting")
    parser.add_argument(
        "--prune",
        action="store_true",
        help="move remove-candidates to .spec-gate-kit/trash/ instead of keeping them",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="treat unmanaged files under managed roots ('extra') as an error",
    )
    parser.add_argument("--json", action="store_true", help="print one JSON object")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kit.py",
        description=(
            "Managed supply for the spec-gate kit: build the source manifest and "
            "plan/apply/verify/adopt it into a target directory."
        ),
        epilog=(
            "Exit codes: 0 clean, 1 changes planned (nothing written), "
            "2 blocked/conflict, 3 apply failed partially (no new manifest). "
            "Default selection: the installed manifest's selection, else core; "
            "--select is a one-shot filter that is never persisted."
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    build = subparsers.add_parser("build", help="build MANIFEST.json from kit.json")
    build.add_argument("--root", default=".", help="kit checkout root (default: cwd)")
    build.add_argument("--out", default=None, help="output path (default: <root>/MANIFEST.json)")
    build.add_argument(
        "--check",
        action="store_true",
        help=(
            "compare the schema v2 payload with the existing manifest (provenance "
            "is not part of the payload; a schema v1 manifest is not clean)"
        ),
    )
    build.add_argument("--json", action="store_true", help="print JSON")
    build.set_defaults(func=cmd_build)

    plan = subparsers.add_parser("plan", help="classify the target against the manifests")
    _add_install_options(plan)
    plan.set_defaults(func=cmd_plan)

    apply_parser = subparsers.add_parser("apply", help="execute a clean plan (manifest last)")
    _add_install_options(apply_parser)
    apply_parser.set_defaults(func=cmd_apply)

    adopt = subparsers.add_parser("adopt", help="explicit migration without (or with) a manifest")
    _add_install_options(adopt)
    adopt.set_defaults(func=cmd_adopt)

    verify = subparsers.add_parser("verify", help="report drift against an installed manifest")
    verify.add_argument("--target", required=True, help="destination directory")
    verify.add_argument(
        "--manifest",
        default=None,
        help=(
            "installed manifest to verify against (default: "
            "<target>/.spec-gate-kit/manifest.json); a source manifest is refused"
        ),
    )
    verify.add_argument(
        "--strict",
        action="store_true",
        help="accepted for CLI symmetry; verify never scans extras",
    )
    verify.add_argument("--json", action="store_true", help="print one JSON object")
    verify.set_defaults(func=cmd_verify)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
