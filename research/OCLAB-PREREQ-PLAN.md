# OCLAB/bwrap — план предусловий перед интеграцией

> **Compose-owned draft.** Этот план **не** входит в roadmap или контрактный
> портфель `spec-gate-kit`. Он описывает возможную интеграцию kit ↔ oclab и
> оставлен как исторический материал; канонический integration-контракт должен
> жить в composition-слое (конфиг/сборка OpenCode), а не в одном из проектов.

- **Статус:** `external-draft` (compose-owned; не контракт kit)
- **Дата:** 2026-12-02
- **Автор:** orchestrator
- **Роль файла:** индекс-план. Это **не контракт**: он не несёт `scope`-мандата
  и `dod`-контура, не даёт права писать код и не является обещанием поставки.
- **Вход:** kit `0.9.0` + roadmap-коммит `51c4e41`; live `~/.config/opencode` —
  43 managed + 7 overrides, `verify` clean; oclab HEAD `44275c1` (dirty),
  `research/OCLAB-REQUEST.md` — draft, привязан к OpenCode v2.0.15.

## 1. Почему сейчас нельзя начинать bwrap-интеграцию

| Блокер | Факт |
|---|---|
| Kit не зафиксирован | `0.9.0` без тега; `0.9.0` не имеет контракта и committed DoD-evidence; live-плагин — `local-override` |
| Tool-классификация гейта | Исходник `config/plugins/spec-gate.ts:154` знает `bash`, но не `shell`; live пропатчен вручную. `opencode_session_move` всё ещё fail-closed — а это единственный санкционированный способ сменить writable-папку |
| Устаревший интерфейс | `research/OCLAB-REQUEST.md` ссылается на OpenCode v2.0.15; живой OpenCode — 2.4.3. Вопросы `plugin` vs `plugins`, `permission` vs `permissions` не закрыты |
| Oclab генерирует неоднозначный конфиг | `src/oclab/config_builder.py:431-432` алиасит `permissions = permission` (объект), хотя V2 ждёт массив правил; `:623` создаёт оба каталога `plugin` и `plugins` |
| Root/approvals/audit не проверены под bind | `root_override`/`work_target_abs`, RO-снапшот approvals, RW-фрагмент audit + merge — только в draft-запросе (R1/R4/R5), e2e нет |
| Read-политика не решена | Если bwrap делает `ro-bind` всего home, `shell` читает всё без per-read approval; если нужен hard read-approval — нужны динамические RO-bind/broker. От этого зависит вся схема монтирования |
| Oclab не стабилен | `git status` — 7 modified; ROADMAP base `d19a8c7` против HEAD `44275c1`; `.slim/GATE-OFF`; интеграционного контракта нет |

## 2. P0 — закрыть до первой строки bwrap-кода

### P0-1. `gate-tool-policy` в kit

**Что:** добавить в `NON_FILE_WRITER_TOOLS` native `shell`, `opencode_session_move`
и решить класс non-file MCP/environment tools (`jupyter_*`, `hf_*`, `arxiv_*`,
`context7_*`, `gh_grep_*`, `opencode_*`, `automation_*`) — allowlist или
project policy, но без «тихого открытия».

**Почему:** Oclab запускает `opencode --standalone`, использует shell/session
move; если гейт блокирует их — интеграция не стартует. Это же нужно для
«переместить сессию в целевую папку».

**Acceptance:** regression-тесты `shell`/`session_move`; representative MCP;
неизвестный writer по-прежнему fail-closed; `kit.py build --check`; live
`--manage --replace plugins/spec-gate.ts`; `install.sh --verify` clean.

### P0-2. Release `0.9.1`

**Что:** контракт + `scope` + `dod`; чистый worktree; `dod-run`; commit
`verify/**`; тег `0.9.1`; CHANGELOG; матрица совместимости OpenCode
2.2.5/2.4.3 и OMOS 3.0.6/3.0.8; повторная установка live без override плагина.

**Почему:** Oclab должен пиновать тег/хеш, а не floating `0.9.0` с локальным
патчем. `0.9.0` уже нарушил процесс (GATE-OFF, нет DoD); повторять нельзя.

**Acceptance:** `git tag 0.9.1`; evidence на тегированном коммите; fresh user и
project installs; live verify 44 managed + 6 overrides (или чище).

### P0-3. Канонический контракт kit ↔ oclab v0

**Что:** зафиксировать один источник истины для генерируемого `.opencode/`:

- каталог плагина — `plugins/` (plural): live OpenCode 2.4.3 грузит именно его
  (лог `loading plugin id=.../plugins/spec-gate.ts`); `plugin/` (singular) не
  считать каноном без live-доказательства;
- `opencode.json`: V2 `permissions` — **массив** правил; V1 `permission` —
  legacy, не алиасить; не писать `permissions: { ... }`;
- точный список артефактов: `plugins/spec-gate.ts`, `bin/**`,
  `spec_scope.py`, `templates/**`, `command/**`, `tools/gov/**` — что именно
  нужно env, а не весь kit;
- `OCLAB_KIT_BIN`/PATH; `OPENCODE_SPEC_GATE_AUDIT_FILE`; каталог approvals;
- версия + `sha256` каждого артефакта в манифесте env.

