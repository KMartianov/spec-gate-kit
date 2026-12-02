# spec-gate-kit — портфель контрактов (индекс)

- **Статус спецификации:** `roadmap`
- **Дата создания:** 2026-11-29
- **Обновлено:** 2026-12-02
- **Автор:** orchestrator
- **Роль файла:** индекс портфеля. Это **не контракт**: он не несёт ни
  `scope`-мандата, ни `dod`-контура и не даёт права писать код.
- **План следующего цикла:** `.slim/spec/ROADMAP-0.10.md` (0.9.1 → 1.0).

## Активные

| Slug | Состояние | Назначение |
|---|---|---|
| — | — | активных контрактов нет; очередь пуста |

## Сделано (не контракты)

| Slug | Дата | Результат |
|---|---|---|
| `selfhost-supply-p0` | 2026-12-02 | Live `~/.config/opencode` переведён на managed supply 0.9.0: 43 managed + 7 local-override, `install.sh --verify` clean. Остаток — plugin override после `shell`-фикса, см. `gate-shell-hotfix-p0`/`release-0.9.1-p0` в `ROADMAP-0.10.md`. |

## Очередь

| Slug | Назначение |
|---|---|
| — | — |

## Кандидаты (не контракты)

> Кандидат — это не мандат и не обещание. Работа начинается только с отдельной
> draft-спеки и человеческого approve. Приоритет обновлён 2026-12-02 по итогам
> 0.9.0 и live-установки; подробности — `ROADMAP-0.10.md`.

| Приоритет | Slug | Суть | Размер | Блокер |
|---|---|---|---|---|
| P0 | `gate-shell-hotfix-p0` | OpenCode 2.4.3 переименовал `bash` → `shell`; добавить `shell` и `opencode_session_move` в native allowlist + regression, исправить исходник кита, вернуть live-плагин в managed | S | — |
| P0 | `release-0.9.1-p0` | Контракт + DoD-evidence + тег 0.9.1 + матрица совместимости (OpenCode 2.2.5/2.4.3, OMOS 3.0.6/3.0.8); 0.9.0 без тега и evidence на HEAD | S/M | gate-shell-hotfix |
| P0 | `gate-mcp-policy-p0` | Non-file MCP (`jupyter_*`, `hf_*`, `arxiv_*`, `context7_*`, `gh_grep_*`) блокируются fail-closed; ADR + project allowlist non-file tools | M | gate-shell-hotfix |
| P0 | `pilot-adoption-p0` | Первый реальный пилот вне `optflow-seg`: установка, `spec-new`, approve, контракт, DoD, retire; отчёт о трении и список фиксов. | M | Человек выбирает проект и разрешает установку |
| P1 | `install-migration-p0` | Plan-file миграция manifest-less target; сейчас 32 conflict-unmanaged и 18 `--replace` вручную | M | release-0.9.1 |
| P1 | `workspace-boundary-p0` | V2 `permissions`/`policies` + plugin: внешнее чтение `ask`, внешняя запись hard deny, `session.move` — единственный способ сменить writable-корень | M | release-0.9.1 |
| P1 | `integration-manifest-p0` | Generic consumer-интерфейс kit: `INTEGRATION.md` + `MANIFEST.json` (packs, paths, env, version, plugin discovery), без Oclab/bwrap-специфики | S/M | release-0.9.1 |
| P1 | `evidence-namespace-p0` | `verify/<slug>/<id>.json` + dual-read legacy + copy-only миграция; обновить `spec-status`, `dod-run`, `wave-run`, `docs-lint`, `check_portability`, CI. Закрывает плоский store и cross-lane same-id. | L | — |
| P1 | `supply-hardening-p0` | Блокировка параллельного `apply` (flock), `--empty-trash`, политика lockfile/`--frozen`, решение по case-insensitive FS. | M | — |
| P1 | `lane-followups-p0` | `spec-preflight` читает lane policy; guard/cleanup для removed-lane legacy. | M | — |
| P2 | `appends-math-p1` | Решить, входит ли LaTeX-блок в custom appends или только в AGENTS/skill; live держит 5 локальных override | S | — |
| P2 | `supply-restructure-p0` | File↔directory restructure: repair/миграция или формальное решение «не поддерживаем». | M/L | — |
| P2 | `docs-assurance-p0` | `docs-fresh` в CI; optional DoD для `profile: release`; решение по ADR-контенту; убрать историческую P1-формулировку README (wave-дедуп уже есть). | S/M | — |
| P2 | `release-1.0-p0` | Политика совместимости CLI/схем, deprecation, upgrade/uninstall, security-model statement, LICENSE, `ARCH.md` кита, финальная синхронизация docs. | M | Human docs/ARCH/LICENSE |
| P3 | — | Oclab и Napalm — отдельные проекты/слои; kit их не планирует, не содержит их кода и не поддерживает `research/OCLAB-REQUEST.md` как контракт. | — | Внешние проекты |

