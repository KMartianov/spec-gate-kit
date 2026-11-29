# Managed Supply 0 — манифест поставки: inspect / apply / verify / adopt

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-29T12:08:46.040966+00:00 (human)
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка репозитория `spec-gate-kit` (без отдельного worktree)
- **Task slug:** `managed-supply-p0`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

Текущий `install.sh` копирует `config/**` в target («drop-in mirror») и при
конфликте делает `.bak`. У этого три дефекта:

1. **Нет provenance.** Нельзя отличить «файл поставлен китом и не менялся» от
   «локальная правка» и от «файл появился из другой версии».
2. **Обновление затирает локальные правки.** `cp -p` перезаписывает всё, кроме
   случая, когда файл побайтово совпал.
3. **Нет проверки дрейфа.** После установки никто не может ответить, какие
   managed-файлы изменились, какие исчезли, какие лишние.

Дополнительно: 12 файлов в рабочем дереве потеряли executable bit
(`755 → 644`), и текущий `cp -p` размножает это в target. Манифест должен
фиксировать режим явно (`0755` для CLI), а не наследовать случайное состояние
рабочего дерева.

### 1.2 Цели

- Ввести **source-манифест** (`MANIFEST.json`) и **installed-манифест**
  (`<target>/.spec-gate-kit/manifest.json`).
- Ввести CLI `plan / apply / verify / adopt` с явными конфликтами и без
  «тихого» `--force`.
- Чётко разделить **managed** (ядро кита), **optional pack** (skills/agents) и
  **project-owned** (AGENTS.md, ARCH.md, `.slim/spec/**`, `verify/**`, `docs/**`,
  машинные JSON).
- Манифест пишется **последним**; при сбое старый манифест сохраняется.
- `install.sh` по умолчанию только **показывает план**; запись — `--apply`.

### 1.3 Non-goals (категорически не менять)

- Семантика `spec-gate`: `deny` остаётся глобальным, `docs/**` — immutable,
  approvals — human-only. Контракт **не меняет** `config/plugins/spec-gate.ts`.
- Lifecycle (retire/brief/aging), docs lifecycle, worktree approvals — отдельные
  контракты. Здесь их нет.
- `docs/**` не трогается (GOV-2), `config/command/**` не трогается.
- Физический перенос `config/{bin,plugins,templates,...}` в `config/core` и
  `config/packs` **откладывается**: логическое разделение задаётся `kit.json`
  (`packs.*.source/include/target`). Это сохраняет пути тестов и уменьшает diff;
  физическая раскладка — отдельный рефакторинг после 0.3.0.
- Не менять `.slim/spec/**` существующих контрактов; их архив — отдельное
  действие Phase 0.

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст и проблема:** `install.sh` не различает managed и project-owned
  файлы; обновление не безопасно; нет проверки дрейфа.
- **Принятое решение:** managed supply по образцу Napalm (манифест и процедура
  обновления managed supply в проекте `optflow-seg`): source-манифест с SHA-256,
  installed-манифест, план изменений, явное применение, manifest last,
  конфликты — только по именованным путям.
- **Базовый ADR:** `docs/adr/0002-external-approval-records.md` (внешние
  артефакты как источник проверяемых фактов), `docs/adr/0001-gate-as-soft-guardrail.md`
  (честная граница: хеши — детектор дрейфа, не безопасность).
- **Отвергнутые альтернативы:**
  - Оставить `.bak` и `--force` — не даёт provenance и не ловит дрейф.
  - Симлинки target → source — непереносимо, ломает target при перемещении кита.
  - Git submodule в target — тяжело и не работает для `~/.config/opencode`.
  - Полностью атомарная многофайловая замена — невозможна на живом config-каталоге;
    принимаем manifest-last + re-inspect после сбоя.
  - Физический `config/core` + `config/packs` сразу — лишний diff, не влияет на
    семантику managed supply; отложено.
- **Последствия:**
  - Позитивные: локальные правки не теряются; обновление воспроизводимо;
    `verify` отвечает на вопрос «что дрейфует»; project-owned файлы не входят в
    план удаления/записи.
  - Негативные / риски: больше кода и тестов; многофайловая установка не
    транзакционна; манифест можно переписать тем же uid — это не граница
    безопасности.

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `kit.json` — описание поставки

