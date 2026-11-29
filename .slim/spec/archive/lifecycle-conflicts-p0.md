# Lifecycle & Conflicts 0 — retire DONE, aging/brief, conflict-safe approvals, drafts zone

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-29T14:18:33.177504+00:00 (human)
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка репозитория `spec-gate-kit` (без отдельного worktree)
- **Task slug:** `lifecycle-conflicts-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

1. **DONE не завершает контракт.** `DONE` — производное состояние, но файл
   остаётся в `.slim/spec/` и продолжает давать мандат. `spec-approve --all`
   одобряет и завершённые контракты. Старые спеки накапливаются.
2. **`deny` блокирует чужие контракты.** Гейт проверяет `deny` **всех**
   одобренных контрактов до `allow` (`config/plugins/spec-gate.ts:719–727`).
   Шаблон использует `deny` для non-goals (`src/**`, `tests/**`), поэтому старый
   контракт блокирует новый. Это вариант **A**: `deny` остаётся глобальным, но
   approval не создаёт конфликтующих мандатов.
3. **Нет дешёвого обзора портфеля.** Чтобы понять, что активно, что stale и что
   можно архивировать, приходится читать все спеки.
4. **Нет легальной agent-writable зоны для черновиков.** Агенты работают через
   `/tmp` и `cp`, что теряет контекст и провоцирует обходы.
5. **Нет проектной политики.** `ARCH.md` не читается; retention и конфликты
   нельзя объявить на уровне проекта.

### 1.2 Цели

- `spec-retire --done`: терминальный переход `DONE → archive/**` без удаления;
  агент может архивировать DONE/non-standing контракты.
- `spec-status --brief/--aging`: производный обзор портфеля и флаги гниения.
- `spec-approve` и `spec-preflight`: конфликт-чек против **валидных approvals**
  (deny-shadow — hard, allow/allow — warning), `--all` не одобряет DONE.
- `.slim/drafts/**`: всегда-writable, не нормативная зона для черновиков;
  `docs/**` остаётся закрытым.
- `ARCH.md` `kit-policy`: `retention.default` и безопасные defaults; invalid
  policy — предупреждение, не тихий обход.
- Шаблон спеки: `deny` — только защитные зоны; `Retention` — явное поле.

### 1.3 Non-goals (категорически не менять)

- `freshness-p0` (`scope_sha256`), `worktree-lanes-p0` (repo-scoped approvals),
  `docs-lifecycle-p0` — отдельные контракты.
- `deny` не становится scoped; глобальная защита не слабеет.
- Автоматическое удаление спек/evidence/approvals запрещено.
- `docs/**` не трогается (GOV-2); `config/command/spec-approve.md` не трогается.
- Второй state-store / TTL / lease не вводится.
- Физический reorg `config/` не делается.

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** старые DONE-спеки продолжают давать мандат; `deny` одного
  контракта глобально блокирует другие; approval не проверяет пересечения.
- **Принятое решение:**
  - **A:** `deny` остаётся глобальным; `deny` используется только для защитных
    зон; approval отказывает при deny-shadow; allow/allow — предупреждение.
  - **Retire:** `spec-retire` переносит спеку в `archive/**`; approval/evidence
    остаются, но мандат исчезает, потому что спека неактивна.
  - **Drafts:** `.slim/drafts/**` — always-writable, gitignored, не нормативная.
  - **Policy:** `ARCH.md` содержит необязательный `kit-policy`; invalid policy
    не отменяет защиту.
- **Базовый ADR:** `docs/adr/0003-derived-lifecycle-state.md` (состояние
  выводится), `docs/adr/0001-gate-as-soft-guardrail.md` (честная граница),
  `docs/adr/0004-dod-evidence-artifacts.md` (evidence не удаляется).
- **Отвергнутые альтернативы:**
  - Scoped `deny` — ослабляет глобальные guardrails и меняет смысл существующих
    спек; потребует отдельного `guard`-фенса и миграции.
  - TTL/lease approvals — второй источник состояния; противоречит ADR-0003.
  - Автоматический retire всех DONE — снимает мандат без решения человека.
  - Удаление спек/evidence при архивации — необратимо; противоречит GOV-6.
- **Последствия:**
  - Позитивные: старые спеки не блокируют новые; approval не создаёт
    конфликтующие мандаты; портфель виден одной командой; drafts легальны.
  - Негативные: больше CLI/тестов; `spec-approve --all` может отказать целиком
    при конфликте; `.slim/drafts` — не песочница (bash по-прежнему обходит гейт).

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 Порядок гейта: drafts

`config/plugins/spec-gate.ts` — новый шаг **после** `.slim/spec/**` и **до**
`docs/**`:

```
kill switch → read-only allowlist → target extraction → exempt
→ .slim/spec/** (always) → .slim/drafts/** (always) → docs/** (blocked)
→ .serena/** → .slim/GATE-OFF → mandate → block
```

- `DRAFTS_REL = path.join(".slim", "drafts")`.
- `isDraftPath(root, target)` по тем же правилам, что `isSpecPath`.
- `.slim/drafts/**` не даёт мандата и не требует approval; это черновик.
- `docs/**` по-прежнему проверяется **после** drafts и остаётся закрытым; drafts
  не открывает docs.
- Тесты TS: `edit .slim/drafts/x.md` allowed без approval; `edit docs/**`
  blocked; `edit .slim/spec/...` allowed; неизвестный writer — fail-closed.

### 3.2 `ARCH.md` `kit-policy`

`config/templates/ARCH.md` уже содержит шаблон. `spec_scope.py` получает
`read_kit_policy(root) -> dict`:

- читает `<root>/ARCH.md`, первый fenced block с info-строкой ровно
  `kit-policy`; body — JSON;
- отсутствие файла/фенса — defaults:
  ```json
  {"retention": {"default": "task"}}
  ```
- invalid JSON/типы — `PolicyError` со списком ошибок; вызывающий инструмент
  печатает WARNING и использует **безопасный default** (`standing` для retire,
  `task` для отображения). Никогда не «угадывать» значение.
- В этом контракте читается только `retention.default` (`task|standing`);
  `delivery`/`lane`/`docs` остаются для будущих контрактов.
- `ARCH.md` — project-owned: kit никогда его не пишет.

### 3.3 `Retention` в спеке

- Необязательная строка шапки:
  ```markdown
  - **Retention:** `task`   <!-- task | standing -->
  ```
- Отсутствует → `ARCH.md` `retention.default` → иначе `task`.
- Invalid значение → WARNING + трактуется как `standing` (fail-safe: retire
  требует человека).
- `spec-status --brief` показывает `retention`; `spec-retire` использует его.

### 3.4 `bin/spec-retire`

```
spec-retire <slug|path> [--done] [--in-lane] [--force] [--dry-run] [--json]
            [--approvals-dir PATH]
```

Поведение:

- цель — активный контракт (не index/undeclared/archive); иначе exit 2;
- состояние должно быть `DONE`; иначе exit 2 (исключение — `--force`, human-only);
- `--done` — явное подтверждение agent-пути: всё равно требует DONE;
- `Retention: standing` → только `--force` (human-only);
- linked worktree (`.git` — файл) → отказ без `--in-lane`;
- целевой путь: `<root>/.slim/spec/archive/<slug>.md`; если существует — exit 2;
- перенос атомарный (`os.replace` в том же каталоге); approval record и
  `verify/**` **не** трогаются; гейт перестаёт видеть спеку, потому что она
  неактивна;
- `--dry-run` печатает `state`, `retention`, `from`, `to`; ничего не пишет;
- `--json` — объект с `slug`, `state`, `retention`, `from`, `to`, `moved`;
- exit codes: `0` успех/dry-run, `1` input/IO, `2` refused.
- Доктрина: агент вправе `--done`; `--force` и `standing` — только человек.
  CLI не аутентифицирует вызывающего; это soft-guardrail.

### 3.5 `spec-status --brief/--aging`

CLI:

```
spec-status [show] [<path>] [--spec S] [--brief] [--aging-days N] [--json]
```

- `--brief`: одна строка на активный контракт:
  ```
  <slug>  <STATE>  approval=ok|—  checks=<passing>/<total>  flags=<...>  retention=<...>
  ```
  Плюс `root`, `head`, `dirty`, `index:`, `undeclared:`, `orphans:`.
- `--aging-days N` (default 30) влияет только на флаги:
  - `retire-candidate` — `DONE` и `retention=task`;
  - `stale-approval` — approval `approved_at` старше N дней и нет passing evidence;
  - `old-draft` — declared `draft` старше N дней (git first commit, fallback mtime);
  - `orphan-evidence` — `verify/<id>.json` не принадлежит ни одному активному
    или архивному `dod` списку;
  - `orphan-approval` — запись в approvals для отсутствующей/неактивной спеки;
  - `shared-writer` — путь покрыт `allow` ≥2 активных контрактов;
  - `standing` — retention standing.
- JSON добавляет `age_days`, `flags`, `retention`, `orphans`; существующие поля
  и default output не меняются.
- Read-only; никаких записей.

### 3.6 Конфликты approval

Общий helper в `spec_scope.py`:

```python
def approval_conflicts(root, candidate_spec, candidate_scope, approvals_dir=None)
    -> list[Conflict]
```

Сравнение — только с **валидными approvals** (не с draft-спеками). Для каждого
tracked-файла $p$ (кроме `.slim/spec/**` и `verify/**`):

$$C_{\text{hard}} = \{p : (\mathrm{allow}_n(p) \land \mathrm{deny}_o(p)) \lor
(\mathrm{allow}_o(p) \land \mathrm{deny}_n(p))\}$$

- $C_{\text{hard}} \ne \varnothing$ → `Conflict(kind="deny-shadow", severity="error")`;
- `allow` ∩ `allow` → `Conflict(kind="shared-writer", severity="warning")`;
- `dod` id, уже встречающийся в `verify/<id>.json` у **другой** спеки →
  `Conflict(kind="dod-history", severity="error")`.

`spec-preflight`:

- новые проверки `preflight-deny-shadow`, `preflight-shared-writer`,
  `preflight-dod-history`, `preflight-policy` (invalid ARCH policy — WARNING);
- сравнение с valid approvals; `--approvals-dir PATH` для тестов;
- существующие E1–E4/W1–W3 сохраняются.

`spec-approve`:

- перед флипом вызывает `approval_conflicts`; hard conflict → exit 2, **ничего
  не записано**, печатает пары «путь → паттерн → контракт» и подсказку
  `spec-retire <old>` / сузить `deny`;
- shared-writer — предупреждение, approval разрешён;
- `--all`: пропускает `DONE` (если нет `--include-done`); если в пачке есть
  hard conflict — не одобряет **ничего** (exit 2); `--changed` сохраняет
  текущую семантику пропуска валидных записей;
- `--list`/dry preview показывает конфликты;
- `--strict` не меняет смысл; approval record schema не меняется.

Шаблон `config/templates/spec-template.md`:

- `deny` — только защитные зоны (`docs/**`, `config/command/spec-approve.md`,
  approvals/audit, `*.db`); **не** non-goals;
- удалить `src/**`, `tests/**` из примера `deny`;
- добавить `Retention` и комментарий про конфликты.

### 3.7 `spec-new` и drafts

- `spec-new` создаёт `<project>/.slim/drafts/` (пустой каталог) и добавляет
  `.slim/drafts/` в генерируемый `.gitignore`;
- kit `.gitignore` получает `.slim/drafts/`;
- drafts не являются tracked-контентом; в них нет «состояния»;
- `--no-drafts` не вводится: зона нужна по умолчанию.

### 3.8 Human-only command

`config/command/spec-retire.md` — TUI-команда:

```markdown
!`~/.config/opencode/bin/spec-retire $ARGUMENTS`
```

Формы: `<slug>`, `<slug> --done`, `--in-lane`, `--force`, `--dry-run`.
Текст: инициировать retire может человек; агент — только `--done` для DONE и
не `standing`; `--force` — только человек.

### 3.9 Ограждение `scope`

```scope
{
  "allow": [
    "config/bin/spec-retire",
    "config/bin/spec-approve",
    "config/bin/spec-preflight",
    "config/bin/spec-status",
    "config/bin/spec_scope.py",
    "config/bin/spec-new",
    "config/plugins/spec-gate.ts",
    "config/plugins/__tests__/spec-gate.test.ts",
    "config/bin/tests/test_spec_retire.py",
    "config/bin/tests/test_spec_approve.py",
    "config/bin/tests/test_spec_preflight.py",
    "config/bin/tests/test_spec_status.py",
    "config/bin/tests/test_spec_new.py",
    "config/bin/tests/test_scope_parity.py",
    "config/templates/spec-template.md",
    "config/templates/ARCH.md",
    "config/command/spec-retire.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "README.md",
    "VERSION",
    "CHANGELOG.md",
    ".gitignore",
    "MANIFEST.json"
  ],
  "deny": [
    "docs/**",
    "config/command/spec-approve.md",
    "**/approvals/**",
    "**/audit/**",
    "**/*.db"
  ]
}
```

## Раздел 4. Evidence Path

- **Стратегия:** `verification-planning`; stdlib + pytest + `node --test`;
  временные проекты — `tmp_path`/`/tmp/opencode`; реальные approvals не читаются
  и не пишутся (тесты передают `--approvals-dir`/`OPENCODE_APPROVALS_DIR`).
- Тесты:
  1. `test_spec_retire.py` — DONE/non-DONE, `--done`, `standing`, worktree,
     archive collision, approval/evidence untouched, `--dry-run`, JSON.
  2. `test_spec_approve.py` — deny-shadow в обе стороны, shared-writer warning,
     `--all` skip DONE, `--all` abort on hard conflict, `--include-done`.
  3. `test_spec_preflight.py` — новые проверки, valid-approval-only, policy warning.
  4. `test_spec_status.py` — `--brief`, aging flags, JSON, default output unchanged.
  5. `test_spec_new.py` — `.slim/drafts/` + `.gitignore`.
  6. `test_scope_parity.py` — helper конфликтов/политики не расходится с TS.
  7. `config/plugins/__tests__/spec-gate.test.ts` — drafts allowed, docs blocked,
     spec dir allowed, fail-closed.
- Команды — в DoD ниже.

## Раздел 5. Definition of Done (чек-лист)

- [ ] `spec-retire` реализован; DONE/standing/worktree/archive semantics верны
- [ ] `spec-status --brief/--aging` read-only; флаги и JSON покрыты тестами
- [ ] `spec-approve`/`spec-preflight` ловят deny-shadow и dod-history; `--all` не одобряет DONE
- [ ] `.slim/drafts/**` всегда writable; `docs/**` по-прежнему blocked
- [ ] `ARCH.md` `kit-policy` читается fail-safe; `Retention` учитывается
- [ ] шаблон спеки больше не использует `deny` для non-goals
- [ ] human-only `/spec-retire` добавлен; `spec-approve.md` не тронут
- [ ] `MANIFEST.json` перегенерирован; `kit.py build --check` чистый
- [ ] версия 0.4.0; README/CHANGELOG/AGENTS обновлены
- [ ] `deny` остаётся глобальным; evidence/approvals не удаляются

```dod
{
  "checks": [
    {"id": "lifecycle-conflicts-p0-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "lifecycle-conflicts-p0-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "lifecycle-conflicts-p0-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "lifecycle-conflicts-p0-docs-lint", "cmd": "python3 config/bin/docs-lint --spec lifecycle-conflicts-p0"},
    {"id": "lifecycle-conflicts-p0-config", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "lifecycle-conflicts-p0-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "lifecycle-conflicts-p0-install", "cmd": "python3 config/tools/gov/check_portability.py install"}
  ]
}
```

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Ожидаемый результат |
|---|------|----------|---------------------|
| 1 | `spec_scope`: policy reader, retention, `approval_conflicts`; unit tests | `@python-expert` | общий helper без дублирования |
| 2 | `spec-retire` + `spec-status --brief/--aging`; tests | `@python-expert` | терминальный переход и aging |
| 3 | `spec-approve` + `spec-preflight` integration; tests | `@python-expert` | конфликты не создаются |
| 4 | plugin drafts, `spec-new`, template, command, docs | `@fixer` | drafts-зона и human command |
| 5 | `MANIFEST.json`, VERSION/CHANGELOG/README, CI smoke | orchestrator | 0.4.0, DoD evidence |

---

## Approval (одобряет только человек)

Одобрение — **исключительно человеческое** действие:
`~/.config/opencode/bin/spec-approve lifecycle-conflicts-p0` либо
`/spec-approve lifecycle-conflicts-p0` в TUI. Агент не пишет артефакт одобрения
сам и не имеет права менять статусную строку на `approved`.

Валидное одобрение (`spec-approve`) — это:
1. флип статусной строки спеки на `approved`;
2. штамп `- **Утверждено:** <ISO8601> (human)`;
3. хеш (sha256) **пост-флип** содержимого спеки;
4. запись `approvals/<sha256(корня)[:16]>/<sha256(пути спеки)[:16]>-<slug>.json`.

Правка спеки после одобрения меняет хеш и **инвалидирует approval** — требуется
переодобрение человеком.
