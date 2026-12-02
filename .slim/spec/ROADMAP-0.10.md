# ROADMAP 0.10 — от 0.9.1 к 1.0

- **Статус спецификации:** `roadmap`
- **Дата:** 2026-12-02
- **Автор:** orchestrator
- **Роль файла:** индекс работ. Это **не контракт**: он не несёт
  `scope`-мандата и `dod`-контура, не даёт права писать код и не является
  обещанием поставки.
- **База:** `0.9.1` (tag `0.9.1`, evidence `8f55a78`); локальный CI зелёный
  (918 pytest, 56 TS); live self-host — 0.9.1, 44 managed + 6 overrides.
- **Интеграция:** kit публикует только generic `INTEGRATION.md` + `MANIFEST.json`;
  Oclab/bwrap-интеграция и её план ведутся в composition-слое, **не** в kit.

## 0. Состояние на входе

| Что | Факт |
|---|---|
| Kit | `VERSION=0.9.1`; активных контрактов нет (0.9.1 specs в archive); очередь пуста |
| CI | GitHub Actions `success` на 0.9.0-HEAD; локальный 0.9.1 replay — 918 pytest, 56 TS, все portability checks rc=0 |
| Live `~/.config/opencode` | 44 managed + 6 local-override; `install.sh --verify` — clean; kit 0.9.1 |
| Live overrides | `orchestrator_append.md`, 5 custom appends (`docs-writer`, `cpp-expert`, `python-expert`, `math-verifier`, `ml-expert`); плагин и `docs-lint` — managed |
| Release | tag `0.9.1` на evidence-коммите `8f55a78`; `0.9.0` остаётся историческим |
| Процесс 0.9.0 | закрыт по чек-листу `ROADMAP-0.9.md` под `GATE-OFF`, без контракта и `verify/<id>.json` на HEAD |
| Процесс 0.9.1 | контракты + human approve + `dod-run` + evidence + tag; live reconcile выполнен |
| 1.0-ассеты | нет `LICENSE`, нет `ARCH.md` кита |
| Документация | `docs/**` содержит pre-0.8.0 тексты (GOV-2, правит человек); `docs-fresh` не в CI |

## 1. Что осталось исправить

### 1.1. Non-file MCP/tool policy — P0

**Исправлено в 0.9.1.** `shell` и `opencode_session_move` добавлены в
`NON_FILE_WRITER_TOOLS`; regression-тесты зелёные; live-плагин снова managed
(`plugins/spec-gate.ts`, hash `957cf922…`). Тег `0.9.1` на evidence `8f55a78`.

**Осталось.** Любой non-file tool вне allowlist по-прежнему блокируется в
gated-проекте: `jupyter_*` (включая `execute_cell`/`use_notebook`), `hf_*`,
`arxiv_*`, `context7_*`, `gh_grep_*`, вероятно `opencode_*`/`automation_*`.
Это следует из порядка `evaluate()`: read-only allowlist → извлечение путей →
`NON_FILE_WRITER_TOOLS`/memory → fail-closed. Для конфигурации с MCP это
регрессия UX.

**Решение требует выбора:**
- либо явный **project allowlist** non-file tools (default-deny), например
  `.slim/gate.json`/`ARCH.md` policy, с аудитом;
- либо ослабить fail-closed до «блокировать неизвестные writer-like имена»,
  оставив явный allowlist для остальных;
- native `shell`/Code-Mode остаются документированным bypass.

**Acceptance:** тест с representative MCP (`jupyter`/`hf`/`arxiv`/`context7`/
`gh_grep`); неизвестный writer по-прежнему fail-closed; ADR о политике
non-file tools; live-smoke в gated-проекте; `kit.py build --check`.

### 1.2. Release 0.9.1 — DONE

Tag `0.9.1` на evidence-коммите `8f55a78`; `gate-shell-hotfix-p0` — 3/3,
`release-0.9.1-p0` — 9/9; live reconcile выполнен (44 managed + 6 overrides).
Both specs retired в `.slim/spec/archive/`. Следующий релиз 0.10 должен
повторить тот же процесс: контракт → human approve → `dod-run` → evidence →
tag; без `GATE-OFF` на релизном прогоне.

### 1.3. Миграция manifest-less target — P1

**Факт.** Live-конфиг не имел `.spec-gate-kit/manifest.json`; полный план дал
32 conflict-unmanaged, и установка потребовала 18 флагов `--replace` + 7
`--keep-local`. Это работает, но хрупко: легко забыть файл, трудно
ревьюить, нет переносимого migration-плана.

**Предложение:** `install.sh --plan migration.json` (классификация и решения)
+ `--apply-plan migration.json`; либо `--adopt --replace-conflicts` с явным
планом и `--backup`. Default остаётся fail-closed, никакого «перезаписать всё
молча». Acceptance: миграция representative manifest-less snapshot одной
командой; тест на конфликт/override/rollback; документация.

### 1.4. Продуктовые и инфраструктурные долги — P1/P2

- **`pilot-adoption-p0`** — первый реальный пилот вне `optflow-seg`; трение,
  отчёт, список фиксов. Без него 1.0 преждевременен.
- **`evidence-namespace-p0`** — `verify/<slug>/<id>.json` + dual-read legacy +
  copy-only миграция; закрывает плоский store и cross-lane same-id.
- **`supply-hardening-p0`** — flock для параллельного `apply`,
  `--empty-trash`, политика lockfile/`--frozen`, решение по case-insensitive
  FS.