Файл в корне кита. Для текущей раскладки (без физического reorg):

```json
{
  "schema_version": 1,
  "packs": {
    "core": {
      "source": "config",
      "target": ".",
      "include": [
        "plugins/spec-gate.ts",
        "bin/*",
        "templates/**",
        "command/**",
        "tools/gov/**"
      ],
      "exclude": [
        "bin/tests/**",
        "**/__pycache__/**",
        "**/*.pyc",
        "**/.pytest_cache/**"
      ]
    },
    "skills": {
      "source": "config/skills",
      "target": "skills",
      "include": ["**"],
      "exclude": ["**/__pycache__/**", "**/*.pyc"]
    },
    "agents": {
      "source": "config/oh-my-opencode-slim",
      "target": "oh-my-opencode-slim",
      "include": ["*.md"],
      "exclude": []
    }
  },
  "executable": ["bin/*"],
  "project_owned": [
    "AGENTS.md",
    "ARCH.md",
    "PROJECT.md",
    "README.md",
    "VERSION",
    ".slim/spec/**",
    "verify/**",
    "docs/**",
    "documentation/**",
    "data/**",
    ".agent/**",
    ".slim/drafts/**",
    "opencode.json",
    "oh-my-opencode-slim.json",
    "cli.json",
    "tui.json",
    "dcp.jsonc"
  ]
}
```

Правила:

- `source` — каталог внутри кита; `target` — префикс в целевом каталоге.
- Файлы обходятся рекурсивно; `include`/`exclude` матчатся относительно
  `source` по glob-семантике `spec_scope.glob_match` (`**` — целый компонент).
- Если `include` указывает файл — включается только он; если каталог/glob —
  рекурсивно.
- `executable` — target-паттерны, для которых mode принудительно `0755`
  независимо от mode источника. Это лечит `755 → 644`.
- `project_owned` — информационный список. Он не расширяет managed set и не
  даёт права писать; он нужен для отчёта и для проверки, что supply не
  пытается управлять проектом.
- Default selection — только `core`. `skills` и `agents` — optional packs.

### 3.2 `MANIFEST.json` — схема

Source-манифест (`kind=source`) и installed-манифест (`kind=installed`) используют
одну схему. Source не содержит `target.path`/`installed_at`; installed — содержит.

```json
{
  "schema_version": 1,
  "kind": "installed",
  "kit": {
    "name": "spec-gate-kit",
    "version": "0.3.0"
  },
  "source": {
    "kind": "checkout",
    "commit": "<40-hex или null>",
    "dirty": false
  },
  "target": {
    "path": "/home/user/.config/opencode",
    "layout": "opencode"
  },
  "installed_at": "2026-11-29T12:00:00+00:00",
  "selection": ["core", "skills"],
  "files": {
    "plugins/spec-gate.ts": {
      "sha256": "<64-hex>",
      "type": "file",
      "mode": "0644",
      "pack": "core",
      "source": "config/plugins/spec-gate.ts"
    },
    "bin/spec-status": {
      "sha256": "<64-hex>",
      "type": "file",
      "mode": "0755",
      "pack": "core",
      "source": "config/bin/spec-status"
    },
    "skills/simplify/SKILL.md": {
      "sha256": "<64-hex>",
      "type": "file",
      "mode": "0644",
      "pack": "skills",
      "source": "config/skills/simplify/SKILL.md"
    }
  },
  "symlinks": {
    ".claude/skills": {
      "target": "../.agents/skills",
      "pack": "skills"
    }
  },
  "local_overrides": [],
  "manifest_note": "hashes confirm bytes, not authenticity"
}
```

Нормативные поля:

- `schema_version` — версия схемы; неизвестная → отказ и явная миграция.
- `kind` — `source | installed`.
- `source.commit`/`source.dirty` — provenance; `dirty=true` означает, что commit
  не описывает все байты.
- `files` — map target-путь → запись. Target-путь всегда POSIX-relative, без
  `..`, без абсолютного пути.
