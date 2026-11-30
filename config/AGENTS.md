# AGENTS.md - OpenCode Configuration (Polyglot C++ / Python, CV/ML/DS)

> [!WARNING]
> **Legacy snapshot.** This document is a pre-0.8.1 example, not the kit
> default. Its host version, preset (`big-pickle`), agent roster (`librarian`),
> and environment paths are stale. The installer does not ship it. For a new
> setup use `config/templates/AGENTS.snippet.md` and the current `agents` pack;
> for a full example see `examples/legacy/`.

This is the user-level OpenCode configuration directory (`~/.config/opencode`).
It targets a **CV / ML / DS / systems-programming** workflow in **Python + C++**,
coordinated by the `oh-my-opencode-slim` orchestrator (preset `big-pickle`).

Host: **OpenCode v2.0.15** (binary `opencode`).

## Project Info

| Field | Value |
|-------|-------|
| Type | Polyglot: Python + C++ |
| Domains | Computer Vision, Machine Learning, Data Science, systems programming |
| C++ | C++17/20/23, CMake (targets, presets, FetchContent), CTest, vcpkg/Conan |
| C++ safety | ASan/UBSan/TSan, valgrind, UB/leak/race prevention |
| Python | 3.12.12 in `~/ml_base/.venv` (numpy, scipy, pandas, polars, sklearn, sympy, torch 2.13+cu130, matplotlib) |
| Math | sympy 1.14 (symbolic), numpy/scipy (numeric cross-checks) |
| Notebooks | JupyterLab 4.6.3, kernel `uv-ml-base` |
| Orchestration | oh-my-opencode-slim, preset `big-pickle` |
| **Compute policy** | **This is a laptop. Never run training / heavy GPU / large-data jobs here. User runs heavy work manually on a cluster; agents produce cluster-ready scripts.** |

## Mathematical Notation (mandatory for every agent)

All agents must write mathematics in **proper LaTeX** and use LaTeX as the
canonical form for storing and transferring formulas.

- Inline math with `$...$`; display equations with `$$...$$`.
- **Never** emit ASCII/Unicode pseudo-math. For example, write
  $$\delta_\ell = \left(W_{\ell+1}^{\top}\,\delta_{\ell+1}\right)\odot\sigma'(z_\ell), \qquad \frac{\partial L}{\partial W_\ell} = \delta_\ell\, a_{\ell-1}^{\top}$$
  and **not** `δ_ℓ = (W_{ℓ+1}ᵀ δ_{ℓ+1}) ⊙ σ′(z_ℓ)`.
- Use LaTeX for all derivations, proofs, and for formulas stored/transferred in
  files, artifacts, tool payloads, reports, commit messages, and agent-to-agent
  messages (Markdown, `.tex`, Jupyter Markdown cells, docs).
- Enforced via append prompts: `oh-my-opencode-slim/<agent>_append.md`
  (orchestrator, explorer, librarian, oracle, fixer, council, cpp-expert,
  python-expert, math-verifier, ml-expert).

## Doc-Driven Development (Zero-Code Gate) — MANDATORY

In any project that contains a `.slim/spec/` directory, every agent-tool write is
checked against the **per-spec mandate** (`plugins/spec-gate.ts`): it is allowed
only when covered by the `scope` fence of an *active, human-approved contract*,
and is **always refused** for `docs/**`.

- **Trigger:** any non-trivial task (≈ >3 files, or a change to interfaces /
  contracts / schemas) in a gated project.
- **Writable surface before approval:** `.slim/spec/**` only (drafts; the
  `archive/**` zone is part of it). `.slim/drafts/**` is a non-authoritative
  scratch zone that is always writable, before and after approval; it needs no
  approval and grants no mandate. Approval alone no longer unlocks the root —
  a spec without a `scope` fence grants **nothing** (fail-closed, GOV-1).
- **Gate decision order** (`tool.execute.before`; every step is terminal):
  1. kill switch `OPENCODE_SPEC_GATE=off` (global, returns before any parse; no
     audit);
  2. read-only allowlist (allowed outright): `read`, `grep`, `glob`, `list`,
     `ls`, `ast_grep_search`, `search`, `webfetch`, `fetch`, `websearch`,
     `todowrite`, `todoread`, `task`, `subagent`, `skill`, `question`,
     `task_status`, `task_result`, `task_cancel`, `task_message`, `task_revoke`,
     `task_revive`;
  3. target extraction — a writer whose paths cannot be parsed is blocked
     **fail-closed** (`apply_patch`/`patch` without paths, unknown writer without
     parseable paths);
  4. **trust anchors** — a tool write to
     `~/.config/opencode/{plugins,bin,command}/**`,
     `~/.local/share/opencode/approvals/**` or
     `~/.local/share/opencode/audit/**` is refused as `trust-anchor`, before
     exemptions and before any root lookup. Both the literal and the canonical
     spelling of a symlinked config/data root are listed, so relocating the root
     does not open an unwatched tree. Reads of the same paths stay allowed
     (step 2). `bash` remains the honest bypass;
  5. **logical + canonical root** — every target is resolved twice:
     `path.resolve` (no symlink resolution) and the realpath of the **raw** path
     (nearest existing prefix), so a raw `..` after a symlink resolves against
     the link target exactly as the kernel does. One view inside a gated root
     while the other is outside, or a dangling link under `.slim/**`, is
     `path-escape`, fail-closed;
  6. exempt paths — only for non-anchor paths (`~/.config/opencode/**`,
     `/tmp/opencode/**`); a path that realpaths into a gated project is still
     gated;
  7. **`docs/**` — always refused** (GOV-2) by logical **and** canonical path,
     before scopes, before the serena cache and before `GATE-OFF`, for
     `edit`/`write`/`multiedit`/`apply_patch`/`patch` **and** the serena MCP
     writers (`replace_content`, `replace_in_files`, `replace_symbol_body`,
     `insert_before_symbol`, `insert_after_symbol`, `rename_symbol`,
     `safe_delete_symbol`). Reason `docs-immutable`; a `docs -> documentation`
     alias or a dangling link under `.slim/**` does not open it; a human edits
     `docs/**` in an editor or relaunches with the global kill switch;
  8. **gate-control** — `<root>/.slim/GATE-OFF` and `<root>/ARCH.md` are
     human-only and hardcoded: a tool write is refused as `gate-control` even
     with `allow: ["**"]`. A marker created by a human outside the tool loop
     still opens the project; it is checked after gate-control and never opens
     `docs/**` or the two gate-control paths;
  9. `<root>/.slim/spec/**` — always writable, including `archive/**` (putting a
     spec into the archive needs no mandate and grants none);
 10. `<root>/.slim/drafts/**` — always writable agent scratch (no approval
     needed, grants no mandate; non-authoritative, never committed);
 11. `<root>/.serena/**` — writable (agent cache);
 12. mandate: the target is covered by some `allow` pattern and by no `deny`
     pattern of an *active approved contract* in `<root>/.slim/spec/*.md`
     (non-recursive); the scope domain is the canonical-relative path; mandates
     of several contracts are unioned, `deny` wins;
 13. otherwise `[SPEC-GATE BLOCKED]` with the reason
     (`docs-immutable` / `gate-control` / `trust-anchor` / `path-escape` /
     `no-mandate` / `deny:<pattern>` / `no-approval` / `inactive-spec`) and the
     human hint.
