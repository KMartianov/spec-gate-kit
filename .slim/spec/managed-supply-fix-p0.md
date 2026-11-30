# Managed Supply Fix 0 — truthful updates, complete manifest, recoverable installs

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T01:35:04.476559+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка репозитория `spec-gate-kit` (без отдельного worktree)
- **Task slug:** `managed-supply-fix-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

Аудит `2026-11-29` (MS-01…MS-17) нашёл в managed supply дефекты доверия:

1. **Optional packs не обновляются по умолчанию.** Selection вычисляется до
   загрузки installed-манифеста; `install.sh --apply` без `--select` после
   `--select core,skills` оставляет skills старыми, а `verify` говорит `clean`.
2. **`verify` принимает source-манифест.** `verify --manifest MANIFEST.json` на
   дереве без installed-манифеста даёт `clean`, хотя `apply` — conflict.
3. **Полнота source-манифеста не проверяется.** Include с 0 совпадений не
   ошибка; `bin/*` не рекурсивен; `source_drift` односторонний; `apply` не
   сверяется со свежим build. Опечатка include + `--prune` уводит файлы в trash;
   новый файл после build не поставляется.
4. **Восстановление/identity:** `--keep-local` — односторонняя дверь; `apply`
   печатает план после записи; state-dir-каталог/симлинк не ловится;
   `target.path`/`kit.name` не проверяются; `adopt` теряет или добавляет packs;
   `--from-source` мёртв; `project_owned` не покрывает `.slim/**`.
5. **`check_portability install`** описывает старый артефакт и дублирует hashes.
6. **bash < 4.4:** пустой `EXTRA=()` под `set -u` ломает invocation.

### 1.2 Цели

- **Selection:** default selection = `installed.selection` (иначе `core`);
  `--select` — **one-shot filter**, не persistent narrowing; `installed.selection`
  остаётся union managed packs; warning, если filter исключает installed pack;
  неизвестный installed pack — explicit error с командой восстановления.
- **Verify:** `verify` = target ↔ **installed manifest**: `kind=installed`,
  `target.path`, payload, manifest-internal non-empty name. `verify` **не**
  проверяет receipt/`kit.name`/source. `plan`/`apply`/`adopt` дополнительно
  сверяют identity с `kit.json` (name, target.path); receipt проверяет
  `check_portability install` (и `plan` только при явном `--source-root`).
- **Manifest schema v2:** source/installed payload-only; v1 legacy читается;
  writers v2; `build --check` v2; migration fixture 0.5.0. `kit.json` остаётся
  schema 1 — это отдельная `MANIFEST_SCHEMA_VERSION=2`.
- **Completeness:** build fail на include с 0 совпадений; `bin/**`; apply/plan
  требуют fresh-build equality; `--manifest` — assertion, не второй source;
  `source_drift` bidirectional.
- **Receipt:** installed manifest получает `source_manifest_sha256`
  (канонический digest source payload); `check_portability install`
  сравнивает receipt **и** subset completeness.
- **Recovery:** `--manage` drops override, затем normal re-classification;
  `--replace` overwrites (+backup only with `--backup`); state-dir lstat;
  target.path mismatch — exit 2, `adopt` rebind; kit.name mismatch — hard error;
  plan печатается до записи; `--json` — один объект `{plan,result}`.
- **Adopt:** selection = installed.selection, если читается; иначе packs,
  **доказанные на диске** (см. §3.3/§3.5); не добавлять optional packs на
  core-only tree; unknown installed pack — explicit `--select <known>` +
  `local_overrides` для его файлов; broken manifest — explicit.
- **Project-owned:** `.slim/**`, `.gitignore`, `.github/**`; `.spec-gate-kit/**`
  защищён safety-проверкой.
- **Bash:** floor **4.4**, явный guard; safe `EXTRA[@]`; 3.2 не заявляется.
- **File→dir:** explicit error (MS-05 defer), тест.
- **Version:** `0.6.0` (schema v2 + CLI); README/AGENTS/orchestrator/CHANGELOG.
- **Tests:** existing updated + migration/update/verify/adopt/recovery.

### 1.3 Non-goals

- **Не менять gate/freshness/evidence** (`spec_scope.py`, `spec-gate.ts`,
  `dod-run`, `spec-status`, `spec-retire`, `spec-approve`).
- **Не делать worktree lanes**, namespaced evidence, docs lifecycle.
- **Не переносить install в Napalm-манифест**; adapter/ADR — отдельно.
- **Не решать lockfile-policy**; installed manifest — local state.
- **Не поддерживать file→dir restructure**; только explicit refusal.
- **Не реализовывать `--empty-trash`** (в 0.6.0 unknown; defer), concurrency
  lock, case-insensitive policy, absolute-symlink warnings.
- **Не менять глобальный `deny`.** `.slim/**` здесь — supply-side
  `project_owned`, не gate-control плагина; A12 остаётся отдельным контрактом.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** три P1 truthfulness-дефекта (partial update, verify kind,
  incomplete manifest) плюс recovery/identity. Schema v2/CLI => 0.6.0.
- **Принятое решение:** schema v2 payload-only + receipt; selection из installed
  (one-shot filter); strict verify kind/target; fresh-build equality;
  recovery/identity; project-owned `.slim/**`; bash 4.4; check_portability
  verify+completeness.
  - Базовый ADR: `docs/adr/0004-dod-evidence-artifacts.md` (payload evidence);
    ADR-0003 (derived state) — no second truth.
- **Отвергнутые альтернативы:**
  - Keep `source.commit/dirty` — structurally false; remove.
  - Keep `--from-source` no-op — dead; remove.
  - Adopt all packs — installs optional packs on core-only; evidence-based.
  - Persistent `--select` narrowing — hides stale packs; one-shot.
  - Napalm adapter now — external ADR; defer.
- **Последствия:**
  - Positive: update optional packs; verify cannot accept source; typo/new file
    fail loud; override reversible; target/identity checked.
  - Negative: v1 installed legacy; `--select` one-shot; target move requires
    adopt; file→dir unsupported; bash 4.4 floor.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `kit.json` — exact diff, not replacement

Текущая структура per-pack `include`/`exclude` **сохраняется**. Изменения:

```diff
 {
   "schema_version": 1,
+  "name": "spec-gate-kit",
   "packs": {
-    "core":   {"source": "config", "target": ".", "include": ["bin/*", ...]}
+    "core":   {"source": "config", "target": ".", "include": ["bin/**", ...]}
     ...
   },
-  "executable": ["bin/*"],
+  "executable": ["bin/*"],
   "project_owned": [
     ...
-    ".slim/spec/**", ".slim/drafts/**",
+    ".slim/**",
+    ".gitignore", ".github/**",
     ...
   ]
 }
```

- `name` — single source of identity; `kit_manifest` derives the name from it;
  no second constant.
- Core `include` keeps its list; only `bin/*` → `bin/**`.
- `executable` remains `["bin/*"]`: nested `bin/lib/**` are libraries 0644;
  test mode.
- `project_owned`: **existing entries retained**; `.slim/spec/**`/`.slim/drafts/**`
  replaced by `.slim/**`; add `.gitignore`, `.github/**`. `.spec-gate-kit/**` is
  not added (safety rejects it).
- Include zero-match after excludes → `KitError` naming pattern.

### 3.2 Manifest schema v2

Source payload:

```json
{
  "schema_version": 2,
  "kind": "source",
  "kit": {"name": "spec-gate-kit", "version": "0.6.0"},
  "files": {
    "bin/spec-status": {
      "sha256": "<64-hex>", "type": "file", "mode": "0755",
      "pack": "core", "source": "config/bin/spec-status"
    }
  },
  "symlinks": {}
}
```

Installed adds `target.path`, `installed_at`, `selection`, `local_overrides`,
`source_manifest_sha256`; no `source`/`layout`.

- `kit.json.schema_version` stays **1**; manifests use
  `MANIFEST_SCHEMA_VERSION=2`; do not reuse one constant.
- `schema_version=2` for new writes. v1 read: `source`/`target.layout` optional
  and ignored. **v1 installed** loads in plan/verify/adopt. **v1 source** is
  validator-readable only: `verify` rejects it; `plan`/`apply`/`--manifest`
  refuse with “run `kit.py build` to upgrade to v2”; `build --check` on v1
  source is not clean. v2 source with `source`/`layout` → fail.
- `source_manifest_sha256` is optional on v1 and required on v2 installed.
  Canonical receipt input = source payload `{schema_version, kind, kit, files,
  symlinks}` with sorted keys, no `manifest_note`/`installed_at`; digest =
  SHA-256 of canonical JSON (UTF-8, sorted keys, no trailing whitespace).
  `plan`/`apply` compare receipt only when a source root is supplied;
  `check_portability install` always compares; `verify` never does.
- `kit.name` identity: `plan`/`apply`/`adopt`/`check_portability` compare to
  `kit.json.name`; `verify` checks only non-empty string. Renamed kit is
  unsupported in 0.6.0 (hard error); `adopt` rebinds `target.path` only.
- `target.path` realpath; verify mismatch exit 2; apply refuses; adopt skips
  path check to rebind.
- `selection` = installed/managed union; `--select` does not persist.

### 3.3 `kit.py` semantics

| Command/flag | Semantics |
|---|---|
| `plan` | load installed **before** selection; default = installed.selection else `core`; explicit `--select` one-shot filter; warning if it omits installed packs; unknown installed pack → error with exact `adopt --select <known>` hint; prints plan; exit 1/0/2 |
| `apply` | print plan **before** writes; refuse blocked/conflict; fresh-build equality; manifest last; `--json` one object `{plan, result}`; receipt compare when source supplied |
| `verify` | target only; kind=installed; target.path; payload; manifest-internal non-empty name; `--manifest` installed only; source → exit 2 |
| `adopt` | selection = installed.selection if readable; else packs **evidence-detected** on disk (see §3.5); `--select` required if ambiguous; skips target.path rebind check; unknown installed pack requires explicit `--select <known>` and moves its files to local_overrides (no delete) |
| `--manage PATH` | drop override, then **normal classification** (restore/clean/upgrade/conflict-local); require owning pack in effective selection; error if not override; never records local hash |
| `--replace PATH` | conflict resolution; on override = drop+overwrite kit payload; backup only with `--backup` |
| `--from-source` | removed |
| `--empty-trash` | not implemented in 0.6.0 (unknown option; defer) |
| `--manifest FILE` | plan/apply/adopt: assertion against fresh build payload (`--source-root`), not standalone install; verify: installed manifest only |
| `--select` | one-shot filter only; does not narrow installed.selection |
| `--backup`/`--prune` | unchanged |

- `_load_installed`: lstat; missing = empty; non-regular (dir/symlink/dangling)
  = hard `KitError`; `_check_state_dir` in plan/verify/apply; state dir real
  directory, no symlink.
- `target.path` check after load; skip only under `adopt`.
- file→dir/dir→file: explicit error “restructuring unsupported in 0.6.0; remove
  the old file manually”; test.

### 3.4 Build/completeness/identity

- `build_source_manifest`: each include after excludes must match ≥1; else
  `KitError("include pattern matched no files: ...")`; `bin/**` recurses.
- `source_drift` removed; `manifest_differences(build_source_manifest,
  source_manifest)` both directions; plan/apply/`--manifest` use it.
- `build --check`: v2 payload; rejects source/layout; v1 source not clean.
- Completeness for installed I, fresh source S, selection σ:
  $$\operatorname{complete}(I,S,\sigma) \iff \{p\in files(S): pack(p)\in\sigma\}\setminus overrides\subseteq files(I)$$
  `verify` checks kind/target/payload only; `check_portability install` asserts
  completeness **and** receipt; `plan`/`apply` ensure fresh equality.
- Receipt canonicalization as §3.2; no claim that verify proves source.

### 3.5 Recovery/identity/state/adopt

- `.spec-gate-kit/.gitignore` = `*`, written before manifest.
- `--manage` normal re-classification; no local hash record; `--replace`
  override overwrite (+backup only `--backup`).
- Plan-before-write; `--json` one object; partial failure manifest last.
- Adopt detection: a pack is detected iff the readable installed manifest names
  it **or** at least one fresh-source path for that pack exists at target with
  matching type/sha256 (and mode for files); target prefixes from
  `kit.json.packs.<name>.target`; unrelated empty `skills/` is not detection;
  ambiguous → `--select`.
- Unknown installed pack: default plan errors with exact
  `adopt --select <known>`; adopt with that flag drops the unknown pack from
  selection, moves its target files to `local_overrides`, warns; no delete.
- `kit.name` mismatch hard error; adopt rebinds target.path only; renamed kit
  unsupported.
- `--empty-trash` deferred; trash stays; DEBT/TODO.

### 3.6 `check_portability.py install`

- Help/description actual layout: `plugins/`, `bin/`, `tools/gov/`,
  `command/`, `templates/`, `.spec-gate-kit/manifest.json`.
- After `install.sh --apply` in temp target **with `--select core,skills`**:
  - `python3 <target>/tools/gov/kit.py verify --target <target>` rc0;
  - load installed manifest and fresh source; assert completeness subset for
    selected packs (core+skills); negative test drops one entry → check fails;
  - compare `source_manifest_sha256` to fresh canonical source payload;
  - independently hash one known file + one executable bit; `.slim/` absent;
  - manifest schema 1/2 accepted; writer v2.
- `install.sh` is not shipped in targets; if target lacks it, `install` mode
  reports “not applicable”.
- Smoke `--verify`/`--adopt`/`--select core`; default plan writes nothing.

### 3.7 `install.sh`/bash/docs

- Floor bash 4.4: `BASH_VERSINFO` guard; safe `EXTRA[@]`; no 3.2 claim.
- Remove `--from-source`; `--empty-trash` not implemented; forward `--manage`;
  help updated.
- `--verify` installed kind; default plan.
- README delta: `bin/**`; default installed selection; one-shot `--select`;
  `--manage`; schema v2/receipt; 0.6.0; MANIFEST count from build, not guessed;
  plugin registration is project-owned (installer prints reminder, no
  `opencode.json` edit). CI runs `check_portability install` and
  `spec-preflight` for release-gate parity.

### 3.8 Invariants

$$
\begin{aligned}
\text{selectionDefault} &= \text{installed.selection} \lor \{\text{core}\}\\
\text{oneShot} &= \text{explicit --select does not change installed.selection}\\
\text{applyAllowed} &\iff payload(freshBuild)=payload(supplied)\land\neg blocked\\
\text{applyCommitted} &\iff applyAllowed\land allWritesOk\land manifestLast\\
\text{verifyClean} &\iff kind=installed\land target.path\land payload\land name\ne\varnothing\\
\text{receiptOk} &\iff source\_manifest\_sha256=digest(canonicalSourcePayload)\\
\text{complete} &\iff selectedSource\setminus overrides\subseteq installedFiles
\end{aligned}
$$

### 3.9 Ограждение `scope`

```scope
{
  "allow": [
    "kit.json",
    "MANIFEST.json",
    "install.sh",
    "config/tools/gov/kit.py",
    "config/tools/gov/kit_manifest.py",
    "config/tools/gov/check_portability.py",
    "config/bin/tests/test_kit_manifest.py",
    "config/bin/tests/test_kit_install.py",
    "config/bin/tests/test_kit_supply.py",
    "config/bin/tests/test_portable_paths.py",
    "README.md",
    "CHANGELOG.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "VERSION",
    "DEBT.md",
    ".github/workflows/ci.yml"
  ],
  "deny": [
    "docs/**",
    "config/command/spec-approve.md",
    "config/command/spec-retire.md",
    "**/approvals/**",
    "**/audit/**",
    ".slim/GATE-OFF",
    "ARCH.md",
    "**/*.db"
  ]
}
```

`docs/**`/command files — guardrails; `ARCH.md`/`GATE-OFF` — gate-control.
Fixtures and `bin/lib/helper.py` — **synthetic temp**, not shipped; no fixture
directory needed.

---

## Раздел 4. Evidence Path (план доказательства)

- **Стратегия:** temp targets; inline fixtures; legacy v1 fixture constructed in
  test; no new framework.
- **Кейсы:**
  1. default apply updates optional packs after `--select core,skills`;
  2. `--select core` one-shot warns and later default updates; stale installed
     pack gives exact `adopt --select <known>`; adopt heals and removes unknown
     from selection, files local_overrides;
  3. verify source manifest (byte-identical payload copy without
     `.spec-gate-kit`) → exit 2; verify/plan semantics;
  4. include zero-match fail; `bin/lib/helper.py` synthetic ship+mode; added
     source without rebuild → plan/apply refuse; typo+`--prune` cannot move
     silently;
  5. v1 **installed** source/layout loads plan/verify/adopt; v1 **source**
     validator-readable but verify rejects and plan/apply refuse “run build”;
     v2 writes no source/layout; build --check v2;
  6. adopt core-only stays core; matching skills file detects skills; unrelated
     empty `skills/` does not; `agents` target `oh-my-opencode-slim` detected by
     target dir; broken manifest explicit; no pack add/loss;
  7. `--manage` identical→managed, differing→conflict/`--replace`; non-override
     refused; backup only `--backup`; selection requirement;
  8. plan-before-write stdout; `--json` one object; state-dir dir/symlink/
     dangling; target.path mismatch exit 2; adopt rebind; kit.name mismatch;
     renamed kit unsupported;
  9. project-owned `.slim/**`/`.gitignore`/`.github/**`; `.spec-gate-kit`
     self-ignore; file→dir explicit error;
  10. check_portability install: verify + completeness subset (core+skills) +
      receipt + independent hash + `.slim` absent; schema 1/2; drop-entry
      negative; no install.sh → not applicable;
  11. bash 4.4 guard/static; `--from-source` unknown; `--empty-trash` unknown;
  12. existing tests updated: `test_kit_manifest.py` fixtures (`name`, schema,
      source/layout), `test_kit_install.py` default/narrowing/schema,
      `test_portable_paths.py` if schema, `check_portability` schema; new
      `test_kit_supply.py` migration/adopt/manage/target/completeness.
- **Команды:** DoD below; heavy.

---

## Раздел 5. Definition of Done

- [ ] `kit.json`: existing entries retained; core `bin/**`; executable `bin/*`;
      `.slim/spec/**`/`.slim/drafts/**` replaced by `.slim/**`; `.gitignore`,
      `.github/**` added; zero-match build error.
- [ ] Default selection from installed; one-shot `--select`; stale pack error;
      adopt evidence-detection; no all-packs add.
- [ ] Schema v2 source/installed; v1 installed legacy; v1 source refuses
      plan/apply/verify; no source/layout; receipt; build --check v2.
- [ ] verify kind/target/payload/name only; source rejected with byte-identical
      payload test; plan/apply/adopt identity vs kit.json.
- [ ] Fresh-build equality; bidirectional completeness; check_portability
      subset (core+skills) + receipt + independent hash.
- [ ] `--manage`/`--replace`; plan-before-write; `--json` one object; state-dir
      lstat; target.path/name; adopt rebind; file→dir refusal.
- [ ] `.spec-gate-kit` self-ignore; bash 4.4 guard; `--from-source` unknown;
      `--empty-trash` unknown; README registration note.
- [ ] Version 0.6.0; README delta (`bin/**`, default selection, `--manage`, v2,
      count from build); AGENTS/orchestrator/CHANGELOG; `build --check` clean.
- [ ] Existing + new tests; pytest/node/docs-lint/preflight/config/paths/install.
- [ ] Evidence committed; contract retired.

```dod
{
  "checks": [
    {"id": "managed-supply-fix-p0-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "managed-supply-fix-p0-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "managed-supply-fix-p0-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "managed-supply-fix-p0-docs-lint", "cmd": "python3 config/bin/docs-lint --spec managed-supply-fix-p0"},
    {"id": "managed-supply-fix-p0-config", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "managed-supply-fix-p0-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "managed-supply-fix-p0-install", "cmd": "python3 config/tools/gov/check_portability.py install"},
    {"id": "managed-supply-fix-p0-preflight", "cmd": "python3 config/bin/spec-preflight --spec managed-supply-fix-p0"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Результат |
|---|---|---|---|
| 1 | Schema/selection/verify | `@python-expert` | kit.py/kit_manifest, v2/migration, tests |
| 2 | Completeness/receipt | `@python-expert` | fresh build, check_portability, tests |
| 3 | Recovery/identity/state | `@python-expert` | manage/target/name/state/adopt, tests |
| 4 | Install/bash/docs/version | `@python-expert` + `@fixer` + `@docs-writer` | install.sh, bash, 0.6.0, MANIFEST |
| 5 | Council/oracle review | `@council`/`@oracle` | verdict + fixes |
| 6 | DoD | — | 8/8, evidence, retire |

**Порядок:** 1 → 2 → 3 → 4 → 5 → 6. `kit.py`/`kit_manifest.py` one writer per
phase; tests lane-specific.

---

## Approval (одобряет только человек)

Одобрение — только человек: `~/.config/opencode/bin/spec-approve managed-supply-fix-p0`
или `/spec-approve managed-supply-fix-p0`. Агент не пишет approval и не меняет
статусную строку. Правка спеки после одобрения инвалидирует approval/evidence.
