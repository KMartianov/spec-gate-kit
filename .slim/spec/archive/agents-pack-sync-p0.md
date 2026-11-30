# agents pack: default-usable после установки

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T18:36:50.842970+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** `master`
- **Task slug:** `agents-pack-sync-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в
> `.slim/spec/**` и `.slim/drafts/**`. Утверждает **человек**.

---

## Раздел 1. Цели и границы (Scope)

### Цели

Привести `agents` pack kit’а к состоянию, в котором он пригоден по умолчанию
после установки, а не является снимком старой машины:

- `agents` pack ставит только явно перечисленные `*_append.md`;
- убрать `librarian_append.md` (в OMOS 3 librarian слит в explorer);
- добавить `docs-writer_append.md`;
- заменить 27-килобайтный `orchestrator_append.md` на компактный
  communication/spec-gate-aware вариант (цель ≤4 KB, жёсткий CI-бюджет ≤6 KB);
- вынести подробную spec-gate-доктрину и режимы общения в skills, а не в
  always-on prompt;
- добавить `communication`, `synthesis`, `handoff`, `spec-gate` skills;
- добавить `project-brief` skill из live-конфига;
- добавить `templates/AGENTS.snippet.md` — минимальный переносимый snippet;
- обновить или явно пометить legacy снапшоты `AGENTS.md`,
  `oh-my-opencode-slim.json`, `opencode.json`, `cli.json`, `tui.json`,
  `dcp.jsonc`;
- добавить валидатор `check_portability.py agents` и тесты install/pack;
- не ставить `noesis`, `invar`, `marp` и машинные обёртки в default pack;
- обновить README/DEBT/CHANGELOG/VERSION и пересобрать `MANIFEST.json`.

### Non-goals

- Не менять `docs/**` (GOV-2).
- Не менять core-механику `config/plugins/spec-gate.ts`,
  `config/bin/spec-*`, `config/bin/spec_scope.py` — core уже прошёл 0.8.1.
- Не добавлять `noesis`/`invar`/`marp` в default `agents`.
- Не переносить машинные `bin/heavy`, `bin/clean`,
  `bin/jupyter-service-install.sh`, `bin/oc-usage`.
- Не переносить `plugins/paseo-managed-bridge`, `session-note.ts`,
  `token-tracker.tsx`.
- Не пинить модели/провайдеров в agents pack; `oh-my-opencode-slim.json`
  остаётся project-owned.
- Не автоматизировать `git worktree add/remove/merge`.
- Не реализовывать HMAC approvals, namespaced evidence, lockfile,
  case-insensitive FS — это отдельные контракты.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст и проблема:** `agents` pack использует `include: ["*.md"]`,
  поэтому вместе с актуальными appends ставит `librarian_append.md` и
  27-килобайтный `orchestrator_append.md`. Снапшоты `config/` отстали:
  OpenCode v2.0.15, preset `big-pickle`, 4 custom-агента, `librarian`,
  `uv-ml-base`. Установка `agents` pack в текущий live-конфиг откатила бы
  communication-промпт и roster.
- **Принятое решение:** pack становится явным, компактным, переносимым:
  - explicit `include` в `kit.json`;
  - compact `orchestrator_append.md`, подробности — в skills;
  - `docs-writer` в default, `noesis` — отдельный optional pack;
  - snapshots либо generic, либо legacy example;
  - `AGENTS.snippet.md` вместо попытки ставить project-owned `AGENTS.md`;
  - проверки `check_portability.py agents` + тесты.
- **Отвергнутые альтернативы:**
  - Оставить `include: ["*.md"]` и просто удалить librarian — тогда любой
    будущий stale-файл снова попадёт в установку.
  - Оставить 27 KB orchestrator append — это возвращает prompt bloat и
    дублирование spec-gate.
  - Включить `noesis-curator` в default — он зависит от большого
    `skills/noesis` и команд; default pack станет тяжёлым и хрупким.
  - Автоматически создавать `AGENTS.md` — нарушает project-owned и может
    перезаписать пользовательский файл.
- **Последствия:**
  - Позитивные: предсказуемая установка, меньше prompt, нет stale roster,
    fresh-target smoke, проще обновлять.
  - Негативные/риски: нужно поддерживать два источника (append + skills);
    `agents` зависит от `skills`; существующий live-конфиг требует
    backup/review; `docs-writer`/`communication` skills должны быть
    разрешены в `oh-my-opencode-slim.json` (project-owned).

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `kit.json` agents pack

Заменить `include: ["*.md"]` на явный список:

```json
"agents": {
  "source": "config/oh-my-opencode-slim",
  "target": "oh-my-opencode-slim",
  "include": [
    "orchestrator_append.md",
    "explorer_append.md",
    "oracle_append.md",
    "fixer_append.md",
    "council_append.md",
    "docs-writer_append.md",
    "cpp-expert_append.md",
    "python-expert_append.md",
    "math-verifier_append.md",
    "ml-expert_append.md"
  ],
  "exclude": []
}
```

`librarian_append.md` удалить из `config/oh-my-opencode-slim/`.
`noesis-curator_append.md` — только в optional `noesis` pack, не в default.

### 3.2 `orchestrator_append.md`

Новый файл ≤4 KB (CI hard cap ≤6 KB). Обязательное содержание:

- роль: workflow manager, не писатель всего;
- 5 принципов: answer first; one message = one job; reader vocabulary;
  known/inferred/not-claimed; example > rules;
- brief: reader, question, answer, 3 points, evidence, not claimed;
- указатель: в `.slim`-проекте загрузить `spec-gate` skill; подробности не
  дублировать;
- LaTeX;
- compute fence;
- honesty / R6.

Запрещено: копировать весь spec-gate, `scope`/`dod`/`GOV-*` механики,
lane-статусы, 27 KB доктрины.

### 3.3 Skills

Добавить:

- `config/skills/communication/SKILL.md` — 5 режимов, brief, 2–3 пары
  «плотно → понятно»;
- `config/skills/synthesis/SKILL.md` — сжатие отчётов субагентов: answer,
  2–4 опоры, evidence, gaps; выбросить lane/tool/status;
- `config/skills/handoff/SKILL.md` — формат сообщения агенту: цель, scope,
  ограничения, acceptance, ссылки;
- `config/skills/spec-gate/SKILL.md` — компактная процедура: когда gate
  активен, как читать `ARCH.md`, `spec-status`, `spec-approve`, `dod-run`,
  worktree lanes; ссылки на README/CLI, без копирования всей доктрины;
- `config/skills/project-brief/**` — перенести из live
  `~/.config/opencode/skills/project-brief/`.

`noesis` skill — не в default; optional pack.

### 3.4 Templates

Добавить `config/templates/AGENTS.snippet.md`:

- LaTeX;
- compute fence;
- spec-gate pointer;
- communication principles;
- без абсолютных путей, моделей и провайдеров.

`agents/README.md` (или `config/oh-my-opencode-slim/README.md`) описывает:

- поддерживаемые версии: OpenCode 2.4.x, OMOS 3.0.8 (3.0.6 best effort);
- `agents` требует `skills`;
- модели не пинятся;
- project-owned файлы не перезаписываются;
- как установить/проверить/откатить;
- что делать, если `AGENTS.md` отсутствует.

### 3.5 Snapshots

`config/AGENTS.md`:

- либо обновить: OpenCode 2.4.x, preset `main`, 6 custom-агентов,
  `docs-writer`/`noesis-curator`, актуальные Jupyter/пути;
- либо переместить в `examples/legacy/AGENTS.md` с явной пометкой
  `legacy snapshot, do not install`.

`config/oh-my-opencode-slim.json`:

- либо `main`/6 агентов, без `big-pickle`;
- либо `examples/legacy/oh-my-opencode-slim.json`.

`config/opencode.json`:

- либо современный `plugins` + env placeholders;
- либо `examples/legacy/opencode.json`.

`config/cli.json`, `tui.json`, `dcp.jsonc` — аналогично.

`kit.json#project_owned` сохраняет эти пути; installer их не ставит.

### 3.6 `docs-lint` divergence

Не переносить live-патч `.slim/docs-lint.json` в kit. Зафиксировать в
README/DEBT: kit 0.8.0 docs policy (`ARCH.md`) — единственный источник;
live-патч требует отдельного решения/контракта.

### 3.7 Валидация

Добавить `config/tools/gov/check_portability.py agents`:

- нет `big-pickle`, `librarian_append`, `uv-ml-base`, `/home/`,
  `~/ml_base`, `OPENROUTER_API_KEY` в `config/oh-my-opencode-slim/**`;
- каждый `*_append.md` соответствует известному агенту;
- `docs-writer` есть, `librarian` нет;
- prompt size budget `orchestrator_append.md` ≤6 KB hard cap;
- optional pack files не попадают в default include.

Добавить тесты:

- `config/bin/tests/test_kit_agents_pack.py` — temp target install
  `core,skills,agents`; точный набор файлов; project-owned не перезаписаны;
- `config/bin/tests/test_kit_agents_pack_manifest.py` — explicit include,
  нет librarian;
- `config/bin/tests/test_kit_agents_pack_budget.py` — prompt budget;
- `config/bin/tests/test_kit_agents_pack_dependencies.py` — agents без skills
  даёт warning/error.

### 3.8 Ограждение `scope` — машинный мандат записи (GOV-1)

```scope
{
  "allow": [
    "config/oh-my-opencode-slim/**",
    "config/skills/**",
    "config/templates/**",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim.json",
    "config/opencode.json",
    "config/cli.json",
    "config/tui.json",
    "config/dcp.jsonc",
    "config/tools/gov/check_portability.py",
    "config/bin/tests/**",
    "examples/**",
    "kit.json",
    "MANIFEST.json",
    "README.md",
    "DEBT.md",
    "CHANGELOG.md",
    "VERSION",
    "verify/**",
    ".slim/spec/notes/**"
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

- `python3 -m pytest config/bin/tests -q` — все Python-тесты, включая новые
  agents pack тесты.
- `node --test config/plugins/__tests__/spec-gate.test.ts` — TS-паритет.
- `python3 config/tools/gov/kit.py build` → `MANIFEST.json`;
  `python3 config/tools/gov/kit.py build --check`.
- `python3 config/tools/gov/check_portability.py agents` — новый чекер.
- `python3 config/bin/docs-lint` — contract-only lint без docs tree.
- Fresh-target smoke: `bash install.sh --target /tmp/... --apply --select
  core,skills,agents`, затем `--verify`; отдельный тест в pytest.
- `rg`-проверка установленного payload на banned tokens.
- 10-task human readability test (вне DoD): объяснение, решение, отчёт, план,
  handoff; считать правки человека, не баллы.

Тяжёлые команды — один владелец (этот контракт); `pytest` и `node --test` уже
являются каноническими командами kit.

---

## Раздел 5. Definition of Done (чек-лист)

- [ ] `kit.json` agents include — explicit, без `*.md`.
- [ ] `librarian_append.md` удалён; `docs-writer_append.md` добавлен.
- [ ] `orchestrator_append.md` ≤4 KB (hard cap ≤6 KB).
- [ ] `communication`, `synthesis`, `handoff`, `spec-gate`, `project-brief`
  skills добавлены.
- [ ] `templates/AGENTS.snippet.md` добавлен.
- [ ] `agents` pack README/контракт описывает версии, зависимости, model
  policy, project-owned.
- [ ] Snapshots обновлены или перемещены в legacy examples; `big-pickle`,
  `librarian`, `uv-ml-base` не остаются как «дефолт».
- [ ] `check_portability.py agents` — clean.
- [ ] Новые тесты добавлены и проходят.
- [ ] Fresh-target install `core,skills,agents` + `--verify` проходит.
- [ ] `MANIFEST.json` пересобран; `kit.py build --check` clean.
- [ ] README/DEBT/CHANGELOG/VERSION обновлены.
- [ ] `docs/**` не изменялся.
- [ ] Live `~/.config/opencode` не изменялся этим контрактом (self-host —
  отдельный `selfhost-supply-p0`).

```dod
{
  "checks": [
    {"id": "agents-pack-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "agents-pack-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "agents-pack-build-check", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "agents-pack-portability", "cmd": "python3 config/tools/gov/check_portability.py agents"},
    {"id": "agents-pack-docs-lint", "cmd": "python3 config/bin/docs-lint"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Ожидаемый результат |
|---|------|----------|---------------------|
| 1 | Pack contract | `@fixer` | `kit.json`, agents README, explicit include |
| 2 | Prompt content | `@docs-writer` + `@fixer` | compact orchestrator append, subagent appends |
| 3 | Skills/templates | `@docs-writer` | communication/synthesis/handoff/spec-gate/project-brief, AGENTS snippet |
| 4 | Snapshots | `@fixer` | generic snapshots или legacy examples |
| 5 | Validation | `@python-expert` | new tests, portability checker, install smoke |
| 6 | Docs/release metadata | `@docs-writer` | README/DEBT/CHANGELOG/VERSION, MANIFEST |

---

## Approval (одобряет только человек)

Одобрение — исключительно человеческое действие:
`~/.config/opencode/bin/spec-approve .slim/spec/agents-pack-sync-p0.md`
либо `/spec-approve agents-pack-sync-p0` в TUI.
Агент не пишет approval сам и не меняет статусную строку на `approved`.
