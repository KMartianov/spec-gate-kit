---
name: spec-gate
description: Use in a project with .slim/spec before writing code. Explains the minimum gate procedure, the scope mandate, human approval, DoD evidence, and docs immutability.
---

# Spec gate

## When it is active

The gate is active when a directory above the target contains `.slim/spec/`.
In such a project, a tool write is allowed only through the `scope` fence of an
active, human-approved contract.

## Minimum procedure

Set the installed config root once:

```sh
CONFIG_ROOT="${OPENCODE_CONFIG:-$HOME/.config/opencode}"
```

For a project-local install, set `CONFIG_ROOT` to `<repo>/.opencode`.

1. Read `ARCH.md` and `.slim/spec/ROADMAP.md` when present.
2. Run `"$CONFIG_ROOT/bin/spec-status" --brief` to see active contracts,
   lanes, and evidence.
3. Write the contract as `.slim/spec/<slug>.md` with:
   - status `draft`;
   - goals and non-goals;
   - a `scope` fence;
   - a `dod` fence;
   - an approval section.
4. Ask the human to approve:
   `"$CONFIG_ROOT/bin/spec-approve" <slug>`, or `/spec-approve <slug>` in the
   TUI.
   Agents must not run the approval CLI, create an approval record, or edit the
   status line.
5. After approval, write only paths covered by `scope` and not covered by
   `deny`.
6. Run the DoD with `"$CONFIG_ROOT/bin/dod-run"`; it writes `verify/<id>.json`.
7. `spec-status` is derived; do not create a second state file.
8. Retire a DONE task with `spec-retire`; do not delete evidence.

## Rules

- `docs/**` is human-only. Agents never write it, even with an approval.
- `.slim/spec/**` is always writable; `.slim/drafts/**` is a non-authoritative
  scratch zone and grants no mandate.
- A missing, broken, or empty `scope` grants nothing (fail-closed).
- `deny` is global; use it only for protective zones, not for non-goals.
- Approval is bound to the spec bytes. Editing the spec invalidates it.
- `published` is not `verified`; a green validator checks form, not truth.
- The gate is a soft guardrail. `bash`, `python -m`, and Code Mode can bypass it.

## Commands

```sh
"$CONFIG_ROOT/bin/spec-status" --brief
"$CONFIG_ROOT/bin/spec-approve" <slug>        # human only, interactive TTY
"$CONFIG_ROOT/bin/spec-preflight"             # read-only pre-approval lint
"$CONFIG_ROOT/bin/docs-lint"                  # contract-only lint
"$CONFIG_ROOT/bin/dod-run"                    # execute the dod fence
"$CONFIG_ROOT/bin/spec-retire" --done <slug>  # archive a DONE contract
```

If a command is missing, read the kit README or ask the human; do not invent a
second implementation.
