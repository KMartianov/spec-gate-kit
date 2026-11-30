---
name: worktrees
description: Manage Git worktrees as OMO safe isolated coding lanes for complex, risky, or parallel work.
---

# Worktrees Orchestration Protocol

The `worktrees` skill provides an opinionated, safe orchestration protocol for
managing Git worktrees as isolated coding lanes. Its value is giving the Orchestrator a consistent OMO workflow for parallel agents, risky experiments, integration review, and cleanup.

## Core Contract

This is an **orchestrator-only** workflow. Other specialists such as `@fixer`
or `@designer` can be assigned tasks inside a worktree lane, but the
Orchestrator owns lane planning, branch/path selection, file ownership,
delegation, diff validation, integration, and cleanup.

All worktrees reside under the project's configured lane path
(`ARCH.md` `kit-policy.lane.path`, default `.slim/worktrees`):

```text
<lane.path>/<slug>/
```

Do not create worktrees as sibling directories of the main repository, and do
not hardcode `.slim/worktrees` when the project configured another path. The
branch template is `ARCH.md` `kit-policy.lane.branch` (default `spec/{slug}`),
not a fixed `omos/<slug>`.

### State Tracking (`.slim/worktrees.json`)

Use the optional local metadata manifest `.slim/worktrees.json` to maintain
structural tracking:

```json
{
  "version": "1.0.0",
  "updatedAt": "2026-06-14T00:00:00.000Z",
  "lanes": [
    {
      "slug": "feature-auth-v2",
      "branch": "spec/feature-auth-v2",
      "path": ".slim/worktrees/feature-auth-v2",
      "base": "main",
      "purpose": "refactor authentication flow to use OAuth2",
      "owner": "orchestrator",
      "status": "active",
      "areas": ["src/auth", "src/config"],
      "createdAt": "2026-06-14T12:00:00.000Z"
    }
  ]
}
```

If `.slim/worktrees.json` does not exist, create it when initializing a lane,
and keep it updated as lanes are transitioned, integrated, or pruned. Treat it
as local workflow metadata by default; ask before making it part of a committed
project convention.

---

## Spec-gate lane protocol (0.7.0)

A lane is a context/merge isolation tool, not a security boundary. The
spec-gate kit supports lanes through repository-scoped approvals:

1. **Read the project policy first.** Read `ARCH.md` `kit-policy.lane`.
   `mode: none` (the default) means stop and ask the human; do not create a lane
   unless the human explicitly overrides. Use `lane.path` and `lane.branch`
   from policy; the defaults are `.slim/worktrees` and `spec/{slug}`.
   `lane.mode: branch` is a deprecated alias for `worktree`.
2. **Migration/approval precondition.** Before the first lane, run
   `spec-approve --migrate-approvals` from main **or** the lane (human-only,
   copy-only by default), or approve the spec inside the lane and commit the
   spec before code. A lane with a pre-contract legacy approval works only
   locally; run migration in that lane (it copies the lane record into the
   shared repo-key store) or re-approve on main after merge. Without a repo-key
   or legacy approval the lane is `SPEC_DESIGN` — do not claim readiness.
3. **One contract, one lane.** Do not edit the same contract in main while its
   lane is active, and do not create a second lane for a slug that already has
   one (`git worktree list` plus `.slim/worktrees.json`).
4. **Approved bytes only.** Create the lane from the commit containing the
   approved spec, or approve the spec inside the lane and commit it before code.
   The spec bytes in the lane must match the approved bytes.
5. **Require the project `.slim/spec`.** A lane of `repo/sub/proj` needs
   `<lane>/sub/proj/.slim/spec`, not `<lane>/.slim/spec`. If that project spec
   directory exists, the plugin gates at `<lane>/sub/proj` and its
   `.slim/spec/**` stays writable. If it is entirely absent, the plugin finds the
   lane root and blocks code **and** that nested spec path with `no-approval`;
   the lane is then not tool-fixable — recreate it from the approved commit or
   have the human create the spec directory through bash. Do not treat an
   incomplete lane as ungated.
