# spec-gate-kit — переносимый комплект управления спецификациями для OpenCode

**Версия `0.2.0` · состояние контрактов — `config/bin/spec-status` · ревизии — `git log`**

**Что это.** Самодостаточный набор механики «запрета кода без одобренной
спецификации» для агентных сессий OpenCode: плагин Zero-Code Gate, CLI жизненного
цикла спек, человеческие одобрения, DoD-доказательства, шаблоны, доктрина и
упаковка для установки на другую машину.

**Зачем.** Механика разрабатывалась «на месте», внутри `~/.config/opencode`,
вперемешку с машинно-зависимой конфигурацией (провайдеры, MCP, абсолютные пути).
Из-за этого её нельзя было ни перенести, ни изолированно протестировать, ни
версионировать. Этот репозиторий выделяет **переносимое ядро** в один каталог,
разворачиваемый поверх целевой конфигурации, и развивает его как обычный проект.

**Честная граница.** Гейт — **soft guardrail, а не граница безопасности**; он даёт
трение и аудит-след. Подробности — §6.

---

## 1. Инвентарь репозитория

Верхнеуровневые элементы (локации — `wc -l` на этом снимке):

| Путь | Роль | Содержимое |
|---|---|---|
| `config/` | source managed-поставки | CLI, плагин, тесты, снапшоты, шаблоны, доктрина; какие именно файлы ставятся — `kit.json` (см. ниже) |
| `kit.json` | логические packs поставки | `core`, `skills`, `agents`; `project_owned`; `executable` |
| `MANIFEST.json` | source-манифест | SHA-256/type/mode 56 файлов; детерминирован; проверяется `kit.py build --check` |
| `docs/` | доктрина и заметки | ADR `0000…0004`, Diátaxis-квадранты (`tutorials/`, `how-to/`, `reference/`, `explanation/`), `guides/`, `notes/`, `SPEC-OpenCode-Hardening.md` — **human-owned (GOV-2)** |
| `research/` | исследовательские материалы + симуляция `research/sim/` | `M1…M4`, `S1…S6`, `SYNTHESIS.md`, `sim/` (скрипты + результаты) |
| `.slim/spec/` | контракты самого кита, `notes/`, `archive/` | активный: `managed-supply-p0`; индекс: `ROADMAP.md`; архив: `audit-chain-p0`, `p0-portability-sprint`, `portable-evidence-paths-p0`, `preflight-0`, `evidence-atomic-p0`, `gate-parity-p0` (состояния — `config/bin/spec-status`) |
| `verify/` | DoD-evidence прогонов (`<id>.json`, schema v2) | **доказательство, не мусор**; число файлов не фиксируется |
| `examples/` | сквозные примеры контрактов | `minimal/` (см. `examples/README.md`) |
| `VERSION` | semver кита | `0.3.0` |
| `CHANGELOG.md` | история изменений | Keep a Changelog |
| `install.sh` | managed-supply installer: plan / apply / verify / adopt | plan по умолчанию; см. §3 |
| `.github/workflows/ci.yml` | CI: pytest + `node --test` + manifest + чекеры | см. §3 |
| `.gitignore` | игнор кэшей (`__pycache__/`, `.pytest_cache/`, `.serena/`, `.spec-gate-kit/`) | `verify/**` **не** игнорируется — см. §5 |
| `.serena/` | локальный кэш serena MCP | не трекается (gitignored) |

### `config/` — CLI, плагин, чекер

