# agents pack: интеграция с внешним OMOS 3.0.8

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T20:05:00.110740+00:00 (human)
- **Дата создания:** 2026-12-01
- **Автор:** orchestrator
- **Целевая ветка / worktree:** `master`
- **Task slug:** `agents-upstream-sync-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в
> `.slim/spec/**` и `.slim/drafts/**`. Утверждает **человек**.

---

## Раздел 1. Цели и границы (Scope)

### Цели

Привести `agents`/`skills` packs к интеграции с **внешним**
`oh-my-opencode-slim` 3.0.8, а не к его частичному вендорингу:

- `agents` по умолчанию — только built-in appends:
  `orchestrator`, `explorer`, `oracle`, `fixer`, `council`;
- `agents-custom` — optional pack для `docs-writer`, `cpp-expert`,
  `python-expert`, `math-verifier`, `ml-expert`;
- `custom-agents.example.json` с `inheritModelFrom: "orchestrator"` — чтобы
  custom appends не были инертны;
- убрать из kit копии upstream bundled skills:
  `clonedeps`, `codemap`, `deepwork`, `oh-my-opencode-slim`, `reflect`,
  `simplify`, `verification-planning`, `worktrees`;
- `skills` оставить kit-specific: `communication`, `synthesis`, `handoff`,
  `spec-gate`;
- `skills-local` — optional: `project-brief`, `ml-experiment`,
  `scientific-python`, `notebook-verify`, `cpp-python-interop`,
  `sympy-verify`;
- параметризовать local-only пути (`~/ml_base`, `uv-ml-base`) и заменить
  `librarian` на `explorer`;
- добавить dependency warning: `agents` требует `skills`; `agents-custom`
  требует custom config;
- добавить `check_portability agents`/`skills` и тесты;
- обновить README/DEBT/CHANGELOG/VERSION/MANIFEST.

### Non-goals

- Не менять core `plugins/spec-gate.ts`, `bin/spec-*`, `spec_scope.py`.
- Не редактировать upstream OMOS.
- Не писать `AGENTS.md`, `opencode.json`, `oh-my-opencode-slim.json` в target
  автоматически.
- Не добавлять `noesis`/`invar`/`marp` в default.
- Не менять live `~/.config/opencode` этим контрактом.
- Не трогать `docs/**`.
- Не реализовывать namespaced evidence, lockfile, HMAC, release 1.0.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** OMOS 3.0.8 — внешняя система. Её built-ins:
  `orchestrator`, `explorer`, `oracle`, `designer`, `fixer`, `observer`,
  `council`, `councillor`; `librarian` — alias на `explorer`.
  `docs-writer`, `cpp-expert`, `python-expert`, `math-verifier`, `ml-expert` —
  custom agents, требующие `model`/`inheritModelFrom`. OMOS уже поставляет
  bundled skills; user `skills/<name>/SKILL.md` shadow’ит bundled.
- **Решение:** kit — тонкий integration layer. Default packs не вендорят
  upstream agents/skills. Built-in appends отделены от custom; local science
  skills вынесены в optional local pack.
- **Отвергнутые альтернативы:**
  - оставить 10 appends в default — 5 инертны без custom config;
  - оставить bundled skills в kit — они shadow’ят актуальные upstream;
  - автоматически писать `oh-my-opencode-slim.json` — project-owned.
- **Последствия:** default install проще и безопаснее; custom-роли требуют
  явного merge; local skills не ставятся по умолчанию.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `kit.json`

```json
"agents": {
  "source": "config/oh-my-opencode-slim",
  "target": "oh-my-opencode-slim",
  "include": [
    "orchestrator_append.md",
    "explorer_append.md",
    "oracle_append.md",
    "fixer_append.md",
    "council_append.md"
  ],
  "exclude": []
},
"agents-custom": {
  "source": "config/oh-my-opencode-slim",
  "target": "oh-my-opencode-slim",
  "include": [
    "docs-writer_append.md",
    "cpp-expert_append.md",
    "python-expert_append.md",
    "math-verifier_append.md",
    "ml-expert_append.md"
  ],
  "exclude": []
},
"skills": {
  "source": "config/skills",
  "target": "skills",
  "include": ["**"],
  "exclude": ["**/__pycache__/**", "**/*.pyc"]
},
"skills-local": {
  "source": "config/skills-local",
  "target": "skills",
  "include": ["**"],
  "exclude": ["**/__pycache__/**", "**/*.pyc"]
}
```

### 3.2 Skills

Удалить из `config/skills` каталоги:

`clonedeps`, `codemap`, `deepwork`, `oh-my-opencode-slim`, `reflect`,
`simplify`, `verification-planning`, `worktrees`.

Оставить в `config/skills`:

`communication`, `synthesis`, `handoff`, `spec-gate`.

Перенести в `config/skills-local`:

`project-brief`, `ml-experiment`, `scientific-python`, `notebook-verify`,
`cpp-python-interop`, `sympy-verify`.

### 3.3 Local skill parameterization

- `~/ml_base/.venv` → «project Python environment from `ARCH.md`/`AGENTS.md`;
  fallback `python3`»;
- `uv-ml-base` → «project Jupyter kernel from `ARCH.md`/`AGENTS.md`;
  fallback `python3`»;
- `librarian` → `explorer`;
- `spec-gate` skill: `bin/spec-approve` from the current config root, not
  `~/.config/opencode/bin/spec-approve`.

### 3.4 Custom agents example

`config/templates/custom-agents.example.json`:

```json
{
  "agents": {
    "docs-writer": {
      "inheritModelFrom": "orchestrator",
      "description": "Documentation writer"
    },
    "cpp-expert": {
      "inheritModelFrom": "orchestrator",
      "description": "C++ specialist"
    },
    "python-expert": {
      "inheritModelFrom": "orchestrator",
      "description": "Python specialist"
    },
    "math-verifier": {
      "inheritModelFrom": "orchestrator",
      "description": "Independent math verifier"
    },
    "ml-expert": {
      "inheritModelFrom": "orchestrator",
      "description": "ML/CV methodology specialist"
    }
  }
}
```

`orchestrator_append.md`: убрать безусловное «delegate to @docs-writer»;
заменить на «delegate to a configured writing specialist if present; otherwise
write/continue yourself».

### 3.5 Dependencies / installer

- `install.sh` warning: `--select agents` без `skills` → warning;
- `--select agents-custom` → warning, что нужен custom config;
- `--apply` warning, если `AGENTS.md` отсутствует: merge
  `templates/AGENTS.snippet.md`;
- `--init-agents` (optional): создать `AGENTS.md` из snippet только если файла
  нет; существующий не перезаписывать.

### 3.6 Validation

`check_portability agents`:

- `agents` include = ровно 5 built-in appends;
- `agents-custom` include = ровно 5 custom appends;
- нет пересечения packs;
- `docs-writer` отсутствует в default `agents`;
- `orchestrator_append.md` ≤ 6144 байт;
- нет `librarian`, `big-pickle`, `uv-ml-base`, `~/ml_base`, author home.

`check_portability skills`:

- `config/skills` содержит только `communication`, `synthesis`, `handoff`,
  `spec-gate`;
- нет имён bundled skills;
- `config/skills-local` не содержит author home, `uv-ml-base`,
  `librarian`, `big-pickle`;
- `project-brief` имеет fallback/описание зависимости.

### 3.7 Ограждение `scope` — машинный мандат записи (GOV-1)

```scope
{
  "allow": [
    "config/oh-my-opencode-slim/**",
    "config/skills/**",
    "config/skills-local/**",
    "config/templates/**",
    "config/tools/gov/check_portability.py",
    "config/bin/tests/**",
    "kit.json",
    "install.sh",
    "MANIFEST.json",
    ".github/workflows/ci.yml",
    "README.md",
    "DEBT.md",
    "CHANGELOG.md",
    "VERSION",
    "examples/**",
    "verify/**",
    ".slim/spec/ROADMAP.md",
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

## Раздел 4. Evidence Path

- `python3 -m pytest config/bin/tests -q`
- `node --test config/plugins/__tests__/spec-gate.test.ts`
- `python3 config/tools/gov/kit.py build --check`
- `python3 config/tools/gov/check_portability.py agents`
- `python3 config/tools/gov/check_portability.py skills`
- `python3 config/bin/docs-lint`
- fresh install `core,skills,agents` + `agents-custom`; `--verify`.

---

## Раздел 5. Definition of Done

- [ ] `agents` default = 5 built-in appends; `agents-custom` = 5 custom appends.
- [ ] `docs-writer` отсутствует в default; `orchestrator_append` не обещает
  несуществующего агента.
- [ ] `custom-agents.example.json` с `inheritModelFrom` добавлен.
- [ ] `config/skills` = 4 kit-specific skills; upstream bundled skills удалены.
- [ ] `config/skills-local` = 6 local skills; параметризованы, без
  `~/ml_base`/`uv-ml-base`/`librarian`.
- [ ] `spec-gate` skill не хардкодит live-путь.
- [ ] dependency warnings/CI обновлены.
- [ ] `check_portability agents`/`skills` clean.
- [ ] tests/README/DEBT/CHANGELOG/VERSION/MANIFEST обновлены.
- [ ] fresh install `core,skills,agents` + `agents-custom` проходит.
- [ ] `docs/**` не изменялся.

```dod
{
  "checks": [
    {"id": "agents-upstream-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "agents-upstream-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "agents-upstream-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "agents-upstream-portability", "cmd": "python3 config/tools/gov/check_portability.py agents"},
    {"id": "agents-upstream-skills", "cmd": "python3 config/tools/gov/check_portability.py skills"},
    {"id": "agents-upstream-docs-lint", "cmd": "python3 config/bin/docs-lint"}
  ]
}
```

---

## Раздел 6. Фазы

| # | Фаза | Результат |
|---|------|-----------|
| 1 | Pack split | `kit.json`, built-in/custom agents, example config |
| 2 | Skills dedup | remove bundled copies, keep kit/local |
| 3 | Parameterization | local paths, librarian → explorer, spec-gate path |
| 4 | Validation | checkers, tests, CI, install smoke |
| 5 | Docs/metadata | README/DEBT/CHANGELOG/VERSION/MANIFEST |

---

## Approval (одобряет только человек)

```sh
~/.config/opencode/bin/spec-approve .slim/spec/agents-upstream-sync-p0.md
```

или в TUI:

```text
/spec-approve agents-upstream-sync-p0
```
