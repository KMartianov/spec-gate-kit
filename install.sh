#!/usr/bin/env bash
#
# spec-gate-kit installer — managed-supply frontend.
#
# Default is a READ-ONLY plan. Nothing is written unless --apply is given.
#
# Usage:
#   bash install.sh --target DIR [--inspect|--json]
#   bash install.sh --target DIR --apply [--layout user|project] [--select core,skills] [--backup] [--init-agents]
#   bash install.sh --target DIR --verify
#   bash install.sh --target DIR --adopt [--replace PATH|--keep-local PATH|--manage PATH]
#   bash install.sh --help
#
# Requires bash >= 4.4 (empty-array expansion under `set -u`), Python >= 3.11.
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
  bash install.sh --target DIR --apply [--layout user|project] [--select core,skills] [--backup] [--init-agents]
  bash install.sh --target DIR --verify
  bash install.sh --target DIR --adopt [--replace PATH|--keep-local PATH|--manage PATH]
  bash install.sh --help

Actions:
  (default) / --inspect   print the plan; never writes
  --apply                 write a clean plan; conflicts require --replace or --keep-local
  --verify                compare target with the installed manifest (installed kind only)
  --adopt                 explicit migration when the installed manifest is missing/broken

Options:
  --target DIR            destination directory (required)
  --layout LAYOUT         user (default) = OpenCode config root;
                          project = <repo>/.opencode, with <repo>/AGENTS.md
  --select LIST           one-shot pack filter for this run, e.g. core,skills
                          (default: the installed manifest's selection; core on a
                          fresh target; --select never narrows what is recorded)
  --manage PATH           undo --keep-local: classify PATH as managed again
  --replace PATH          overwrite one conflicting target path (repeatable);
                          on a local override it drops the override and writes the kit
  --keep-local PATH       stop managing one path and record it as a local override
  --backup                keep <path>.bak before overwriting (only with --replace/--manage)
  --init-agents           with --apply, create AGENTS.md from templates/AGENTS.snippet.md
                          only when the target has no AGENTS.md; never overwrite
  --prune                 move removed managed files to .spec-gate-kit/trash/
  --strict                report extra files under managed roots as errors
  --json                  machine-readable output (apply emits one {plan,result} object)
  --manifest FILE         source manifest asserted against a fresh build
                          (default: <kit>/MANIFEST.json; it is not a second source)
  --source-root DIR       explicit kit source root (default: this directory)
  -h, --help              show this help

