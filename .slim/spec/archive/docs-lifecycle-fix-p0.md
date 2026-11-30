# Docs Lifecycle Fix 0 — path-boundary false positives and the kit docs hand-off

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T17:13:50.201114+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка `spec-gate-kit`; без lane
- **Task slug:** `docs-lifecycle-fix-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, писать можно только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

Финальный `@oracle` review `docs-lifecycle-p0` (0.8.0) нашёл два P1:

1. **Path-boundary false positives.** `DOCS_REF_RE` использует
   `(?<![\w/])`, но не исключает `-`/`.`; `ADR_REF_RE` не имеет границы.
   Спека, упоминающая `agent-docs/guide` или
   `project-docs/adr/0001-x`, ложно получает `docs-path`/`adr-reference`
   ERROR — контракт блокируется за путь, который не является `docs/...`.
2. **Kit docs hand-off.** `docs/**` кита (человеческая зона, GOV-2) всё ещё
   описывает pre-0.8.0 поведение: четыре Diátaxis-каталога обязательны,
   `docs-lint` требует ADR, `spec-new` разворачивает полный docs-tree. Агент
   не может править `docs/**`; hand-off не записан в `DEBT.md`.

Это патч-релиз 0.8.1: исправить false-positive и зафиксировать hand-off, не
меняя docs-policy/freshness поведение.

### 1.2 Цели

- **Границы regex.** `ADR_REF_RE` и `DOCS_REF_RE` не совпадают внутри более
  длинного компонента пути; добавить `(?<![\w/.\-])` к обоим.
- **Регрессии.** Спека с `agent-docs/guide` и
  `project-docs/adr/0001-x` не даёт `docs-path`/`adr-reference` ERROR; ADR
  absence остаётся WARNING.
- **DEBT hand-off.** Добавить в `DEBT.md` явный пункт: kit `docs/**` содержит
  pre-0.8.0 утверждения; человек обновляет их под GOV-2. Агент `docs/**` не
  трогает.
- **Версия 0.8.1**, CHANGELOG, README/AGENTS без изменений поведения; MANIFEST
  rebuild.
- **DoD:** targeted docs-lint tests, full docs-lint, build --check,
  spec-preflight, paths.

### 1.3 Non-goals

- Не менять `docs_policy`, `docs-fresh`, `spec-new`, `docs/**`.
- Не переписывать kit docs (human-only); только DEBT hand-off.
- Не менять gate/approvals/freshness/worktree/supply.
- Не добавлять новые docs checks.
- Не понижать ADR absence WARNING и не менять release semantics.

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** regex boundary bug и docs hand-off после 0.8.0.
- **Принятое решение:** границы `(?<![\w/.\-])` для ADR и docs regex; один
  regression test; DEBT bullet; patch 0.8.1.
  - Базовые ADR: `docs/adr/0001-gate-as-soft-guardrail.md`,
    `docs/adr/0003-derived-lifecycle-state.md`.
- **Отвергнутые альтернативы:**
  - Менять docs-lint на “ignore missing paths” — скрывает реальные ошибки;
    отклонено.
  - Править `docs/**` агентом — GOV-2; отклонено.
  - Оставить DEBT без записи — release inconsistency; отклонено.
- **Последствия:** false positive исчезает; kit docs остаются stale до
  human-правки; DEBT фиксирует долг.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `docs-lint` regexes

```python
ADR_REF_RE = re.compile(
    r"(?<![\w/.\-])docs/adr/\d+-[A-Za-z0-9._\-]+\.md"
)
DOCS_REF_RE = re.compile(
    r"(?<![\w/.\-])docs/[A-Za-z0-9._/\-]*\.[A-Za-z0-9]+"
)
```

- `agent-docs/...`, `project-docs/adr/...`, a sibling `x.docs` directory не совпадают.
- `docs/adr/0001-gate-as-soft-guardrail.md` совпадает; ADR exists → no error.
- ADR absence remains WARNING; missing referenced ADR remains ERROR.

### 3.2 Tests

`config/bin/tests/test_docs_lint.py`:

- spec body with `agent-docs/guide` and `project-docs/adr/0001-x` →
  no `docs-path`/`adr-reference` ERROR; ADR absence WARNING only.
- a real `docs/...` missing path still ERROR; existing path clean.
- raw template placeholder still ignored.

### 3.3 DEBT hand-off

Add under a docs section of `DEBT.md`:

> **Kit docs (`docs-lifecycle-p0`, 0.8.0):** `docs/**` still describes the
> pre-0.8.0 behavior (four mandatory Diátaxis dirs, ADR-required, full
> `spec-new` tree). `docs/**` is GOV-2/human-only; a human must update or
> explicitly accept the stale text. This is a hand-off, not an agent task.

### 3.4 Version

- `VERSION` 0.8.1; `CHANGELOG.md` 0.8.1 Fixed/DEBT; README version line if
  present; MANIFEST rebuild (docs-lint changed).
- `README`/`AGENTS`/orchestrator behavior unchanged; no need to rewrite docs
  sections.

### 3.5 Scope fence

```scope
{
  "allow": [
    "config/bin/docs-lint",
    "config/bin/tests/test_docs_lint.py",
    "DEBT.md",
    "CHANGELOG.md",
    "README.md",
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

`docs/**` remains human-owned. `MANIFEST.json` is regenerated after the
docs-lint change.

## Раздел 4. Evidence Path

- **Сценарии:**
  1. Regex unit: `agent-docs/guide`, `project-docs/adr/0001-x`,
     a sibling `x.docs` directory ignored; real docs path checked.
  2. `docs-lint` full kit rc0; `docs-lint --spec` rc0.
  3. Full pytest; build --check; preflight; paths.
  4. DEBT entry exists; VERSION 0.8.1; MANIFEST 0.8.1.
- **Численный свип:** none.
- **Владелец тяжёлого прогона:** один; pytest only.

## Раздел 5. Definition of Done

- [ ] Regex boundaries updated; regression test added.
- [ ] DEBT hand-off entry added.
- [ ] VERSION 0.8.1, CHANGELOG, README version, MANIFEST rebuilt.
- [ ] Full pytest, docs-lint full/spec, preflight, paths, build --check green.
- [ ] DoD at clean HEAD, evidence committed, retire.

```dod
{
  "checks": [
    {"id": "docs-lifecycle-fix-p0-pytest", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 -m pytest config/bin/tests -q"},
    {"id": "docs-lifecycle-fix-p0-docs-lint", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/docs-lint"},
    {"id": "docs-lifecycle-fix-p0-preflight", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/spec-preflight --spec docs-lifecycle-fix-p0"},
    {"id": "docs-lifecycle-fix-p0-build", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/kit.py build --check"},
    {"id": "docs-lifecycle-fix-p0-paths", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/check_portability.py paths"}
  ]
}
```

## Раздел 6. Автономные фазы

1. Regex + tests + DEBT; VERSION/CHANGELOG/MANIFEST.
2. DoD at clean HEAD; evidence; retire.
