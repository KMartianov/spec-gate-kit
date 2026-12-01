---
name: project-brief
description: Use when starting in an unfamiliar repository, needing a compact project map, locating symbol definitions, tracing imports/impact/callers, or scoping work to git-changed files. The CLI is read-only; it maps the project, while the agent still reads code and reasons.
---

# Project Brief

## Overview

`project-brief` is an optional external read-only navigation CLI. If it is not
installed, use the fallback: `rg`/`git grep` for raw occurrences and direct
file reads for structure; do not invent a map. It produces a compact project
map and answers structural questions:

- `symbol NAME` — where a class/function/method is defined;
- `imports FILE` — what a file imports/includes;
- `impact FILE` — what imports/includes a file;
- `callers SYMBOL` — approximate direct call sites;
- `--changed` — limit the map/index to staged, unstaged, and untracked files.

It is **not** a semantic answer engine and it does not replace `rg`, `read`, or
the model's reasoning.

## When to use

- A new session starts in a repository you have not inspected yet.
- The user asks "where is X handled?", "what depends on Y?", "what changed?".
- You need to choose a small set of files before reading.
- You need a symbol/import/caller map without loading a graph JSON.

Do not use it to search raw text occurrences; use `rg`/`git grep`.

## Workflow

1. Build the map:

   ```sh
   project-brief . --max-chars 16000
   ```

2. Read only the 2–4 files named by the map that match the task.

3. For names:

   ```sh
   project-brief symbol NAME
   project-brief symbol '*Config*' --kind class --lang cpp
   ```

4. For relationships:

   ```sh
   project-brief imports src/foo.cpp
   project-brief impact src/foo.hpp
   project-brief callers Foo::bar
   ```

5. For raw occurrences:

   ```sh
   rg -n "NAME|keyword" <dir>
   git grep -n "NAME"
   ```

6. Read the actual files and verify before editing.

7. Scope to a change:

   ```sh
   project-brief --changed .
   project-brief symbol on_init --changed
   ```

## Rules

- Treat the brief as a **map**, not evidence. Read the referenced files.
- Never dump `project-brief --graph` JSON into context; it is 80–800 KiB.
- `callers` is approximate. `[short]` means name-only match; verify it.
- `impact` means reverse imports/includes, not a full runtime impact analysis.
- In `--changed` mode, imports to unchanged files are unresolved.
- C++ is syntax-level via tree-sitter; macros/overloads are not resolved.
- Python uses stdlib AST; test files are excluded from the symbol outline.

## Install

`project-brief` is an external dependency of this skill; the kit does not
install it. Install it in the project environment:

```sh
uv tool install --editable /path/to/project-brief
project-brief --help
```

Update after changing the package:

```sh
uv tool install --force --editable /path/to/project-brief
```

## Failure modes

- Missing `ctags`: Python/C++ still work; other languages lose symbols.
- Stale build paths in `compile_commands.json`: the brief flags them; do not
  trust them.
- `--changed` with no git: empty scope.
- Ambiguous file names: `imports`/`impact` print candidates; pass a full path.
