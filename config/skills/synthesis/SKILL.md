---
name: synthesis
description: Use when an orchestrator must turn subagent reports, tool results, and internal status into one human answer. Removes workflow narration and preserves only the answer, evidence, and gaps.
---

# Synthesis

## When to use

Use after delegation, when several reports or checks must become one answer for
the reader.

Do not paste subagent reports into the final message.

## Procedure

1. State the answer in one sentence.
2. Keep 2–4 supporting points that change the reader’s decision.
3. Attach evidence: `file:line`, a command result, or an artifact path.
4. State what is not verified, not covered, or still blocked.
5. Drop everything else: lane names, tool names, task IDs, retries, routine
   status, repeated context, and “the agent said” claims.

## Rules

- A subagent summary is a claim, not evidence. Read the artifact or check before
  repeating it.
- Do not re-tell a report; synthesize it.
- Do not show the delegation plan unless the user asked for it.
- If two reports conflict, say so and name the conflict; do not average it away.
- If nothing was verified, say “not verified” instead of “done”.

## Shape

```text
Answer: one sentence.

Why:
- point with evidence
- point with evidence

Not verified / open:
- ...
```

For a trivial answer, skip the headings and use prose.
