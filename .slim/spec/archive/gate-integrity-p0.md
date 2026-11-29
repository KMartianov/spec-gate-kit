# Gate Integrity 0 — approval truthfulness, trust anchors, logical paths, DoD-id safety

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-29T16:05:50.483187+00:00 (human)
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator (по аудиту `.slim/spec/notes/audit-2026-11-29.md`; независимые lane: `@explorer` ×2, `@oracle`, `@council`)
- **Целевая ветка / worktree:** текущая ветка репозитория `spec-gate-kit` (без отдельного worktree)
- **Task slug:** `gate-integrity-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем (подтверждённые факты аудита)

Аудит `0f12c28` нашёл дыры в **самом человеческом гейте**, а не только в удобстве:

1. **Approval можно «переодобрить» молча.** Если в спеке уже стоят `approved`
   и `Утверждено`, `spec-approve` без `--restamp` хеширует текущие байты, пишет
   новую запись и печатает `unchanged`. Агент может расширить `scope`, поменять
   `dod`/`Retention`, сохранив эти строки; человек запускает `--all/--changed`
   и «одобряет» не то, что видел. Плюс `approved_at` перезаписывается при каждом
   `--all`, поэтому `stale-approval` не срабатывает.
   `config/bin/spec-approve:505-537`.
2. **Trust anchors гейта writable через `write`.** `isExempt` пропускает
   `~/.config/opencode/**`, `approvals/**`, `audit/**`, `/tmp/opencode/**` до
   `findRoot`, без audit. Агент может подделать approval-запись или переписать
   плагин обычным `write`, не через `bash`.
   `config/plugins/spec-gate.ts:55-57, 210-217, 1128-1131`.
3. **Symlink/logical-path escape.** Symlink наружу канонизируется вне root и
   target пропускается; `docs -> documentation` обходит `docsBlocked`; dangling
   final-component symlink в `.slim/drafts` может создать файл в docs.
   `config/plugins/spec-gate.ts:179-194, 224-236, 250-252`.
4. **DoD `id` — path traversal.** `dod_check_ids` не валидирует id, а
   `spec-status` строит `verify/<id>.json`. Id `../../../../tmp/opencode/x`
   после approval читает evidence из `/tmp/opencode`, куда агент может писать:
   `DONE` без `dod-run`. `config/bin/spec_scope.py:738-764`,
   `config/bin/spec-status:202`, `config/bin/spec-approve:477-490`.
5. **Gate-control не защищён.** `.slim/GATE-OFF` и policy-фенс `ARCH.md`
   создаются/меняются обычной записью, если `allow` их покрывает; «human-only
   escape hatch» — одна разрешённая запись. `config/plugins/spec-gate.ts:723-725`.
6. **`dod-run` не проверяет approval.** Он требует только active/class и
   выполняет `shell=True`; агент может вписать произвольный `cmd` в draft-спеку
   и выполнить его через `dod-run`. Доктрина «executes the approved DoD checks»
   ложна на уровне кода. `config/bin/dod-run:211-226, 389-395`.
7. **Drafts делают дерево dirty.** `tree_dirty` исключает `.slim/spec` и
   `verify`, но не `.slim/drafts`; проект без сгенерированного `.gitignore`
   после любого черновика не достигает `DONE`.
   `config/bin/spec_scope.py:545-567`.
8. **Retire создаёт вечный `orphan-approval`.** Штатная операция оставляет
   approval, `spec-status` считает его orphan; project-level флаги зеркалятся в
   каждый контракт. `config/bin/spec-status:362-367, 751-765`.
9. **Две реализации state расходятся.** `contract_state` → archived
   `INACTIVE`, `spec-status` → `SPEC_DESIGN`; malformed `dod` — tolerant vs
   abort; duplicate ids — DONE vs abort. `config/bin/spec_scope.py:1116-1167`,
   `config/bin/spec-status:200-256`.
10. **`spec-status` не читает `--approvals-dir`/env**, в отличие от остальных
    CLI; lane-тесты и сверка с `spec-retire` невозможны.
11. **Conflict-check слеп к untracked/новым путям и fail-open без git.**
    `tracked_files=[]` → ноль проверок молча; старый `deny: src/new/**` не
    ловит approval нового `allow: src/new/**`, пока файла нет.
    `config/bin/spec_scope.py:989`, `config/bin/spec-approve:354`.

### 1.2 Цели

- Сделать approval **правдивым**: `unchanged` только для валидной неизменной
  записи; изменённые байты — `--restamp` с diff; `approved_at` не сбрасывается.
- Защитить trust anchors от tool-записи; `bash`-bypass остаётся честной
  границей, но `write` больше не подделывает approval/плагин.
- Вести **logical + canonical** путь: `path-escape`, docs по logical,
  dangling symlink fail-closed.
- Валидировать `dod.id` централизованно; evidence не читается вне `verify/`.
- Сделать `.slim/GATE-OFF`, `ARCH.md` policy и human-only CLIs hardcoded
  gate-control, независимыми от `scope`.
- `dod-run`/`wave-run` требуют валидный approval до исполнения.
- Исключить `.slim/drafts` из `tree_dirty`.
- Разделить `archived-approval` и `orphan-approval`; не зеркалить project-flags
  в каждый контракт.
- Один state renderer для `spec-status`/`contract_state`; archived — `INACTIVE`
  либо `state: null`, slug lookup по archive.
- `spec-status --approvals-dir` + env fallback, один resolver.
- Conflict-check: громкий warning без git; conservative pattern-level warning
  для untracked/новых путей (не выдавать за доказательство).
- `spec-retire` печатает исчезающий `deny`-set; `--done`/`--force` явно
  разделены.
- Обновить README/AGENTS/CHANGELOG/VERSION/MANIFEST; закрыть docs drift этого
  релиза.

### 1.3 Non-goals (категорически запрещено менять)

- **Не менять семантику глобального `deny`** (никакого scoped deny/`guard`):
  решение **A** остаётся; `deny` — только guardrails.
- **Не внедрять `scope_sha256` freshness** и не менять формулу `DONE`:
  global cert / scope cert / hybrid — отдельное решение с ADR (A1 аудита).
- **Не менять manifest-механизм**: `kit.json`, selection, verify kind,
  source drift, `--from-source`, `.spec-gate-kit` — отдельный
  `managed-supply-fix-p0`.
- **Не делать worktree lanes**, repo-scoped approvals, namespaced evidence.
- **Не менять docs-lint shape/Diátaxis/`docs.profile`**; `docs/**` не трогать.
- **Не добавлять `docs-fresh`, HMAC, audit-chain изменения, новый state-store.**
- **Не менять approval-store key/имя записи**; запись остаётся host-local.
- **Не менять `spec-retire` archive-имя/slug cleanup** (P2 аудита).
- **Не писать `docs/**`** и не создавать новый ADR: используются существующие
  `docs/adr/0001-gate-as-soft-guardrail.md`, `docs/adr/0002-external-approval-records.md`, `docs/adr/0004-dod-evidence-artifacts.md`.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** 0.3/0.4 добавили managed supply, retire, conflicts и drafts.
  Аудит показал, что approval/path/evidence trust anchors можно обойти
  tool-инструментами, а `DONE`/state имеют две реализации. Это дешевле
  исправить до freshness/worktree/docs.
- **Принятое решение:** один узкий fix-release 0.4.1, меняющий только
  целостность гейта. `deny` остаётся глобальным (A); freshness не меняется;
  manifest-механизм не трогается.
  - Базовые ADR: `docs/adr/0001-gate-as-soft-guardrail.md`,
    `docs/adr/0002-external-approval-records.md`,
    `docs/adr/0004-dod-evidence-artifacts.md`.
- **Отвергнутые альтернативы:**
  - **Scoped deny (`allow ∧ ¬own deny`)** — меняет защиту существующих спек и
    требует `guard`-фенса; решение A уже принято, откладывается до инцидента.
  - **Scope-only freshness** — противоречит `research/SYNTHESIS.md` M4/H2 и
    ADR-0004; требует отдельного ADR и решения человека.
  - **Сначала manifest fixes** — MS-01…MS-03 важны, но не восстанавливают
    доверие к approval; идут отдельным контрактом после.
  - **Добавить второй state-store/approval-daemon** — запрещено ADR-0003;
    state выводится.
- **Последствия:**
  - Позитивные: `unchanged` снова означает «человек одобрил те же байты»;
    `write` не подделывает approval; symlink не обходит docs; DoD id не читает
    вне `verify/`; один state.
  - Негативные/риски: ужесточение gate-control может сломать привычные
    tool-записи в `~/.config/opencode`; `dod-run` на draft-спеках начнёт
    отказывать (это цель); pattern-level conflict — эвристика, не proof;
    freshness-проблема (A1) остаётся до отдельного ADR.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

> Нормативно. Реализация — строго по этому разделу.

### 3.1 Trust anchors: read-exempt, write-denied

В `config/plugins/spec-gate.ts` разделить `isExempt` на:

```ts
const READ_EXEMPT = [CONFIG_DIR, APPROVALS_DIR, AUDIT_DIR, TMP_DIR]
const WRITE_DENY = [
  path.join(CONFIG_DIR, "plugins"),
  path.join(CONFIG_DIR, "bin"),
  path.join(CONFIG_DIR, "command"),
  APPROVALS_DIR,
  AUDIT_DIR,
]
```

- Для read-only tools allowlist уже возвращает `allow` до `isExempt`; чтение
  остаётся.
- Для writer: если canonical **или** logical target под `WRITE_DENY` →
  `{allow:false, reason:"trust-anchor"}`; audit line пишется.
- `bash` по-прежнему может обойти; honest-scope обновить одной строкой.
- Тесты: `write` в `approvals/x.json`, `plugins/spec-gate.ts`,
  `bin/spec-approve`, `command/spec-approve.md` → block; чтение — allow;
  `write` в `skills/foo`/`opencode.json` (не trust anchor) — прежнее поведение.

### 3.2 Logical + canonical path

`canonicalize` возвращает `{logical, canonical}`:

- `logical = path.resolve(directory, expandTilde(raw))` без realpath;
- `canonical` — текущий realpath ближайшего существующего предка;
- для final-component symlink использовать `lstat` + `readlink` цикл; dangling
  symlink под `.slim/**` → fail-closed (`path-escape`/`dangling-symlink`).

`findRoot` вызывать для `logical` и `canonical`; если один root найден, а другой
путь вне него — `path-escape`. Если оба null — skip (gate inactive). Если оба
указывают на один root — evaluate.

`decideTarget(root, canonical, logical)`:

1. `docsBlocked` = `isUnder(logical, root/docs) || isUnder(canonical, root/docs)`.
2. `isSpecPath`/`isDraftPath` — по `logical`; canonical вне root уже blocked.
3. `trust-anchor` — по обоим.
4. `GATE-OFF` — только если оба canonical/logical под root и marker существует.
5. mandate — по canonical-relative пути (scope-домен остаётся canonical).
6. `ARCH.md` (root) — hardcoded `gate-control` (см. 3.3).

Тесты: symlink наружу; `docs -> documentation`; `.slim/drafts -> docs`
(блокируется); dangling symlink в drafts на несуществующий файл в docs-root (блокируется);
`docs/..` traversal (allow); `findRoot` null (по-прежнему skip).

### 3.3 Gate-control

Hardcoded, до `isExempt`, для любого writer:

| Target | Reason |
|---|---|
| `<root>/.slim/GATE-OFF` | `gate-control` |
| `<root>/ARCH.md` | `gate-control` |
| `plugins/**`, `bin/**`, `command/**` под `CONFIG_DIR` | `trust-anchor` |
| `APPROVALS_DIR/**`, `AUDIT_DIR/**` | `trust-anchor` |

- `gate-off`/`gate-on` остаются human-only shell CLI; tool-запись запрещена.
- `ARCH.md` редактирует человек; policy-фенс не может быть изменён агентом,
  даже если `allow: ["**"]`.
- `spec-approve`/`spec-retire` — human-only по доктрине; tool-запись их
  исходников запрещена.
- Тесты: approved `allow: ["**"]` не создаёт `.slim/GATE-OFF`/не пишет
  `ARCH.md`; docs всё ещё blocked; `GATE-OFF`, созданный человеком, работает.

### 3.4 Approval truthfulness

`spec-approve`:

1. `valid = find_valid_approval(root, spec, approvals_dir)`.
2. `already` больше **не** вычисляется из текста. Если `valid` и digest
   совпадает:
   - `--restamp` не задан → `unchanged`, **не** писать запись, **не** менять
     `approved_at`;
   - `--restamp` → перештамповать, записать, напечатать diff.
3. Если `valid` нет, но текст содержит `approved` + `Утверждено`:
   - найти все записи для этой спеки (stale digests);
   - если текущий digest отличается от любой stale-записи → **отказ** без
     `--restamp`; напечатать `scope.allow/deny`, `dod.id`, `Retention` и
     `previous_sha256`;
   - если записи нет вовсе (clone/lost record) → `recorded` (не `unchanged`),
     запись текущих байтов; это явное действие человека.
   - `--all`/`--changed` **не** записывают text-approved без record
     автоматически: такие спеки пропускаются с `needs-record` (exit 3), пока
     человек не вызовет `spec-approve <slug> --record-missing` (новый явный
     флаг) или не сделает `--restamp`.
4. При `--restamp`/`recorded` добавить в запись аддитивные поля:
   `previous_sha256` (null для первой), `scope_allow`, `scope_deny`,
   `dod_ids`, `retention`; readers игнорируют неизвестные поля.
5. Отказывать, если в спеке больше одного `scope`- или `dod`-фенса
   (`parse_fences` first-wins): иначе человек проверяет один мандат, а гейт
   берёт другой. Сообщение — список info-строк и номера строк.
6. `approved_at` — момент фактического approve/restamp, не `now` для
   неизменной записи.
7. Тесты: edited approved spec + `--all` без restamp → exit 2, запись не
   изменена; edited + `--restamp` → diff, новая запись; unchanged + `--all` →
   `approved_at` не меняется; text-approved без record → `recorded`;
   duplicate scope/dod fence → refuse.

### 3.5 DoD id safety

Централизованно в `spec_scope.py`:

```python
DOD_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
def dod_id_problem(cid: str) -> str | None: ...
```

- `dod_check_ids(text)` возвращает только ids; новый `dod_checks_strict(text)`
  возвращает `(id, cmd)` или ошибки (missing, non-string, unsafe id, duplicate).
- Небезопасный id: `/`, `\`, `.`/`..` как сегменты, absolute, empty, NUL, id
  длиннее 128 → ERROR.
- `spec-approve` вызывает strict-парсер и **всегда** отказывает при unsafe id
  (не только `--strict`).
- `spec-status`/`contract_state`/`approval_conflicts` не строят путь вне
  `verify/`; unsafe id → `invalid-check`/ERROR, не чтение.
- `dod-run`/`spec-preflight` используют тот же helper; поведение не меняется,
  но одна реализация.
- Тесты: id `../../../tmp/x`, `a/b`, `..`, empty, duplicate; evidence вне
  `verify/` не читается; `spec-status` не падает на tolerant JSON.

### 3.6 `dod-run` approval gate

- Перед первым чеком: `find_valid_approval(root, spec, approvals_dir)`.
  Нет валидного approval → `dod-run: error: no valid approval`, exit 2, evidence
  не пишется.
- `wave-run` наследует через `dod-run`; добавить тест, что draft-спека не
  исполняется.
- В honest-scope/AGENTS: `bash` по-прежнему может исполнить произвольную
  команду; `dod-run` больше не является легальным обходом approval.
- Тесты: draft spec → refuse; approved → works; archived → refuse.

### 3.7 Drafts и `tree_dirty`

- `tree_dirty` исключает `:!.slim/drafts` (симметрично `.slim/spec`).
- `spec-new` уже добавляет `.slim/drafts/` в `.gitignore`; preflight WARNING,
  если `git check-ignore` не подтверждает ignore (не ERROR, чтобы не ломать
  существующие проекты).
- Тесты: draft-файл не делает tree dirty; `dod-run` на чистом дереве с drafts
  достигает `tree_dirty=false`; preflight warning без ignore.

### 3.8 Orphans и state parity

`spec-status`:

- `collect_orphans` различает:
  - `retired` — approval record, чья spec существует под
    `.slim/spec/archive/**`;
  - `orphan` — spec отсутствует/undeclared/index.
- `orphan-approval` flag — только `orphan`; `retired-approval` — отдельный
  счётчик, не flag.
- Project-level `orphan-*` **не** добавлять в `flags` каждого контракта;
  `--brief` печатает `orphans: evidence=N approval=M retired=R`.
- JSON: сохранить `orphans` для обратной совместимости (повторяется в каждом
  report, документировано), добавить `retired` в объект; не менять top-level
  array.
- `spec-status --spec .slim/spec/archive/<slug>.md` → `state: null`,
  `active:false`, `role:"spec"`; slug lookup ищет active, затем archive.
- `--approvals-dir` + `OPENCODE_APPROVALS_DIR`; один resolver в `spec_scope`;
  `collect_orphans`/`build_report` используют его.
- Один state renderer: `spec_scope` экспортирует `evidence_state(root, spec,
  digest, head, approvals_dir)`; `contract_state` и `spec-status` используют
  его. Archived → `INACTIVE`. Malformed `dod` — явная ошибка, не tolerant
  `APPROVED`; duplicate id — ошибка, не DONE. Parity-тест over active/archive/
  malformed/stale matrix.
- `spec-retire` при успехе печатает `deny`-set, который перестаёт действовать;
  `--done` и `--force` взаимоисключающие; `--force`/standing — human-only
  (policy; CLI не аутентифицирует).
- Тесты: retire → `retired`, не `orphan`; brief counts; JSON backward-compatible;
  archive state null; env/flag store parity; malformed dod exit; duplicate id.

### 3.9 Conflict-check: no-git и новые пути

- `tracked_files` пуст и git недоступен → `approval_conflicts` возвращает
  warning `conflict-check-unavailable`; `spec-approve` печатает его; `--strict`
  — отказ.
- Для untracked/новых путей: conservative `pattern_shadow` warning, если
  статический prefix `deny` пересекается с `allow` (exact/prefix, не полный
  glob-proof). Это **warning**, не hard; tracked-file hard checks остаются.
- `spec-preflight`/`spec-approve --list` показывают warning; `pair_conflicts`
  также проверяет его для пары draft-кандидатов.
- Тесты: no-git warning; old deny + new allow без tracked → warning; tracked
  path → hard error; `--strict` no-git → exit 2.

### 3.10 Write durability

- `spec_scope.atomic_write`: добавить `flush` + `os.fsync` перед `os.replace`,
  fsync directory (best-effort); поведение ошибок не менять.
- `spec-approve.write_record`: не удалять legacy-запись до успешной записи
  новой; при ошибке сохранить старую и восстановить исходные байты спеки.
- `spec-new` оставить как есть, если не входит в scope; не расширять.
- Тесты: mock `os.replace`/write failure → original spec bytes restored, old
  record intact; fsync call not asserted (platform).

### 3.11 Инварианты

$$
\begin{aligned}
\text{unchanged} &\iff \exists r:\ r.spec=r.spec \land r.spec\_sha256=\operatorname{sha256}(\text{bytes}) \\
\text{restamp} &\iff \text{stale record exists} \land \operatorname{sha256}(\text{bytes})\ne r.spec\_sha256 \\
\text{path-escape} &\iff \text{logical}\in R \land \text{canonical}\notin R \\
\text{safe-id} &\iff \text{id}\in [A-Za-z0-9][A-Za-z0-9._-]^* \land \text{no path separator} \\
\text{dod-run allowed} &\iff \text{active}\land\text{valid approval}
\end{aligned}
$$

`DONE`-формула **не меняется** в этом контракте.

### 3.12 Ограждение `scope`

```scope
{
  "allow": [
    "config/plugins/spec-gate.ts",
    "config/plugins/__tests__/spec-gate.test.ts",
    "config/bin/spec_scope.py",
    "config/bin/spec-status",
    "config/bin/spec-approve",
    "config/bin/spec-preflight",
    "config/bin/spec-retire",
    "config/bin/dod-run",
    "config/bin/wave-run",
    "config/bin/tests/**",
    "config/templates/spec-template.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "README.md",
    "CHANGELOG.md",
    "VERSION",
    "MANIFEST.json"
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

`docs/**` и `config/command/**` — guardrails; `ARCH.md`/`GATE-OFF` — gate-control.
Non-goals не в `deny`, а просто не в `allow`.

---

## Раздел 4. Evidence Path (план доказательства корректности)

- **Стратегия:** `verification-planning`; unit/integration на существующих
  фикстурах; никаких новых QA-фреймворков.
- **Символика:** не применимо (нет математических утверждений, кроме
  инвариантов §3.11; они проверяются property-тестами).
- **Краевые случаи:** symlink (наружу, docs alias, dangling, `..`), id
  traversal, edited-approved, text-approved без record, duplicate fence,
  no-git, untracked deny-shadow, archive/retired, env/flag store, drafts dirty,
  malformed dod, duplicate id.
- **Команды:**
  ```bash
  python3 -m pytest config/bin/tests -q
  node --test config/plugins/__tests__/spec-gate.test.ts
  python3 config/tools/gov/kit.py build --check
  python3 config/bin/docs-lint --spec gate-integrity-p0
  python3 config/tools/gov/check_portability.py config
  python3 config/tools/gov/check_portability.py paths
  python3 config/tools/gov/check_portability.py install
  python3 config/bin/spec-preflight --spec gate-integrity-p0
  ```
- **Владение тяжёлым прогоном:** один контракт; `pytest`/`node` — под
  `heavy --` на этой машине; строки `cmd` не менять.
- **Тестовая матрица:** см. §3.1–§3.10; каждый пункт имеет минимум один
  positive и один negative тест. Новые тесты — в существующих файлах, плюс
  `config/bin/tests/test_gate_integrity.py` для сквозных сценариев (approve →
  edited → restamp; symlink; id; drafts; orphan).

---

## Раздел 5. Definition of Done (чек-лист)

- [ ] `scope` покрывает все изменённые файлы; `deny` — только guardrails.
- [ ] Trust anchors: tool-write в `plugins/**`, `bin/**`, `command/**`,
      `approvals/**`, `audit/**` блокируется; чтение работает.
- [ ] Logical/canonical: symlink наружу, docs alias, dangling, `..` — тесты;
      docs всё ещё blocked.
- [ ] Approval: `unchanged` только для валидной неизменной записи; edited →
      `--restamp`; `approved_at` не сбрасывается; duplicate scope/dod fence
      отказ.
- [ ] DoD id: unsafe id отказ в approve/status; evidence вне `verify/` не
      читается.
- [ ] `dod-run`/`wave-run`: draft/archived без valid approval → exit 2, evidence
      не пишется.
- [ ] `.slim/drafts` не делает `tree_dirty`; preflight warning без ignore.
- [ ] Orphans: `retired` ≠ `orphan`; project flags не зеркалятся; brief counts;
      archive state `null`/`INACTIVE`; slug lookup archive.
- [ ] `spec-status --approvals-dir` + env; parity `contract_state`/`spec-status`;
      malformed/duplicate — явная ошибка.
- [ ] Conflict: no-git warning; untracked pattern warning; tracked hard error
      остаётся.
- [ ] `spec-retire` печатает deny-set; `--done`/`--force` exclusive.
- [ ] README/AGENTS/orchestrator/CHANGELOG/VERSION обновлены; README больше не
      содержит 0.2.0/0.3.0/56/`<slug>.json`/`--aging N`.
- [ ] `kit.py build` пересобрал `MANIFEST.json`; `build --check` clean.
- [ ] `pytest`/`node` зелёные; `docs-lint`/`spec-preflight`/`check_portability`
      rc=0.
- [ ] `verify/**` закоммичен; `spec-status` DONE **или** явно зафиксирован
      freshness-конфликт (A1) в отчёте — DONE не заявлять ложью.

```dod
{
  "checks": [
    {"id": "gate-integrity-p0-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "gate-integrity-p0-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "gate-integrity-p0-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "gate-integrity-p0-docs-lint", "cmd": "python3 config/bin/docs-lint --spec gate-integrity-p0"},
    {"id": "gate-integrity-p0-config", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "gate-integrity-p0-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "gate-integrity-p0-install", "cmd": "python3 config/tools/gov/check_portability.py install"},
    {"id": "gate-integrity-p0-preflight", "cmd": "python3 config/bin/spec-preflight --spec gate-integrity-p0"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Файлы | Ожидаемый результат |
|---|------|----------|-------|---------------------|
| 1 | Gate path/trust anchors | `@fixer` | `config/plugins/spec-gate.ts`, TS tests | logical/canonical, `path-escape`, trust-anchor write-deny, gate-control; 31+ tests |
| 2 | Approval/DoD id/durability | `@python-expert` | `spec-approve`, `spec_scope.py`, tests | truthful approve, strict DoD ids, fsync/restore |
| 3 | State/orphans/approvals-dir/drafts | `@python-expert` | `spec-status`, `spec_scope.py`, tests | one renderer, `--approvals-dir`, retired≠orphan, drafts dirty |
| 4 | `dod-run`/conflicts/retire | `@python-expert` | `dod-run`, `spec-preflight`, `spec-retire`, tests | approval gate, no-git/pattern warnings, deny-set print |
| 5 | Docs/manifest/version | `@docs-writer` + `@fixer` | README, AGENTS, append, CHANGELOG, VERSION, MANIFEST | docs drift closed; `build --check` clean |
| 6 | Independent verification | `@oracle` (read-only) | — | verdict on §3 invariants and test gaps |

**Порядок:** 1 → 2 → 3 → 4 → 5 → 6. Фазы 2–4 меняют `spec_scope.py`;
параллельно их не запускать. Фаза 1 и 5 могут идти параллельно только после
фиксации интерфейсов §3.1–3.3.

---

## Approval (одобряет только человек)

Одобрение — исключительно человеческое действие:
`~/.config/opencode/bin/spec-approve gate-integrity-p0` либо
`/spec-approve gate-integrity-p0` в TUI. Агент не пишет артефакт одобрения и не
меняет статусную строку на `approved`.

Валидное одобрение: флип статуса → штамп → sha256 пост-флип байтов → запись
`approvals/<sha256(корня)[:16]>/<sha256(пути спеки)[:16]>-<slug>.json`. Правка
спеки после одобрения меняет хеш и инвалидирует approval; требуется
переодобрение человеком.
