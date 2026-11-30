---
name: handoff
description: Use when sending work to another agent. Produces a compact, self-contained brief instead of prose that the receiver must reinterpret.
---

# Handoff

## Contract

A handoff contains:

- **Objective** — the observable result.
- **Scope** — files, modules, or paths that may change.
- **Constraints** — what must not change; relevant decisions and invariants.
- **Acceptance** — the check that proves the work.
- **References** — `file:line`, spec, or artifact; do not paste large contents.
- **Open questions** — only real blockers, not commentary.

## Rules

- The receiver starts with fresh context; do not rely on “as discussed”.
- One handoff = one bounded task. Split independent work.
- Name the validation owner and the command, not just “test it”.
- Do not include internal lane IDs, retries, or narration.
- If the task is ambiguous, ask before delegating; do not guess silently.

## Shape

```text
Objective: ...
Scope: ...
Constraints: ...
Acceptance: ...
References: ...
Open: ...
```