- **`scope` fence (the only mandate).** First fenced block whose info string is
  exactly `scope`, JSON body `{"allow": [...], "deny": [...]}`; glob semantics:
  `*` (any run without `/`), `?` (one non-`/` char), `[abc]`/`[a-z]`/`[!abc]`,
  `**` as a whole component (zero or more components; `a/**` also matches `a`).
  A missing or invalid fence, bad JSON/types, unsafe patterns (absolute, `~`,
  `\`, `..`, empty) or an empty `allow` grant **nothing**. Editing the spec —
  including its `scope` — changes the hash and **invalidates** the approval.
  More than one `scope` or `dod` fence is refused by `spec-approve` (with line
  numbers): `parse_fences` is first-wins, so the block a human reviews may
  differ from the one the gate reads.
- **File classes in `.slim/spec/` (GOV-7).** The status line declares the role:
  `roadmap`/`index` token ⇒ portfolio **index** (not a contract: no mandate, no
  `dod` circuit, no lifecycle state — `ROADMAP.md` is one); any other token ⇒
  contract; no status line ⇒ `undeclared` (not a contract, fail-closed). An
  approval on an index/`undeclared` file is harmless but useless, and no
  approval can change the class. `docs-lint` gives an index zero ERRORs
  (at most a WARNING about an ignored `scope` fence).
- **Archive (GOV-6).** `.slim/spec/archive/**` is the inactive zone: moving a
  spec there = retire *without delete* (spec, `verify/*.json` and the approval
  record stay on disk; the approval simply stops granting). Gate, `spec-status`
  and `docs-lint` ignore the archive; the approval-directory records of
  archived specs are dead by location. The sanctioned tool is `bin/spec-retire`:
  an agent may run `spec-retire <slug> --done` on a `DONE` contract with
  `Retention: task`; `--force` and `Retention: standing` are human-only.
  `--done` and `--force` are mutually exclusive (the CLI refuses both), and an
  `INVALID` contract is never retired, `--force` included. Under default
  `hybrid` a contract stays `DONE` after its `verify/**` commit, so `--done`
  works on committed proof; `scope`/`head` follow their own policy. On success
  (and on `--dry-run`) the CLI prints the `deny` set that stops applying: the
  archived contract is no longer an active mandate.
- **Audit trail:** every gated decision is appended to
  `~/.local/share/opencode/audit/spec-gate.jsonl` as
  `{"ts","sessionID","tool","targets","root","decision","reason","spec"}` —
  e.g. `reason: "allowed-via:<slug>"` / `"deny:<pattern>"` / `"docs-immutable"`.
- **Approval is human-only.** Never create, fake, or "self-approve" a record,
  and never run the human-only CLIs yourself. The human runs:
  `~/.config/opencode/bin/spec-approve <your-spec>`, where `<your-spec>` is a
  bare slug (resolved as `cwd/.slim/spec/<slug>`, then `<slug>.md`, then up the
  ancestor chain), a path, or a directory; **with no argument it only previews**
  (`--list`; the only read-only mode an agent may run). It flips the spec status line to `approved` and stamps
  `- **Утверждено:** <ISO8601> (human)`, **then** hashes the post-flip payload into
  `~/.local/share/opencode/approvals/<repo_key>/<sha256(rel_spec)[:16]>-<sha256(bytes)[:16]>-<slug>.json`
  (repo-key = common dir + project subpath; legacy root-key is read dual-accept).
  **Truthfulness:** `unchanged` is printed only when a valid record's
  `spec_sha256` equals the current bytes; nothing is written and `approved_at`
  is not refreshed. An edited approved spec is refused (exit 2) until the human
  reviews the printed `previous_sha256`/scope/DoD/retention and passes
  `--restamp`, which rewrites the stamp, prints a diff and records the new bytes
  (evidence becomes stale: `DONE → VERIFY`). A text-approved spec with no record
  at all is `recorded` for a single target: `approved_at` is the recording
  moment, and the stamp the text claims is stored separately as `claimed_stamp`
  (audit only; it never drives aging/ordering). `--all`/`--changed` skip it as
  `needs-record` (exit 3) unless `--record-missing` (or `--restamp`) is given.
  `--all`/`--changed` also skip DONE, indexes and `undeclared`; `--include-done`
  lifts only the DONE skip. DONE is decided under `freshness.model`: under
  `hybrid` a committed `verify/**` keeps the contract DONE, so `--all` skips
  it too. A restamp/record adds `previous_sha256`,
  `scope_allow`, `scope_deny`, `dod_ids` and `retention` to the record (readers
  ignore unknown fields).
- **Approval conflicts.** `deny` is **global**: it is checked over every active
  valid approval before any `allow`, so one contract's `deny` blocks that zone
  for all others. Therefore `deny` holds only guardrails (`docs/**`,
  `config/command/spec-approve.md`, approvals/audit, `*.db`); **non-goals are not
  put in `deny`** — they are simply omitted from `allow`. Before flipping,
  `spec-approve`/`spec-preflight` compare the candidate with every valid
  approval: a `deny`-shadow (either direction) or a DoD `id` already backed by
  another spec's evidence is a hard error (nothing is written); `allow`/`allow`
  overlap is a warning. With no git the tracked-file check is unavailable: a
  `conflict-check-unavailable` warning is printed, and `--strict` refuses. For
  new/untracked paths a conservative static-prefix `pattern-shadow` warning is
  printed instead of a hard error (a heuristic, not proof). `--all` skips
  `DONE`, indexes, `undeclared` and text-approved-without-record
  (`needs-record`).
- **An agent MAY run:** `bin/spec-new <name>` (scaffold a project: spec from
  `templates/spec-template.md`, `.slim/drafts/`, README, `.gitignore`, `git
  init`; docs-free unless the human requested `--docs`, which adds the Diátaxis
  tree, `docs/adr/` and draft `doc-meta` stubs), `bin/spec-status [<path>] [--spec <slug|path>]
  [--brief] [--aging-days N] [--approvals-dir PATH] [--json]` (read-only derived
  state; **multi-spec**: by default it reports every active contract and prints
  `index:`/`undeclared:` info lines, `--json` is an array, `--spec` selects one —
  index/undeclared/archive return `state: null` with `role`/`active`;
  `INVALID` is exit 1; `--brief` prints
  `orphans: evidence=N approval=M retired=R` and never mirrors project-level
  flags into each contract; the report names `freshness.model` and every check
  exposes `scope_digest_algo`, attested `scope_dirty` and `stale_reason`),
  `bin/dod-run [--spec <slug|path>]` (requires a valid
  approval for the current spec bytes; without one it exits 2 and writes no
  evidence; the approval store is the fixed `spec_scope.APPROVALS_DIR`, with no
  `--approvals-dir`/env override; it re-checks the digest before the first check
  (TOCTOU guard), then executes the DoD checks → `verify/<id>.json` v3 with
  `scope_digest_algo`/`scope_dirty`; only active
  contracts have a `dod` circuit — index/undeclared/archive are refused without
  writing evidence),
  `bin/docs-lint [<path>] [--spec <slug|path>] [--json] [--quiet]`
  (contracts only: status, `scope`, ADR references, file-like docs paths,
  duplicate DoD ids; no docs dirs required)
  and `bin/docs-fresh [<path>] [--json] [--quiet]` (read-only docs maturity:
  leading `doc-meta`, stable pinned bytes, release root/stable; never a gate),
  `bin/spec-preflight [<path>] [--spec <slug|path>] [--json] [--quiet]
  [--approvals-dir PATH]` and
  `bin/wave-run [<path>] [--spec <slug|path>]... [--dry-run] [--json]
  [--only <id>]... [--timeout <sec>]` (both read-only w.r.t. the repository:
  `spec-preflight` is the pre-approval consensus lint — it never writes and never
  executes; `wave-run` defaults to `--dry-run`; `--execute` runs each
  representative through the sibling `dod-run` (sibling preferred over `$PATH`),
  then writes the other members' evidence itself under a guard: only the same spec + same
  `spec_sha256` may be replaced, foreign/unparseable member evidence stays
  byte-identical, member `spec` is root-relative, member evidence is v3
  (`scope_digest_algo: "v2"`, the member's own `scope_dirty` sampled at plan
  time), draft/unapproved contracts are
  excluded, duplicate check ids refuse the group without execution, and exit is
  1 if any group is refused or not green; the store is the same fixed
  `spec_scope.APPROVALS_DIR`, no flag/env), `bin/spec-retire <slug> --done`
  (archive a `DONE` contract with `Retention: task`; `--force` and `standing` are
  human-only).
- **Human-only CLIs** (`~/.config/opencode/bin/`, not on `$PATH`): `spec-approve`
  (`<slug>|<path>|<dir>`, `--all`, `--changed`, `--list`, `--include-done`,
  `--restamp`, `--record-missing`, `--strict`, `--approvals-dir PATH`; no
  argument only previews and never writes), `spec-revoke`
  (`<slug>|<path>|<dir>` or `--all`; reverts the status and deletes **only** the
  records of the specs it actually reverts — never the whole project's;
  `--list` previews, `--approvals-dir PATH` retargets the store), `gate-off` /
  `gate-on` (create/remove `.slim/GATE-OFF`; the tool-write to the marker is
  `gate-control`, so only a human outside the tool loop can create it).

**Retire is not wholly human-only.** An agent may run `spec-retire <slug>
--done` (above); `spec-retire --force` and `Retention: standing` are
human-only. TUI shortcut: `/spec-retire`.

The human may also type `/spec-approve <spec>` in the TUI
(`command/spec-approve.md`; the shell block runs in the client process, not as
an agent tool).

- **Project freshness policy (`ARCH.md` `kit-policy`).** `freshness.model` is
  `hybrid` (kit default), `scope` (live `optflow-seg` compatibility) or `head`
  (legacy). A missing `freshness`/`model` means `hybrid`; an unknown value or a
  wrong type is a `PolicyError` (clean error in `spec-status`/`spec-retire`/
  `spec-approve --all`, warning in `spec-preflight`), never a guessed default.
  The project value wins over the kit default. `hybrid` is:

  $$\text{hybridFresh} = [\text{ev.tree\_dirty}=\text{false}]
    \land [\text{ev.scope\_dirty}=\text{false}]
    \land [\text{ev.scope\_digest\_algo}=\text{"v2"}]
    \land \operatorname{ancestry}(\text{ev.git\_head}, \text{HEAD})
    \land [\text{ev.scope\_sha256}=\operatorname{scopeDigest}_2(S)]
    \land \lnot\operatorname{scopeDirty}(S)$$

  `scope` compares `scope_sha256` only (no ancestry; a missing recorded digest
  or current digest falls back to the HEAD rule); `head` is the legacy
  `git_head == HEAD && tree_dirty == false`. The kit does **not** modify or
  install into `optflow-seg`: its `documentation/agents/workflow.md` and
  `scope_sha256` stay authoritative. If the kit is ever installed there, the
  project must declare `freshness.model: scope`; `hybrid` must not override it.
- **Task state is derived, never stored.** There is no `.slim/state.json` and no
  `r6` counter. `bin/spec-status` computes `INTAKE → SPEC_DESIGN → APPROVED →
  VERIFY → DONE` read-only from the spec bytes, the approval records and
  `verify/*.json`; `DISCOVERY` and `AUTONOMOUS_EXEC` are prose only. Editing the
  spec invalidates the approval **and** the evidence — the same `sha256` rule.
  `DONE` requires every declared check to be present (matching `spec_sha256`),
  exit 0 and **fresh under the selected `freshness.model`** (evidence v3,
  GOV-4). Under default `hybrid`, evidence captured at `X` stays fresh while
  `X` is an ancestor of `HEAD`, the recorded `scope_sha256` equals the current
  digest and the current scope is clean; committing `verify/**` or unrelated
  commits no longer stales it. Legacy v2 evidence without `scope_digest_algo`
  is stale under `hybrid`; under `scope` a recorded digest is compared (HEAD
  fallback only when it is absent); `head` keeps the old HEAD rule. A stale
  check yields `VERIFY`, never `DONE`; each check carries `stale`,
  `stale_reason`, `scope_digest_algo` and attested `scope_dirty`.
  `spec-status` and `contract_state` share one renderer
  (`spec_scope.evidence_state`); index/`undeclared`/`archive/**` reports carry
  `state: null` (archive: `active:false`), and a malformed, unsafe or duplicate
  `dod` block is the explicit `INVALID` state (exit 1), never APPROVED/DONE.
  Each of `spec-status`/`spec-approve`/`spec-retire`/`spec-preflight`/
  `spec-revoke` accepts `--approvals-dir PATH` (env fallback
  `OPENCODE_APPROVALS_DIR`); `dod-run`/`wave-run` deliberately pin
  `spec_scope.APPROVALS_DIR` and ignore both. Project-wide `orphans`
  distinguishes `retired` (sanctioned archive) from `approval`, and flags stay
  per contract. Templates: `templates/spec-template.md`,
  `templates/adr-template.md`; orchestrator-facing rules in
  `oh-my-opencode-slim/orchestrator_append.md`.
- **DoD block:** the spec carries a fenced block whose info string is exactly
  `dod`, with JSON body `{"checks":[{"id","cmd"}]}`. `bin/dod-run` first requires
  a valid approval for the spec's current bytes (`spec_scope.find_valid_approval`,
  fixed `spec_scope.APPROVALS_DIR`, no flag/env); without one it exits 2 with
  `error: no valid approval` and writes nothing, so a
  draft/edited/archived contract can no longer execute commands through
  `dod-run`/`wave-run --execute`. It re-reads the bytes and compares the digest
  before the first check (TOCTOU guard), then executes the checks (destructive
  commands are refused before execution, default timeout 900 s, contract specs
  only) and writes `verify/<id>.json` — schema v3:
  `{check, cmd, exit_code, started_at, finished_at, duration_s, spec,
  spec_sha256, tail, git_head, tree_dirty, scope_sha256, scope_digest_algo,
  scope_dirty}` — which **is committed**: it is proof, not junk. Ids are
  validated by one strict parser, `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`; path
  separators, `.`/`..` segments, absolute/empty ids, ids over 128 chars and
  duplicates are refused by `spec-approve` (always, not only `--strict`),
  `dod-run` and `spec-preflight`; `spec-status` reports them as `INVALID`
  (exit 1). Evidence is read only from `verify/<id>.json`. The attestation
  (including `git_head`, `scope_sha256`, `scope_digest_algo: "v2"` and
  `scope_dirty`) is captured once before the first check; commit everything
  outside `.slim/spec/**`, `.slim/drafts/**` and `verify/**` **before**
  `dod-run`, otherwise `tree_dirty=true` and `DONE` stays unreachable
  (`tree_dirty` ignores the drafts zone, so a scratch note does not block
  DONE). Committing `verify/**` **after** the run is safe under `hybrid`: the
  evidence stays fresh while `X` is an ancestor and the scope digest is
  unchanged. `bin/docs-lint` lints contracts only (index → at most a WARNING,
  undeclared → exactly one ERROR; it requires no docs tree, reports ADR absence
  as WARNING and a referenced-missing ADR/path as ERROR), validates the `scope`
  fence (broken form =
  ERROR, missing/empty = WARNING) and errors when a DoD check `id` collides
  inside one spec or across two contracts (the flat `verify/<id>.json` store
  would be overwritten, so one of them could never reach `DONE`).
- **R6 (a policy line, not a counter):** stop and ask the human after three
  consecutive failures on the same check, on a spec/contract contradiction, on a
  risk of irreversible data loss outside the worktree, or on a critical
  environment failure. Count from the audit journal if you must — a mutable
  counter file is bash-writable and resettable by renaming the check.
- **Kill switch:** start OpenCode with `OPENCODE_SPEC_GATE=off` (the global
  escape hatch, `docs/**` included). The `.slim/GATE-OFF` marker is per project
  and deliberately does **not** open `docs/**`.
- **Rollback:** `rm ~/.config/opencode/plugins/spec-gate.ts` + restart.
- **Honest limitation:** this is a **soft guardrail, not a security boundary**.
  0.7.0 preserves the tool-path trust added in 0.4.1 for the gate's
  trust anchors (`trust-anchor`) and
  to `GATE-OFF`/`ARCH.md` (`gate-control`), and resolves logical+canonical paths
  so a symlink cannot dodge `docs/**` or the project root. But `bash`
  (`python -m *` is allowlisted), Code-Mode `execute` and the
  `spec-new`/`dod-run` shell paths still sit outside the gate: a shell with the
  same uid can write the approval store, the plugin or `GATE-OFF` directly. `execute` carries no
  path args and is unmodeled; an MCP writer may resolve a path from its own
  server root (serena `relative_path`), so the checked path can differ from the
  written one. Hybrid freshness requires git: no git ⇒ `VERIFY`; rebase/squash/
  force-push changes ancestry, so evidence must be re-run. `scope` is a
  project-policy override (research M4/H2 risk), not a safety-equivalence claim.
  Kernel-level read-only mounting belongs to the deferred oclab Stage 3. 0.7.0
  adds lane identity and the fail-closed linked-worktree root; 0.8.0 adds the
  lazy docs policy and read-only `docs-fresh`, but does **not** change
  freshness/evidence/supply schema or implement namespaced evidence, `spec-lane`,
  automatic worktree operations or a docs gate. Flat `verify/<id>.json`,
  cross-lane same-id merges, removed-lane legacy and the manual docs-fresh/ADR
  render follow-ups remain documented risks in `DEBT.md`. A nested `.git` under a
  gated root is an intentional repo boundary and can act as an agent-writable
  off-switch (`findRoot` stops at `.git`); unanchored config (`opencode.json`,
  `skills/**`, `AGENTS.md`) is not a tool-gate anchor; `bash` remains the general
  bypass.

## Agents

Model IDs mirror `oh-my-opencode-slim.json` (preset `big-pickle`). `T` is the
sampling temperature fixed by the Doc-Driven spec §7 and tuned to each role's
quota pool.

| Agent | Role | Model (`opencode-go/…`) | Variant | `T` |
|-------|------|------------------------|:-------:|:---:|
| orchestrator | Planning, delegation, synthesis | `deepseek-v4.1-flash` | `max` | 0.6 |
| oracle | Architecture, risk, code review, simplification | `muse-spark-1.3-contributor` | `xhigh` | 0.6 |
| explorer | Fast codebase recon | `deepseek-v4.1-flash` | `high` | 0.2 |
| librarian | External docs / library research | `glm-5.3-flash` | `high` | 0.2 |
| fixer | Bounded implementation | `deepseek-v4.1-flash` | `high` | 0.3 |
| council | Multi-model consensus (`@council`) — synthesizer | `deepseek-v4.1-flash` | — | 0.5 |
| cpp-expert | Modern C++ / CMake implementation, memory safety, performance | `deepseek-v4.1-flash` | `max` | 0.4 |
| python-expert | Python implementation: scientific stack, notebooks, reproducibility | `deepseek-v4.1-flash` | `max` | 0.4 |
| math-verifier | Independent verification of math claims (symbolic/numeric), read-only | `muse-spark-1.3-contributor` | `xhigh` | 0.5 |
| ml-expert | ML/CV/DS methodology, experiments, evaluation, cluster-ready pipelines | `deepseek-v4.1-flash` | `high` | 0.4 |

`designer` and `observer` are globally disabled, so image attachments are not
analyzed. If you change a model or temperature, update **both** this table and
`oh-my-opencode-slim.json`.

**Variant semantics (verified live 2026-09-27).** `variant` is honoured by
OpenCode v2 and maps to the provider's reasoning-effort setting. For
**subagents** omos writes `model` + `variant` from this preset, so the table
above is what actually runs (probe: `python-expert` persisted
`variant: "max"`; `oracle` persisted `xhigh`). For the **orchestrator** omos
deliberately leaves `model` unset so the session's `/model` choice wins — the
orchestrator's effective variant therefore follows the *session model*, not the
preset's `variant: max`; pick a variant in the TUI (`/model`) if you want one.
`temperature` is applied for every agent, the orchestrator included.

### C++ agent (`@cpp-expert`)
Per-call instructions: `oh-my-opencode-slim.json` → `agents.cpp-expert.prompt`;
routing block: `agents.cpp-expert.orchestratorPrompt` (starts `@cpp-expert`).
Skills: `simplify`, `modern-cmake`, `cpp-sanitizers`, `cpp-profiling`,
`cpp-python-interop`. MCP: `serena`.

### Python agent (`@python-expert`)
The deprecated Python Expert pack (`.opencode/`) has been **removed**; global
skills live in `skills/`. Python work is owned by the `python-expert` custom
agent. Skills: `simplify`, `notebook-verify`, `sympy-verify`,
`scientific-python`. MCPs: `serena`, `jupyter`.

### Math verifier (`@math-verifier`)
Read-only (`edit: deny`, `bash: allow`). Verifies derivations/formulas/invariants
with sympy + numeric cross-checks and counterexample search. Every verdict is
labeled `verified (symbolic)` / `verified (numeric on <domain>)` / `UNVERIFIED`,
with the exact code. Use it whenever a mathematical claim must be *trusted*.

### ML agent (`@ml-expert`)
Owns experiment methodology: leakage-free splits, metrics, ablations,
determinism, training hygiene. Skills: `simplify`, `scientific-python`,
`ml-experiment`. MCP: `hf`. Output must be cluster-ready; no local training.

### Council
`@council <question>` runs three councillors in parallel and synthesizes a single
answer with a consensus confidence rating. Preset `balanced`:

| Councillor | Model (`opencode-go/…`) | Variant | `T` | Focus |
|-----------|------------------------|:-------:|:---:|-------|
| architect | `glm-5.3` | `max` | 0.6 | Architecture, boundaries, maintainability |
| reviewer | `mimo-v2.6-pro` | — | 0.5 | Correctness, bugs, edge cases |
| pragmatist | `hy3` | `high` | 0.4 | Simplicity, scope, cost/benefit |

Use it for high-stakes or ambiguous decisions, not routine work.

## MCP Servers

Registered in `opencode.json` → `mcp`; distributed per agent via `mcps` arrays in
`oh-my-opencode-slim.json`. **Restart OpenCode after changing them.**

| MCP | Type | Purpose | Assigned to |
|-----|------|---------|-------------|
| `serena` | local | Symbolic navigation/editing for large C++/Python monorepos | orchestrator, explorer, fixer, oracle, cpp-expert, python-expert |
| `jupyter` | local | Create/read/edit and **execute** notebook cells (Datalayer server) | orchestrator, python-expert |
| `hf` | remote | Hugging Face models/datasets/Spaces/papers discovery | librarian, ml-expert |
| `arxiv` | local | Literature search + LaTeX source reading | librarian |
| `memory` | local | Cross-session knowledge graph (`memory.jsonl`) | orchestrator |
| `context7`, `gh_grep` | remote (built-in) | Library docs + GitHub code search | librarian |

Prerequisites:
- **serena**: `uv tool install -p 3.13 serena-agent` (installed). Command:
  `serena start-mcp-server --context ide --project-from-cwd`.
- **jupyter**: needs a running JupyterLab with `jupyter-collaboration` +
  `ipykernel`. `JUPYTER_URL` задан в `opencode.json` литерально
  (`http://127.0.0.1:8888`) — это не секрет. `JUPYTER_TOKEN` берётся **только из
  окружения** (`{env:JUPYTER_TOKEN}`); литерального токена в `opencode.json` нет и
  быть не должно. Токен выдаёт `bash tools/jupyter_up.sh` (в проекте Diplom: при
  пустом `JUPYTER_TOKEN` генерирует `openssl rand -hex 16`, печатает
  `JUPYTER_URL`/`JUPYTER_TOKEN` и поднимает JupyterLab строго на `127.0.0.1:8888`
  из корня проекта); OpenCode нужно запускать из того же окружения. Если Jupyter
  уже был поднят со старым токеном — сменить токен (перезапуск через
  `tools/jupyter_up.sh`), старый считается скомпрометированным.
  ```bash
  # внутри проекта Diplom используется conda `optflow_env`, а не ~/ml_base/.venv
  bash tools/jupyter_up.sh
  ```
  Without a running server the `jupyter` MCP will fail to connect.
- **hf**: no token configured by default; run `opencode mcp auth hf` (or set
  `HF_TOKEN` and add an Authorization header in `opencode.json`) for gated assets.
- **arxiv** uses `uvx arxiv-mcp-server`; **memory** uses `npx -y
  @modelcontextprotocol/server-memory` (both auto-fetch on first run).

## Skills

### Local custom skills (`skills/*/SKILL.md`)

| Skill | Assigned to | Purpose |
|-------|-------------|---------|
| notebook-verify | python-expert | Deterministic `.ipynb` verification: nbconvert execute, nbval, papermill, jupytext, nbstripout |
| sympy-verify | python-expert, math-verifier | Symbolic + numeric verification of math claims via subprocess |
| scientific-python | python-expert, math-verifier, ml-expert | numpy/scipy/pandas/polars/sklearn correctness, reproducibility, performance |
| ml-experiment | ml-expert | Leakage-free splits, metrics, ablations, determinism, cluster-ready training |
| modern-cmake | cpp-expert | Target-based CMake, presets, FetchContent, CTest, export |
| cpp-sanitizers | cpp-expert | ASan/UBSan/TSan/MSan, valgrind, report triage |
| cpp-profiling | cpp-expert | perf, callgrind/cachegrind, Google Benchmark, cache-friendly layout |
| cpp-python-interop | cpp-expert | pybind11/nanobind, GIL, zero-copy numpy, scikit-build-core |

### oh-my-opencode-slim (bundled)

| Skill | Assigned to | Purpose |
|-------|-------------|---------|
| simplify | oracle, orchestrator, fixer, python-expert, ml-expert, cpp-expert | Behavior-preserving simplification |
| codemap | orchestrator, explorer | Hierarchical repository mapping |
| clonedeps | orchestrator | Local dependency source mirroring |
| deepwork | orchestrator | Heavy/complex coding-session workflow |
| verification-planning | orchestrator | Design project-specific evidence before implementation |
| reflect | orchestrator | Review repeated work, suggest reusable workflow |
| worktrees | orchestrator | Safe git-worktree lane management |
| oh-my-opencode-slim | orchestrator | Plugin configuration / self-improvement guidance |

Usage: `skill(name="notebook-verify")`

### Removed: Python Expert pack (`.opencode/`)

The deprecated, inert `.opencode/` pack was deleted; global skills live in
`skills/`. Do not recreate it.

## Subagents

| Subagent | Source | Use For |
|----------|--------|---------|
| cpp-expert | `oh-my-opencode-slim.json` | C++/CMake implementation, memory safety, performance |
| python-expert | `oh-my-opencode-slim.json` | Python/scientific implementation, notebooks |
| math-verifier | `oh-my-opencode-slim.json` | Independent math verification (read-only) |
| ml-expert | `oh-my-opencode-slim.json` | ML/CV/DS methodology and experiment design |

## Configuration Files

| File | Purpose |
|------|---------|
| `opencode.json` | Core: providers, plugin registration, **`mcp` servers**, native agent toggles, LSP |
| `oh-my-opencode-slim.json` | Plugin: preset, agent models/skills/**MCPs**, custom agents (cpp-expert, python-expert, math-verifier, ml-expert), council, backgroundJobs |
| `cli.json` | CLI v2: plugins, diffs, session, animations |
| `tui.json` | TUI plugin list |
| `memory.jsonl` | Persistent knowledge graph for the `memory` MCP |

## Documentation lifecycle (spec-gate-kit 0.8.0)

- **Policy.** `ARCH.md` `kit-policy.docs` is read lazily by `docs_policy`:
  `profile: none|draft|release`, `roots: ["docs"]` by default. `none` requires no
  docs; `draft` is the same enforcement with an early-stage name; `release`
  requires an existing non-empty root and at least one `stable` page.
  `docs/**` is the only GOV-2, human-only docs zone; `documentation/**` is an
  explicit opt-in and **not** GOV-2. Invalid policy is reported as
  `profile: invalid`; `docs-fresh` uses strict mode and exits 2.
- **`docs-lint` contract-only.** It never requires Diátaxis directories, never
  warns on empty quadrants and does not read `docs_policy`. Missing concrete ADR
  reference is WARNING `adr-reference`; a referenced ADR or file-like `docs/...`
  path that is missing is ERROR. Placeholder/planned paths are ignored.
- **`spec-new` docs-free.** Default scaffold writes no `docs/**`. `--docs`
  explicitly adds a new-project docs index, ADR template + concrete ADR, and four
  Diátaxis READMEs whose leading `doc-meta {"status":"draft"}` fence precedes the
  heading. It never edits an existing docs tree.
- **`docs-fresh` read-only.** It reads only a leading `doc-meta` fence, skips
  `adr/**`/indexes/archive/cache directories, and checks `stable` pages against
  the pinned source spec bytes. `draft`/`deprecated` are not hash-checked;
  `unversioned` is WARNING under `none|draft` and ERROR under `release`;
  `release` requires a non-empty root and a stable page (`release-root`/
  `release-stable`); `doc-draft` is a release warning. JSON/quiet/exit 0/1/2;
  policy/slug/hash/symlink errors fail closed. `stable` means pinned bytes, not
  DONE certification; `docs-fresh` is a release/check tool, not a gate or
  mandatory DoD.
- **Timing.** Agents draft docs in `.slim/drafts/<slug>/`; a human writes or
  updates stable docs after the source contract is released. ADRs are decision
  records, may precede code, and are skipped by `docs-fresh`. Existing `docs/**`
  is never tool-written; `documentation/**` is agent-writable working docs.

## Managed supply (spec-gate-kit 0.6.0)

`kit.json` is the single supply definition and `name` is the kit identity:
`core` includes `bin/**` (recursive), `executable` is `bin/*` (nested
`bin/lib/**` stay `0644`), and `project_owned` covers `.slim/**`, `.gitignore`,
`.github/**` plus the machine config snapshots. `AGENTS.md`, `ARCH.md`,
`README.md`, `VERSION` are project-owned too; the installer never writes them.

- **Selection.** Default = installed manifest `selection` (`core` on a fresh
  target). `--select` is a one-shot filter: it never narrows the recorded
  selection, warns when it omits an installed pack, and an unknown installed
  pack is an explicit error with `adopt --select <known>` recovery. There is no
  "all packs" mode; `adopt` without a readable manifest detects packs only by
  matching source path/type/hash/mode on disk (an unrelated empty `skills/` does
  not count) and asks for `--select` when ambiguous.
- **Manifests.** Schema v2 is payload-only: source has `schema_version`, `kind`,
  `kit`, `files`, `symlinks`; installed adds `target.path`, `installed_at`,
  `selection`, `local_overrides`, `source_manifest_sha256`. There is no
  `source`/`layout` block. v1 **installed** remains readable; v1 **source**
  requires `kit.py build`. `verify` accepts an installed manifest only and
  checks `kind`, `target.path`, payload and non-empty `name`; it does not prove
  the source. Plan/apply/adopt additionally check `kit.json` identity; receipt
  and completeness are checked by `check_portability.py install`.
- **Recovery.** `--manage PATH` drops a local override and re-classifies it
  normally; `--replace PATH` overwrites a conflict (on an override it drops the
  override); `--backup` is the only way to get `<path>.bak`. `plan` prints before
  any write, `apply` writes the manifest last and emits `{plan, result}` with
  `--json`; `.spec-gate-kit` must be a real directory with a `*` `.gitignore`.
  A target/name mismatch is a hard error (adopt rebinds `target.path` only), and
  file↔directory restructure is refused explicitly.
- **Installer.** `install.sh` requires bash ≥ 4.4; default is a read-only plan.
  `--from-source` is removed; `--empty-trash` is not implemented (unknown). The
  deployed layout is `plugins/`, `bin/`, `tools/gov/`, `command/`, `templates/`,
  `.spec-gate-kit/manifest.json`. Plugin registration stays project-owned: the
  installer prints a reminder and never edits the target `opencode.json`.

## Worktree lanes (spec-gate-kit 0.7.0)

Lanes are a context/merge isolation tool, not a security boundary. The gate
supports them through repository-scoped approvals and lane identity.

- **Repo-scoped approvals.** The store is `<approvals>/<repo_key>/`, where
  $\operatorname{repoKey}(r) = \operatorname{SHA256}\bigl(\operatorname{realpath}(\operatorname{gitCommonDir}(r)) \;\|\; \texttt{0x00} \;\|\; \operatorname{rel}(r,\operatorname{gitTopLevel}(r))\bigr)[:16]$
  (`.` normalizes to `""`; fallback `root_hash` when git is
  unavailable). Main and every lane of the same project share the store; two
  gated subprojects of one repository and clones do not. Readers also scan the
  legacy root-key store (repo-key wins). New records use root-relative `spec`
  and `<sha256(rel_spec)[:16]>-<sha256(bytes)[:16]>-<slug>.json`; a normal
  approval deletes only the same spec+digest inside repo-key — other versions
  and legacy records stay.
- **Migration/revoke.** `spec-approve --migrate-approvals` is **human-only**,
  copy-only, preserves `approved_at`/additive fields and is idempotent;
  `--prune-legacy` removes only the migrated legacy source. It scans the current
  project root's legacy store (main **or** lane). `spec-revoke` matches
  project-relative and removes the repo-key and every reachable legacy store,
  cleans empty legacy directories and warns when several stores or a linked
  worktree are involved. A lane removed before migration/prune leaves an
  unreachable legacy store.
- **`spec-status`.** `worktree.kind/linked/branch/common_root/worktree_top/
  project_root/main_project_root`, `store=repo|legacy|both|none`,
  `orphans.other_worktree`, `lane: main|linked|other` and
  `policy: lane=none|worktree|invalid` (`lane_error` never aborts the report);
  `--brief` prints lane/policy and `other-worktree=K`.
- **`spec-retire`.** A genuine linked worktree is `is_linked_worktree` (git dir
  differs from common dir), not a `.git`-file heuristic. Without `--in-lane` a
  lane is refused with the main project root; `--in-lane` in main is refused
  before the state is checked. Archive path is
  `<project_root>/.slim/spec/archive/` (a subproject lane archives under its
  subproject path).
- **Plugin vs CLI.** At a `.git` boundary `spec-gate.ts:findRoot` returns a
  linked worktree even without `.slim/spec`, so code writes fail closed
  (`no-approval`). A **top-level** `.slim/spec/**` stays writable; for a
  subproject lane the writable zone is `<lane>/<rel>/.slim/spec/**`. If that
  nested project spec dir is entirely absent, the fail-closed root is the lane
  top and the nested path is also blocked — recreate the lane from the approved
  commit or use bash/human; it is not tool-fixable. Submodules and
  `--separate-git-dir` keep the boundary. Python `spec_scope.find_root` stays
  spec-directory-based for the CLIs.
- **Lane policy/skill.** `ARCH.md` `kit-policy.lane` is lazy: `mode=none`
  (default) or `worktree`; `mode: branch` is a deprecated alias for `worktree`;
  `path`/`branch` are validated only by `spec-status` (reports invalid) and the
  `worktrees` skill (strict). `path` must be relative and outside
  `.slim/spec/**`, `verify/**`, `.git/**`, `docs/**`; `branch` must contain
  `{slug}`. The skill checks `git check-ignore`/`git check-ref-format`, requires
  the migration/approval precondition, keeps one contract per lane, runs
  `docs-lint` on merged main, migrates/prunes before lane removal, and never
  creates/removes/merges worktrees automatically. `spec-new` adds
  `.slim/worktrees/` and `.slim/worktrees.json` to the labeled ignore block.
  The kit is not installed into `optflow-seg`; its advisor/workflow rules stay
  authoritative.

## Resources

- Local skills: `skills/*/SKILL.md`
- Plugin source (installed): `~/.cache/opencode/packages/oh-my-opencode-slim@latest/`

## Known Caveats

- **Compute:** never launch training/heavy GPU/large-data jobs on this laptop;
  output cluster-ready scripts (SLURM/sbatch) and small smoke tests only.
- **Compute throttle (laptop, 6 cores) — обязательный троттлинг тяжёлых команд.**
  Замер 2026-09-30: `load average` до **26.68** при 6 ядрах — сборка `cmake --build build`
  (по умолчанию `-j$(nproc)`), C++-стенды `ctest` и I/O-воркеры `btrfs/zstd`+LUKS.
  Правила для агентов и фоновых лейнов:
  - сборка: **только** `cmake --build build -j2`; никогда без `-j` и никогда `-j$(nproc)`;
  - тесты: `ctest --test-dir build -j1`; узкие подмножества (`-k`, `-R`) вместо полного
    сьюта; полный `pytest tests`, `tests/e2e` и ASan-стенды — только когда это DoD-чек,
    по одному разу и под троттлингом;
  - тяжёлый шаг оборачивать: `nice -n 19 taskset -c 0,1 ionice -c3 <cmd>`;
  - перед python-прогонами: `OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    NUMEXPR_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1`;
  - **никогда** два тяжёлых прогона одновременно (в т.ч. у параллельных лейнов);
  - `dod-run` вызывать под тем же троттлингом
    (`nice -n 19 taskset -c 0,1 <BIN>/dod-run …`) — строки `cmd` в спеках не менять.
  Жёсткий предел при необходимости: `systemd-run --user --scope -p CPUQuota=150% <cmd>`
  (`cpulimit` в системе отсутствует).
- **Python env:** use `~/ml_base/.venv` (Python 3.12). Missing there:
  `pytest`, `cv2`, `transformers`, `datasets`, `wandb`, `mlflow` — add with
  `uv pip install --python ~/ml_base/.venv/bin/python <pkg>`.
- **Python env (правило приоритета):** env выбирается по корню проекта. Внутри
  `~/Projects/Diplom` действует только conda `optflow_env`
  (`~/.conda/envs/optflow_env`, Python 3.12.0, kernelspec ноутбуков
  `display_name: optflow_env`) — это же окружение поднимает `tools/jupyter_up.sh`.
  `~/ml_base/.venv` (Python 3.12.12, ядро `uv-ml-base`) — глобальный дефолт вне
  проекта Diplom; в задачах по Diplom его не использовать.
- **Provider keys:** only `OPENROUTER_API_KEY` is set; the other declared
  providers (DeepSeek, Moonshot, SiliconFlow, MiniMax, ZAI, FCM*) have no keys
  and fail if selected. `opencode-go/*` models are the working default.
- **serena** — the installed **1.7.0 is MIT-licensed** (the project moved to
  GPL-3.0 only from v2/`main`); it partially duplicates built-in tools and is
  launched with `--context ide` and assigned only to the agents that benefit.
- **Built-in websearch** requires `OPENCODE_ENABLE_EXA=1` in the launch env.
- **MCP changes require an OpenCode restart.**

## Tamper-evidence boundary & release policy

- **Audit journal is tamper-evident, not tamper-proof.** The `prev_hash` chain
  (`audit-chain-p0`) detects accidental corruption, truncation and mid-file line
  removal, but does **not** stop a malicious full rewrite by a process sharing the
  file owner's UID. Resisting that is delegated to the host/OS and release practice:
  `chattr +a` (settable only by root/`CAP_LINUX_IMMUTABLE`, filesystem-dependent, and
  still permissive to *append* forgery), forwarding the journal to syslog/file-tail
  configured **outside** the hook, and pinning release hashes in Git. The hook
  performs **no** network or extra-file writes.
- **Policy (d)-lite.** `verify/**` is tracked proof (schema v3), and "a release is not
  a release until `git push`": the remote is the trust boundary, because a local
  `.git` is rewritable by the same user.
- **Approvals are host-local and repo-scoped.** Records live in
  `<approvals>/<repo_key>/`, where `repo_key` includes the git common dir and the
  project subpath; `spec` is root-relative and the filename is content-addressed
  (`sha256(rel_spec)[:16]-sha256(bytes)[:16]-slug.json`). Main and lanes of one
  project share a store; clones and other gated subprojects do not. Legacy
  root-key stores are read dual-accept; `--migrate-approvals` (human-only,
  copy-only) moves them, `--prune-legacy` removes only the source. Cloning or
  moving the repo makes approvals invisible (`SPEC_DESIGN`); recovery is
  human-only via `spec-approve --all`/`--migrate-approvals`. The record's core
  identity is `spec_sha256`; a restamp
  also stores `previous_sha256`, `scope_allow`, `scope_deny`, `dod_ids` and
  `retention` as additive evidence. The portable artifact is `verify/**`: the
  `spec` field is root-relative (POSIX), read with dual-accept (legacy absolute
  + relative), with `spec_sha256` as the primary identity. Matching `sha256` is
  the only validation: a record written through `bash` is indistinguishable from
  a human one.