Layout of the installed target: plugins/, bin/**, tools/gov/, command/,
templates/, .spec-gate-kit/manifest.json (schema v2, kind=installed).
Optional packs add skills/** (skills) and oh-my-opencode-slim/** (agents);
only the selected packs are written.

Safety:
  * project-owned files (AGENTS.md, ARCH.md, README.md, VERSION, .slim/**,
    .gitignore, .github/**, verify/**, docs/**, data/**, machine JSON) are never
    written or removed by this installer;
  * a local edit is never overwritten automatically;
  * the installed manifest is written last; a partial apply leaves the old one;
  * registering the plugin in the receiving project's opencode.json is
    project-owned: this installer only prints a reminder, it never edits it.

Requires bash >= 4.4 and Python >= 3.11.
Exit codes: 0 clean, 1 plan has changes (nothing written), 2 blocked/conflict,
3 partial apply failure (manifest not written).
EOF
}

if [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
  usage
  exit 0
fi

# Bash 4.4 floor: `${EXTRA[@]}` on an empty array is an unbound-variable error
# under `set -u` before 4.4. Guard explicitly instead of claiming 3.2 support.
if [ "${BASH_VERSINFO[0]:-0}" -lt 4 ] \
  || { [ "${BASH_VERSINFO[0]:-0}" -eq 4 ] && [ "${BASH_VERSINFO[1]:-0}" -lt 4 ]; }; then
  echo "install.sh: error: bash >= 4.4 required, found ${BASH_VERSION:-unknown}" >&2
  exit 2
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
INIT_AGENTS=0
LAYOUT="user"
SELECTS=()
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
    --layout)
      need_value "$@"; LAYOUT="$2"; shift 2 ;;
    --layout=*)
      LAYOUT="${1#*=}"; shift ;;
    --select)
      need_value "$@"; SELECTS+=("$2"); EXTRA+=("--select" "$2"); shift 2 ;;
    --select=*)
      SELECTS+=("${1#*=}"); EXTRA+=("--select" "${1#*=}"); shift ;;
    --init-agents)
      INIT_AGENTS=1; shift ;;
    --manage)
      need_value "$@"; EXTRA+=("--manage" "$2"); shift 2 ;;
    --manage=*)
      EXTRA+=("--manage" "${1#*=}"); shift ;;
    --replace)
      need_value "$@"; EXTRA+=("--replace" "$2"); shift 2 ;;
    --replace=*)
      EXTRA+=("--replace" "${1#*=}"); shift ;;
    --keep-local)
      need_value "$@"; EXTRA+=("--keep-local" "$2"); shift 2 ;;
    --keep-local=*)
      EXTRA+=("--keep-local" "${1#*=}"); shift ;;
    --backup|--prune|--strict)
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

case "$LAYOUT" in
  user|project) ;;
  *) echo "install.sh: error: --layout must be user or project" >&2; exit 2 ;;
esac
if [ "$LAYOUT" = "project" ] && [ "$(basename "$TARGET")" != ".opencode" ]; then
  echo "install.sh: error: --layout project requires --target <repo>/.opencode" >&2
  exit 2
fi
if [ "$LAYOUT" = "project" ]; then
  AGENTS_ROOT="$(dirname "$TARGET")"
else
  AGENTS_ROOT="$TARGET"
fi

if [ "${#SELECTS[@]}" -gt 0 ]; then
  COMBINED="$(IFS=,; echo "${SELECTS[*]}")"
  # kit.py strips whitespace around the commas; mirror that so these warnings
  # describe the effective selection (e.g. --select "core, agents").
  COMBINED="${COMBINED//[[:space:]]/}"
  case ",$COMBINED," in
    *",agents,"*)
      case ",$COMBINED," in
        *",skills,"*) ;;
        *) echo "install.sh: warning: agents requires the skills pack; add 'skills' to --select" >&2 ;;
      esac
      ;;
  esac
  case ",$COMBINED," in
    *",agents-custom,"*)
      echo "install.sh: warning: agents-custom appends are inert until custom agents are defined in project-owned oh-my-opencode-slim.json (see templates/custom-agents.example.json)" >&2
      ;;
  esac
fi

if [ "$INIT_AGENTS" -eq 1 ]; then
  if [ "$ACTION" != "apply" ]; then
    echo "install.sh: error: --init-agents requires --apply" >&2
    exit 2
  fi
  mkdir -p "$TARGET"
  if [ -f "$AGENTS_ROOT/AGENTS.md" ]; then
    echo "install.sh: warning: $AGENTS_ROOT/AGENTS.md exists; not overwriting" >&2
  else
    cp "$ROOT/config/templates/AGENTS.snippet.md" "$AGENTS_ROOT/AGENTS.md"
    echo "install.sh: created $AGENTS_ROOT/AGENTS.md from templates/AGENTS.snippet.md" >&2
  fi
elif [ "$ACTION" = "apply" ] && [ ! -f "$AGENTS_ROOT/AGENTS.md" ]; then
  echo "install.sh: warning: $AGENTS_ROOT/AGENTS.md is missing; merge templates/AGENTS.snippet.md before relying on spec-gate/compute rules" >&2
fi

# `verify` defaults to the installed manifest inside the target. Only an
# explicit --manifest overrides that; never feed it the source manifest.
if [ "$MANIFEST_EXPLICIT" -eq 0 ] && [ "$ACTION" != "verify" ] \
   && [ -z "$MANIFEST" ] && [ -f "$SOURCE_ROOT/MANIFEST.json" ]; then
  MANIFEST="$SOURCE_ROOT/MANIFEST.json"
fi

ARGS=("$ACTION" "--target" "$TARGET")
if [ "$ACTION" != "verify" ]; then
  ARGS+=("--source-root" "$SOURCE_ROOT" "--layout" "$LAYOUT")
fi
if [ -n "$MANIFEST" ]; then
  ARGS+=("--manifest" "$MANIFEST")
fi
# Safe empty-array expansion (bash >= 4.4, guarded above): never append an
# unquoted empty word.
if [ "${#EXTRA[@]}" -gt 0 ]; then
  ARGS+=("${EXTRA[@]}")
fi

exec python3 "$KIT" "${ARGS[@]}"