- `sha256` — SHA-256 точных байтов. Для `type=symlink` хешируется строка
  `target`, а сравнение идёт по `readlink`.
- `mode` — `0644` или `0755`; для `symlink` отсутствует.
- `type` — `file | symlink`. Каталоги не перечисляются; создаются как родители.
- `local_overrides` — target-пути, которые проект сознательно оставил
  локальными. Supply их больше не трогает.
- Сам манифест **не хешируется** и не входит в `files`: это bootstrap-якорь.
  Повреждённый/неизвестный манифест = неизвестный baseline → `--adopt`, не
  догадка.

### 3.3 CLI

`install.sh` — тонкая обёртка; вся логика в `config/tools/gov/kit.py`.

```bash
bash install.sh --target DIR                 # plan only (default), ничего не пишет
bash install.sh --target DIR --inspect      # то же, human-readable
bash install.sh --target DIR --json         # JSON plan
bash install.sh --target DIR --apply        # записать только чистый план
bash install.sh --target DIR --verify       # проверить дрейф
bash install.sh --target DIR --adopt        # явная миграция без манифеста
bash install.sh --target DIR --select core,skills
bash install.sh --target DIR --replace PATH # разрешить конкретный конфликт
bash install.sh --target DIR --keep-local PATH
bash install.sh --target DIR --backup
bash install.sh --target DIR --prune        # remove-candidates → trash/
```

Прямой CLI:

```bash
python3 config/tools/gov/kit.py build [--root .] [--out MANIFEST.json] [--check] [--json]
python3 config/tools/gov/kit.py plan  --target DIR [--source-root .] [--manifest MANIFEST.json] [--select ...] [--json]
python3 config/tools/gov/kit.py apply --target DIR ... [--replace PATH] [--keep-local PATH] [--backup] [--prune]
python3 config/tools/gov/kit.py verify --target DIR [--manifest MANIFEST.json] [--json]
python3 config/tools/gov/kit.py adopt --target DIR ...
```

Exit codes (нормативно):

| Код | Значение |
|---|---|
| `0` | чисто, изменений нет |
| `1` | план содержит изменения, ничего не записано |
| `2` | blocked/conflict/небезопасное состояние |
| `3` | apply частично не удался; манифест не записан |

`--target` обязателен; `target == source` и target внутри source запрещены.
`--help` обязателен. `--json` печатает один объект с `plan`, `summary`,
`target`, `manifest_kind`.

### 3.4 Классификация плана

Для каждого target-пути источник сравнивается с installed-манифестом и
фактическим объектом:

| Состояние | Условие | Действие |
|---|---|---|
| `clean` | hash/mode/type совпадают | ничего |
| `add` | файла нет, в installed-манифесте нет | создать |
| `restore` | был в installed, файла нет | восстановить |
| `upgrade` | текущий hash = installed hash, но ≠ source | заменить (локальной правки нет) |
| `conflict-local` | текущий hash ≠ installed и ≠ source | **стоп**, нужен `--replace`/`--keep-local` |
| `conflict-unmanaged` | файл есть, installed-записи нет | **стоп**, не затирать |
| `mode-drift` | hash совпадает, mode нет | исправить mode |
| `type-mismatch` | file/dir/symlink не совпал | **blocked** |
| `remove-candidate` | был в installed, исчез из source, hash совпадает | по умолчанию `keep`; `--prune` → trash |
| `remove-modified` | исчез из source, hash не совпадает | **blocked**, не удалять |
| `local-override` | путь в `local_overrides` | info, не трогать |
| `extra` | файл под managed root, но не в манифесте | info; ERROR только с `--strict` |
| `blocked` | unsafe path, symlink-родитель, project-owned target, битый manifest | **blocked** |

Правило: **локальная правка всегда важнее обновления**. Автоматического
`--force` нет; `--replace PATH` называется по пути. `--keep-local PATH` убирает
путь из managed set и добавляет в `local_overrides`; дальнейшие обновления по
нему только информируют.

### 3.5 Алгоритм apply