| Путь | LOC | Что это |
|---|---|---|
| `config/plugins/spec-gate.ts` | 1291 | Сам гейт: `tool.execute.before`, allow/block, аудит-JSONL |
| `config/plugins/__tests__/spec-gate.test.ts` | 714 | Тесты гейта (`node --test`), включая fail-closed разбор путей |
| `config/bin/spec-approve` | 753 | Одобрение контракта человеком: флип статуса → штамп → `sha256`; conflict-чек против valid approvals |
| `config/bin/spec-revoke` | 388 | Отзыв одобрения (ревертит статус; удаляет записи только отозванных спек) |
| `config/bin/spec-status` | 791 | `INTAKE → … → DONE`, read-only, multi-spec, `--json`, `--brief/--aging` |
| `config/bin/spec-retire` | 335 | `DONE → archive/**` без удаления; agent `--done`, human `--force`/standing |
| `config/bin/spec-new` | 261 | Скаффолд проекта: спека, `.slim/drafts/`, Diátaxis-дерево, `docs/adr/`, README, `.gitignore`, `git init` |
| `config/bin/dod-run` | 568 | Исполнение `dod`-чеков → `verify/<id>.json` (evidence v2: `spec_sha256`, `git_head`, `tree_dirty`, `tail`) |
| `config/bin/docs-lint` | 474 | Линт контрактов: статус, `scope`, ADR-ссылки, коллизии `dod.id` |
| `config/bin/spec-preflight` | 625 | Read-only pre-approval линт: deny-shadow, dod-history, policy, heavy-дубли |
| `config/bin/wave-run` | 522 | Волна по контрактам; `--dry-run` по умолчанию, `--execute` → делегирует `dod-run` |
| `config/bin/gate-off`, `config/bin/gate-on` | 93 / 87 | Локальный escape hatch (`<root>/.slim/GATE-OFF`) — только человеку |
| `config/bin/spec_scope.py` | 1331 | `scope`/glob, policy/retention, `approval_conflicts`, `contract_state` |
| `config/tools/gov/check_portability.py` | 746 | Исполняемый чекер портируемости: `paths` / `config` / `install` (stdlib) |
| `config/tools/gov/kit.py` | 477 | CLI managed supply: `build/plan/apply/verify/adopt`, exit 0/1/2/3 |
| `config/tools/gov/kit_manifest.py` | 1577 | Манифест, классификация, path safety, atomic apply, manifest last |
| `config/tools/gov/scope_vectors.json` | 32 | Вектор-кейсы glob-семантики `scope` |

**Тесты CLI** — `config/bin/tests/*.py` (16 файлов; число строк не фиксируется):
`test_audit_verify.py`, `test_docs_lint.py`, `test_dod_run.py`,
`test_gate_marker.py`, `test_kit_install.py`, `test_kit_manifest.py`,
`test_portable_paths.py`, `test_scope_parity.py`, `test_spec_approve.py`,
`test_spec_new.py`, `test_spec_preflight.py`, `test_spec_retire.py`,
`test_spec_revoke.py`, `test_spec_status.py`, `test_wave_run.py`,
`test_wave_run_real_dod.py`.

Остальное в `config/`:
`templates/{spec-template,adr-template,ARCH}.md`,
`command/{spec-approve,spec-retire}.md` (слэш-команды TUI),
`oh-my-opencode-slim/*_append.md` (10 ролей),
`skills/{verification-planning,oh-my-opencode-slim}/SKILL.md`,
`AGENTS.md` (доктрина), снапшоты `opencode.json`, `oh-my-opencode-slim.json`,
`cli.json`, `tui.json`, `dcp.jsonc`. Снапшоты и `ARCH.md` — **project-owned**
примеры/шаблоны, установщик их не ставит и не перезаписывает.

---

## 2. Как это работает (сжато)

- **Когда включается.** Гейт активен, если вверх по дереву от целевого пути есть
  `.slim/spec/`. Проект без `.slim/spec` гейт не трогает.
- **Порядок решения** (`tool.execute.before`, каждый шаг терминален): kill switch
  `OPENCODE_SPEC_GATE=off` → read-only allowlist (`read`, `grep`, `glob`, `task`, …)
  → извлечение целей (writer без разбираемых путей блокируется fail-closed) → exempt
  (`~/.config/opencode/**`, approvals/audit, `/tmp/opencode/**`) → `.slim/spec/**`
  всегда writable → **`.slim/drafts/**` всегда writable** (черновики, без мандата) →
  **`docs/**` всегда запрещено** → `.serena/**` → `.slim/GATE-OFF` → мандат: цель
  покрыта `allow` и не покрыта `deny` активного одобренного контракта, иначе
  `[SPEC-GATE BLOCKED]`.
- **`scope`-фенс — единственный мандат.** JSON `{"allow": [...], "deny": [...]}`;
  globs `*`, `?`, `[a-z]`, `**` как целый компонент. Пустой/битый фенс не даёт
  ничего (fail-closed). `deny` **глобальный**: он действует и на чужие `allow`;
  поэтому в `deny` только защитные зоны, а non-goals просто не входят в `allow`.