**Oclab-файлы:** `src/oclab/config_builder.py:431-432` (алиас), `:459-462`
(allowlist ключей), `:597-653` (`materialize_opencode_dir`), `:623` (оба
каталога); `src/oclab/sandbox/bwrap.py:316-321` (RO `.opencode`).

**Acceptance:** fixture env с kit-артефактами; `opencode --standalone` стартует
без plugin load error; unapproved write → `[SPEC-GATE BLOCKED]`; `spec-status`
видит approvals; `dod-run` пишет `verify/<id>.json` в `$HOME/work`.

### P0-4. Root / approvals / audit под bind-mount

**Что:** реализовать и протестировать R1/R4/R5:

- `root_override`/`work_target_abs`: рабочий корень внутри env виден по тому же
  абсолютному пути, `root_hash`/`repo_key` совпадают с хостом;
- approvals — RO-снапшот в env; human `spec-approve` только на хосте;
- audit — RW-фрагмент env + merge в хост-журнал; проверить
  `OPENCODE_SPEC_GATE_AUDIT_FILE`, порядок, отсутствие потерь/форков;
- `findRoot`/`repo_key` не ломаются от bind/symlink/HOME внутри bwrap.

**Acceptance:** e2e: хост-одобренная спека внутри env = `APPROVED`; запись в
approvals → `EROFS`; N gated-решений → ровно N строк после merge;
`audit-verify` без gaps/forks.

### P0-5. Решение по read-политике

**Что:** выбрать и записать ADR:

- **soft read:** остальные каталоги `ro-bind`; `external_directory: ask`
  действует только на tool-чтение, `shell` читает их без approval;
- **hard read:** не монтировать ничего, кроме cwd и явно одобренных RO-путей;
  approval → динамический RO-bind/broker; сложнее, но соответствует
  «чтение только по разрешению».

**Почему:** от этого зависит mount layout, session move и весь дизайн env.
Начинать bwrap до решения нельзя: можно получить ложное чувство границы.

## 3. P1 — до пилота S2

- **`session.move` semantics:** внутри env move разрешён только в пределах
  RW-корня, либо триггерит новый env; выход за bind не должен давать
  «UI разрешил, ядро запретило». Проверить, что плагин видит новый `directory`.
- **`workspace-boundary-p0`:** V2 `permissions`/`policies` (external read `ask`,
  external edit hard deny), плюс plugin для `glob`/`grep`/`list`/MCP-писателей;
  тест-матрица cwd/external/`../`/session move.
- **Oclab integration branch/contract:** почистить 7 modified, объявить
  `kit-env-p0` (или обновить `OCLAB-REQUEST.md` до 2.4.3), approve, пиновать
  kit `0.9.1` + hashes; `R9b` (permission singular/plural) закрыть кодом и
  тестом.
- **MCP/loopback matrix (R11):** jupyter/hf/arxiv/memory/context7/gh_grep —
  stdio внутри env, service MCP через loopback, `dns-only`; явная матрица.
- **State/config mounts:** `.opencode` RO, audit RW, approvals RO, state/log
  вне writable-границы; что переживает restart; никакой записи в host home.
- **Doctor:** `plugin_present+loadable`, plugin dir name, permission schema,
  audit/approvals paths, Landlock/seccomp; fail-closed.
- **E2E harness:** генерируемый `.opencode` + `opencode --standalone`;
  unapproved write blocked; approved scope allowed; `dod-run`; audit merge;
  approvals EROFS; session move within/outside env.

## 4. P2 — во время S1/S2

- `sandbox-workspace-p0`: dynamic RW bind при session move; read broker, если
  выбран hard read; R6 (H-токен/лимиты), R8 (порты), R10 (x86_64 seccomp).
- HMAC/audit-chain поверх merge — только после стабильного merge.
- Документация: ADR двухслойной модели (plugin советует, ядро запрещает),
  обновление `docs/**` человеком.

## 5. Порядок и Definition of Ready

1. **P0-1 → P0-2:** tool policy + release `0.9.1` (тег, DoD, live reconcile).
2. **P0-3:** контракт артефактов + fixture `.opencode` (без bwrap).
3. **P0-4:** root/approvals/audit e2e под bind (можно на `bwrap --ro-bind` без
   полного Oclab).
4. **P0-5:** ADR read-политики.
5. **P1:** Oclab branch/contract + workspace-boundary + MCP/doctor.
6. Только затем — Oclab S1/S2 (эмиттер манифеста, materialize, doctor), потом
   S3.

**Definition of Ready для Oclab/bwrap:** все P0 закрыты; `0.9.1` тегирован и
запинован; fixture `.opencode` стартует с гейтом; approvals/audit e2e зелёные;
read-политика объявлена; Oclab чист и имеет approved-контракт.

## 6. Решения человека

1. Read-политика: soft (ro-bind всего, `shell` читает) или hard (dynamic
   RO-bind/broker).
2. `session.move` внутри env: разрешён только внутри RW-корня или создаёт новый
   env?
3. Approvals: RO-снапшот на старте env или live RO-bind?
4. Тег/релиз `0.9.1` и approve контракта.
5. Судьба oclab: закоммитить 7 modified / выбрать чистый base.

## 7. Non-goals

Парсинг `bash` в гейте, uid-split/DynamicUser, microVM, HMAC сейчас,
замена плагина ядром, автоматический `git worktree add/remove/merge`.
