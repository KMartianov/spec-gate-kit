# `agents` pack

Portable prompt appends for the external `oh-my-opencode-slim` plugin.

## What it installs

`agents` is the default pack. It contains **built-in OMOS agents only**:

- `orchestrator_append.md`
- `explorer_append.md`
- `oracle_append.md`
- `fixer_append.md`
- `council_append.md`

`agents-custom` is an optional pack for **custom agents**:

- `docs-writer_append.md`
- `cpp-expert_append.md`
- `python-expert_append.md`
- `math-verifier_append.md`
- `ml-expert_append.md`

OMOS does not define those five custom agents by default. An append alone does
not create an agent; upstream skips a custom agent without a model or
`inheritModelFrom`. Merge `templates/custom-agents.example.json` into the
project-owned `oh-my-opencode-slim.json` before installing `agents-custom`.

The packs do **not** install `AGENTS.md`, `opencode.json`, or
`oh-my-opencode-slim.json`: those are project-owned. They never pin a model or a
provider.

## Requirements

- OpenCode 2.4.x;
- `oh-my-opencode-slim` 3.0.8 (3.0.6 is best-effort);
- the `skills` pack for `communication`, `synthesis`, `handoff`, and
  `spec-gate`.

Do not copy OMOS bundled skills into the target. OMOS 3.0.8 already registers
`ai-estimates`, `clonedeps`, `codemap`, `deanchor`, `deepwork`,
`oh-my-opencode-slim`, `reflect`, `simplify`, `step-back`,
`verification-planning`, and `worktrees`; a same-named user skill shadows the
bundled version. `skills-local` is optional and only for project-specific
science/C++ skills.

## Install

Plan first; the installer never writes without `--apply`:

```sh
bash install.sh --target "$HOME/.config/opencode"
bash install.sh --target "$HOME/.config/opencode" --apply --select core,skills,agents
bash install.sh --target "$HOME/.config/opencode" --verify
```

For custom appends, merge the example config, then:

```sh
bash install.sh --target "$HOME/.config/opencode" --apply --select core,skills,agents,agents-custom
```

`agents` and `agents-custom` replace the listed appends; they do not merge them.
Back up an existing config and review every conflict.

## `AGENTS.md`

The pack does not write `AGENTS.md`. Merge
`templates/AGENTS.snippet.md` into the project's `AGENTS.md`. The snippet
contains only universal rules; add project facts, model tables, MCP lists, and
paths yourself.

If `AGENTS.md` is absent, the appends still work, but the spec-gate pointer and
the compute policy are missing — add the snippet before relying on the pack.

## Model policy

The appends are model-agnostic. For custom agents, `inheritModelFrom:
"orchestrator"` follows the active orchestrator model without pinning a
provider. Explicit project models remain project-owned.

## Uninstall / update

Use the kit installer with a backup; do not delete project-owned files. The
`--verify` mode checks the installed manifest, not the project-owned config.