```
plan = build_plan(source_manifest, installed_manifest, target, selection)
if plan has blocked or unresolved conflicts:
    print plan; exit 2

for item in plan.actions:
    recheck: lstat target, type, current hash == plan.precondition
    if mismatch: abort(partial); do not write manifest
    mkdir parents (refuse symlink ancestor)
    write temp in same dir; fsync; chmod; os.replace
    read back; hash must equal source
    if symlink: temp symlink + replace; readlink check
    if remove: move to .spec-gate-kit/trash/<UTC>/<path>

verify all intended managed bytes
write installed manifest atomically (temp + fsync + replace) LAST
```

Инварианты:

- манифест пишется **последним**; при сбое старый манифест остаётся;
- многофайловая установка не атомарна; частичный сбой печатает точные пути,
  следующий `--inspect` увидит расхождение и потребует решения;
- preconditions перепроверяются непосредственно перед каждой записью;
- project-owned пути никогда не входят в план удаления/записи;
- `--prune` не удаляет, а переносит в `trash/<UTC>/`; `--delete-removed` не
  вводится.

### 3.6 Source-манифест и релиз

- `kit.py build --check` собирает манифест из `kit.json` и сравнивает с
  `MANIFEST.json`; расхождение — ошибка CI.
- Генерация детерминирована: сортировка target-путей, `json.dumps(...,
  sort_keys=True, indent=2)` + завершающий `\n`, без timestamp.
- Для checkout: `source.kind=checkout`, commit, `dirty`; для релизного tarball:
  `source.kind=release`, версия; `MANIFEST.json` уже внутри.
- `--from-source` разрешает установку из checkout, но честно пишет `dirty=true`.
- `VERSION` и `kit.version` должны совпадать; `schema_version` проверяется до
  любых записей.

### 3.7 Adoption и миграция

Сценарий «старый `install.sh` уже что-то скопировал, манифеста нет»:

1. `--adopt` строит план по managed-путям, не трогая project-owned.
2. Совпало с source → `adopt` (запись в манифест без перезаписи).
3. Отличается → `conflict-unmanaged`; нужен `--replace` или `--keep-local`.
4. Отсутствует → `add`.
5. Только после решений пишется installed-манифест; никакой тихой замены.

Старый `--force` не сохраняется как «перезаписать всё»: он либо удаляется, либо
требует явного `--replace` по путям. `.bak` больше не является скрытым
поведением: только `--backup`.

Миграция схемы: `schema_version` неизвестен/повреждён → `--adopt` или отдельная
явная команда; никакого автоматического «дочитать как v1».

### 3.8 Project-owned и `ARCH.md`

`ARCH.md` — project-owned policy, не часть поставки:

- `config/templates/ARCH.md` создаётся как шаблон; установщик **не** создаёт и
  **не** перезаписывает `ARCH.md` в target.
- В шаблоне — необязательный фенс `kit-policy` с полями `delivery`, `lane`,
  `docs`, `retention`; его читают будущие project-tools, не установщик.
- `AGENTS.md`, `opencode.json`, `oh-my-opencode-slim.json`, `cli.json`, `tui.json`,
  `dcp.jsonc` остаются project-owned; source supply их не содержит.

### 3.9 Ограждение `scope` — машинный мандат записи (GOV-1)

```scope
{
  "allow": [
    "install.sh",
    "kit.json",
    "MANIFEST.json",
    "README.md",
    "VERSION",
    "CHANGELOG.md",
    ".gitignore",
    ".github/workflows/ci.yml",
    "config/tools/gov/kit_manifest.py",
    "config/tools/gov/kit.py",
    "config/tools/gov/check_portability.py",
    "config/bin/tests/test_kit_manifest.py",
    "config/bin/tests/test_kit_install.py",
    "config/templates/ARCH.md"
  ],
  "deny": ["docs/**", "config/command/**", "**/approvals/**", "**/audit/**", "**/*.db"]
}
```

## Раздел 4. Evidence Path

- **Стратегия:** `verification-planning`; stdlib-only, pytest, temp targets под
  `tmp_path`/`/tmp/opencode`, без сети и без записи в живой
  `~/.local/share/opencode`.