- **Классы файлов в `.slim/spec/`.** Токен `roadmap`/`index` ⇒ портфельный индекс
  (мандата не даёт); иной токен ⇒ контракт; нет статус-строки ⇒ `undeclared`.
  `archive/**` — неактивная зона (retire без удаления): `spec-retire --done`
  переносит DONE-контракт туда, approval/evidence остаются, мандат исчезает.
- **Одобрение — только человек.** `spec-approve` флипает статусную строку в
  `approved`, ставит штамп и хэширует **пост-флип** байты в
  `~/.local/share/opencode/approvals/<sha256(root)[:16]>/<slug>.json`. Любая правка
  спеки меняет хэш и **аннулирует** одобрение. Из сессии — только `/spec-approve`.
  Approval проверяет конфликты против **валидных** approvals: deny-shadow и
  `dod-history` — отказ, allow/allow — warning. `--all` пропускает DONE.
- **Черновики.** `.slim/drafts/**` — agent-writable, gitignored, не нормативная
  зона; `docs/**` она не открывает. Это замена `/tmp` + `cp`.
- **Проектная политика.** `ARCH.md` (project-owned) может нести `kit-policy`:
  `retention.default` = `task|standing`; invalid policy — warning, не тихий обход.
- **Обзор портфеля.** `spec-status --brief` — одна строка на контракт;
  `--aging N` добавляет флаги `retire-candidate`, `stale-approval`, `old-draft`,
  `orphan-evidence`, `orphan-approval`, `shared-writer`, `standing`.
- **DoD.** Фенс `dod` с `{"checks":[{"id","cmd"}]}`; `dod-run` выполняет чеки
  (destructive-команды отклоняются до запуска, таймаут 900 с ⇒ `exit_code 124`) и
  пишет `verify/<id>.json`.
- **Состояние выводится, не хранится** (`INTAKE → SPEC_DESIGN → APPROVED → VERIFY →
  DONE`). `DONE` требует по каждому чеку `exit_code == 0`, совпадения `spec_sha256`,
  `git_head == HEAD` и `tree_dirty == false`:

  $$\text{stale} \;=\; \bigl(\text{ev\_head} \neq \text{HEAD}\bigr) \;\lor\; \text{tree\_dirty}$$

- **Кто что может.** Агентам: `spec-new`, `spec-status` (`--brief`),
  `spec-retire --done` (DONE/non-standing), `dod-run`, `docs-lint`,
  `spec-preflight`, `wave-run`. Только человеку: `spec-approve`, `spec-revoke`,
  `spec-retire --force`/standing, `gate-off`/`gate-on`, `/spec-approve` и
  `/spec-retire` в TUI.

---

## 3. Установка

**Требования:** Python ≥ 3.11 (CLI — только stdlib). Node ≥ 22 нужен только
для тестов гейта, не для установки.

Установка — **managed supply** с манифестом. По умолчанию `install.sh` только
показывает план и ничего не пишет.

```bash
bash install.sh --help                                  # справка
bash install.sh --target DIR                            # plan only (ничего не пишет)
bash install.sh --target DIR --json                     # машиночитаемый план
bash install.sh --target DIR --apply                    # записать чистый план
bash install.sh --target DIR --verify                   # проверить дрейф
bash install.sh --target DIR --adopt                    # явная миграция без манифеста
bash install.sh --target DIR --apply --select core,skills
bash install.sh --target DIR --apply --backup
```

- **Managed** (ядро): `plugins/spec-gate.ts`, `bin/*`, `templates/**`,
  `command/**`, `tools/gov/**`; при выборе — `skills/**` и
  `oh-my-opencode-slim/*.md`.
- **Project-owned** (никогда не пишутся и не удаляются): `AGENTS.md`, `ARCH.md`,
  `PROJECT.md`, `.slim/spec/**`, `verify/**`, `docs/**`, `documentation/**`,
  `data/**`, `.agent/**`, `.slim/drafts/**`, `opencode.json`,
  `oh-my-opencode-slim.json`, `cli.json`, `tui.json`, `dcp.jsonc`.
