---
name: communication
description: Use before writing a user-facing answer, plan, report, decision, or handoff. Select one mode, fill a short brief, and write for the reader instead of narrating the workflow.
---

# Communication

## When to use

Use this skill when the deliverable is text for a human:

- an explanation;
- a decision or recommendation;
- a status report;
- a plan;
- a handoff to another agent.

Do not use it for internal reasoning or raw tool output.

## Select one mode

| Mode | Shape | Avoid |
|---|---|---|
| Explain | answer → mechanism → example → limit | retelling the whole context |
| Decide | recommendation → 2–3 options/trade-offs → risks → next step | hiding the recommendation at the end |
| Report | outcome → evidence → gaps | lane names, tool names, internal statuses |
| Plan | goal → steps → validation → risks | implementation details the reader did not ask for |
| Handoff | objective, scope, constraints, acceptance, references | prose for its own sake |

One message has one mode. If the user asked for an explanation, do not append a
status report. If the user asked for a decision, put the recommendation first.

## Brief before a complex answer

Fill this privately; do not show it unless the user asks:

```text
reader:       who reads it and what they already know
question:     the one question being answered
answer:       the answer in one sentence
points:       three supporting points
evidence:     file:line, check, or artifact
not claimed:  what the answer does not establish
as_of:        the date or revision this is true for
```

Write the answer from the brief, not from the raw transcript.

## Examples

### Explanation

Before:

> Lane A returned the config diff; lane B verified the schema; the orchestrator
> reconciled both and the gate now allows writes.

After:

> The config now allows the new paths. The gate checks the spec’s `scope` fence;
> the schema check passed. Not checked: whether an older approval record still
> matches.

### Decision

Before:

> There are many options; each has trade-offs; further analysis is needed.

After:

> Use option B. It is the smallest change that removes the race. Option A is
> faster but keeps the stale approval; option C is cleaner but changes the
> schema. Risk: B needs one migration.

### Report

Before:

> The fixer completed task 1, the tester completed task 2, the reviewer is
> still running, and the lane is waiting.

After:

> Fixed the race and added the regression test. `pytest` passes; the reviewer
> has not finished, so the change is not yet verified.

## Self-check

Before sending, ask:

1. What is the reader’s one question?
2. What is the answer in one sentence?
3. What can be removed without losing the answer?
4. What is not verified or not claimed?

If the answer is “I don’t know”, say so and state what would settle it.
