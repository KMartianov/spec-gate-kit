# Worktree Lanes 0 — repo-scoped approvals, lane identity, worktree-safe retirement

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T11:15:31.114773+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка `spec-gate-kit`; контракт создаёт lane-механику, не сам lane
- **Task slug:** `worktree-lanes-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, писать можно только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

Worktree — это другой абсолютный root. Сейчас одобрения привязаны к
`sha256(root)[:16]` (`spec_scope.root_hash`, `spec-gate.ts:rootHash`), а запись
хранит абсолютный `spec`. Поэтому в linked worktree:

- `approvalScan` читает пустой каталог `<approvals>/<sha256(lane)[:16]>`;
- `find_valid_approval` не находит запись main даже при побайтово той же спеке;
- `spec-status` показывает `SPEC_DESIGN`, `spec-retire --done` отказывает;
- `--in-lane` в `spec-retire` недостижим, потому что state уже не `DONE`;
- `verify/<id>.json` остаётся плоским, а две ветки могут перезаписать один id.

При этом существующий `worktrees` skill уже поставляется и назначается
orchestrator'у, но spec-gate его не поддерживает. Получается «лейн есть, мандата
нет».

### 1.2 Цели

- **Repo-scoped approvals.** Ключ каталога одобрений — git common dir **плюс
  путь проекта внутри worktree**, а не путь worktree. Main и lanes одного
  проекта видят один набор записей; два gated-подпроекта одного репозитория —
  разные наборы; clones — разные наборы.
- **Portable record spec.** Новые записи хранят `spec` как root-relative
  `.slim/spec/<slug>.md`; legacy absolute читается dual-accept.
- **Content-addressed records.** Имя записи включает относительный путь спеки и
  sha256 её bytes, поэтому две ветки могут одобрить разные версии одной спеки
  без перезаписи.
- **Approval preservation.** Нормальный approval удаляет только запись **того
  же** spec+digest в repo-key store; legacy и другие версии не трогаются.
- **Legacy migration.** Human-only `spec-approve --migrate-approvals` **копирует**
  старые root-key записи в repo-key, сохраняя `approved_at` и additive fields;
  legacy не удаляется по умолчанию (copy-only); `--prune-legacy` удаляет только
  перенесённый legacy-source. `spec-revoke` удаляет все stores.
- **Lane identity.** `spec-status` и `spec-retire` различают main checkout,
  linked worktree, submodule и `--separate-git-dir`; `--in-lane` становится
  осмысленным.
- **Lane policy.** `ARCH.md` `kit-policy.lane` (`none|worktree`, path, branch)
  потребляется `spec-status`/worktrees skill; по умолчанию lanes выключены.
- **Один контракт — один lane.** Плоский `verify/<id>.json` сохраняется: разные
  активные контракты имеют уникальные DoD id **в одном дереве**, а один
  контракт нельзя вести в двух worktrees. `docs-lint` видит только текущий
  worktree; два lane могут независимо завести один id до merge. Это остаточный
  merge-риск, а не гарантия: после merge `docs-lint` обязателен, коллизию
  лечат переименованием id и повторным DoD, не удалением evidence. Namespaced
  evidence — отдельное решение (DEBT).
- **Worktree-safe retirement.** `spec-retire --in-lane` разрешён только в
  настоящем linked worktree; политика — retire на main после merge, `--in-lane`
  только для брошенного lane.
- **Tests/DoD:** реальный temp git repo + два worktree, approval visibility,
  invalidation, record coexistence, revoke/migration, lane detection, policy,
  submodule/`separate-git-dir`, TS parity.

### 1.3 Non-goals

- Не менять hybrid freshness, `scope`/`deny`, DoD evidence schema, gate-control,
  docs lifecycle.
- Не добавлять `spec-lane start/finish` CLI и не автоматизировать
  `git worktree add/remove/merge`: это остаётся worktrees skill и человеку.
- Не делать approvals cross-clone/cross-machine: они host-local по-прежнему.
- Не вводить namespaced `verify/<slug>/<id>.json`; только явная lane-политика
  «один контракт — один lane» и уникальные id.
- Не интегрировать GitLab issue/MR, docs profile, Napalm adapter.
- Не менять `.slim/drafts/**`, `ARCH.md` retention/freshness, install manifest
  schema (0.6.0 остаётся).
- Не обещать безопасность: worktree — изоляция контекста/merge, не граница;
  `bash` по-прежнему обходит файловый гейт.

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** worktree root отличается, approvals root-keyed; `spec` absolute;
  запись одна на спеку; evidence плоский; `ARCH.md.lane` — декорация.
- **Принятое решение:**
  1. `repo_key(root)` = `sha256(realpath(git-common-dir) || 0x00 ||
     rel(root, realpath(git-top-level)))[:16]`, fallback `root_hash(root)`,
     когда common dir **или** top level недоступны (non-git/bare/ошибка).
     Это разделяет gated-подпроекты одного репозитория.
  2. Каталоги одобрений: repo-key **и** legacy root-key; чтение — оба,
     запись — repo-key; dedupe по `(spec_rel, spec_sha256)`.
  3. Новый `spec` в записи — root-relative; legacy absolute читается.
  4. Имя записи:
     `sha256(rel_spec)[:16]-sha256(spec_bytes)[:16]-<slug>.json`.
  5. `spec-status`/`spec-retire` используют `git_common_dir != git_dir` как
     признак linked worktree, а не `.git`-файл.
  6. `ARCH.md.lane.mode=none|worktree`; path/branch — только для skill и
     отчёта. `spec-status` показывает policy/lane, но не создаёт lane.
     Валидация lane — lazy, не в `read_kit_policy`.
  7. Плоский `verify/<id>.json`; один контракт — один lane. `docs-lint`
     ловит коллизии **в текущем дереве**, не между lanes; после merge он
     обязателен. `dod-history` — ворота в одном дереве; cross-lane merge —
     остаточный риск (DEBT).
  - **Нормативность:** если §2 расходится с §3.1/§3.2/§3.5, действует §3.
  - Базовые ADR: `docs/adr/0001-gate-as-soft-guardrail.md` (soft guardrail),
    `docs/adr/0003-derived-lifecycle-state.md` (state derived, no store).
- **Отвергнутые альтернативы:**
  - Копировать approval-записи в каждый worktree — требует human-write на
    каждый lane, рассинхронизируется; отклонено.
  - Scoped deny / менять gate semantics — вне задачи и ослабляет защиты.
  - Namespaced evidence сейчас — большой migration; внутри одного worktree
    коллизии нет, но cross-lane merge-риск существует. Вместо неё — один
    контракт на lane, уникальные id и merge-time `docs-lint`; namespaced
    evidence отложен в DEBT.
  - `spec-lane` CLI, создающий worktrees — дублирует skill, не может быть
    границей (bash), добавляет bloat.
  - Repo key по remote URL — spoofable/нестабильный; common dir — фактическая
    идентичность клона.
- **Последствия:**
  - Positive: main approval работает в lane при тех же bytes; две версии
    спеки сосуществуют; submodule не путается с worktree; policy видима.
  - Negative: старые approvals надо мигрировать (copy-only) или переодобрить
    для lane; записи накапливаются по версиям; non-git lane невозможен;
    linked worktree без `.slim/spec` теперь fail-closed (no-approval), а не
    ungated; cross-lane same-id evidence — остаточный merge-риск.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `spec_scope` — identity and stores

Новые/изменённые функции (stdlib only):

```python
def git_common_dir(root: Path) -> Path | None
def git_dir(root: Path) -> Path | None
def git_top_level(root: Path) -> Path | None
def git_worktrees(root: Path) -> list[Path]
def project_roots(root: Path) -> list[Path]
def is_linked_worktree(root: Path) -> bool
def repo_key(root: Path) -> str
def approval_dirs(root: Path, approvals_dir: Path | None = None) -> list[Path]
def legacy_approval_dirs(root: Path, approvals_dir: Path | None = None) -> list[Path]
```

- `git_common_dir`: `git -C root rev-parse --git-common-dir`; resolve relative
  output against root; `realpath`; `None` when git is unavailable/not a repo.
  `git_top_level`: realpath(`git rev-parse --show-toplevel`);
  `git_worktrees(root) -> list[Path]`: **every** `worktree <path>` line of
  `git worktree list --porcelain`, porcelain order, realpath'd; `[0]` is the
  main worktree (used for `common_root`). All identity calls run
  with `GIT_DIR`/`GIT_COMMON_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE` scrubbed and a
  short timeout; Python and TS must agree on this.
- `repo_key` includes the project subpath inside its worktree:
  $$\operatorname{repoKey}(r)=\operatorname{SHA256}\bigl(\operatorname{realpath}(\operatorname{gitCommonDir}(r))\;\|\;\texttt{0x00}\;\|\;\operatorname{rel}(r,\operatorname{gitTopLevel}(r))\bigr)[:16]$$
  with `rel="."` normalized to `""`; realpath both sides and reject a `..`
  result. Fallback `root_hash(root)` when common dir/top level is unavailable or
  the root is not under top level. Main and lane of `repo/sub/proj` both yield
  `sub/proj`; `repo/sub-a` and `repo/sub-b` differ.
- `is_linked_worktree`: both dirs exist and `realpath(common) != realpath(git_dir)`.
  This excludes submodules (common == git dir) and `--separate-git-dir` unless
  git itself reports distinct common/git dirs.
- **Plugin fail-closed lane detection.** Only `spec-gate.ts:findRoot` changes:
  at a `.git` boundary, if `isLinkedWorktree(p)` is true
  (realpath(common) != realpath(git_dir)), return `p` **even when
  `.slim/spec` is absent**. The gate is then active with zero approvals: code
  writes are blocked, `.slim/spec/**` stays writable so the lane can be fixed.
  A submodule `.git` file (common == git dir, including a submodule inside a
  linked worktree) keeps the boundary behavior. Do not use a `/worktrees/`
  substring heuristic; it misclassifies that submodule. Python
  `spec_scope.find_root` remains “nearest ancestor with `.slim/spec`”: the CLIs
  need a real spec directory and `docs-lint`/`spec-preflight` have separate
  copies that are out of scope.
- `project_roots(root)` = caller-side helper: for each worktree top `wt`,
  return `wt / rel(root, git_top_level(root))`. Used by `spec-status`’s
  `other_worktree` scan, `spec-revoke`, and tests — not by
  `--migrate-approvals`.
- `approval_dirs`: `[base/repo_key, base/root_hash(current)]`, deduped,
  repo-key first. This is the **read** set for one root.
- `legacy_approval_dirs`: `base/root_hash(p)` for every `p` in
  `project_roots(root)`, plus the current root/dedup; used by **`spec-revoke`**
  and tests to see pre-contract lane stores. `--migrate-approvals` scans only
  the current project root’s legacy store (below).
- `approvals_dir_from` remains the base resolver; all readers use
  `approval_dirs`, not `base/root_hash` directly.
- `find_valid_approval`: scan `approval_dirs`; match `norm_spec_path(root,
  record.spec) == spec.resolve()` and digest; first valid wins.
- `approved_scopes` / `spec_approval_records` / `classify_approval_records`:
  scan both dirs; dedupe by `(resolved spec path, spec_sha256)`; a repo-key record
  wins over a legacy duplicate.
- `classify_approval_records(root, approvals_dir=None, project_roots=None)`
  gains an **`other_worktree`** bucket. The parameter is a list of **project
  roots**, not worktree tops: for each top `wt` of
  `git worktree list --porcelain`, the candidate is
  `wt / rel(root, git_top_level(root))`. A record absent in the current root but
  present with the same digest at `<project_root>/<record.spec>` in another
  worktree is `other_worktree`, not `orphan`. `orphan`/`retired` remain for
  unresolvable/dead records. `spec-status` computes the list once.
- `root_hash` remains for legacy paths and non-git fallback; not removed.

### 3.2 Record format and writing

New records preserve the frozen core keys (`root`, `spec`, `spec_sha256`, `task`,
`approved_by`, `approved_at`) and additive fields. `spec` is written as
root-relative:

```json
{
  "root": "/abs/main-or-lane",
  "spec": ".slim/spec/example.md",
  "spec_sha256": "<64hex>",
  "task": "example",
  "approved_by": "human",
  "approved_at": "<ISO8601>",
  "previous_sha256": null,
  "scope_allow": ["..."],
  "scope_deny": ["..."],
  "dod_ids": ["..."],
  "retention": "task",
  "claimed_stamp": null
}
```

- `write_record` target dir = `<base>/<repo_key>`; filename =
  `<sha256(rel_spec)[:16]>-<sha256(spec_bytes)[:16]>-<slug>.json`.
- Same `(rel_spec, digest)` → idempotent overwrite of the same file; a different
  digest → different file.
- **Deletion invariant:** normal approval may delete only files **inside the
  repo-key directory** whose parsed `spec` resolves to this spec **and** whose
  `spec_sha256` equals the new digest, excluding the target. It never deletes a
  different digest, and never touches the legacy directory when it is a
  distinct store. In the non-git fallback `repo_key == root_hash`, so there is
  one store; the same-digest rule still applies. `--restamp` leaves the old
  version in place; `find_valid_approval` selects the new digest.
- Legacy same-spec filename migration belongs **only** to
  `--migrate-approvals`; that command is copy-only by default, with an explicit
  `--prune-legacy` (below).
- Record write remains atomic (temp+fsync+replace); spec flip/restore semantics
  unchanged. A failed write must not leave a new record without matching bytes;
  the existing restore-on-failure path is kept.
- Tests: two versions coexist; a normal approval leaves a legacy root-key record
  byte-identical; `--restamp` leaves the old version and select-the-new works.

### 3.3 `spec-approve`

- Resolve root/spec as today; write to repo-key via `spec_scope`.
- `--migrate-approvals` (human-only, no spec target): scan legacy
  `<base>/<root_hash>` records; for each record whose spec resolves under this
  root, is active/class `spec`, and whose digest matches current bytes, write the
  repo-key content-addressed record with root-relative `spec`. **Default is
  copy-only: never unlink the legacy record.** Preserve every other
  core/additive field (`root`, `approved_at`, `claimed_stamp`,
  `previous_sha256`, `scope_allow`, `scope_deny`, `dod_ids`, `retention`); only
  `spec` becomes root-relative. Read back `{spec, spec_sha256}` before
  reporting success. Idempotent. If digest does not match, keep the legacy
  record and report `stale`, never migrate bytes.
- `--prune-legacy` (only with `--migrate-approvals`, human-only): after a
  successful copy+readback, remove **only the migrated legacy source record**;
  never remove the repo-key record or another version. This prevents a
  pre-contract lane approval from resurrecting when the lane path is recreated.
  Without it, legacy duplicates remain and `spec-revoke` is the only bulk
  cleanup. `spec-revoke` remains the command that deletes all stores.
- `--list` prints `store=repo|legacy|both` and the record path; no writes.
- `--all`/`--changed`/`--record-missing`/`--restamp` semantics unchanged, but the
  `unchanged` check scans both stores; `--migrate-approvals` is incompatible with
  a positional spec, `--all`, `--changed`, `--record-missing` and `--restamp`.
- Migration is human-only: agents may run `--list`/read-only only, never
  `--migrate-approvals`.
- Migration may run from **main or a linked worktree**. It scans the repo-key
  store plus the legacy root-hash store of the **current project root**; in a
  lane, that is the lane's pre-contract store. It copies to the shared repo-key
  store with `spec` relative to that project root, preserving fields; the record
  is then visible to main and every lane with identical bytes. Run migration in
  each existing lane before removing it if it has a legacy approval; a lane
  without a legacy/repo approval is blocked until the human migrates or
  re-approves. Main migration and lane migration are complementary, not
  substitutes.
- `--migrate-approvals` interacts with `--list` (preview only),
  `--prune-legacy` and `--approvals-dir`; it is incompatible with `--all`,
  `--changed`, `--record-missing`, `--restamp`, `--include-done`, `--strict`
  and a positional target (strict is irrelevant: migration never changes spec
  bytes). `--prune-legacy` without `--migrate-approvals` is refused. Exit
  0 = no-op/success, 1 = input/validation error, 2 = refused.
- If no legacy store exists, migration is a no-op with `exit 0` and a clear
  message.
- Test: `approved_at` and additive fields are byte-identical before/after; aging
  does not move; a second run is idempotent; a stale digest is reported, not
  migrated.

### 3.4 `spec-revoke`

- Resolve the target spec **relative to the project root** via
  `spec_scope.norm_spec_path(root, raw)`, not the process cwd; apply the same
  rule to `evidence_for`. A call from `<root>/src` with a root-relative record
  must still find the record.
- Match **project-root-relative**, not absolute, across stores:
  ```text
  target_rel = spec_rel(root, norm_spec_path(root, raw))
  for each store with project root p:
      candidate = norm_spec_path(p, record.spec)
      if spec_rel(p, candidate) == target_rel: delete
  ```
  This is required because a lane legacy record stores an absolute lane path
  while main stores an absolute main path; absolute equality would miss it.
- Resolve records from **all** stores: repo-key, the current legacy root-hash,
  and every legacy store of `project_roots(root)` (`legacy_approval_dirs`).
  Delete every record whose project-relative spec equals `target_rel`,
  regardless of digest/filename/store; never delete a record of a different
  spec. This is what prevents a pre-contract lane approval from resurrecting
  when a lane is recreated at the same path.
- `--list` shows all stores, grouped, with `repo`/`root_hash(<project>)` labels;
  print a warning when the target has multiple versions/stores or when run from
  a linked worktree, because the deletion is repo-wide by design.
- Remove a store directory only if it becomes empty **and** it is not the
  repo-key directory of another project; never remove a non-empty/foreign store.
- A legacy orphan with an unresolvable absolute spec is reported, not guessed.
- **Removed-lane limitation:** `project_roots` only covers worktrees that still
  exist. A lane removed before migration/prune leaves its legacy store
  unreachable from main; the skill must migrate/prune or revoke **while the
  lane exists** before `git worktree remove`.
- Exit codes unchanged (0/1/2). Tests: subdirectory, main revoke with a live
  lane legacy, lane revoke with a main legacy, then remove/recreate the lane.

### 3.5 Plugin (`spec-gate.ts`)

- New `gitCommonDir(root)` / `gitDir(root)` / `gitTopLevel(root)` using
  `execFileSync("git", ["rev-parse", ...], {cwd: root, timeout: 5000, env:
  scrubbedRepoEnv()})`, `realpathSync.native`; cache common/top-level/**gitDir**
  per root in a `Map` per process. Do not cache a transient `null` forever; fallback →
  `rootHash` for that scan only. Scrub `GIT_DIR`, `GIT_COMMON_DIR`,
  `GIT_WORK_TREE`, `GIT_INDEX_FILE` for identity calls.
- `repoKey(root)` = SHA-256 of `realpath(common)` + `0x00` +
  `rel(root, top-level)` (`"."` → `""`), first 16 hex; same formula as Python.
- `approvalDirs(root)`: repo-key first, then legacy root-key; no duplicates.
- `approvalScan`: read both dirs; parse `record.spec` relative or absolute via
  existing `canonicalize(record.spec, root)`; match digest/class/active; dedupe
  by canonical spec path; repo-key record wins. `records` counts parseable
  records from both dirs (dedupe not applied to the count).
- `findRoot`: at a `.git` boundary (dir or file), call `isLinkedWorktree(p)`
  using the cached `gitCommonDir`/`gitDir`; return `p` even without
  `.slim/spec` only when they genuinely differ. The gate then runs with no
  approvals and blocks code (fail closed). Submodules (including submodules
  inside a linked worktree) keep the boundary behavior.
- `hasValidApproval` and `decideTarget` unchanged semantically; only the scan
  set changes. No git call in `decideTarget` beyond the cached scan.
- `--test` exports: `gitCommonDir`, `approvalDirs`, `repoKey` (alias), plus
  existing.

### 3.6 `spec-status`

Additive worktree fields in `--json` and human/brief output:

```json
"worktree": {
  "head": "<40hex|null>",
  "dirty": false,
  "kind": "main|linked|submodule|separate|unknown",
  "linked": true,
  "branch": "spec/foo",
  "common_root": "/abs/main",
  "worktree_top": "/abs/main/.slim/worktrees/foo",
  "project_root": "/abs/main/.slim/worktrees/foo/sub/proj",
  "main_project_root": "/abs/main/sub/proj"
}
```

- `project_root` = current gated root (the `root` the CLIs use);
  `worktree_top` = current worktree top (realpath `git rev-parse
  --show-toplevel`); `main_project_root` = `common_root /
  rel(project_root, worktree_top)` (the path to use in a retire message).
- `linked` from `is_linked_worktree`. `kind` detection:
  `linked` if common != git; `submodule` if
  `git rev-parse --show-superproject-working-tree` is non-empty; `separate` if
  `.git` is a file, common == git, and not a submodule; `main` if `.git` is a
  directory; `unknown` when git is unavailable.
- `branch` from `git rev-parse --abbrev-ref HEAD` (`HEAD` when detached);
  `common_root` is `[0]` of `git worktree list --porcelain`, realpath'd. For
  bare/non-git, `kind="unknown"`, `worktree_top=None`,
  `main_project_root=None`, `branch=None`, `common_root=None`.
- `approval_store` in the report is the resolved repo-key path; `approval_record`
  remains the matched record path. Add `store: repo|legacy|both|none` (both =
  matching versions exist in both stores; none = no record matched). If only a
  legacy record matched, report its parent as `approval_store` and
  `store=legacy`.
- `orphans` gains `other_worktree: [...]`; lane-only records on main are not
  `orphan`. A record whose spec is archived in another worktree is `retired`
  (not `other_worktree`) when the archive path is resolvable; otherwise it is
  reported as `orphan` with the unresolved path. `--brief` prints
  `orphans: evidence=N approval=M retired=R other-worktree=K`.
- `--brief` adds `lane: main|linked|other` and
  `policy: lane=none|worktree|invalid`; invalid also prints
  `lane_error: <reason>` and never aborts the report.
- `--json` remains an array; `worktree` keys are additive. Index/undeclared
  reports keep `state:null`; no lifecycle change.
- Read-only; no git writes. Compute `worktree` identity and `lane_policy` **once
  per invocation** in `main`, pass them to every `build_report`; do not run
  `rev-parse`/`worktree list` per contract.

### 3.7 `spec-retire`

- Replace `.git`-file heuristic with `spec_scope.is_linked_worktree(root)`.
- In a linked worktree without `--in-lane` → exit 2 with
  `main_project_root` (not just the worktree top); with `--in-lane` → normal
  DONE/retention checks; archive path is
  `<project_root>/.slim/spec/archive/<slug>.md` (branch-local). For a
  subproject lane this is `<lane>/sub/proj/.slim/spec/archive/<slug>.md`, not
  the lane worktree top.
- `--in-lane` in the main checkout (not linked) is a misuse → exit 2; check it
  **before** DONE/retention so the message names the flag, not an unrelated
  state. It is not silently ignored.
- In a submodule/separate-git-dir `linked=false`, so `--in-lane` is not required;
  this fixes the old false positive.
- Retire policy: normal completion retires on **main after merge**; `--in-lane`
  is for a lane-only spike/abandonment and is branch-local (merging that branch
  moves the archive to main). The CLI prints this distinction.
- `deny` set print, `--done`/`--force` exclusivity, `INVALID` refusal, approval/
  evidence retention unchanged.

### 3.8 `ARCH.md` lane policy

`kit-policy` adds/uses:

```kit-policy
{
  "lane": {
    "mode": "none",
    "path": ".slim/worktrees",
    "branch": "spec/{slug}"
  }
}
```

- **Lazy validation.** Do **not** add `lane` to `_policy_defaults` and do not
  make it part of the exact `read_kit_policy` shape (that would break
  `test_freshness.py` and block approval/retirement on an optional-lane typo).
  New `lane_policy(root)` returns `{"mode":"none","path":".slim/worktrees",
  "branch":"spec/{slug}"}` when absent, and validates only when called by
  `spec-status` or the worktrees skill.
- `lane.mode`: `none` (default) or `worktree`; legacy `branch` is accepted as a
  deprecated alias for `worktree` with a warning for one release. Unknown value
  → `lane_policy(strict=False)` sets `policy: lane=invalid` and
  `lane_error: <reason>` in `spec-status`; the worktrees skill calls
  `strict=True` and refuses. It is never a `PolicyError` that bricks
  retention/freshness/approval. No `spec-preflight` consumer in this contract.
- `lane.path`: POSIX relative, no absolute/`~`/`..`/backslash/NUL/empty/`.`,
  must stay under root, not `.slim/spec/**`/`verify/**`/`.git/**`/`docs/**`;
  default
  `.slim/worktrees`. When `mode=worktree`, the worktrees skill validates it with
  `git check-ignore --no-index` before creating a lane; a bad path is a skill
  refusal, not an approval failure. `spec-status` only reports the policy.
- `lane.branch`: default `spec/{slug}`; must contain `{slug}` and pass
  `git check-ref-format --branch` after rendering; no whitespace, leading `-`,
  `..`, `@{` or trailing `.lock`. It is a skill convention, not a gate rule.
- If `lane.mode=none`, the worktrees skill must refuse a new lane unless the
  human explicitly overrides; `spec-status` shows `policy: lane=none`
  (`lane: main|linked|other` remains the worktree kind).
- Existing `delivery`/`docs` keys stay unused/untouched; no new consumers.
- Project policy wins: `optflow-seg`'s advisor rules are read before this
  section; the kit does not install or edit into that project.

### 3.9 Worktrees skill (orchestrator-only)

Update `config/skills/worktrees/SKILL.md` with a spec-gate section:

- Read `ARCH.md` lane policy first; `mode=none` → stop and ask the human. Use
  `lane.path`/`lane.branch` from policy, not hardcoded names; default
  `spec/{slug}`, not the old `omos/<slug>`.
- **Migration precondition.** Before the first lane, the human runs
  `spec-approve --migrate-approvals` from **main or the lane** (copy-only by
  default), or the spec is approved inside the lane and committed before code.
  A lane with a
  pre-contract legacy approval works only locally; run migration **in that
  lane** (it copies the lane legacy record to the shared repo-key store) or
  record the current bytes with a targeted `spec-approve` on main after merge.
  A lane without repo-key or legacy approval is blocked (`SPEC_DESIGN`); the
  skill must not claim readiness without one of these.
- One contract is **owned by at most one lane** while active: do not edit the
  same contract in main concurrently. Do not create a lane for a slug that
  already has one (`git worktree list` + `.slim/worktrees.json`).
- The lane must be created from the commit containing the approved spec, **or**
  the spec must be approved inside the lane and committed before code. The
  spec bytes in the lane must be the approved bytes.
- Require `.slim/spec` in the lane. If it is absent, the gate finds the lane
  root and blocks code with `no-approval` (`.slim/spec/**` remains writable),
  so an incomplete lane cannot silently become ungated.
- Check `lane.path` is gitignored (`git check-ignore --no-index`) and the
  branch passes `git check-ref-format --branch` before creating anything.
- Run `spec-status --brief` in the lane and confirm `APPROVED`/`DONE` + matching
  approval before edits; run DoD in the lane; commit evidence.
- After merge, run `docs-lint` on **merged main**: two lanes can independently
  introduce the same DoD id before either tree sees the other. A collision is
  resolved by renaming one id and re-running DoD, never by deleting evidence
  (residual risk is recorded in `DEBT.md`).
- Merge only on explicit human request; after merge run `spec-status` on main,
  then retire on main. `--in-lane` only for a lane-only spike/abandonment.
- Before removing a lane that had a pre-contract legacy approval, run
  `spec-approve --migrate-approvals --prune-legacy` **in the lane** (or
  `spec-revoke` if the approval should die) so the legacy source cannot
  resurrect at a recreated path; keep the repo-key record when migrating. A
  lane removed before this is the documented residual limitation.
- `.slim/worktrees/` and `.slim/worktrees.json` remain local/gitignored; the
  metadata file is not a source of truth (git worktree list wins).
- No automatic `git worktree add/remove/merge`; the skill's existing safety
  confirmations remain.

### 3.10 `spec-new`

Add both `.slim/worktrees/` and `.slim/worktrees.json` to the generated
`.gitignore` in a labeled `spec-gate worktrees` block (idempotently, alongside
`.slim/drafts/`); do not create the directory. `.slim/worktrees.json` is the
skill's local metadata and would otherwise make `tree_dirty`/`scope_dirty`
permanently true, blocking DONE. Generalize `ensure_gitignore_entry` to a list;
preserve existing content and collapse duplicates; test `--force` on a custom
`.gitignore`. The worktrees skill must detect existing lines/blocks and not
duplicate them; it may add its own block only if the lines are absent.

### 3.11 Scope fence

```scope
{
  "allow": [
    "config/bin/spec_scope.py",
    "config/bin/spec-approve",
    "config/bin/spec-revoke",
    "config/bin/spec-status",
    "config/bin/spec-retire",
    "config/bin/spec-new",
    "config/plugins/spec-gate.ts",
    "config/plugins/__tests__/spec-gate.test.ts",
    "config/bin/tests/test_scope_parity.py",
    "config/bin/tests/test_spec_approve.py",
    "config/bin/tests/test_spec_revoke.py",
    "config/bin/tests/test_spec_status.py",
    "config/bin/tests/test_spec_retire.py",
    "config/bin/tests/test_spec_new.py",
    "config/bin/tests/test_freshness.py",
    "config/bin/tests/test_worktree_lanes.py",
    "config/skills/worktrees/SKILL.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "config/templates/ARCH.md",
    "README.md",
    "CHANGELOG.md",
    "VERSION",
    "MANIFEST.json",
    "DEBT.md"
  ],
  "deny": [
    "docs/**",
    "config/command/**",
    "**/approvals/**",
    "**/audit/**",
    ".slim/GATE-OFF",
    "ARCH.md",
    "**/*.db"
  ]
}
```

`docs/**` remains human-owned; the ADR references are only `0001`/`0003`.
`kit.json` is unchanged; `MANIFEST.json` is regenerated after all shipped
edits.

## Раздел 4. Evidence Path (план доказательства)

- **Стратегия:** `verification-planning` + temp git repo fixtures.
- **Обязательные сценарии:**
  1. `repo_key` same for main + linked worktree of the **same project**;
     differs for a clone and for two gated subprojects of one repo (`sub-a` vs
     `sub-b`), including a project below the repo top.
  2. Approve on main; gate/`find_valid_approval` allows the identical spec in
     the lane; no approval before; edit spec in lane → invalid.
  3. Two lanes approve different bytes of the same spec → both records coexist
     in repo-key store; each lane matches its own digest; a normal approval
     never deletes the other version or a legacy root-key record.
  4. Legacy root-key record is read in main; migration **copies** it repo-key/
     root-relative with byte-identical `approved_at`/additive fields; legacy
     remains by default; `--prune-legacy` removes only the migrated source;
     idempotent; stale legacy kept, not migrated. A pre-contract lane legacy
     works locally; lane migration (or main targeted approval) makes it visible
     on main.
  5. `spec-revoke` removes all stores for the target, including pre-contract
     lane legacy stores, leaves foreign records, works from a subdirectory with
     a root-relative record, and a recreated lane path does not resurrect the
     old approval. Run revoke/prune **while the lane exists**, then remove and
     recreate it; a lane removed before cleanup is the documented residual
     limitation.
  6. `spec-status` reports `kind/linked/branch/common_root/worktree_top/
     project_root/main_project_root`, policy none/worktree, repo-key approval;
     main reports `linked=false`; a lane-only approval on main is
     `other_worktree`, not `orphan`.
  7. `spec-retire` refuses in linked without `--in-lane`, allows with, refuses
     `--in-lane` in main; submodule `.git` file does **not** require
     `--in-lane`; submodule inside a linked worktree is not misclassified;
     a subproject lane archives under `<project_root>/.slim/spec/archive/`,
     not the lane worktree top.
  8. Worktrees skill text/policy checks (source-level; no git mutation):
     migration precondition, configured path/branch, merge-time `docs-lint`,
     flat-evidence residual collision.
  9. `spec-new` adds `.slim/worktrees/` **and** `.slim/worktrees.json` exactly
     once under `--force`, preserving a custom `.gitignore`.
  10. TS: both stores, relative/absolute record, exact digest, repo-key wins,
      legacy fallback, no git → root fallback, cached identity, submodule
      inside lane.
  11. Linked worktree **without** `.slim/spec`: TS `findRoot` returns the lane;
      a code write is blocked `no-approval`; `.slim/spec/**` remains writable.
      A submodule `.git` file does not get this treatment. Python CLI
      `find_root` remains spec-directory-based (no false INTAKE root).
  12. Lane policy: absent defaults to none; legacy `branch` alias warns;
      invalid mode/path/branch does not break retention/freshness or unrelated
      approval/retire.
  13. Cross-lane same-id evidence: merge conflict is documented; `docs-lint` on
      merged main flags it; resolution is rename + re-run, not delete proof.
- **Численный свип:** none; this is a semantics/integration contract.
- **Владелец тяжёлого прогона:** один; DoD — обычный pytest/node, без GPU.

## Раздел 5. Definition of Done

- [ ] `repo_key` (common dir + project subpath), `approval_dirs`,
      `is_linked_worktree`, `git_worktrees`; plugin fail-closed `findRoot`
      (Python `find_root` stays spec-directory-based); non-git fallback.
- [ ] New approvals write repo-key, root-relative, content-addressed; normal
      approval never deletes another digest/legacy record; legacy readable;
      migration copy-only preserving fields (`--prune-legacy` optional);
      revoke all project-root legacy stores from any cwd; pre-contract lane
      migration/prune tested.
- [ ] Plugin scans both stores with cached identity, scrubbed git env, no
      permanent null cache; TS tests.
- [ ] `spec-status` lane fields + `other_worktree` bucket + lazy lane policy;
      `spec-retire` uses `is_linked_worktree`; `--in-lane` works and is refused
      in main; submodule-inside-lane false positive gone.
- [ ] `lane_policy` lazy, `none` default, legacy `branch` alias; worktrees
      skill consumes configured path/branch, migration precondition, merge-time
      docs-lint; one-contract-per-lane wording.
- [ ] `spec-new` adds both `.slim/worktrees/` and `.slim/worktrees.json`
      idempotently.
- [ ] `DEBT.md` records namespaced evidence, cross-lane id collision, lane
      path/preflight follow-ups.
- [ ] Tests: all scenarios above; existing suites green.
- [ ] README/AGENTS/orchestrator/CHANGELOG updated; VERSION 0.7.0; MANIFEST
      rebuilt.
- [ ] `docs-lint`/`spec-preflight` for this spec rc=0.

```dod
{
  "checks": [
    {"id": "worktree-lanes-p0-pytest", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 -m pytest config/bin/tests -q"},
    {"id": "worktree-lanes-p0-ts", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "worktree-lanes-p0-build", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/kit.py build --check"},
    {"id": "worktree-lanes-p0-docs-lint", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/docs-lint --spec worktree-lanes-p0"},
    {"id": "worktree-lanes-p0-preflight", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/spec-preflight --spec worktree-lanes-p0"},
    {"id": "worktree-lanes-p0-paths", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/check_portability.py paths"}
  ]
}
```

## Раздел 6. Автономные фазы

1. **core identity/store** — `spec_scope` (`git_common_dir`, `repo_key`,
   `approval_dirs`, `is_linked_worktree`), approval read/write/migrate/revoke;
   tests. Владелец: python-expert.
2. **plugin parity** — `spec-gate.ts` repo key/cached scan, TS tests.
   Владелец: fixer.
3. **CLI/lane** — `spec-status` fields/policy, `spec-retire` detection,
   `spec-approve --migrate-approvals`, `spec-revoke`; tests. Владелец:
   python-expert.
4. **skill/docs/tests** — worktrees skill, `spec-new` ignore, policy template,
   README/AGENTS/CHANGELOG/VERSION/MANIFEST; DoD. Владелец: docs-writer/fixer.
5. **review** — @council/@oracle final; DoD at clean HEAD; commit evidence;
   retire on main.
