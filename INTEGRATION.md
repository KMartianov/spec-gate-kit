# Integration interface — spec-gate-kit

This file is the **consumer-facing contract** of `spec-gate-kit`. It is generic:
it describes what an OpenCode configuration/build can install and rely on, and
it deliberately contains **no sandbox/execution-specific assumptions**. The
gate is a soft guardrail, not a security boundary.

## 1. Version and pinning

- `VERSION` — semver of the kit; `MANIFEST.json` `kit.version` must match it.
- `MANIFEST.json` is the source manifest (schema v2, payload-only):
  `files` + `symlinks`, no `source`/`layout` block. Do not hand-edit; build with
  `python3 config/tools/gov/kit.py build`, check with `--check`.
- Pin a released tag/commit and the manifest hashes; do not consume a floating
  working tree.

## 2. What is shipped

Packs are declared in `kit.json` and installed by `install.sh`:

| Pack | Contents | Notes |
|---|---|---|
| `core` | `plugins/spec-gate.ts`, `bin/**`, `templates/**`, `command/**`, `tools/gov/**` | always required |
| `skills` | 4 kit skills (`spec-gate`, `handoff`, `synthesis`, `communication`) | optional |
| `skills-local` | 9 optional science/C++ skills | optional |
| `agents` | 5 built-in OMOS append prompts | optional; requires `skills` |
| `agents-custom` | 5 custom-agent append prompts | optional; project must define the custom agents |

`install.sh` default is a read-only plan; `--apply` writes a clean plan,
`--verify` compares the target with the installed manifest. The installer never
edits project-owned files (`opencode.json`, `AGENTS.md`,
`oh-my-opencode-slim.json`, `.slim/**`, `docs/**`, `verify/**`, `VERSION`,
`README.md`, `.gitignore`, `.github/**`). Project-owned files are the consumer's
responsibility.

## 3. OpenCode wiring

- **Plugin discovery (OpenCode 2.4.x):** local `.ts`/`.js` files are loaded from
  the config root's `plugins/` directory (plural) and from a project's
  `.opencode/plugins/` directory. The canonical path is
  `plugins/spec-gate.ts`.
- `plugin/` (singular) is not the canonical directory. A file path placed in an
  `opencode.json` `plugins` array is not a substitute for directory discovery
  (the array accepts plugin directories, not file entries).
- The installer does **not** register the plugin in `opencode.json`; in a
  standard user/project config the directory discovery is sufficient. A
  consumer that uses a non-standard layout must register the directory itself.
- The plugin is loaded once per plugin runtime. Session `directory` is captured
  at setup; a consumer that relies on a per-session Location after a session
  move must verify the runtime behavior on its OpenCode version.

## 4. Runtime paths and environment

| Purpose | Default | Override |
|---|---|---|
| Approvals store | `$HOME/.local/share/opencode/approvals/<repo_key>/` | TS plugin: none; Python CLIs: `OPENCODE_APPROVALS_DIR` (except `dod-run`, which pins the fixed store) |
| Audit journal | `$HOME/.local/share/opencode/audit/spec-gate.jsonl` | `OPENCODE_SPEC_GATE_AUDIT_FILE` (absolute path) |
| Evidence | `<project>/verify/<id>.json` (schema v3) | fixed |
| CLI | `<config>/bin/*` | consumer may expose `bin` on `PATH` or call absolute paths |

Approvals are repo-scoped (`repo_key` = git common dir + project subpath);
legacy root-key records are read dual-accept. A clone or move makes approvals
invisible until the consumer re-materializes or re-approves them. The evidence
store is flat `verify/<id>.json`; DoD ids must be unique across active contracts.

## 5. Contract formats

- A contract is a `.md` file directly in `.slim/spec/` with a status line.
  `roadmap`/`index` are portfolio indexes, not contracts.
- `scope` fence (info string exactly `scope`, JSON `{allow, deny}`) is the only
  write mandate; missing/invalid/empty grants nothing (fail-closed).
- `dod` fence (info string exactly `dod`, JSON `{checks:[{id,cmd}]}`) is the
  machine-readable verification circuit; `dod-run` requires a valid human
  approval and a clean worktree, then writes `verify/<id>.json`.
- `docs/**` is human-only in gated projects; the plugin refuses tool writes even
  with a mandate or `GATE-OFF`.
- Human-only CLIs: `spec-approve`, `spec-revoke`, `gate-off`, `gate-on` (plus
  `spec-retire --force`/`standing`). Agents may run `spec-status`,
  `spec-preflight`, `docs-lint`, `docs-fresh`, `dod-run`, `wave-run`,
  `spec-retire --done` under the contract rules.

## 6. Compatibility and honest limits

- Live smoke: OpenCode **2.4.3** with OMOS **3.0.6** (2026-12-02);
  OpenCode 2.2.5 is a historical baseline, not a current target.
- Upstream OMOS alignment: **3.0.8**.
- The gate is a soft guardrail. `shell`, Code Mode, MCP servers and any process
  with the same uid can bypass it; OS isolation is the real boundary and is
  owned by the execution/sandbox layer, not by this kit.
- The kit does not parse shell commands, does not enforce mount policy and does
  not depend on a particular sandbox implementation.

## 7. Consumer checklist

1. Pin the kit tag/commit and `MANIFEST.json`.
2. Run `install.sh --target <config-root> --select ... --apply`; run `--verify`.
3. Ensure the plugin is discoverable at `<config-root>/plugins/spec-gate.ts`.
4. Mount/expose approvals and audit according to the paths above; keep the
   config root writable only where the consumer intends.
5. Run a smoke: unapproved write in a gated project → `[SPEC-GATE BLOCKED]`;
   approved scope → allowed; `spec-status` sees the approval; `dod-run` writes
   evidence.
