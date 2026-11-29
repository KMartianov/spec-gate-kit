#!/usr/bin/env bash
#
# spec-gate-kit installer — managed-supply frontend.
#
# Default is a READ-ONLY plan. Nothing is written unless --apply is given.
#
# Usage:
#   bash install.sh --target DIR [--inspect|--json]
#   bash install.sh --target DIR --apply [--select core,skills] [--backup]
#   bash install.sh --target DIR --verify
#   bash install.sh --target DIR --adopt [--replace PATH|--keep-local PATH]
#   bash install.sh --help
#
# Exit codes: 0 clean, 1 plan has changes (nothing written), 2 blocked/conflict,
# 3 partial apply failure (manifest not written).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KIT="$ROOT/config/tools/gov/kit.py"

usage() {
  cat <<'EOF'
spec-gate-kit installer (managed supply)

Usage:
  bash install.sh --target DIR [--inspect|--json]
  bash install.sh --target DIR --apply [--select core,skills] [--backup]
  bash install.sh --target DIR --verify
  bash install.sh --target DIR --adopt [--replace PATH|--keep-local PATH]
  bash install.sh --help

Actions:
  (default) / --inspect   print the plan; never writes
  --apply                 write a clean plan; conflicts require --replace or --keep-local
  --verify                compare target with the installed manifest
  --adopt                 explicit migration when no installed manifest exists

Options:
  --target DIR            destination directory (required)
  --select LIST           packs to manage, e.g. core,skills (default: core)
  --replace PATH          overwrite one conflicting target path (repeatable)
  --keep-local PATH       stop managing one path and record it as a local override
  --backup                keep <path>.bak before replacing
  --prune                 move removed managed files to .spec-gate-kit/trash/
  --strict                report extra files under managed roots as errors
  --json                  machine-readable plan/verify output
  --manifest FILE         explicit source manifest (default: <kit>/MANIFEST.json)
  --source-root DIR       explicit kit source root (default: this directory)
  -h, --help              show this help

Safety:
  * project-owned files (AGENTS.md, ARCH.md, .slim/spec/**, verify/**, docs/**,
    data/**, machine JSON) are never written or removed by this installer;
  * a local edit is never overwritten automatically;
  * the installed manifest is written last; a partial apply leaves the old one.

Exit codes: 0 clean, 1 plan has changes (nothing written), 2 blocked/conflict,
3 partial apply failure (manifest not written).
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
  exit 0
fi

if [ ! -f "$KIT" ]; then
  echo "install.sh: error: missing $KIT" >&2
  exit 2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "install.sh: error: python3 not found (requires Python >= 3.11)" >&2
  exit 2
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info[:2] >= (3, 11) else 1)'; then
  echo "install.sh: error: Python >= 3.11 required, found $(python3 -V 2>&1)" >&2
  exit 2
fi

ACTION="plan"
TARGET=""
SOURCE_ROOT="$ROOT"
MANIFEST=""
MANIFEST_EXPLICIT=0
EXTRA=()

need_value() {
  if [ "$#" -lt 2 ]; then
    echo "install.sh: error: $1 requires a value" >&2
    exit 2
  fi
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --target)
      need_value "$@"; TARGET="$2"; shift 2 ;;
    --target=*)
      TARGET="${1#*=}"; shift ;;
    --apply)
      ACTION="apply"; shift ;;
    --inspect)
      ACTION="plan"; shift ;;
    --verify)
      ACTION="verify"; shift ;;
    --adopt)
      ACTION="adopt"; shift ;;
    --json)
      EXTRA+=("--json"); shift ;;
    --select)
      need_value "$@"; EXTRA+=("--select" "$2"); shift 2 ;;
    --select=*)
      EXTRA+=("--select" "${1#*=}"); shift ;;
    --replace)
      need_value "$@"; EXTRA+=("--replace" "$2"); shift 2 ;;
    --keep-local)
      need_value "$@"; EXTRA+=("--keep-local" "$2"); shift 2 ;;
    --backup|--prune|--strict|--from-source)
      EXTRA+=("$1"); shift ;;
    --manifest)
      need_value "$@"; MANIFEST="$2"; MANIFEST_EXPLICIT=1; shift 2 ;;
    --manifest=*)
      MANIFEST="${1#*=}"; MANIFEST_EXPLICIT=1; shift ;;
    --source-root)
      need_value "$@"; SOURCE_ROOT="$2"; shift 2 ;;
    --source-root=*)
      SOURCE_ROOT="${1#*=}"; shift ;;
    *)
      echo "install.sh: error: unknown argument: $1" >&2
      usage >&2
      exit 2 ;;
  esac
done

if [ -z "$TARGET" ]; then
  echo "install.sh: error: --target DIR is required" >&2
  usage >&2
  exit 2
fi

# `verify` defaults to the installed manifest inside the target. Only an
# explicit --manifest overrides that; never feed it the source manifest.
if [ "$MANIFEST_EXPLICIT" -eq 0 ] && [ "$ACTION" != "verify" ] \
   && [ -z "$MANIFEST" ] && [ -f "$SOURCE_ROOT/MANIFEST.json" ]; then
  MANIFEST="$SOURCE_ROOT/MANIFEST.json"
fi

ARGS=("$ACTION" "--target" "$TARGET")
if [ "$ACTION" != "verify" ]; then
  ARGS+=("--source-root" "$SOURCE_ROOT")
fi
if [ -n "$MANIFEST" ]; then
  ARGS+=("--manifest" "$MANIFEST")
fi

exec python3 "$KIT" "${ARGS[@]}" "${EXTRA[@]}"