6. **Validate the path and branch before creating anything.** Reject a
   `lane.path` that is absolute, contains `~`/`..`/backslash, or lives under
   `.slim/spec/`, `verify/`, `.git/` or `docs/`. Run
   `git check-ignore --no-index` for the configured lane path and
   `git check-ref-format --branch` for the rendered branch; `lane.branch` must
   contain `{slug}`. A bad value is a refusal, not an approval failure.
7. **Verify in the lane.** Run `spec-status --brief` and require
   `APPROVED`/`DONE` with the matching approval before edits; run DoD in the
   lane and commit `verify/**`. The shared repo-key store is visible to main and
   every lane of the same project; a lane-only legacy record is not.
8. **Merge-time docs.** Merge only on explicit human request. After merge, run
   `docs-lint` on merged main: two lanes can independently introduce the same
   DoD id before either tree sees the other. Resolve a collision by renaming one
   id and re-running DoD, never by deleting evidence.
9. **Retire on main.** After merge run `spec-status` on main, then retire there.
   `spec-retire --in-lane` is only for a lane-only spike/abandonment and is
   branch-local; normal completion retires on main.
10. **Cleanup.** Before removing a lane that had a pre-contract legacy approval,
    run `spec-approve --migrate-approvals --prune-legacy` in the lane (or
    `spec-revoke` if the approval should die), so a recreated lane path cannot
    resurrect the old record. Keep the repo-key record. A lane removed before
    migration/prune leaves an unreachable legacy store — a documented
    limitation, so clean up while the lane exists.
11. **Metadata is not truth.** `.slim/worktrees.json` is local skill metadata;
    `git worktree list` wins. Flat `verify/<id>.json` remains a merge-time
    collision risk; there is no namespaced evidence or `spec-lane` CLI.
12. **No automatic Git mutation.** Never run `git worktree add/remove/merge`,
    branch deletion or merges without the existing explicit human confirmation.

---

## Safety Guidelines

Before executing any Git mutation command, the Orchestrator must observe the
following guards:

### 1. Pre-Flight Checklist
- Read `ARCH.md` `kit-policy.lane`; if `mode: none`, stop and ask the human.
  Use `lane.path`/`lane.branch`, not hardcoded `.slim/worktrees` or
  `omos/<slug>`.
- Confirm the current directory is inside a Git repository.
- Check the current branch, base branch, and dirty/uncommitted state.
- Inspect the output of `git worktree list` to avoid path or branch conflicts;
  do not create a second lane for a slug that already has one.
- Ensure the rendered branch name does not already exist locally or on remote.
- Ensure the configured lane path is ignored by Git
  (`git check-ignore --no-index`) before creating nested worktrees.
- Confirm the migration/approval precondition: main or lane approval is visible
  in the repo-key store, or the spec is approved inside the lane and committed
  before code. Require the **project** `.slim/spec` (`<lane>/<rel>`); a missing
  project spec dir is blocked by the gate with `no-approval` and is not
  tool-fixable (recreate from the approved commit or use bash/human).
- Do not edit the same contract in main while its lane is active.

### 2. Mandatory User Confirmation
You must seek explicit user confirmation before executing:
- `git worktree add` or `git worktree remove`
- Branch creation, deletion, or renaming
- Merges, rebases, or cherry-picks
- `git prune` or `git worktree prune`
- Destructive commands (e.g., `git reset --hard`, `git clean`, `git push --force`, or removing a dirty worktree directory).

Never execute destructive commands, delete branches, remove dirty worktrees, or
clean uncommitted changes without explicit user confirmation for that exact
operation.

### 3. Ignore File Setup

Before creating or cleaning lanes, inspect existing `.gitignore` and `.ignore`.
Update the managed block in place when present; otherwise append it. Add only
the missing exact lines below, never duplicate entries or modify unrelated
rules. If `lane.path` differs from `.slim/worktrees`, use `<lane.path>/` in the
gitignore block and the corresponding `!<lane.path>/`/`!<lane.path>/**`
allowlist in `.ignore` instead; if `spec-new` already wrote a `spec-gate worktrees` block, keep one
block with those lines and do not add a second. These blocks
keep lane artifacts git-local while the `.ignore` allowlist keeps them readable
to OpenCode.

`.gitignore`:

```gitignore
# BEGIN oh-my-opencode-slim worktrees
.slim/worktrees/
.slim/worktrees.json
# END oh-my-opencode-slim worktrees
```

