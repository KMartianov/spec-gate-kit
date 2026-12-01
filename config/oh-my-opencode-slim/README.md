# `agents` pack

Portable prompt appends for the external `oh-my-opencode-slim` plugin. They add
role guidance; they do not vendor upstream agents or skills.

## What it installs

`agents` is the standard agents pack and contains **built-in OMOS agents
only**:

- `orchestrator_append.md`
- `explorer_append.md`
- `oracle_append.md`
- `fixer_append.md`
- `council_append.md`

`agents-custom` is optional and contains the **custom-agent appends**:

- `docs-writer_append.md`
- `cpp-expert_append.md`
- `python-expert_append.md`
- `math-verifier_append.md`
- `ml-expert_append.md`

A custom append alone does not create an agent. OMOS 3.0.8 skips a custom agent
whose project definition has neither `model` nor `inheritModelFrom`; without
one the custom append is inert. Merge
`templates/custom-agents.example.json` into the project-owned
`oh-my-opencode-slim.json`; do not replace that file. The example gives every
custom agent `inheritModelFrom: "orchestrator"`, a `skills` list, and an
`orchestratorPrompt`; `math-verifier` also sets `permission.edit: "deny"`.

The example's `skills` lists include `skills-local` names (`project-brief`,
`modern-cmake`, `cpp-sanitizers`, ...). Install `skills-local` or trim the lists
to the skills the target actually has.

The packs never install `AGENTS.md`, `opencode.json`, or
`oh-my-opencode-slim.json`: those are project-owned. They never pin a model or a
provider.

## Requirements

- OpenCode 2.4.x;
- `oh-my-opencode-slim` 3.0.8 (3.0.6 is best-effort);
- the `skills` pack for `communication`, `synthesis`, `handoff`, and
  `spec-gate`;
- the optional `skills-local` pack if the custom-agent example keeps its full
  skill lists.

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

For custom appends, merge the example config, then install the local skills the
example references:

```sh
bash install.sh --target "$HOME/.config/opencode" --apply \
  --select core,skills,skills-local,agents,agents-custom
```

`agents` and `agents-custom` replace the listed appends; they do not merge them.
Back up an existing config and review every conflict.

`--init-agents` (with `--apply`) creates `AGENTS.md` from the snippet only when
the file is absent; an existing `AGENTS.md` is never overwritten.

## `AGENTS.md`

The pack does not write `AGENTS.md`. Merge
`templates/AGENTS.snippet.md` as a starting point: it carries the cross-project
rules (LaTeX, spec-gate pointer, communication, compute fence), not project
facts, model tables, MCP lists, or paths. Adjust the compute fence to the target
machine — it assumes a laptop without a GPU.

If `AGENTS.md` is absent, the appends still work, but the spec-gate pointer and
the compute policy are missing — add the snippet before relying on the pack.

## Model policy

The appends are model-agnostic. For custom agents,
`inheritModelFrom: "orchestrator"` follows the active orchestrator model
without pinning a provider. Explicit project models remain project-owned.

## Uninstall / update

Use the kit installer with a backup; do not delete project-owned files. The
`--verify` mode checks the installed manifest, not the project-owned config.