- **Ключевые инварианты для тестов:**
  1. `build` детерминирован; `--check` ловит расхождение.
  2. Пустой target → `add`; `--apply` → `--verify` clean; повторный `apply` → `clean`.
  3. Локальная правка managed-файла → `conflict-local`; apply отказывает.
  4. Upgrade: installed hash = старая версия, source = новая → `upgrade`; apply заменяет.
  5. `--keep-local` → `local_overrides`; следующее обновление не трогает.
  6. `--replace` + `--backup` → замена и backup.
  7. Пропавший managed-файл → `restore`.
  8. File/dir/symlink mismatch → `blocked`.
  9. `../`, абсолютный путь, symlink-родитель → `blocked`.
  10. Битый/неизвестный манифест → отказ; `--adopt` явный.
  11. Нет манифеста, файлы есть → `adopt`/`conflict-unmanaged`; ничего не перезаписано.
  12. Remove-candidate по умолчанию `keep`; `--prune` → trash; modified не удаляется.
  13. `mode-drift` на `755 → 644` исправляется.
  14. Инъекция сбоя в `os.replace` → манифест не записан, partial report.
  15. Project-owned путь в source → `blocked` (ошибка supply).
  16. Selection: невыбранный pack не устанавливается.

## Раздел 5. Definition of Done (чек-лист)

- [ ] `kit.json` покрывает core и optional packs; project-owned пути в managed set не попадают
- [ ] `MANIFEST.json` детерминирован; `kit.py build --check` чистый
- [ ] `plan/apply/verify/adopt` реализованы; конфликты не затираются; `local_overrides` работают
- [ ] манифест пишется последним; частичный сбой не оставляет новый манифест
- [ ] `install.sh` по умолчанию только plan; `--apply/--verify/--adopt/--help` работают
- [ ] `check_portability.py install` переведён на новый installer и зелёный
- [ ] Тесты из §4 зелёные; CI обновлён
- [ ] README/CHANGELOG/VERSION обновлены; `docs/**` не тронут
- [ ] Семантика `deny`/`docs`/approvals не изменена

```dod
{
  "checks": [
    {"id": "managed-supply-p0-pytest", "cmd": "python3 -m pytest config/bin/tests/test_kit_manifest.py config/bin/tests/test_kit_install.py -q"},
    {"id": "managed-supply-p0-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "managed-supply-p0-install", "cmd": "python3 config/tools/gov/check_portability.py install"},
    {"id": "managed-supply-p0-portability", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "managed-supply-p0-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "managed-supply-p0-docs-lint", "cmd": "python3 config/bin/docs-lint --spec managed-supply-p0"}
  ]
}
```

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Ожидаемый результат |
|---|------|----------|---------------------|
| 1 | `kit.json` + `kit_manifest.py` + `MANIFEST.json` + `build --check` | `@python-expert` | source-манифест и детерминированная проверка |
| 2 | `plan`/`verify` + classification + path safety | `@python-expert` | read-only plan, JSON, exit codes |
| 3 | `apply`/`adopt`/`prune` + conflict resolution | `@python-expert` | атомарные записи, manifest last, local overrides |
| 4 | `install.sh` wrapper, `check_portability install`, CI, README/CHANGELOG/VERSION | orchestrator + `@fixer` | сквозной smoke, документация, релиз 0.3.0 |

---

## Approval (одобряет только человек)

Одобрение — **исключительно человеческое** действие:
`~/.config/opencode/bin/spec-approve managed-supply-p0` либо
`/spec-approve managed-supply-p0` в TUI. Агент не пишет артефакт одобрения сам
и не имеет права менять статусную строку на `approved`.

Валидное одобрение (`spec-approve`) — это:
1. флип статусной строки спеки на `approved`;
2. штамп `- **Утверждено:** <ISO8601> (human)`;
3. хеш (sha256) **пост-флип** содержимого спеки;
4. запись `approvals/<sha256(корня)[:16]>/<sha256(пути спеки)[:16]>-<slug>.json`.

Правка спеки после одобрения меняет хеш и **инвалидирует approval** — требуется
переодобрение человеком.
