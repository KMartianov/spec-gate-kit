# Changelog

Все заметные изменения этого проекта документируются здесь.

Формат — [Keep a Changelog](https://keepachangelog.com/ru/1.1.0/);
версионирование — [Semantic Versioning](https://semver.org/lang/ru/).

## [0.4.1] — 2026-11-29

Fix-release целостности гейта: approval больше не «переодобряется» молча,
tool-запись не подделывает якоря гейта, symlink не обходит `docs/**`, а `dod-run`
не исполняет неодобренную спеку.

### Added
- **Approval truthfulness:** `spec-approve --record-missing`; режимы `recorded`
  (одиночная цель; `approved_at` = момент записи, текстовая дата — только
  `claimed_stamp` для audit) и `needs-record` (bulk, exit 3); `--restamp` печатает
  diff и пишет аддитивные поля записи `claimed_stamp`, `previous_sha256`,
  `scope_allow`, `scope_deny`, `dod_ids`, `retention`.
- **Trust anchors:** tool-запись в `~/.config/opencode/{plugins,bin,command}/**`,
  `approvals/**`, `audit/**` блокируется как `trust-anchor`, в literal и
  canonical написании symlinked-корня; чтение тех же путей разрешено. `bash`
  остаётся честным обходом.
- **Gate-control:** `<root>/.slim/GATE-OFF` и `<root>/ARCH.md` hardcoded и
  human-only для любого writer, независимо от `scope`; созданный человеком
  `GATE-OFF` по-прежнему открывает проект.
- **Logical + canonical path:** `path-escape` для symlink наружу, в том числе для
  raw `..` после symlink (резолвится от target ссылки); `docs/**` проверяется по
  обоим видам; `docs -> documentation` и dangling symlink fail-closed.
- **DoD id safety:** один strict-парсер (`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`);
  unsafe/duplicate id отвергаются в `spec-approve`, `dod-run`, `spec-preflight`,
  а `spec-status` даёт `INVALID` (exit 1); evidence читается только из
  `verify/<id>.json`.
- **`dod-run` approval gate:** без валидного approval для текущих байтов — exit 2,
  ничего не исполняется, evidence не пишется; store фиксирован
  (`spec_scope.APPROVALS_DIR`, без `--approvals-dir`/env), digest перепроверяется
  перед первым чеком (TOCTOU guard).
- **`wave-run` evidence fan-out:** `--execute` гоняет representative через sibling
  `dod-run` (sibling предпочтительнее `$PATH`), затем сам пишет evidence остальным
  членам: только same-spec/same-`spec_sha256` перезаписывается,
  foreign/unparseable evidence остаётся byte-identical, `spec`/`executed_spec`
  root-relative, duplicate id — отказ группы, draft/unapproved исключены, exit 1
  на refused/not-green группе; store фиксирован.
- **`spec-status`:** `--approvals-dir` + `OPENCODE_APPROVALS_DIR` (reader/approval
  CLI; `dod-run`/`wave-run` их игнорируют); `--brief` печатает
  `orphans: evidence=N approval=M retired=R`; `retired` отделён от `orphan`;
  индекс/`undeclared`/`archive/**` дают `state: null`.
- **`spec-retire`:** печатает `deny`-set, который перестаёт действовать; `--done`
  и `--force` взаимоисключающие; `INVALID` не ретирится даже с `--force`.
- **Conflict-check:** warning `conflict-check-unavailable` без git; conservative
  `pattern-shadow` для untracked/новых путей (`--strict` — отказ на no-git).
- **Write durability:** `atomic_write` с `flush`/`fsync`/directory-`fsync`;
  `spec-approve` восстанавливает исходные байты спеки при сбое записи.

### Changed
- `spec-approve`: `unchanged` — только валидная запись с совпадающим
  `spec_sha256` (ничего не пишется, `approved_at` не обновляется); правка
  одобренной спеки требует `--restamp`; text-approved без записи не одобряется
  bulk-режимом автоматически, а `recorded` ставит `approved_at` = now и хранит
  текстовый штамп только как `claimed_stamp` (audit; aging не двигает).
  `--all`/`--changed` пропускают DONE, индексы, `undeclared` и `needs-record`.
- Больше одного `scope`/`dod`-фенса — отказ `spec-approve` (first-wins читателя
  не должен расходиться с проверенным блоком).
- `spec-status`/`contract_state` используют один renderer; битый/unsafe/duplicate
  `dod` — явный `INVALID` (exit 1), а не APPROVED/DONE; project-level флаги не
  зеркалятся в каждый контракт.
- `.slim/drafts/**` исключён из `tree_dirty` (симметрично `.slim/spec/**` и
  `verify/**`), поэтому черновик не мешает `DONE`.

### Fixed
- README/AGENTS/orchestrator: версия `0.4.1`, `MANIFEST.json` — 58 файлов,
  имя approval-записи `<16hex>-<slug>.json`, `--aging-days` вместо `--aging N`,
  актуальные состояния портфеля — через `spec-status`/`ROADMAP.md`, а не
  захардкоженный список.
- Docs: убраны ложные формулировки «`wave-run` только делегирует `dod-run`» и
  «общий store resolver с `dod-run`»; `dod-run`/`wave-run` документированы как
  fixed-store, LOC-числа удалены (см. `wc -l`).
- Убрана двусмысленность `spec-retire`: агент — только `--done`;
  `--force`/`Retention: standing` — человеку.
- `AGENTS.md`: `--all` больше не описан как «одобряет все контракты» — он
  пропускает DONE/индексы/`undeclared`/`needs-record`.

### Deferred
- **Freshness / `scope_sha256`:** freshness-проверка не реализована (поле в
  evidence — только дайджест покрытых файлов); global cert / scope cert / hybrid —
  отдельное решение с ADR. Формула `DONE` не менялась.
- **Worktree lanes, repo-scoped approvals, namespaced evidence** —
  отдельные контракты; 0.4.1 их не меняет.
- **Manifest fixes** (selection, verify kind, source drift) —
  `managed-supply-fix-p0`.
- HMAC-подпись одобрений, wave-дедуп, `docs-fresh` — вне среза.

## [0.4.0] — 2026-11-29

### Added
- `bin/spec-retire`: терминальный переход `DONE → archive/**` без удаления;
  агент вправе `--done` для DONE/non-standing, `--force`/standing — только человек.
- `spec-status --brief/--aging`: retire-candidate, stale-approval, old-draft,
  orphan-evidence, orphan-approval, shared-writer, standing; JSON.
- `.slim/drafts/**` — always-writable, не нормативная agent-зона; `docs/**`
  остаётся закрытым.
- `ARCH.md` `kit-policy` (`retention.default`) и `Retention` в шапке спеки.
- `config/command/spec-retire.md` — human-only TUI-команда.

### Changed
- `spec-approve`/`spec-preflight`: deny-shadow и dod-history против **валидных**
  approvals; allow/allow — warning. `--all` пропускает DONE и при hard-конфликте
  не одобряет ничего.
- Шаблон спеки: `deny` — только защитные зоны; non-goals не перечисляются в deny.
- `spec-new` создаёт `.slim/drafts/` и gitignore-строку.

### Not in this release
- `freshness-p0` (`scope_sha256`), `worktree-lanes-p0`, `docs-lifecycle-p0`.

## [0.3.0] — 2026-11-29

### Added
- Managed supply: `kit.json`, source/installed `MANIFEST.json`, и CLI
  `build / plan / apply / verify / adopt` (`config/tools/gov/kit.py`,
  `config/tools/gov/kit_manifest.py`).
- `config/templates/ARCH.md` — project-owned policy template; установщик его не
  создаёт и не перезаписывает.

### Changed
- `install.sh` по умолчанию **только показывает план**; запись — `--apply`.
  Конфликты не затираются: `--replace PATH` / `--keep-local PATH`.
- `check_portability.py install` проверяет новый managed-манифест, а не старый
  `config/`-снимок.

### Not in this release
- Lifecycle (`spec-retire`, `--brief/--aging`), docs lifecycle и worktree lanes —
  отдельные контракты после `managed-supply-p0`.
- Физический перенос `config/` в `core/packs` отложен; текущая раскладка
  описывается логическими packs в `kit.json`.

## [0.2.0] — 2026-10-03

### Added
- Tamper-evident audit chain (`prev_hash` / `entry_hash` / `pid` / `seq` / `plugin`)
  в `config/plugins/spec-gate.ts`, boot-canary (в т.ч. под `OPENCODE_SPEC_GATE=off`),
  read-only `config/bin/audit-verify`, кросс-языковые векторы
  `config/tools/gov/audit_vectors.json` (`audit-chain-p0`).

### Changed
- `verify/*.json`: поле `spec` теперь root-relative + dual-accept чтение;
  `check_portability.py paths` сканирует `spec`-поле `verify/**/*.json`
  (active → hard-fail, archived → note) (`portable-evidence-paths-p0`).

### Docs
- Граница тампер-эвиденс и релизная политика; доктрина m8 «одобрения host-local».

## [0.1.0] — 2026-10-02

Первый «portable» срез кита в рамках контракта `p0-portability-sprint`
(строки дерева — на ревизии `f984997`, working tree).

### Added
- `config/tools/gov/check_portability.py` — исполняемый чекер портируемости с тремя
  режимами (`paths`, `config`, `install`), только stdlib; `config/tools/gov/scope_vectors.json`
  как вектор-кейсы glob-семантики `scope`.
- Поведенческие тесты `config/bin/tests/**` на `spec-status` (все переходы + stale),
  `spec-new`, `gate-off`/`gate-on`, `wave-run --execute` на реальном `dod-run`.
- `VERSION` (`0.1.0`), `CHANGELOG.md`, `install.sh --target DIR`, `.github/workflows/ci.yml`.
- `examples/` — сквозной пример `examples/minimal/` (валидные `scope` и `dod` со
  slug-префиксными `id`).

### Changed
- **F1 / D1 — изоляция:** тесты CLI и TS-харнесс резолвят пути от собственного файла;
  ни один файл под `config/**` больше не содержит абсолютный домашний путь автора
  (исключение — human-owned `config/command/spec-approve.md:9`, зона `deny`).
- **F2 / D3 — харденинг отгружаемого снапшота:** из `permission.external_directory`
  (`config/opencode.json`) убраны каталоги живой конфигурации OpenCode; `bash`-разрешения
  всех агентов (`config/oh-my-opencode-slim.json`) переведены из строковой формы в
  объектные карты без human-only CLI.
- **F3 / D4 — README** переписан по фактам дерева: актуальный инвентарь с LOC, реальный
  состав тестов, чек-лист подстановок `файл:line`, маркер `SYNCED`.
- **F12 / D6 — шаблон:** `config/templates/spec-template.md` — `scope.allow` с
  `<task_slug>`, `dod.id` со slug-префиксом (защита от коллизий в плоском
  `verify/<id>.json`).
- **F19 / D7 — дерево:** удалён `.pytest_cache/`.

### Removed
- `.pytest_cache/` и пик-кэши из рабочего дерева (артефакты, не исходники).

### Not in this release
- **F8:** политика `verify/**` (tracked vs untracked) — решение человека.
- **P1:** HMAC-подпись одобрений, namespaced `verify/<slug>/<id>.json`, wave-дедуп, `oc-usage`.
- Tamper-evident аудит-журнал (`prev_hash`-цепочка).
