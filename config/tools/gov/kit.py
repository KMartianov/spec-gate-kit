#!/usr/bin/env python3
"""``kit.py`` -- managed-supply CLI for the spec-gate kit (managed-supply-p0).

Commands::

    kit.py build [--root DIR] [--out PATH] [--check] [--json]
    kit.py plan  --target DIR [--source-root DIR] [--manifest PATH]
                 [--select PACKS] [--replace PATH] [--keep-local PATH]
                 [--backup] [--prune] [--strict] [--json]
    kit.py apply --target DIR ... (same options as plan)
    kit.py verify --target DIR [--manifest PATH] [--strict] [--json]
    kit.py adopt  --target DIR ... (same options as plan)

Exit codes (normative, spec §3.3)::

    0  clean, nothing to change (or apply succeeded)
    1  the plan contains changes; nothing was written
    2  blocked / conflict / unsafe state
    3  apply failed partially; the installed manifest was not written

The default selection is ``core`` only; ``skills`` and ``agents`` are optional
packs.  There is no "--force": every conflicted path is named with ``--replace``
or ``--keep-local``.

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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _error(message: str) -> int:
    print(f"kit.py: error: {message}", file=sys.stderr)
    return EXIT_BLOCKED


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


def _parse_selection(values: list[str] | None) -> list[str]:
    names: list[str] = []
    for value in values or []:
        names.extend(part.strip() for part in value.split(",") if part.strip())
    return sorted(set(names)) or list(DEFAULT_SELECTION)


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
    return km.load_manifest(path, expect_kind="source")


def _load_installed(target: Path, *, adopt: bool) -> dict | None:
    """Installed manifest or ``None`` (empty baseline: every path is ``add``).

    A *missing* manifest is a legitimate empty baseline.  A *present but
    unreadable/unknown* manifest is not: it is refused unless this is the
    explicit ``adopt`` path, which may rebuild the baseline from the files.
    """
    path = target / km.INSTALLED_MANIFEST_REL
    if not path.is_file():
        return None
    try:
        return km.load_manifest(path, expect_kind="installed")
    except km.ManifestError as exc:
        if adopt:
            print(
                f"kit.py: warning: ignoring the unusable installed manifest: {exc}",
                file=sys.stderr,
            )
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


def _plan_from_args(args: argparse.Namespace, *, adopt: bool) -> km.Plan:
    target = Path(args.target).expanduser()
    source_root = _resolve_source_root(args.source_root)
    _check_target_relation(source_root, target)
    kit = km.load_kit_json(source_root)
    source_manifest = _load_source_manifest(source_root, args.manifest)
    version = km.read_version(source_root)
    if source_manifest["kit"]["version"] != version:
        raise km.KitError(
            f"MANIFEST.json kit.version {source_manifest['kit']['version']!r} does not "
            f"match VERSION {version!r}; run 'kit.py build' first"
        )
    selection = _parse_selection(args.select)
    unknown = sorted(set(selection) - set(kit["packs"]))
    if unknown:
        raise km.KitError(f"unknown pack(s) in --select: {', '.join(unknown)}")
    installed = _load_installed(
        Path(os.path.realpath(target)),
        adopt=adopt,
    )
    problems = km.source_drift(source_manifest, source_root, selection)
    if problems:
        raise km.KitError(
            "the source tree does not match MANIFEST.json "
            "(run 'kit.py build' first):\n  " + "\n  ".join(problems)
        )
    return km.build_plan(
        source_manifest,
        installed,
        target,
        selection=selection,
        known_packs=set(kit["packs"]),
        project_owned=kit["project_owned"],
        replace=set(args.replace or []),
        keep_local=set(args.keep_local or []),
        prune=args.prune,
        strict=args.strict,
        adopt=adopt,
    )


def cmd_plan(args: argparse.Namespace) -> int:
    try:
        plan = _plan_from_args(args, adopt=False)
    except km.KitError as exc:
        return _error(str(exc))
    if args.json:
        _emit(plan.to_json())
    else:
        _print_plan(plan)
    return plan.exit_code()


def _run_apply(args: argparse.Namespace, *, adopt: bool) -> int:
    try:
        plan = _plan_from_args(args, adopt=adopt)
    except km.KitError as exc:
        return _error(str(exc))
    if plan.is_blocked():
        if args.json:
            _emit(plan.to_json())
        else:
            _print_plan(plan, header="apply" if not adopt else "adopt")
            print("apply: blocked; nothing was written")
        return EXIT_BLOCKED
    source_root = _resolve_source_root(args.source_root)
    result = km.apply_plan(plan, source_root, backup=args.backup)
    if args.json:
        _emit(result.to_json())
    else:
        _print_plan(plan, header="apply" if not adopt else "adopt")
        _print_apply(result)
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
        manifest = km.load_manifest(path)
    except km.KitError as exc:
        return _error(str(exc))
    plan = km.verify_installed(target, manifest)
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
        "--source-root",
        default=None,
        help="kit checkout root (default: nearest ancestor with kit.json, else cwd)",
    )
    parser.add_argument(
        "--manifest",
        default=None,
        help="source manifest path (default: <source-root>/MANIFEST.json)",
    )
    parser.add_argument(
        "--select",
        action="append",
        default=None,
        metavar="PACKS",
        help="comma-separated pack selection (default: core)",
    )
    parser.add_argument(
        "--replace",
        action="append",
        default=None,
        metavar="PATH",
        help="allow overwriting one conflicted path",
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
        "--from-source",
        action="store_true",
        help=(
            "explicitly allow installing from a working checkout; provenance "
            "is still recorded honestly (dirty=true when the tree is dirty)"
        ),
    )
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
            "2 blocked/conflict, 3 apply failed partially (no new manifest)."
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
            "compare the payload with the existing manifest (provenance is "
            "excluded: HEAD moves when the manifest itself is committed)"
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
        help="manifest to verify against (default: <target>/.spec-gate-kit/manifest.json)",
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