- Installed-манифест: `<target>/.spec-gate-kit/manifest.json`; source-манифест —
  `MANIFEST.json` в корне кита.
- Конфликт локальной правки **не затирается**: нужен `--replace PATH` или
  `--keep-local PATH`. `--backup` сохраняет `<path>.bak`.
- Манифест пишется **последним**; при сбое старый манифест остаётся, а
  `--inspect` покажет частичное состояние.
- `.slim/spec/`, `README.md` и `VERSION` в target больше не копируются: это не
  managed core. Контракты кита не утекают в принимающий проект.

После установки — **рестарт OpenCode** (плагины и MCP читаются на старте процесса):

```bash
bash install.sh --target <target> --verify
python3 -m pytest config/bin/tests -q          # из кита; dev-тесты не ставятся
node --test config/plugins/__tests__/spec-gate.test.ts
```

CI (`.github/workflows/ci.yml`) на push/PR гоняет pytest, node-тесты,
`kit.py build --check`, `docs-lint`, portability и install-smoke.

---

## 4. Чек-лист подстановок для принимающей машины

Снимок `config/` — не «настройка по умолчанию», а рабочая конфигурация конкретной
машины. Перед переносом замените (номера строк — на ревизии `f984997`, working tree):

| `файл:line` | Что заменить |
|---|---|
| `config/command/spec-approve.md:9` | Абсолютный путь в `!`-строке TUI-команды — на путь целевой машины. **Правит только человек**: файл лежит в `deny`-зоне `config/command/**`, агент писать в него не вправе (GOV-2). |
| `config/AGENTS.md:375,377` | Пути Python-окружения (`~/ml_base/.venv`, `uv pip …`) |
| `config/AGENTS.md:379,380` | Локальные проекты/conda (`~/Projects/…`, `~/.conda/envs/…`) |
| `config/AGENTS.md:197,251` | Таблица моделей/ролей (`opencode-go/*`) и их варианты |
| `config/opencode.json:5` | `permission.external_directory` (`*` deny, `~/Projects/**`, `/tmp/opencode/**`) — под вашу машину. Каталоги живой конфигурации OpenCode сюда добавлять **нельзя**. |
| `config/opencode.json:318` | MCP `serena` (`command`) — бинарь берётся из `$PATH` |
| `config/opencode.json:329` | MCP `jupyter` (`JUPYTER_URL`, `JUPYTER_TOKEN`) |
| `config/opencode.json:342` | MCP `hf` (`url`) |
| `config/opencode.json:347` | MCP `arxiv` (`uvx arxiv-mcp-server`) |
| `config/opencode.json:355` | MCP `memory` (`MEMORY_FILE_PATH`) |
| `config/opencode.json:45` | Провайдеры и ключи (`{env:…}`); рабочий по умолчанию — `OPENROUTER_API_KEY` |
| `config/oh-my-opencode-slim.json:28-294` | 20× `opencode-go/*` (модели пресетов, council, кастомных агентов), промпты, объектные `bash`-карты |
| `config/bin/spec-new:170` | Путь venv в генерируемом `README.md` (`~/ml_base/.venv`) |
| `docs/**` | **human-owned (GOV-2)**: агент не трогает; редактирует человек в редакторе |

Проверка (read-only): `python3 config/tools/gov/check_portability.py paths`.
Чекер даёт `rc=0` — `0` нарушений и `48` информационных `note:`: `34`
`[doctrine]` + `4` `[code]` (упоминания `~/.config/opencode`) и `10`
`[evidence-inactive]` (доказательства архивных контрактов); как нарушения они не
засчитываются.

---

## 5. Состояние и честность

**Проверено командами (числа в тексте не фиксируются — они гниют):**

- `python3 -m pytest config/bin/tests -q` — изоляция тестов; пути CLI
  резолвятся от `__file__`, не от живой машины.
- `node --test config/plugins/__tests__/spec-gate.test.ts` — TS-паритет гейта.
- `python3 config/tools/gov/kit.py build --check` — манифест совпадает с деревом.
- `python3 config/tools/gov/check_portability.py config` — снапшот харденизирован:
  в `permission.external_directory` нет каталогов живой конфигурации OpenCode;
  `bash` всех агентов — объектные карты без human-only CLI.
