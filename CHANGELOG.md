# Changelog

Все заметные изменения этого проекта документируются здесь.

Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/);
версионирование — [Semantic Versioning](https://semver.org/lang/ru/).

## [0.9.1] — 2026-12-02

Hotfix: native non-file tools on OpenCode 2.4.3.

### Fixed
- `shell` and `opencode_session_move` are explicit non-file tools; an unknown
  writer without parseable paths still fails closed.
- `opencode_session_move` is no longer blocked, so a manual session move can
  serve as the sanctioned way to change the writable root.
- OpenCode 2.4.3 renamed the native shell tool from `bash` to `shell`; both
  names are accepted, `bash` remains the documented bypass.

### Verification
- 918 pytest and 56 TS tests green on `autonomy/0.10`;
  `python3 config/tools/gov/kit.py build --check` clean; `docs-lint` rc=0.
- Live compatibility: OpenCode **2.4.3** with OMOS **3.0.6** (2026-12-02);
  upstream OMOS alignment remains 3.0.8.
- Live reconcile to managed plugin and `install.sh --verify` are release steps,
  not claimed before the human approval/DoD run.

## [0.9.0] — 2026-12-01

Autonomy hardening: gate semantics, target layout, custom-agent quality, and a
portable scaffold.

### Added
- `--layout user|project`: project installs require `<repo>/.opencode` and place
  `AGENTS.md` at `<repo>/AGENTS.md`; `--init-agents` is opt-in and never
  overwrites.
- Interactive-TTY guard for mutating `spec-approve` modes; `--list` remains
  read-only without a TTY.
- Checker enforcement for wildcard human-CLI grants, pack `target`/`include`,
  custom example permissions/skills/routing, and skill frontmatter.
- Role-specific custom appends and a merge-ready `custom-agents.example.json`
  with skills, permissions, and `inheritModelFrom`.
- Regression coverage for unknown writers, memory graph tools, `**` grammar,
  canonical `.slim` zones, deep roots, gate-control, patch moves, target layout,
  scaffold defaults, and non-interactive approval.

### Changed
- Unknown tools without parseable file targets now fail closed; `bash`,
  Code Mode, and memory graph tools are explicit non-file exemptions.
- `.slim/spec/**` and `.slim/drafts/**` exemptions follow the canonical path;
  a symlink cannot inherit the writable zone.
- `opencode.json` and `AGENTS.md` are gate-control paths.
- `spec-new` defaults to the current directory; generated README/approval text
  no longer contains author paths.
- `spec-template` is project-neutral: generic DoD placeholders, optional ADR,
  optional custom specialists, current approval filename.
- Local skills no longer claim host-specific tool versions, kernels, or package
  sets; `ml-experiment` seeds the generator it actually uses.
- `--strict` no longer reports installed-but-unselected packs as extras;
  repeated `--select` values are combined for dependency warnings.

### Verification
- 918 pytest, 56 TS, `check_portability agents/skills/config/paths/install`
  clean, fresh user/project installs verified.

## [0.8.3] — 2026-12-01

External-OMOS alignment: the kit is now a thin integration layer over
`oh-my-opencode-slim` 3.0.8, not a partial vendor.

### Added
- `agents-custom` optional pack for `docs-writer`, `cpp-expert`,
  `python-expert`, `math-verifier`, `ml-expert`.
- `templates/custom-agents.example.json` using
  `inheritModelFrom: "orchestrator"`; custom appends are inert without it.
- `skills-local` optional pack for project-brief, science, and C++ skills.
- `check_portability.py skills` and expanded `test_kit_agents_pack.py`.
- Installer warnings for `agents` without `skills`, custom appends without a
  custom config, and a missing `AGENTS.md`; opt-in `--init-agents`.

### Changed
- Default `agents` is now exactly the five built-in appends:
  orchestrator, explorer, oracle, fixer, council.
- `orchestrator_append.md` no longer promises an unconfigured `@docs-writer`.
- Local skills use the project Python env/kernel instead of `~/ml_base` and
  `uv-ml-base`; `librarian` references use `explorer`.
- `spec-gate` skill resolves `bin/spec-approve` from the config root, not the
  live absolute path.

### Removed
- Vendored copies of OMOS bundled skills: `clonedeps`, `codemap`, `deepwork`,
  `oh-my-opencode-slim`, `reflect`, `simplify`, `verification-planning`,
  `worktrees`; they shadowed current upstream registrations.

## [0.8.2] — 2026-11-30

Agents-pack release: the optional `agents` pack is now explicit, portable, and
safe to install by default.

### Added
- Explicit `agents` include list in `kit.json`; `librarian_append.md` retired,
  `docs-writer_append.md` added.
- Compact `orchestrator_append.md` (communication kernel, spec-gate pointer,
  LaTeX, compute fence, honesty) instead of the 27 KB legacy prompt.
- `communication`, `synthesis`, `handoff`, `spec-gate` skills and
  `project-brief` from the live config.
- `templates/AGENTS.snippet.md`; `agents` README with version, dependency, and
  project-owned policy.
- `check_portability.py agents` and `test_kit_agents_pack.py` (explicit include,
  required/forbidden roles, prompt budget, no machine tokens).

### Changed
- Legacy `AGENTS.md` and JSON snapshots are marked legacy; JSON snapshots moved
  to `examples/legacy/` and are no longer shipped as defaults.
- `check_portability.py config` validates the legacy examples when present and
  reports `not applicable` in an installed tree.

### Deferred
- `noesis`/`invar`/`marp` as optional packs; `noesis-curator` is not in the
  default agents pack.
- Docs lifecycle consumer/CI and `release-1.0-p0` remain separate contracts.

## [0.8.1] — 2026-11-30

### Fixed
- `docs-lint` path boundaries: `ADR_REF_RE`/`DOCS_REF_RE` no longer match a
  `docs/...` substring inside `agent-docs/...` or `project-docs/adr/...`;
  regression test added.

### Docs
- `DEBT.md` records the human hand-off for the kit’s own pre-0.8.0 `docs/**`
  text; `docs/**` remains GOV-2.

## [0.8.0] — 2026-11-30

Docs-lifecycle release: documentation is optional until a project opts in, the
contract lint no longer requires a Diátaxis tree, and a new read-only
`docs-fresh` checks page metadata against pinned spec bytes. Gate, freshness,
approval and supply/worktree schemas are unchanged.

### Added
- **Lazy docs policy:** `ARCH.md` `kit-policy.docs` via `docs_policy`:
  `profile: none|draft|release`, `roots: ["docs"]` default; `docs/**` stays the
  only GOV-2 human-only zone, `documentation/**` is explicit opt-in and
  non-GOV2; invalid policy is `profile: invalid` (loose) or `PolicyError`
  (the internal strict reader used by `docs-fresh`, which exits 2).
- **`docs-fresh`:** read-only `doc-meta` checker; leading metadata fence only;
  `stable` pages pin `sources` (spec slug + 64-hex `spec_sha256`) to current
  active/archive bytes; `draft`/`deprecated` are not hash-checked; unversioned
  WARNING under `none|draft` and ERROR under `release`; `doc-draft` warnings;
  `release-root`/`release-stable` errors; JSON/quiet/exit 0/1/2; no writes.
- **`docs-lint` contract-only mode:** no required Diátaxis directories or empty
  quadrant warnings; missing concrete ADR reference is WARNING; a referenced
  missing ADR or file-like `docs/...` path is ERROR; placeholders/planned paths
  are ignored; the docs policy is not read.
- **`spec-new` docs-free default:** no `docs/**`; `--docs` explicitly scaffolds a
  new project's docs index, ADR template + concrete ADR, and four Diátaxis
  READMEs with a leading `doc-meta {"status":"draft"}` before the heading.
- **Docs timing/policy:** `ARCH.md` docs table updated; `docs/**` remains
  human-only, `documentation/**` non-GOV2; agents draft under `.slim/drafts`,
  humans write stable docs after release; ADRs are decision records.

### Changed
- `docs-lint` no longer requires docs directories and reports ADR absence as a
  warning; `spec-new` no longer emits docs by default.
- `docs/**` remains tool-immutable; only the explicit new-project `spec-new
  --docs` scaffold writes it (never an existing tree).
- `VERSION`/README/AGENTS/orchestrator/CHANGELOG are `0.8.0`; the manifest is
  expected to be rebuilt after the shipped docs-fresh addition.

### Deferred
- **`docs-fresh` consumer** — not wired into the gate, CI, or a mandatory DoD;
  projects with `docs.profile=release` are its first manual consumers.
- **ADR rendering/content** — `docs-lint` checks referenced-file existence only;
  ADR body/template rendering is not checked.
- **Stable docs are human-authored** — no generation from a spec; `stable` means
  pinned bytes, not DONE certification.
- **`docs-lint` policy blindness** — it never reads `docs_policy`; release
  expectations stay in `docs-fresh`.
- Existing lane/supply debt (namespaced evidence, cross-lane id merge,
  removed-lane legacy, file↔dir, lockfile, Napalm, `--empty-trash`, concurrency,
  case-insensitive paths) remains in `DEBT.md`.

## [0.7.0] — 2026-11-30

Worktree-lanes release: approvals become repository-scoped and content-addressed,
main and linked worktrees share one project store, and lane identity is visible to
status/retire. Freshness (0.5.0) and managed-supply schema (0.6.0) are unchanged.

### Added
- **Repo-scoped approvals:** `<approvals>/<repo_key>/`, with
  $\operatorname{repoKey}(r) = \operatorname{SHA256}\bigl(\operatorname{realpath}(\operatorname{gitCommonDir}(r)) \;\|\; \texttt{0x00} \;\|\; \operatorname{rel}(r,\operatorname{gitTopLevel}(r))\bigr)[:16]$
  (`.` → `""`, `root_hash` fallback).
  Main and every lane of the same project share it; gated subprojects and clones
  do not.
- **Portable, content-addressed records:** new records write root-relative
  `spec` and `<sha256(rel_spec)[:16]>-<sha256(bytes)[:16]>-<slug>.json`; legacy
  root-key records stay readable (repo-key wins). A normal approval deletes only
  the same spec+digest in the repo-key store — other versions and legacy records
  remain.
- **Migration:** human-only `spec-approve --migrate-approvals` copies the
  current project root's legacy records into repo-key, preserving `approved_at`
  and additive fields; idempotent and readback-verified; `--prune-legacy`
  removes only the migrated source. Stale legacy records are kept, not migrated.
- **Revoke:** `spec-revoke` matches project-relative across the repo-key store
  and every reachable legacy store, cleans empty legacy directories, and warns
  about multiple stores/linked worktrees.
- **`spec-status` lane fields:** `worktree.kind/linked/branch/common_root/
  worktree_top/project_root/main_project_root`, `store=repo|legacy|both|none`,
  `orphans.other_worktree`, `lane`, `policy: lane=none|worktree|invalid` and
  `lane_error`; `--brief` prints lane/policy and `other-worktree=K`.
- **`spec-retire --in-lane`:** uses `is_linked_worktree` (common dir != git dir),
  not a `.git`-file heuristic; archive is
  `<project_root>/.slim/spec/archive/`; subproject lanes archive under their
  project path.
- **Plugin fail-closed lane root:** at a `.git` boundary `findRoot` returns a
  linked worktree even without `.slim/spec`, so code is blocked `no-approval`;
  a top-level `.slim/spec/**` stays writable (a subproject lane's zone is
  `<lane>/<rel>/.slim/spec/**`; if that nested dir is absent the lane is not
  tool-fixable — recreate it or use bash/human); submodules/
  `--separate-git-dir` keep the boundary.
- **Lane policy/skill:** lazy `ARCH.md` `lane.mode=none|worktree` (legacy
  `mode: branch` alias), `path`/`branch` validation, worktrees skill migration
  precondition, `git check-ignore`/`check-ref-format`, one contract per lane,
  merge-time `docs-lint`, migrate/prune before removal, no automatic Git mutation.
- **`spec-new`:** adds `.slim/worktrees/` and `.slim/worktrees.json` to the
  labeled ignore block (idempotent; custom `.gitignore` preserved).

### Changed
- Approval reads scan repo-key first and legacy root-key second; writes go to
  repo-key. `--list` reports `store=repo|legacy|both|none`; normal approval no
  longer removes a legacy store or another byte version.
- `spec-status` computes worktree identity/lane policy once per invocation;
  `orphans` gains `other_worktree`; `--brief` prints the lane identity and policy.
- `spec-retire` refuses a linked worktree without `--in-lane` (naming the main
  project root), refuses `--in-lane` in main before state, and treats
  submodules/`--separate-git-dir` as not linked.
- Worktrees skill uses configured `lane.path`/`lane.branch` (default
  `spec/{slug}`), not hardcoded `omos/<slug>`; migration and cleanup are explicit
  preconditions.
- `VERSION`/README/AGENTS/orchestrator/CHANGELOG are `0.7.0`; the manifest is
  expected to be rebuilt after the shipped changes.

### Deferred
- **Namespaced evidence** (`verify/<slug>/<id>.json`) — flat `verify/<id>.json`
  remains; one contract per lane and unique ids are the current policy.
- **Cross-lane same-id merge collision** — two lanes can introduce one DoD id
  before merge; `docs-lint` on merged main is mandatory, resolution is rename +
  re-run, never delete evidence.
- **Removed-lane legacy** — a lane removed before migrate/prune leaves an
  unreachable legacy store; cleanup must happen while the lane exists.
- **`spec-lane` CLI / automatic `git worktree add/remove/merge`** — deliberately
  not added; the worktrees skill + human confirmation own Git mutations.
- **Lane path/preflight follow-ups** and **optflow-seg install/precedence** —
  kit is not installed into `optflow-seg`; advisor rules stay authoritative.
- Supply debt from 0.6.0 (file↔dir, lockfile, Napalm adapter, `--empty-trash`,
  concurrency, case-insensitive paths) remains.

## [0.6.0] — 2026-11-30

Managed-supply release: schema v2 payload-only manifests, selection from the
installed manifest, strict installed-only `verify`, complete source builds,
receipt/completeness checks, and recoverable updates. Gate/freshness/evidence
are unchanged (freshness remains the 0.5.0 feature).

### Added
- **`kit.json`:** `name` identity; `core` includes `bin/**` (recursive);
  `executable` stays `bin/*`; `project_owned` covers `.slim/**`, `.gitignore`,
  `.github/**` (existing entries retained). Zero-match includes fail the build.
- **Manifest schema v2:** source/installed payload-only (`kit`, `files`,
  `symlinks`); installed adds `target.path`, `installed_at`, `selection`,
  `local_overrides`, `source_manifest_sha256`; no `source`/`layout`.
  `source_manifest_sha256` is the canonical receipt of the source payload.
- **Selection/adopt:** default selection from the installed manifest (core on a
  fresh target); `--select` is a one-shot filter (warning if it omits an
  installed pack); unknown installed pack error points to
  `adopt --select <known>`; adopt can detect packs from matching on-disk
  source paths/type/hash/mode (empty unrelated `skills/` is not evidence); no
  all-packs mode.
- **Recovery/identity:** `--manage` drops an override and re-classifies
  normally; `--replace` overwrites a conflict (and drops an override);
  `--backup` is the only backup switch; plan is printed before writes; `--json`
  apply is one `{plan,result}` object; state-dir must be a real directory;
  target/name identity is checked (adopt rebinds `target.path` only); file↔dir
  restructure is explicitly refused.
- **Completeness/receipt:** `check_portability.py install` runs the deployed
  `kit.py verify`, checks selected-set completeness (core+skills), compares the
  canonical receipt, and independently hashes one file plus the executable bit;
  without `install.sh` in the target it reports “not applicable”.
- **State self-ignore:** `.spec-gate-kit/.gitignore` = `*`, written before the
  installed manifest.

### Changed
- `kit.py verify` now accepts only an **installed** manifest: kind,
  `target.path`, payload and non-empty manifest-internal name; a source manifest
  is refused (exit 2). `plan`/`apply`/`adopt` additionally compare `kit.json`
  identity; `--manifest` is an assertion against a fresh build, not a second
  source.
- v1 **installed** manifests remain readable by plan/verify/adopt; a v1
  **source** manifest is validator-readable only and requires `kit.py build`
  before plan/apply; `build --check` on v1 source is not clean.
- `--select` never narrows `installed.selection`; a fresh default updates
  optional packs.
- `install.sh` requires bash ≥ 4.4 (explicit guard); `--from-source` is removed;
  `--empty-trash` is not implemented (unknown option); help/layout/reminder text
  is current. `install.sh` is not shipped into targets.
- Plugin registration is project-owned: the installer prints a reminder and
  never edits the target `opencode.json`.
- `VERSION`/README/AGENTS/orchestrator/CHANGELOG are `0.6.0`; `MANIFEST.json` is
  schema v2 (58 entries at this snapshot; the count comes from `kit.py build`).

### Deferred
- **File↔directory restructure** — explicit refusal in 0.6.0; migration design
  pending.
- **Lockfile policy** — installed manifest is local state, not a lockfile.
- **Napalm adapter** — external manifest/adapter needs its own ADR.
- **`--empty-trash`** — trash retains pruned files.
- **Concurrency / case-insensitive filesystems** — no lock and no case-folding
  policy.
- Worktree lanes, repo-scoped approvals, namespaced evidence and docs lifecycle
  remain separate contracts. See `DEBT.md`.

## [0.5.0] — 2026-11-30

Freshness-релиз: под default `hybrid` `DONE` больше не привязан к literal
`HEAD`, поэтому коммит `verify/**` и посторонние коммиты не старят
доказательство. Проект может объявить `scope` (live `optflow-seg`) или `head`
(legacy); проектное значение важнее kit default.

### Added
- **Политика свежести:** `ARCH.md` `kit-policy` `freshness.model` =
  `hybrid` (default), `scope`, `head`; отсутствие `freshness`/`model` —
  `hybrid`; неизвестное значение/тип — `PolicyError` (clean error в
  `spec-status`/`spec-retire`/`spec-approve --all`, warning в
  `spec-preflight`), не тихий default. Проектное значение важнее kit default.
- **Hybrid ancestry:** evidence снято на `X`; `X` — предок `HEAD`;
  `tree_dirty=false` и `scope_dirty=false` на момент evidence;
  `scope_digest_algo="v2"`; текущий `scope_sha256` равен записанному; текущий
  scope чист. Формула — в README/AGENTS/spec §3.3.
- **Evidence v3:** добавлены `scope_digest_algo: "v2"` и `scope_dirty`; v2
  остаётся читаемым (под `hybrid` без algo — stale; под `scope` — digest, если
  есть, иначе HEAD; под `head` — legacy).
- **Scope digest/dirty v2:** `scope_digest` исключает governance-зоны
  `.slim/spec/**`, `.slim/drafts/**`, `verify/**` (даже при `scope=None` или
  `allow: ["**"]`); `scope_dirty` читает tracked+untracked non-ignored изменения
  в scope, проверяет оба пути rename/delete, игнорирует ignored/governance и
  возвращает `true` без git (fail-closed).
- **`spec-status`:** печатает `freshness.model` и по каждому чеку
  `scope_digest_algo`, attested `scope_dirty` и `stale_reason`; invalid policy —
  clean error (exit 1).
- **`optflow-seg` precedence:** kit не изменяет и не устанавливается в
  `optflow-seg`; его `documentation/agents/workflow.md`/`scope_sha256`
  остаются авторитетными. Если kit когда-либо поставят туда, проект обязан
  объявить `freshness.model: scope`; `hybrid` не перебивает проект.

### Changed
- `DONE` вычисляется по выбранной модели. Под `hybrid` коммит `verify/**` и
  коммиты вне scope больше не старят DONE; старят изменение tracked-файла в
  scope, untracked non-ignored файл в scope, грязный scope сейчас,
  `tree_dirty`/`scope_dirty` на момент evidence, rebase/force-push/squash,
  отсутствие/чужой `scope_digest_algo`, отсутствие git.
- `spec-retire --done` работает после коммита evidence под `hybrid`;
  `spec-approve --all` пропускает такой DONE (по policy, не по literal HEAD).
- `dod-run`/`wave-run` пишут evidence v3; member evidence `wave-run` несёт
  **свой** `scope_digest_algo`/`scope_dirty`, снятый на plan-time.
- `VERSION`/README/AGENTS/orchestrator/CHANGELOG — `0.5.0`; `config/templates/ARCH.md`
  документирует `freshness.model`.

### Deferred
- **Worktree lanes, repo-scoped approvals, namespaced evidence**
  (`verify/<slug>/<id>.json`) — отдельные контракты.
- **Manifest fixes** (selection, verify kind, source completeness) —
  `managed-supply-fix-p0`.
- **Human-owned ADR в `docs/**`** не создавался; решение зафиксировано в
  `.slim/spec/notes/freshness-hybrid-decision-2026-11-30.md`. `docs-fresh`
  отложен.
- `scope` — project-policy override с известным риском research M4/H2, **не**
  заявление о safety-equivalence глобальному cert.

## [0.4.1] — 2026-11-29

Fix-release целостности гейта: approval больше не «переодобряется» молча,
tool-запись не подделывает якоря гейта, symlink не обходит `docs/**`, а `dod-run`
не исполняет неодобренную спеку.

### Added
- **Approval truthfulness:** `spec-approve --record-missing`; режимы `recorded`
  (одиночная цель; `approved_at` = момент записи, текстовая дата — только
  `claimed_stamp` для audit) и `needs-record` (bulk, exit 3); `--restamp` печатает
  diff и пишет аддитивные поля записи `claimed_stamp`, `previous_sha256`,
  `scope_allow`, `scope_deny`, `dod_ids`, `retention`.
- **Trust anchors:** tool-запись в `~/.config/opencode/{plugins,bin,command}/**`,
  `approvals/**`, `audit/**` блокируется как `trust-anchor`, в literal и
  canonical написании symlinked-корня; чтение тех же путей разрешено. `bash`
  остаётся честным обходом.
- **Gate-control:** `<root>/.slim/GATE-OFF` и `<root>/ARCH.md` hardcoded и
  human-only для любого writer, независимо от `scope`; созданный человеком
  `GATE-OFF` по-прежнему открывает проект.
- **Logical + canonical path:** `path-escape` для symlink наружу, в том числе для
  raw `..` после symlink (резолвится от target ссылки); `docs/**` проверяется по
  обоим видам; `docs -> documentation` и dangling symlink fail-closed.
- **DoD id safety:** один strict-парсер (`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`);
  unsafe/duplicate id отвергаются в `spec-approve`, `dod-run`, `spec-preflight`,
  а `spec-status` даёт `INVALID` (exit 1); evidence читается только из
  `verify/<id>.json`.
- **`dod-run` approval gate:** без валидного approval для текущих байтов — exit 2,
  ничего не исполняется, evidence не пишется; store фиксирован
  (`spec_scope.APPROVALS_DIR`, без `--approvals-dir`/env), digest перепроверяется
  перед первым чеком (TOCTOU guard).
- **`wave-run` evidence fan-out:** `--execute` гоняет representative через sibling
  `dod-run` (sibling предпочтительнее `$PATH`), затем сам пишет evidence остальным
  членам: только same-spec/same-`spec_sha256` перезаписывается,
  foreign/unparseable evidence остаётся byte-identical, `spec`/`executed_spec`
  root-relative, duplicate id — отказ группы, draft/unapproved исключены, exit 1
  на refused/not-green группе; store фиксирован.
- **`spec-status`:** `--approvals-dir` + `OPENCODE_APPROVALS_DIR` (reader/approval
  CLI; `dod-run`/`wave-run` их игнорируют); `--brief` печатает
  `orphans: evidence=N approval=M retired=R`; `retired` отделён от `orphan`;
  индекс/`undeclared`/`archive/**` дают `state: null`.
- **`spec-retire`:** печатает `deny`-set, который перестаёт действовать; `--done`
  и `--force` взаимоисключающие; `INVALID` не ретирится даже с `--force`.
- **Conflict-check:** warning `conflict-check-unavailable` без git; conservative
  `pattern-shadow` для untracked/новых путей (`--strict` — отказ на no-git).
- **Write durability:** `atomic_write` с `flush`/`fsync`/directory-`fsync`;
  `spec-approve` восстанавливает исходные байты спеки при сбое записи.

### Changed
- `spec-approve`: `unchanged` — только валидная запись с совпадающим
  `spec_sha256` (ничего не пишется, `approved_at` не обновляется); правка
  одобренной спеки требует `--restamp`; text-approved без записи не одобряется
  bulk-режимом автоматически, а `recorded` ставит `approved_at` = now и хранит
  текстовый штамп только как `claimed_stamp` (audit; aging не двигает).
  `--all`/`--changed` пропускают DONE, индексы, `undeclared` и `needs-record`.
- Больше одного `scope`/`dod`-фенса — отказ `spec-approve` (first-wins читателя
  не должен расходиться с проверенным блоком).
- `spec-status`/`contract_state` используют один renderer; битый/unsafe/duplicate
  `dod` — явный `INVALID` (exit 1), а не APPROVED/DONE; project-level флаги не
  зеркалятся в каждый контракт.
- `.slim/drafts/**` исключён из `tree_dirty` (симметрично `.slim/spec/**` и
  `verify/**`), поэтому черновик не мешает `DONE`.

### Fixed
- README/AGENTS/orchestrator: версия `0.4.1`, `MANIFEST.json` — 58 файлов,
  имя approval-записи `<16hex>-<slug>.json`, `--aging-days` вместо `--aging N`,
  актуальные состояния портфеля — через `spec-status`/`ROADMAP.md`, а не
  захардкоженный список.
- Docs: убраны ложные формулировки «`wave-run` только делегирует `dod-run`» и
  «общий store resolver с `dod-run`»; `dod-run`/`wave-run` документированы как
  fixed-store, LOC-числа удалены (см. `wc -l`).
- Убрана двусмысленность `spec-retire`: агент — только `--done`;
  `--force`/`Retention: standing` — человеку.
- `AGENTS.md`: `--all` больше не описан как «одобряет все контракты» — он
  пропускает DONE/индексы/`undeclared`/`needs-record`.

### Deferred
- **Freshness / `scope_sha256`:** freshness-проверка не реализована (поле в
  evidence — только дайджест покрытых файлов); global cert / scope cert / hybrid —
  отдельное решение с ADR. Формула `DONE` не менялась.
- **Worktree lanes, repo-scoped approvals, namespaced evidence** —
  отдельные контракты; 0.4.1 их не меняет.
- **Manifest fixes** (selection, verify kind, source drift) —
  `managed-supply-fix-p0`.
- HMAC-подпись одобрений, wave-дедуп, `docs-fresh` — вне среза.

## [0.4.0] — 2026-11-29

### Added
- `bin/spec-retire`: терминальный переход `DONE → archive/**` без удаления;
  агент вправе `--done` для DONE/non-standing, `--force`/standing — только человек.
- `spec-status --brief/--aging`: retire-candidate, stale-approval, old-draft,
  orphan-evidence, orphan-approval, shared-writer, standing; JSON.
- `.slim/drafts/**` — always-writable, не нормативная agent-зона; `docs/**`
  остаётся закрытым.
- `ARCH.md` `kit-policy` (`retention.default`) и `Retention` в шапке спеки.
- `config/command/spec-retire.md` — human-only TUI-команда.

### Changed
- `spec-approve`/`spec-preflight`: deny-shadow и dod-history против **валидных**
  approvals; allow/allow — warning. `--all` пропускает DONE и при hard-конфликте
  не одобряет ничего.
- Шаблон спеки: `deny` — только защитные зоны; non-goals не перечисляются в deny.
- `spec-new` создаёт `.slim/drafts/` и gitignore-строку.

### Not in this release
- `freshness-p0` (`scope_sha256`), `worktree-lanes-p0`, `docs-lifecycle-p0`.

## [0.3.0] — 2026-11-29

### Added
- Managed supply: `kit.json`, source/installed `MANIFEST.json`, и CLI
  `build / plan / apply / verify / adopt` (`config/tools/gov/kit.py`,
  `config/tools/gov/kit_manifest.py`).
- `config/templates/ARCH.md` — project-owned policy template; установщик его не
  создаёт и не перезаписывает.

### Changed
- `install.sh` по умолчанию **только показывает план**; запись — `--apply`.
  Конфликты не затираются: `--replace PATH` / `--keep-local PATH`.
- `check_portability.py install` проверяет новый managed-манифест, а не старый
  `config/`-снимок.

### Not in this release
- Lifecycle (`spec-retire`, `--brief/--aging`), docs lifecycle и worktree lanes —
  отдельные контракты после `managed-supply-p0`.
- Физический перенос `config/` в `core/packs` отложен; текущая раскладка
  описывается логическими packs в `kit.json`.

## [0.2.0] — 2026-10-03

### Added
- Tamper-evident audit chain (`prev_hash` / `entry_hash` / `pid` / `seq` / `plugin`)
  в `config/plugins/spec-gate.ts`, boot-canary (в т.ч. под `OPENCODE_SPEC_GATE=off`),
  read-only `config/bin/audit-verify`, кросс-языковые векторы
  `config/tools/gov/audit_vectors.json` (`audit-chain-p0`).

### Changed
- `verify/*.json`: поле `spec` теперь root-relative + dual-accept чтение;
  `check_portability.py paths` сканирует `spec`-поле `verify/**/*.json`
  (active → hard-fail, archived → note) (`portable-evidence-paths-p0`).

### Docs
- Граница тампер-эвиденс и релизная политика; доктрина m8 «одобрения host-local».

## [0.1.0] — 2026-10-02

Первый «portable» срез кита в рамках контракта `p0-portability-sprint`
(строки дерева — на ревизии `f984997`, working tree).

### Added
- `config/tools/gov/check_portability.py` — исполняемый чекер портируемости с тремя
  режимами (`paths`, `config`, `install`), только stdlib; `config/tools/gov/scope_vectors.json`
  как вектор-кейсы glob-семантики `scope`.
- Поведенческие тесты `config/bin/tests/**` на `spec-status` (все переходы + stale),
  `spec-new`, `gate-off`/`gate-on`, `wave-run --execute` на реальном `dod-run`.
- `VERSION` (`0.1.0`), `CHANGELOG.md`, `install.sh --target DIR`, `.github/workflows/ci.yml`.
- `examples/` — сквозной пример `examples/minimal/` (валидные `scope` и `dod` со
  slug-префиксными `id`).

### Changed
- **F1 / D1 — изоляция:** тесты CLI и TS-харнесс резолвят пути от собственного файла;
  ни один файл под `config/**` больше не содержит абсолютный домашний путь автора
  (исключение — human-owned `config/command/spec-approve.md:9`, зона `deny`).
- **F2 / D3 — харденинг отгружаемого снапшота:** из `permission.external_directory`
  (`config/opencode.json`) убраны каталоги живой конфигурации OpenCode; `bash`-разрешения
  всех агентов (`config/oh-my-opencode-slim.json`) переведены из строковой формы в
  объектные карты без human-only CLI.
- **F3 / D4 — README** переписан по фактам дерева: актуальный инвентарь с LOC, реальный
  состав тестов, чек-лист подстановок `файл:line`, маркер `SYNCED`.
- **F12 / D6 — шаблон:** `config/templates/spec-template.md` — `scope.allow` с
  `<task_slug>`, `dod.id` со slug-префиксом (защита от коллизий в плоском
  `verify/<id>.json`).
- **F19 / D7 — дерево:** удалён `.pytest_cache/`.

### Removed
- `.pytest_cache/` и пик-кэши из рабочего дерева (артефакты, не исходники).

### Not in this release
- **F8:** политика `verify/**` (tracked vs untracked) — решение человека.
- **P1:** HMAC-подпись одобрений, namespaced `verify/<slug>/<id>.json`, wave-дедуп, `oc-usage`.
- Tamper-evident аудит-журнал (`prev_hash`-цепочка).
