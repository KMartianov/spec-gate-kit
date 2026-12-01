# Deferred work

Items deliberately out of scope for the current contracts. No ordering or
delivery promise is implied.

## Agents packs (`agents-upstream-sync-p0`, 0.9.0)

- **Custom-agent bootstrap is manual** — `agents-custom` installs role appends
  only; the project must merge `templates/custom-agents.example.json` into
  `oh-my-opencode-slim.json`. The installer warns but never edits that
  project-owned file.
- **Optional packs** — `noesis` (with `skills/noesis` and commands),
  `invar`, `marp-deck` are not packs in this kit; they are future separate work.
- **Live self-host** — `selfhost-supply-p0` remains separate; this release
  changes the kit source, not `~/.config/opencode`.
- **Communication evaluation** — the 10-task human readability test is a
  release follow-up, not a DoD gate; no clarity score is introduced.
- **Upstream compatibility** — tested against OMOS 3.0.8; a future OMOS major
  may change built-ins, bundled skills, or custom-agent model rules.
- **Custom appends** — they are role guidance, not a shared LaTeX block; a
  project that needs universal math notation adds it in its own AGENTS/skill.

## Gate hardening (0.9.0)

- **TTY guard is friction, not security** — an agent with a pseudo-TTY or shell
  can still invoke `spec-approve`; OS isolation remains the real boundary.
- **Intermediate dangling symlink** — `resolveTarget` can treat a symlink whose
  target is missing as lexical; a full fix belongs in `resolveTarget`/`linkTarget`.
- **`bash`/Code Mode** remain documented bypasses; the gate is not a security
  boundary.
- **Approvals store** — alternate `--approvals-dir` stores are not read by the
  plugin; use the host store for gate-visible approvals.

## Supply (`managed-supply-fix-p0`, 0.6.0)

- **File↔directory restructure** — `kit.py` refuses it explicitly in 0.6.0; a
  migration/repair design is still needed.
- **Lockfile policy** — the installed manifest is local install state, not a
  reproducible lockfile; pinning policy is undecided.
- **Napalm adapter** — the external manifest/adapter needs its own ADR and is
  not part of the kit installer.
- **`--empty-trash`** — not implemented; `.spec-gate-kit/trash/` retains pruned
  files.
- **Concurrency** — there is no lock; parallel `apply` runs against one target
  are not protected.
- **Case-insensitive filesystems** — no case-folding policy; path matching stays
  case-sensitive.

## Worktree lanes (`worktree-lanes-p0`, 0.7.0)

- **Namespaced evidence** — `verify/<slug>/<id>.json` is not implemented; the
  store stays flat. One contract per active lane is the current collision rule.
- **Cross-lane same-id merge** — two lanes can independently introduce the same
  DoD id before either tree sees the other. `docs-lint` on merged main must catch
  it; the fix is rename + re-run DoD, never deleting evidence.
- **Removed-lane legacy** — `project_roots` only covers existing worktrees. A
  lane removed before `--migrate-approvals --prune-legacy`/`spec-revoke` leaves
  its legacy root-hash store unreachable from main; clean up while the lane
  exists.
- **`spec-lane` CLI / automatic Git mutation** — no `git worktree
  add/remove/merge` automation; the worktrees skill and explicit human
  confirmation own those operations.
- **Lane path/preflight follow-ups** — `spec-preflight` does not consume
  `ARCH.md` lane policy; path/branch validation remains in `spec-status` and the
  worktrees skill.
- **`optflow-seg`** — the kit does not install or edit into it; its
  `documentation/agents/workflow.md` and advisor rules remain authoritative.

## Documentation (`docs-lifecycle-p0`, 0.8.0)

- **`docs-fresh` consumer** — the checker is not wired into the gate, CI, or a
  mandatory DoD; projects with `docs.profile=release` are its first manual
  consumers.
- **ADR rendering/content** — `docs-lint` checks existence of referenced ADRs
  only; ADR body/template rendering and `docs-fresh` coverage of ADR content are
  not implemented.
- **Stable docs are human-authored** — no generation from a spec; `stable` means
  pinned bytes, not DONE certification. Re-editing the spec requires a human to
  update the page.
- **`docs-lint` policy blindness** — it never reads `docs_policy` and never
  requires a docs tree; policy/release expectations are `docs-fresh`'s job.
- **`documentation/**` is non-GOV2** — opt-in working docs; only `docs/**` is
  tool-immutable/human-only.
- **Kit docs hand-off (`docs-lifecycle-p0`, 0.8.0)** — the kit’s own `docs/**`
  still describes the pre-0.8.0 behavior (four mandatory Diátaxis directories,
  ADR-required, full `spec-new` tree). `docs/**` is GOV-2/human-only; a human
  must update or explicitly accept the stale text. This is a hand-off, not an
  agent task.
