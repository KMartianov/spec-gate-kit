# gate-shell-hotfix-p0 — native non-file tools

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-12-02T01:24:49.896828+00:00 (human)
- **Дата создания:** 2026-12-02
- **Автор:** orchestrator
- **Целевая ветка / worktree:** `autonomy/0.10` / `/home/asdcxfrt/TMP_Opencode/spec-gate-kit-autonomy`
- **Task slug:** `gate-shell-hotfix-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, запись кода формально требует
> одобрения человеком. Работа идёт в human-created `.slim/GATE-OFF` worktree
> `autonomy/0.10`; approval и `dod-run` остаются человеческими шагами и будут
> запрошены после реализации. Агент не переводит спеку в `approved` сам.

---

## Раздел 1. Цели и границы (Scope)

### Цели

- Добавить native-tool `shell` (OpenCode 2.4.3 переименовал `bash` → `shell`)
  в явный `NON_FILE_WRITER_TOOLS`, чтобы гейт не блокировал shell-вызовы
  fail-closed.
- Добавить `opencode_session_move` в тот же allowlist: у инструмента нет
  файловых аргументов, а ручное перемещение сессии — санкционированный способ
  сменить writable-корень.
- Закрепить поведение regression-тестами: `shell` и `opencode_session_move`
  разрешены в gated-проекте; неизвестный writer без путей по-прежнему
  блокируется fail-closed.
- Обновить `MANIFEST.json` штатным `kit.py build` (не руками).

### Non-goals (не включать в allow)

- `docs/**` — human-only (GOV-2).
- `config/command/spec-approve.md`, approvals, audit, `.slim/GATE-OFF`,
  `ARCH.md` — guardrails; hardcoded gate-control/trust-anchor.
- Широкая политика non-file MCP (`jupyter_*`, `hf_*`, `arxiv_*`, `context7_*`,
  `gh_grep_*`, `opencode_*`, `automation_*`) — отдельный контракт
  `gate-mcp-policy-p0`; здесь не открывается.
- `CHANGELOG.md`, `VERSION`, `README.md` — отдельная release-спека `0.9.1`.
- Любой парсинг `bash`/shell-команд.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст и проблема:** `NON_FILE_WRITER_TOOLS` содержит `bash`, но не
  `shell`; на OpenCode 2.4.3 любой shell-вызов без пути блокируется
  fail-closed (`[SPEC-GATE BLOCKED]`, `could not parse`). Live-плагин уже
  пропатчен вручную как `local-override`, но исходник кита и release-артефакт
  остаются дефектными. `opencode_session_move` также не имеет file-target и
  блокируется, хотя это единственный санкционированный способ перейти в другую
  папку.
- **Принятое решение:** явно перечислить оба native-tool имени в
  `NON_FILE_WRITER_TOOLS`; не вводить regex/`startsWith`-исключения; сохранить
  fail-closed для всех остальных неизвестных writers.
- **Отвергнутые альтернативы:**
  - Разрешать все tools с именем `shell*`/`opencode_*` — слишком широко,
    открывает будущие writer-tools без ревью.
  - Ослабить fail-closed до «блокировать только writer-like имена» — меняет
    threat model и требует отдельного ADR.
  - Оставить live-override навсегда — release-артефакт остаётся сломанным,
    следующая установка возвращает блокировку.
- **Последствия:**
  - Позитивные: `shell` и `session.move` работают на 2.4.3; gate сохраняет
    fail-closed для неизвестных writers; release-артефакт совпадает с live.
  - Негативные / риски: `shell` остаётся документированным bypass; MCP-политика
    не закрыта этим контрактом (отдельный P0).

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### Изменяемый набор

`config/plugins/spec-gate.ts`:

```ts
const NON_FILE_WRITER_TOOLS = new Set([
  "bash",
  "shell",
  "execute",
  "opencode_session_move",
  "acp_run",
  "interview_submit_state",
  "wait_for_user",
  "marketplace_inspect",
  "marketplace_manage",
])
```

Порядок элементов не является контрактом; важны имена и отсутствие regex.

### Regression-тесты

`config/plugins/__tests__/spec-gate.test.ts`, тест 50 (non-file writers)
дополняется:

- `expectAllowed(P.gated, "shell", { command: "ls src" })`
- `expectAllowed(P.gated, "opencode_session_move", { directory: "/tmp/example" })`
- существующая проверка `create_files` остаётся блокируемой (`could not parse`).

### Ограждение `scope` — машинный мандат записи (GOV-1)

```scope
{
  "allow": [
    "config/plugins/spec-gate.ts",
    "config/plugins/__tests__/spec-gate.test.ts",
    "MANIFEST.json"
  ],
  "deny": [
    "docs/**",
    "config/command/spec-approve.md",
    "**/approvals/**",
    "**/audit/**",
    ".slim/GATE-OFF",
    "ARCH.md",
    "**/*.db"
  ]
}
```

---

## Раздел 4. Evidence Path (план доказательства корректности)

- **Стратегия:** `verification-planning`.
- **Символика:** не требуется (нет математических утверждений).
- **Численный свип:** не требуется.
- **Команды доказательства:**
  ```bash
  node --test config/plugins/__tests__/spec-gate.test.ts
  python3 -m pytest config/bin/tests -q
  python3 config/tools/gov/kit.py build --check
  python3 config/bin/docs-lint
  ```
- **Владение тяжёлым прогоном:** `pytest` — единственный тяжёлый шаг; запускать
  через `~/.config/opencode/bin/heavy -- ...`, не параллельно с другим lane.
- **Live-smoke (после установки):** `opencode_session_move` и `shell` разрешены;
  неизвестный writer (`copy`/`frobnicate`) по-прежнему блокируется.

---

## Раздел 5. Definition of Done (чек-лист)

- [ ] `scope` покрывает изменяемые файлы.
- [ ] `shell` и `opencode_session_move` в `NON_FILE_WRITER_TOOLS`.
- [ ] Regression-тесты зелёные; неизвестный writer блокируется.
- [ ] Полный `pytest` — DoD-чек контракта `release-0.9.1-p0` (один владелец
  тяжёлого прогона); здесь не дублируется.
- [ ] `python3 config/tools/gov/kit.py build --check` — clean.
- [ ] `python3 config/bin/docs-lint` — без ERROR.
- [ ] Live-плагин после release снова managed, без `local-override`.

```dod
{
  "checks": [
    {"id": "gate-shell-hotfix-node", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "gate-shell-hotfix-manifest", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "gate-shell-hotfix-docs-lint", "cmd": "python3 config/bin/docs-lint"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Ожидаемый результат |
|---|------|----------|---------------------|
| 1 | Правка плагина + тестов | `@fixer` | `shell`/`session_move` в allowlist; regression-тесты |
| 2 | Manifest + проверки | `@fixer` | `kit.py build`, node tests, отчёт |
| 3 | Review + full suite | orchestrator | `pytest`, `docs-lint`, commit |
| 4 | Release | orchestrator + человек | `0.9.1`, approval, `dod-run`, tag |

---

## Approval (одобряет только человек)

Одобрение — исключительно человеческое действие:
`<opencode-config>/bin/spec-approve gate-shell-hotfix-p0` либо
`/spec-approve gate-shell-hotfix-p0` в TUI. Агент не пишет approval-артефакт и
не меняет статусную строку на `approved`.
