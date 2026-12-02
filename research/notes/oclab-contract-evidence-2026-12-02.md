# Oclab contract evidence — 2026-12-02

Источник: read-only lane `explorer` по `autonomy/0.10`; live OpenCode 2.4.3.
Compose-owned evidence: не контракт kit и не часть `oclab-contract-p0` (этот
пункт из kit-roadmap удалён; интеграционный контракт живёт в composition-слое).

## 1. Plugin discovery

- Канон — **`plugins/` (plural)**: OpenCode docs `/plugins` §Discover загружает
  direct `.ts`/`.js` из `.opencode/plugins/`; live log:
  `loading plugin id=/home/asdcxfrt/.config/opencode/plugins/spec-gate.ts`.
- `plugin/` (singular) — мёртвый путь. Файл, переданный в `plugins: ["..."]`,
  **пропускается** (в массив принимаются только директории).
- В генерируемом env нужен `.opencode/plugins/spec-gate.ts`; `opencode.json`
  `plugins` для него не нужен.

## 2. Permissions schema

- V2: `permissions` — **массив** `{action, resource, effect}`; `permission`
  помечен `deprecated` в `https://opencode.ai/config.json`.
- Oclab `src/oclab/config_builder.py:431-432` делает
  `permissions = permission` (объект) → не соответствует схеме V2.
  `merge_opencode_config` (`:483-490`) при не-словарях берёт generated,
  поэтому `{}` может затереть корректный base-массив.
- `_ALLOWED_BASE_KEYS` (`:459-468`) разрешает deprecated `plugin`, но не
  канонический `plugins`.
- Рекомендация: генерировать `permissions: []` (или реальный RuleSet), не
  алиасить; `permission` не писать; `plugins` добавить в allowlist.

## 3. `opencode_session_move`

- Существует как Code Mode tool `tools.opencode.session.move`; flat id
  `opencode_session_move`.
- Действие permission — **`external_directory`** (для внешней цели); отдельного
  action нет.
- Меняет `session.location.directory` на next safe boundary.
- **Важно:** `ctx.directory` в plugin context — это location инстанса плагина,
  а не каждой сессии; kit захватывает его один раз
  (`config/plugins/spec-gate.ts:1733,1746`). После `session.move` plugin
  `directory` может остаться старым. Требуется проверка/фикс для
  `workspace-boundary-p0`; нельзя строить точную границу только на этом поле.

## 4. Kit paths

- Audit override: `OPENCODE_SPEC_GATE_AUDIT_FILE` (`spec-gate.ts:77-80`),
  default `$HOME/.local/share/opencode/audit/spec-gate.jsonl` (`:71,80`).
- Approvals TS: жёсткий `$HOME/.local/share/opencode/approvals` (`:70`), **без
  env override**; repo-key + legacy root-hash (`:481-487,590-620`).
- Python: `OPENCODE_APPROVALS_DIR` (`spec_scope.py:1104-1118`), но `dod-run`
  пинит fixed store (`bin/dod-run:293-299`).
- Mounts для env: RO — `.opencode` → `$HOME/.config/opencode` и
  `approvals/` → `$HOME/.local/share/opencode/approvals` (последний сейчас
  отсутствует); RW — `$HOME/.local/share/opencode` (audit), `$HOME/.cache/opencode`,
  `$HOME/work`.

## 5. Oclab deltas

- **R1:** `bind` + `destination:"work"` есть (`schema.py:84-95,326`;
  `bwrap.py:587-619`), но всегда `$HOME/work` (`:615`) с `--chdir $HOME/work`
  (`:527,769`) и минимальным root (`/usr,/etc,/proc,/dev`, `:555-585`).
  Нужен `work_target_abs` + `--dir` для отсутствующих предков.
- **R2:** `config_builder.py:623` только `mkdir` для `plugin`+`plugins`; копии
  `spec-gate.ts`/`bin` нет. Нужно писать `.opencode/plugins/spec-gate.ts` и
  `bin/**` (plugin ожидает `$HOME/.config/opencode/bin/spec-approve`,
  `spec-gate.ts:95`); `plugins` array не нужен.
- **R4:** approvals RO-bind добавить после `bwrap.py:631-633`; custom
  `read_only` (`:666-692`) уже позже.
- **R5:** audit fragment/merge — hook `run_headless` (`launcher.py:127-169`) и
  `launch_interactive` (`:172+`).
- **R9b:** то же, что §2: `permissions` массив, `permission` deprecated.

## 6. Противоречия в `research/OCLAB-REQUEST.md`

- Привязан к OpenCode v2.0.15 (`:4,80,107-108`), live — 2.4.3.
- `r16 = sha256(root)[:16]` (`:22`) — legacy; канон теперь
  `repoKey = sha256(realpath(gitCommonDir) || 0x00 || rel(root,gitTopLevel))[:16]`
  (`spec_scope.py:867-891`, `spec-gate.ts:590-609`).
- R9b направление инвертировано (`:60`: «`permissions` → `permission`»).
- `plugin_dir_name: plugin` (`:80`) неверно; R2 acceptance
  «`opencode.json: plugin[]` указывает на путь» (`:53`) неверен: file entries
  пропускаются, `plugin` deprecated.
- Номера строк в request сдвинулись: `bwrap.py:305-313` → `:587-619`;
  `spec-gate.ts:502-546` → `:879-952`.

## 7. Open questions

1. 2.4.3: `permissions: {}` — hard-fail или warning? Схема говорит array;
   runtime не проверен.
2. Несёт ли `tool.execute.before` per-session directory в 2.4.3? Публичные docs
   показывают только `tool`/`input`; если да — kit должен перестать брать
   `directory` из setup-time.
3. Переинстанцируются ли плагины при `session.move`? Не проверено.
4. Загрузится ли плагин из RO-bwrap bind `~/.config/opencode` (watcher/mtime)?
5. Oclab working tree dirty (7 modified) — line numbers сняты с рабочего
   дерева, не с чистого HEAD.
