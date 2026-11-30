# `agents` pack

Portable prompt appends for `oh-my-opencode-slim`.

## What it installs

The pack installs only these files into `<target>/oh-my-opencode-slim/`:

- `orchestrator_append.md`
- `explorer_append.md`
- `oracle_append.md`
- `fixer_append.md`
- `council_append.md`
- `docs-writer_append.md`
- `cpp-expert_append.md`
- `python-expert_append.md`
- `math-verifier_append.md`
- `ml-expert_append.md`

It does **not** install `AGENTS.md`, `opencode.json`, or
`oh-my-opencode-slim.json`: those are project-owned. It never pins a model or a
provider.

## Requirements

- OpenCode 2.4.x;
- `oh-my-opencode-slim` 3.0.8 (3.0.6 is best-effort);
- the `skills` pack for `project-brief`, `spec-gate`, and `communication`.

`noesis-curator` is intentionally not in this default pack. It depends on a
large `skills/noesis` tree and belongs in an optional `noesis` pack.

## Install

Plan first; the installer never writes without `--apply`:

```sh
bash install.sh --target "$HOME/.config/opencode"
bash install.sh --target "$HOME/.config/opencode" --apply --select core,skills,agents
bash install.sh --target "$HOME/.config/opencode" --verify
```

For an existing config, back it up and review every conflict. `agents` replaces
the listed appends; it does not merge them.

## `AGENTS.md`

The pack does not write `AGENTS.md`. Merge
`templates/AGENTS.snippet.md` into the project's `AGENTS.md`. The snippet
contains only universal rules; add project facts, model tables, MCP lists, and
paths yourself.

If `AGENTS.md` is absent, the appends still work, but the spec-gate pointer and
the compute policy are missing — add the snippet before relying on the pack.

## Model policy

The pack does not choose models. Configure models in the project-owned
`oh-my-opencode-slim.json`; the appends are model-agnostic.

## Uninstall / update

Use the kit installer with a backup; do not delete project-owned files. The
`--verify` mode checks the installed manifest, not the project-owned config.