`.ignore`:

```ignore
# BEGIN oh-my-opencode-slim worktrees
!.slim/
!.slim/worktrees.json
!.slim/worktrees/
!.slim/worktrees/**
# END oh-my-opencode-slim worktrees
```

---

## Workflow Guide

### Phase 1: Planning & Setup
1. Identify the task scope and determine a short `<slug>` for the worktree.
2. Read `ARCH.md` `kit-policy.lane`: stop if `mode: none`; use its `path` and
   `branch` (default `.slim/worktrees`, `spec/{slug}`). Render the branch and
   validate it with `git check-ref-format --branch`.
3. Satisfy the migration/approval precondition from the Spec-gate protocol
   (`spec-approve --migrate-approvals` in main or the lane, or approval inside
   the lane committed before code). Confirm the **project** `.slim/spec`
   (`<lane>/<rel>`) will exist in the lane; a missing nested spec dir is not
   tool-fixable under the fail-closed root.
4. Validate repository safety and the configured lane path with
   `git check-ignore --no-index`. Ask the user for confirmation to initialize
   the lane.
5. Before creating the lane, ensure the managed ignore blocks are present using
   the Ignore File Setup rules above.
6. Run:
   ```bash
   git worktree add -b <rendered-branch> <lane.path>/<slug> <base-commit/branch>
   ```
7. Register the metadata in `.slim/worktrees.json`; `git worktree list` is the
   source of truth.

### Phase 2: Execution & Delegation
1. Run all sub-agents with their working directory set strictly to the worktree
   path, such as `<lane.path>/<slug>`.
2. Before edits, run `spec-status --brief` in the lane and require
   `APPROVED`/`DONE` with the matching approval; run DoD in the lane and commit
   `verify/**`.
3. Do not modify the main checkout for lane work. Keep build, test, and edit
   operations isolated inside the lane. One contract is owned by at most one
   active lane.
4. Track file or folder ownership per lane to avoid merge conflicts between
   parallel agents.
5. Commit progress within the worktree only when the user asked for commits or
   approved local checkpoint commits.

### Phase 3: Integration & Validation
Before merging or integrating the worktree branch:
1. Apply a proportionate final-state verification plan to the changed behavior
   and its important boundaries. Run checks required by repository or release
   instructions.
2. Generate and display a clear diff comparing the worktree branch to the
   integration base branch.
3. Ask the user for confirmation to integrate.
4. Perform the approved integration, such as merge or cherry-pick, from the main
   checkout or the user-approved integration checkout.
5. After merge, run `docs-lint` on **merged main**: two lanes may independently
   introduce the same DoD id. Resolve a collision by renaming one id and
   re-running DoD, never by deleting evidence.
6. Run `spec-status` on main, then retire on main. Use
   `spec-retire --in-lane` only for a lane-only spike/abandonment.

### Phase 4: Cleanup & Pruning
1. Before cleaning the lane, ensure the managed ignore blocks follow the Ignore
   File Setup rules above.
2. Ensure all changes are safely merged or archived.
3. Before removing a lane that had a pre-contract legacy approval, run
   `spec-approve --migrate-approvals --prune-legacy` **in the lane** (or
   `spec-revoke` if the approval should die), keeping the repo-key record. A
   lane removed before migration/prune leaves an unreachable legacy store.
4. Confirm the worktree has no uncommitted changes.
5. Request user approval to remove the worktree.
6. Safely remove the worktree using:
   ```bash
   git worktree remove <lane.path>/<slug>
   ```
7. Update `.slim/worktrees.json` to mark the lane as `archived` or remove it;
   `git worktree list` remains the source of truth.

---

## When to Use vs. Not Use

### Use When:
- Performing risky or destructive refactoring that could break the active working environment.
- Working on parallel tasks/bugfixes that require switching contexts without committing half-finished work.
- Running independent background agents on separate branches.
- Conducting exploratory spikes or prototyping that may be discarded.
- Isolating third-party packages or complex upgrades.
- Explicitly asked to use worktrees for a specific task.

### Do NOT Use When:
- Making simple single-file changes, documentation updates, or minor bug fixes.
- Working in a git repository that is not fully initialized or has complex multi-submodule states not supported easily by worktrees.