- **`lane-followups-p0`** — `spec-preflight` читает lane policy; cleanup
  removed-lane legacy.
- **`appends-math-p1`** — решить, является ли LaTeX-блок частью custom
  appends или только AGENTS/skill. Сейчас kit custom appends его не содержат,
  live держит 5 локальных override; нужен шаблон/merge-политика, иначе
  обновление appends меняет поведение агентов.
- **`docs-assurance-p0`** — `docs-fresh` в CI; optional DoD для
  `profile: release`; решение по ADR-контенту; убрать исторические
  формулировки README.
- **`supply-restructure-p0`** — file↔directory restructure: repair/миграция
  или формальное «не поддерживаем».
- **`release-1.0-p0`** — `LICENSE`, `ARCH.md` кита, политика совместимости
  CLI/схем, deprecation, upgrade/uninstall, security-model statement,
  синхронизация docs.

## 2. Приоритеты и порядок

| P | Slug | Результат | Размер | Зависит от |
|---|---|---|---|---|
| P0 | `gate-mcp-policy-p0` | ADR + project allowlist non-file tools; MCP не блокируются молча | M | 0.9.1 |
| P1 | `install-migration-p0` | plan-file миграция manifest-less target | M | 0.9.1 |
| P1 | `pilot-adoption-p0` | первый пилот + отчёт о трении | M | 0.9.1 |
| P1 | `evidence-namespace-p0` | namespaced `verify/` + dual-read | L | pilot feedback |
| P1 | `supply-hardening-p0` | flock, trash, lockfile, FS policy | M | — |
| P1 | `lane-followups-p0` | preflight lane policy + legacy cleanup | M | — |
| P1 | `workspace-boundary-p0` | V2 `permissions`/`policies` + plugin: external read `ask`, external edit hard deny, `session.move` — единственный способ сменить writable-корень; тест-матрица | M | 0.9.1 |
| P1 | `integration-manifest-p0` | Generic consumer-интерфейс kit: `INTEGRATION.md` + `MANIFEST.json` (packs, paths, env, version, plugin discovery), без Oclab/bwrap-специфики | S/M | 0.9.1 |
| P2 | `appends-math-p1` | политика LaTeX в appends/AGENTS | S | — |
| P2 | `docs-assurance-p0` | docs-fresh в CI, ADR, release profile | S/M | — |
| P2 | `supply-restructure-p0` | file↔dir решение/миграция | M/L | — |
| P2 | `release-1.0-p0` | LICENSE/ARCH, compat/deprecation, upgrade/uninstall | M | P0/P1 закрыты |
| P3 | внешние | Oclab и Napalm — отдельные проекты/слои; kit их не планирует и не содержит их кода | — | внешние проекты |

**Порядок волн:**

1. **0.9.1 — DONE:** tag `0.9.1` @ `8f55a78`; evidence 3/3 + 9/9; live reconcile.
2. **0.10:** `gate-mcp-policy-p0` + `install-migration-p0` +
   `workspace-boundary-p0` + `integration-manifest-p0`; затем `pilot-adoption-p0`.
3. **0.11:** `evidence-namespace-p0`, `supply-hardening-p0`,
   `lane-followups-p0` — можно тремя lane, write scopes не пересекаются.
4. **0.12:** `appends-math-p1`, `docs-assurance-p0`,
   `supply-restructure-p0`.
5. **1.0:** `release-1.0-p0` + внешние; только после пилота и закрытых P0.

## 3. Правила работы

- Каждый пункт начинается с draft-спеки в `.slim/spec/`, получает
  человеческий approve и только затем `scope`-мандат.
- `DONE` — только через `verify/<id>.json` на чистом worktree; evidence
  коммитится. `GATE-OFF` больше не используется для релизных работ.
- Один контракт — один lane; cross-lane same-id лечится переименованием id и
  повторным DoD.
- Изменения плагина/CLI сопровождаются regression-тестом и `kit.py build`
  (MANIFEST не редактируется руками).
- Live-конфиг после фикса плагина возвращается в managed-состояние
  (`--manage` + `--replace`), а не остаётся вечным override.

## 4. Не делаем без смены threat model

HMAC-подпись approvals, второй state-файл, R6-счётчик,
full-suite-per-contract, scope-shallow/sampling как default,
Windows/case-insensitive runtime (пока документируем как неподдерживаемое),
автоматический `git worktree add/remove/merge` без человеческого
подтверждения.

## 5. Человеческие задачи

1. `docs/**` — обновить pre-0.8.0 тексты или явно принять их (GOV-2).
2. Выбрать пилотный проект (не `optflow-seg`) и разрешить установку.
3. `ARCH.md` кита и `LICENSE` — объявить политику и лицензию.
4. Решить судьбу локальных appends: оставить LaTeX-only override или
   merge-ить ролевые тексты кита.
5. Push release `0.9.1` (master + tag) when ready; remote is the trust boundary.
6. Oclab/bwrap-интеграция — отдельный composition-слой; kit публикует только
   `INTEGRATION.md`/`MANIFEST.json` и не ведёт oclab-контракт.

## 6. Критерии выхода 1.0

- Нет открытых P0; `gate-shell` закрыт, MCP-политика закрыта и покрыта тестами.
- Пилот пройден; отчёт о трении обработан.
- 1.0-контракт с DoD-evidence, тег, CHANGELOG, `LICENSE`, `ARCH.md`.
- `docs/**` синхронизирован или явно принят человеком.
- Live и пилот работают на managed supply; overrides только осознанные.