- `python3 config/tools/gov/check_portability.py paths` — `rc=0`: жёстких
  нарушений нет; информационные `note:` про `~/.config/opencode` и архивные
  evidence не влияют на код возврата.
- `python3 config/bin/docs-lint` — без ERROR.

**Почему `verify/**` трекается.** `.gitignore` существует и намеренно **не**
игнорирует `verify/**`: это доказательство прогонов DoD (schema v2), а не мусор.
Feedback-правило источника: editing spec invalidates approval **и** evidence, поэтому
и то, и другое коммитится.

**Не решено (честно).**
- **F8 — политика `verify/**`.** Выбор tracked / untracked + `.gitignore` / внешнее
  артефакт-хранилище — отдельное продуктовое решение человека; контракт его не
  предрешает. Аудит 2026-10-02 рекомендует **tracked** (совпадает с `.gitignore`,
  ADR-0004 и этим README); `research/SYNTHESIS.md §3a` по трекингу **совпадает**
  (tracked). Фактическое расхождение — только **namespacing**
  `verify/<slug>/<id>.json` (P1, не реализован, отложено).
- **P1.** HMAC-подпись одобрений, namespaced `verify/<slug>/<id>.json`,
  wave-дедуп, `oc-usage` — вне этого среза.
- **Аудит-журнал** tamper-evident (`prev_hash`/`entry_hash`/`boot-canary`,
  `audit-chain-p0`), но не tamper-proof: тот же uid может переписать файл
  целиком. См. §6 и `.slim/spec/notes/full-audit-2026-10-02.md`.

---

## 6. Честные ограничения

- Гейт даёт **трение и аудит-след**, не безопасность: `bash` (в т.ч. `python -m *`),
  Code-Mode `execute` и shell-пути `spec-new`/`dod-run` находятся вне гейта,
  `docs/**` защищён только от файловых инструментов, а записи одобрений
  подделываемы по построению (проверяется лишь совпадение `sha256` байтов спеки).
  Для устойчивости к противнику нужна ОС-изоляция (`bwrap`, uid-split).
- **Тампер-эвиденс, не тампер-пруф.** Цепочка `prev_hash` в журнале аудита
  (`audit-chain-p0`) обнаруживает случайные повреждения, усечение и вырезание строк
  в середине, но **не** останавливает злонамеренную полную перезапись процессом с
  тем же UID: файл принадлежит тому же пользователю, что и агент. Сопротивление
  этому делегируется хосту/ОС и релизной практике — `chattr +a` (ставится только
  root/`CAP_LINUX_IMMUTABLE`, зависит от ФС и допускает подделку **добавлением**
  корректных строк), пересылка журнала в syslog/файл-тейлер, настроенная **вне**
  хука, и фиксация хэшей в Git-релизах. Внешний якорь в самом плагине сознательно
  **не** делается (автономность, офлайн, риск дедлоков).
- **Политика (d)-lite.** `verify/**` трекается как доказательство прогонов DoD
  (schema v2): «релиз — это релиз только после `git push`». Удалённый репозиторий —
  граница доверия; локальный `.git` перезаписываем тем же пользователем.
- **Одобрения host-local.** Записи одобрений
  (`~/.local/share/opencode/approvals/<rootHash>/<slug>.json`) привязаны к
  абсолютному пути корня проекта (`root_hash = sha256(str(root))[:16]`) и к
  абсолютному пути спеки в имени файла. Клон или перемещение репозитория ⇒
  одобрения не видны ⇒ контракт в `SPEC_DESIGN`. Восстановление — только
  человеком: `~/.config/opencode/bin/spec-approve --all`. Портируемый артефакт —
  `verify/**`: поле `spec` хранится root-relative (POSIX), чтение dual-accept
  (legacy-абсолютный + относительный), первичная идентичность — `spec_sha256`.
- `DONE` зарабатывается артефактами (`verify/<id>.json`), а не заявлением;
  состояние никогда не хранится файлом — только выводится.
- Снапшот `config/` — не «настройка по умолчанию»: это рабочая конфигурация
  конкретной машины, требующая ревизии перед переносом (§4).
