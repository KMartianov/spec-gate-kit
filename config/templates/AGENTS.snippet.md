# AGENTS.md — minimal portable snippet

Merge this into the target project's `AGENTS.md`. It is intentionally small but
is a **starting point**: adapt the compute fence and any host-specific facts to
the target. Project facts, model tables, MCP lists, and local paths belong to the
project, not to this kit.

## Mathematics

Use proper LaTeX: inline `$...$`, display `$$...$$`. Never emit ASCII or Unicode
pseudo-mathematics. Keep LaTeX as the canonical form in files, reports, and
agent-to-agent messages.

## Spec gate

In a project with `.slim/spec/`, install/load the `spec-gate` skill before any
write. `scope` is the only mandate; `docs/**` is human-only. Never create an
approval, a `GATE-OFF`, or edit a spec status line — approval is a human action.

Deny the human-only CLIs in every bash permission map (including a global
`"*": "allow"` map):

```jsonc
"*spec-approve*": "deny",
"*spec-revoke*": "deny",
"*gate-off*": "deny",
"*gate-on*": "deny"
```

## Communication

Answer the reader's question first. One message = one job. Use the reader's
vocabulary; define a term once. Separate what is known, what is inferred, and
what is not claimed. Prefer one example to three rules.

## Compute

Adapt this fence to the host: on a laptop, no training, heavy GPU, large-data,
or long profiling jobs; produce cluster-ready scripts instead.