**Не делаем без смены threat model:** HMAC-подпись approvals, второй state-файл,
R6-счётчик, full-suite-per-contract, scope-shallow/sampling как default,
Windows/case-insensitive runtime (пока документируем как неподдерживаемое).

## Человеческие задачи (не агент)

1. `docs/**` — обновить pre-0.8.0 тексты (см. `DEBT.md`) или явно принять их.
2. Выбрать пилотный проект (не `optflow-seg`) и разрешить установку.
3. `0.9.1`: approve контракт, тег и push; после фикса плагина вернуть live
   `plugins/spec-gate.ts` в managed (`--manage` + `--replace`).
4. `ARCH.md` кита и `LICENSE` — объявить политику и лицензию.
5. Решить судьбу LaTeX в appends и 7 local-override в live-конфиге.
6. Oclab/bwrap-интеграция — только composition-слой; решить, куда перенести
   `research/OCLAB-REQUEST.md`/`OCLAB-PREREQ-PLAN.md` (kit их не поддерживает).

## Архив

| Slug | Причина |
|---|---|
| `agents-upstream-sync-p0` | завершён 0.8.3 (DoD e880f29; evidence commit e850d4d); external OMOS 3.0.8 split: 5 built-in appends + 5 custom, `agents-custom`, `custom-agents.example.json`, 4 kit skills + 9 local, no vendored bundled skills, `check_portability skills`, installer warnings |
| `agents-pack-sync-p0` | завершён 0.8.2 (DoD db4c29d; evidence commit db4c29d); explicit agents include, compact orchestrator prompt, docs-writer, skills, AGENTS snippet, legacy snapshots, portability checker/tests |
| `managed-supply-fix-p0` | завершён 0.6.0 (DoD b18c698; evidence commit 8ce5cf0, DONE сохранился под hybrid); schema v2/selection/verify/adopt/manage |
| `docs-lifecycle-fix-p0` | завершён 0.8.1 (DoD 2ed3708; evidence commit dd0bfaa, DONE сохранился под hybrid); regex boundary + DEBT handoff |
| `docs-lifecycle-p0` | завершён 0.8.0 (DoD 4ea0a91; evidence commit 2000df8, DONE сохранился под hybrid); docs policy/lint/fresh/spec-new |
| `worktree-lanes-p0` | завершён 0.7.0 (DoD 119e85e; evidence commit 75d3f9d, DONE сохранился под hybrid); repo-scoped approvals, lanes, 0.7.0 |
| `freshness-hybrid-p0` | завершён (DoD 9ff65ed; evidence commit d3d5bf2, DONE сохранился под hybrid); policy hybrid/scope/head, evidence v3 |
| `gate-integrity-p0` | завершён (DoD HEAD 81329c4; fixes b8a8554/10230f5/81329c4); trust anchors, approval truthfulness, logical paths, DoD-id, wave-run/TOCTOU |
| `lifecycle-conflicts-p0` | завершён (HEAD 3761e99); retire/aging/conflicts/drafts отгружены |
| `managed-supply-p0` | завершён (HEAD 4b70189); манифест поставки отгружен |
| `audit-chain-p0` | завершён в 0.2.0; tamper-evident журнал отгружен |
| `p0-portability-sprint` | завершён в 0.1.0/0.2.0; портируемое ядро выделено |
| `portable-evidence-paths-p0` | завершён; root-relative evidence и dual-accept отгружены |
| `evidence-atomic-p0` | завершён; атомарная запись evidence |
| `gate-parity-p0` | завершён; TS/Python parity |
| `preflight-0` | завершён; `spec-preflight` и `wave-run` |

Архив — retire без удаления: файлы и `verify/**` остаются на диске, но мандат
не дают. Восстановление — только явным решением человека.
