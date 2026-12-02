# release-0.9.1-p0 — hotfix release with evidence

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-12-02T01:24:50.121645+00:00 (human)
- **Дата создания:** 2026-12-02
- **Автор:** orchestrator
- **Целевая ветка / worktree:** `autonomy/0.10` / `/home/asdcxfrt/TMP_Opencode/spec-gate-kit-autonomy`
- **Task slug:** `release-0.9.1-p0`
- **Retention:** `task`

> Release-контракт. Зависит от `gate-shell-hotfix-p0`; исполняется после его
> merge в `autonomy/0.10` и зелёных локальных проверок. Approval и тег —
> человеческие шаги.

---

## Раздел 1. Цели и границы (Scope)

### Цели

- Зафиксировать `0.9.1` как первый release после 0.9.0 с контрактом и
  committed DoD-evidence.
- Обновить `VERSION` → `0.9.1`, `CHANGELOG.md` (Keep a Changelog), `README.md`
  (краткая матрица совместимости OpenCode 2.2.5/2.4.3 и OMOS 3.0.6/3.0.8).
- Пересобрать `MANIFEST.json` после hotfix и проверить `build --check`.
- Обеспечить, чтобы live-плагин после установки был managed, без
  `local-override` и без `shell`-регрессии.
- Подготовить evidence для `dod-run` и тег `0.9.1`; тег ставит человек после
  approve и evidence.

### Non-goals

- Новая функциональность (`gate-mcp-policy-p0`, `workspace-boundary-p0`,
  `install-migration-p0`, Oclab/bwrap) — отдельные контракты.
- `docs/**` — human-only (GOV-2), не трогать.
- `config/command/spec-approve.md`, approvals, audit, `.slim/GATE-OFF`,
  `ARCH.md` — guardrails.
- Не менять `config/plugins/spec-gate.ts` в этом контракте: hotfix уже
  завершён в `gate-shell-hotfix-p0`.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** 0.9.0 не тегирован, не имеет contract/DoD-evidence на HEAD;
  live-плагин — local override из-за `shell`-бага. Oclab не может пиновать
  floating 0.9.0.
- **Решение:** 0.9.1 — patch release: hotfix + version/changelog/readme +
  manifest + evidence + tag. Тег и approve — только человек.
- **Отвергнутые альтернативы:**
  - Сразу 0.10.0 — смешивает hotfix и новые фичи, затрудняет pin/rollback.
  - Оставить 0.9.0 без тега — Oclab и live не имеют стабильной точки.
- **Последствия:** предсказуемый pin; evidence на теге; повторная установка
  live возвращает managed-плагин.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

- `VERSION` — ровно `0.9.1` (без префикса `v`).
- `CHANGELOG.md` — секция `## [0.9.1] — 2026-12-02`:
  - Fixed: native `shell`/`opencode_session_move` non-file classification;
  - Verification: test counts, `kit.py build --check`, install verify;
  - Compatibility: OpenCode 2.4.3 live; 2.2.5 baseline; OMOS 3.0.6 live,
    3.0.8 tested upstream.
- `README.md` — строка версии/совместимости; не переписывать docs.
- `MANIFEST.json` — результат `python3 config/tools/gov/kit.py build`;
  руками не редактировать.

### Ограждение `scope` — машинный мандат записи (GOV-1)

```scope
{
  "allow": [
    "VERSION",
    "CHANGELOG.md",
    "README.md",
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
- **Символика:** не требуется.
- **Команды доказательства:**
  ```bash
  node --test config/plugins/__tests__/spec-gate.test.ts
  python3 -m pytest config/bin/tests -q
  python3 config/tools/gov/kit.py build --check
  python3 config/bin/docs-lint
  python3 config/tools/gov/check_portability.py config
  python3 config/tools/gov/check_portability.py paths
  python3 config/tools/gov/check_portability.py agents
  python3 config/tools/gov/check_portability.py skills
  python3 config/tools/gov/check_portability.py install
  ```
- **Владение тяжёлым прогоном:** `pytest` — один раз, под
  `~/.config/opencode/bin/heavy`; не параллельно с hotfix lane.

---

## Раздел 5. Definition of Done (чек-лист)

- [ ] `gate-shell-hotfix-p0` merged; `shell`/`session_move` regression зелёный.
- [ ] `VERSION=0.9.1`; CHANGELOG/README синхронизированы.
- [ ] `MANIFEST.json` пересобран; `build --check` clean.
- [ ] Все DoD-чеки exit 0; `dod-run` выполнен на чистом worktree.
- [ ] `verify/**` закоммичен; approval спеки получен человеком.
- [ ] Тег `0.9.1` поставлен человеком.
- [ ] Live-плагин managed, `install.sh --verify` clean.

```dod
{
  "checks": [
    {"id": "release-0-9-1-node", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "release-0-9-1-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "release-0-9-1-manifest", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "release-0-9-1-docs-lint", "cmd": "python3 config/bin/docs-lint"},
    {"id": "release-0-9-1-port-config", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "release-0-9-1-port-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "release-0-9-1-port-agents", "cmd": "python3 config/tools/gov/check_portability.py agents"},
    {"id": "release-0-9-1-port-skills", "cmd": "python3 config/tools/gov/check_portability.py skills"},
    {"id": "release-0-9-1-port-install", "cmd": "python3 config/tools/gov/check_portability.py install"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Результат |
|---|------|----------|-----------|
| 1 | Проверка hotfix | orchestrator | node/pytest зелёные |
| 2 | Release-файлы | orchestrator / docs-writer | VERSION/CHANGELOG/README |
| 3 | Manifest + полный CI | orchestrator | `kit.py build`, все проверки |
| 4 | Evidence + approve | человек | `dod-run`, approval |
| 5 | Tag + live reconcile | человек + orchestrator | `0.9.1`, managed plugin |

---

## Approval (одобряет только человек)

`<opencode-config>/bin/spec-approve release-0.9.1-p0` либо
`/spec-approve release-0.9.1-p0` в TUI. Агент не пишет approval и не ставит тег.
