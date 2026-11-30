# Legacy configuration examples

These files are snapshots of an older machine configuration. They are **not**
the kit default and the installer does not ship them into a target.

Why they are here:

- they show the shape of a full OpenCode / oh-my-opencode-slim config;
- they preserve the pre-0.8.0 agent roster for historical reference;
- they are useful when migrating, not when starting a new project.

Do **not** copy them verbatim. In particular:

- `opencode.json` uses the old `plugin` key and includes providers/MCP servers
  that may not exist on your machine;
- `oh-my-opencode-slim.json` uses the retired `big-pickle` preset and only four
  custom agents;
- the agent prompts are stale relative to the current `agents` pack.

For a current setup, use `config/templates/AGENTS.snippet.md`, the installed
`agents` pack, and a project-owned `oh-my-opencode-slim.json`.
