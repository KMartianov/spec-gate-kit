# spec-gate-kit — переносимый комплект управления спецификациями для OpenCode

**Версия `0.5.0` · состояние контрактов — `config/bin/spec-status` · ревизии — `git log`**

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
| `MANIFEST.json` | source-манифест | SHA-256/type/mode 58 файлов; детерминирован; проверяется `kit.py build --check` |
| `docs/` | доктрина и заметки | ADR `0000…0004`, Diátaxis-квадранты (`tutorials/`, `how-to/`, `reference/`, `explanation/`), `guides/`, `notes/`, `SPEC-OpenCode-Hardening.md` — **human-owned (GOV-2)** |
| `research/` | исследовательские материалы + симуляция `research/sim/` | `M1…M4`, `S1…S6`, `SYNTHESIS.md`, `sim/` (скрипты + результаты) |
| `.slim/spec/` | контракты самого кита, `notes/`, `archive/` | активные и архивные контракты — `config/bin/spec-status --brief`; очередь и назначение — `.slim/spec/ROADMAP.md` (индекс, не контракт); `notes/` — аудит |
| `verify/` | DoD-evidence прогонов (`<id>.json`, schema v3) | **доказательство, не мусор**; число файлов не фиксируется |
| `examples/` | сквозные примеры контрактов | `minimal/` (см. `examples/README.md`) |
| `VERSION` | semver кита | `0.5.0` |
| `CHANGELOG.md` | история изменений | Keep a Changelog |
| `install.sh` | managed-supply installer: plan / apply / verify / adopt | plan по умолчанию; см. §3 |
| `.github/workflows/ci.yml` | CI: pytest + `node --test` + manifest + чекеры | см. §3 |
| `.gitignore` | игнор кэшей (`__pycache__/`, `.pytest_cache/`, `.serena/`, `.spec-gate-kit/`) | `verify/**` **не** игнорируется — см. §5 |
| `.serena/` | локальный кэш serena MCP | не трекается (gitignored) |

### `config/` — CLI, плагин, чекер

LOC здесь не фиксируются (они гниют): `wc -l <path>` или `git log`.

| Путь | Что это |
|---|---|
| `config/plugins/spec-gate.ts` | Сам гейт: `tool.execute.before`, trust anchors (literal + canonical), raw-`..`/symlink пути, gate-control, allow/block, аудит-JSONL |
| `config/plugins/__tests__/spec-gate.test.ts` | Тесты гейта (`node --test`), включая raw `..`, symlinked anchors, gate-control |
| `config/bin/spec-approve` | Одобрение контракта человеком: truthful `unchanged`/`recorded`/`needs-record`, `--restamp` с diff, `claimed_stamp` (audit), conflict-чек против valid approvals |
| `config/bin/spec-revoke` | Отзыв одобрения (ревертит статус; удаляет записи только отозванных спек) |
| `config/bin/spec-status` | `INTAKE → … → DONE`, read-only, multi-spec, `--json`, `--brief/--aging-days`, `--approvals-dir`/env; freshness model, `algo`/`s.dirty`/`stale_reason`; `INVALID` — exit 1 |
| `config/bin/spec-retire` | `DONE → archive/**` без удаления, policy-aware (`hybrid`/`scope`/`head`); печатает исчезающий `deny`-set; `--done`/`--force` взаимоисключающие |
| `config/bin/spec-new` | Скаффолд проекта: спека, `.slim/drafts/`, Diátaxis-дерево, `docs/adr/`, README, `.gitignore`, `git init` |
| `config/bin/dod-run` | Исполнение `dod`-чеков → `verify/<id>.json` (v3: `scope_digest_algo`, `scope_dirty`); требует валидный approval, store фиксирован, TOCTOU-проверка digest |
| `config/bin/docs-lint` | Линт контрактов: статус, `scope`, ADR-ссылки, коллизии `dod.id` |
| `config/bin/spec-preflight` | Read-only pre-approval линт: deny-shadow, no-git/pattern warning, dod-history, policy, heavy-дубли |
| `config/bin/wave-run` | Волна по контрактам; `--execute` гоняет representative через sibling `dod-run`, затем пишет member evidence v3 с guard; store фиксирован |
| `config/bin/gate-off`, `config/bin/gate-on` | Локальный escape hatch (`<root>/.slim/GATE-OFF`) — только человеку |
| `config/bin/spec_scope.py` | `scope`/glob, strict `dod` ids, `approval_conflicts`, единый `evidence_state`; `freshness_model`, `scope_digest`, `scope_dirty`, `is_ancestor` |
| `config/tools/gov/check_portability.py` | Исполняемый чекер портируемости: `paths` / `config` / `install` (stdlib) |
| `config/tools/gov/kit.py` | CLI managed supply: `build/plan/apply/verify/adopt`, exit 0/1/2/3 |
| `config/tools/gov/kit_manifest.py` | Манифест, классификация, path safety, atomic apply, manifest last |
| `config/tools/gov/scope_vectors.json` | Вектор-кейсы glob-семантики `scope` |

**Тесты CLI** — `config/bin/tests/*.py` (17 файлов; число строк не фиксируется):
`test_audit_verify.py`, `test_docs_lint.py`, `test_dod_run.py`, `test_freshness.py`,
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
  → извлечение целей (writer без разбираемых путей блокируется fail-closed) →
  **trust anchors** (tool-запись в `~/.config/opencode/{plugins,bin,command}/**`,
  `~/.local/share/opencode/approvals/**`, `~/.local/share/opencode/audit/**` →
  `trust-anchor`; чтение разрешено; literal **и** canonical написание
  symlinked-корня одинаково блокируются) → logical- и canonical-root каждого
  target (`path-escape`, если один вид внутри проекта, другой — вне; raw `..`
  после symlink резолвится от target ссылки, как в ядре) → exempt только для
  не-anchor путей (`~/.config/opencode/**`, `/tmp/opencode/**`) →
  **`docs/**` запрещён по logical И canonical**
  (alias/dangling symlink не обходит) → **gate-control** (`<root>/.slim/GATE-OFF`,
  `<root>/ARCH.md`; hardcoded — маркер, созданный человеком, по-прежнему
  открывает проект, но не docs и не сам себя) → `.slim/spec/**` всегда writable →
  **`.slim/drafts/**`** всегда writable (черновики, без мандата) → `.serena/**` →
  мандат по canonical-relative пути. Иначе `[SPEC-GATE BLOCKED]`; причины:
  `docs-immutable` / `gate-control` / `trust-anchor` / `path-escape` /
  `no-mandate` / `deny:<pattern>` / `no-approval` / `inactive-spec`.
- **`scope`-фенс — единственный мандат.** JSON `{"allow": [...], "deny": [...]}`;
  globs `*`, `?`, `[a-z]`, `**` как целый компонент. Пустой/битый фенс не даёт
  ничего (fail-closed). `deny` **глобальный**: он действует и на чужие `allow`;
  поэтому в `deny` только защитные зоны, а non-goals просто не входят в `allow`.
  Больше одного `scope`- или `dod`-фенса — отказ `spec-approve`: читатель
  first-wins мог бы взять не тот блок, который проверял человек.
- **Классы файлов в `.slim/spec/`.** Токен `roadmap`/`index` ⇒ портфельный индекс
  (мандата не даёт); иной токен ⇒ контракт; нет статус-строки ⇒ `undeclared`.
  `archive/**` — неактивная зона (retire без удаления): `spec-retire --done`
  переносит DONE-контракт туда, approval/evidence остаются, мандат исчезает;
  `spec-retire` печатает `deny`-set, который перестаёт действовать;
  `--done`/`--force` взаимоисключающие, а `INVALID` не ретирится даже с
  `--force`.
- **Одобрение — только человек.** `spec-approve` флипает статусную строку в
  `approved`, ставит штамп и хэширует **пост-флип** байты в
  `~/.local/share/opencode/approvals/<sha256(root)[:16]>/<16hex>-<slug>.json`
  (`<16hex>` — `sha256(absolute spec path)[:16]`). `unchanged` печатается только
  при валидной записи, чей `spec_sha256` совпадает с текущими байтами; запись и
  `approved_at` при этом не меняются. Правка одобренной спеки аннулирует запись:
  обычный `spec-approve` откажется (exit 2) и покажет `previous_sha256`,
  `scope.allow/deny`, `dod` ids и `Retention`; повторное одобрение — только
  `--restamp` (печатает diff и перештамповывает). Text-approved спека без записи
  (клон/потерянный store) для одиночной цели даёт `recorded`: `approved_at`
  становится моментом записи, а заявленный в тексте штамп хранится отдельно
  как `claimed_stamp` (audit; aging не двигает). `--all`/`--changed`
  пропускают её как `needs-record` (exit 3), пока человек не передаст
  `--record-missing` или `--restamp`. `--all`/`--changed` также пропускают DONE,
  индексы и `undeclared`; `--include-done` снимает только DONE-фильтр. DONE
  определяется по `freshness.model`: под `hybrid` коммит `verify/**` больше не
  делает контракт открытым, поэтому `--all` пропускает и такой DONE. Запись
  `--restamp`/`recorded` несёт аддитивные поля `previous_sha256`, `scope_allow`,
  `scope_deny`, `dod_ids`, `retention`. Из сессии — только `/spec-approve`.
  Approval проверяет конфликты против **валидных** approvals: deny-shadow и
  `dod-history` — отказ, allow/allow — warning; без git — warning
  `conflict-check-unavailable`, для untracked/новых путей — conservative
  `pattern-shadow` warning (`--strict` превращает no-git в отказ).
- **Черновики.** `.slim/drafts/**` — agent-writable, gitignored, не нормативная
  зона; `docs/**` она не открывает. `tree_dirty` исключает `.slim/drafts/**`
  симметрично `.slim/spec/**`, поэтому черновик не мешает `DONE`.
- **Проектная политика.** `ARCH.md` (project-owned) несёт `kit-policy`:
  `retention.default` = `task|standing` и `freshness.model` (см. ниже).
  Отсутствие `freshness`/`model` — документированный `hybrid`; неизвестное
  значение или тип — `PolicyError`. `spec-preflight` даёт warning, а
  `spec-status`/`spec-retire`/`spec-approve --all` — clean error (exit 1), не
  тихий `DONE`. Tool-запись в `ARCH.md` и `.slim/GATE-OFF` — `gate-control`
  (только человек).
- **optflow-seg precedence.** Kit **не** меняет `optflow-seg`, его
  `documentation/agents/workflow.md`, `scope_sha256` и live
  `~/.config/opencode/bin`; kit туда не устанавливается. Если kit когда-либо
  будет установлен в `optflow-seg` или другой scope-проект, проект обязан
  объявить `freshness.model: scope`; default `hybrid` не имеет права перебить
  проектное значение. `scope` — явный project-policy override, а **не**
  заявление о safety-equivalence глобальному cert (research M4/H2).
- **Обзор портфеля.** `spec-status --brief` — одна строка на контракт;
  `--aging-days N` (default 30) двигает только пороги `stale-approval`/`old-draft`.
  Флаги: `retire-candidate`, `stale-approval`, `old-draft`, `shared-writer`,
  `standing`; project-level `orphans` печатается отдельно:
  `orphans: evidence=N approval=M retired=R` (`retired` — санкционированный
  retire, не orphan), а project-level флаги не зеркалятся в каждый контракт.
  `--approvals-dir PATH`/`OPENCODE_APPROVALS_DIR` выбирает store для
  `spec-status`/`spec-approve`/`spec-retire`/`spec-preflight`/`spec-revoke`;
  `dod-run`/`wave-run` намеренно используют фиксированный host store и
  игнорируют оба.
- **DoD.** Фенс `dod` с `{"checks":[{"id","cmd"}]}`; `dod-run` требует валидный
  approval для текущих байтов (иначе exit 2, ничего не исполняется и evidence не
  пишется), сверяет digest повторно прочитанных байтов перед первым чеком
  (TOCTOU guard), отклоняет destructive-команды до запуска (таймаут 900 с ⇒
  `exit_code 124`) и пишет только `verify/<id>.json`. Evidence v3 добавляет к
  v2-ключам `scope_digest_algo: "v2"` и `scope_dirty`; store фиксирован
  (`spec_scope.APPROVALS_DIR`), без `--approvals-dir`/env. Id проверяется строго:
  `^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`; unsafe/duplicate id — отказ в
  `spec-approve`/`dod-run`/`spec-preflight` и `INVALID` (exit 1) в `spec-status`;
  evidence вне `verify/` не читается.
- **Волна.** `wave-run` планирует только active approved contracts (draft/
  unapproved исключены); duplicate check id у двух членов — группа отказана без
  исполнения. `--execute` запускает representative через sibling `dod-run`
  (sibling предпочтительнее `$PATH`), затем сам пишет evidence остальным членам:
  чужой/устаревший digest или unparseable member evidence не перезаписывается,
  `spec` — root-relative. Member evidence тоже v3: `scope_digest_algo: "v2"` и
  **свой** `scope_dirty`, снятый на plan-time, не унаследованный от
  representative. Exit 1, если хоть одна группа отказана или не зелёная.
- **Состояние выводится, не хранится** (`INTAKE → SPEC_DESIGN → APPROVED →
  VERIFY → DONE`). `DONE` = валидный approval ∧ каждый чек `present` (совпадает
  `spec_sha256`), `exit_code == 0` и fresh по выбранной модели. `spec-status` и
  `contract_state` используют один renderer; индекс, `undeclared` и
  `archive/**` дают `state: null` (archive — `active:false`), а `INVALID`
  (битый/unsafe/duplicate `dod`) — hard error (exit 1), не отображение.
- **Модели свежести** (`ARCH.md` `kit-policy` `freshness.model`; проектное
  значение важнее kit default):
  - `hybrid` (default kit): evidence снято на `X`; `X` — предок `HEAD`,
    `tree_dirty=false` и `scope_dirty=false` **на момент evidence**, текущий
    `scope_sha256` равен записанному, текущий scope чист, а
    `scope_digest_algo="v2"`:

    $$\begin{aligned}
    \text{hybridFresh} &= [\text{ev.tree\_dirty}=\text{false}]
      \land [\text{ev.scope\_dirty}=\text{false}]
      \land [\text{ev.scope\_digest\_algo}=\text{"v2"}] \\
    &\land \operatorname{ancestry}(\text{ev.git\_head}, \text{HEAD})
      \land [\text{ev.scope\_sha256}=\operatorname{scopeDigest}_2(S)]
      \land \lnot\operatorname{scopeDirty}(S)
    \end{aligned}$$

  - `scope`: live-модель `optflow-seg`. Если evidence несёт `scope_sha256` и
    текущий digest доступен, сравнивается **только** он; ancestry, `tree_dirty`,
    `scope_dirty` и `scope_digest_algo` игнорируются. Если evidence без
    `scope_sha256` или текущий digest недоступен — legacy HEAD-fallback
    (`git_head == HEAD`, `tree_dirty == false`).
  - `head`: legacy HEAD-rule (`git_head == HEAD` ∧ `tree_dirty == false`); scope
    не учитывается.
  - Отсутствие `freshness`/`model` — `hybrid`; неизвестное значение/тип —
    `PolicyError`: `spec-status`/`spec-retire`/`spec-approve --all` дают clean
    error (exit 1), `spec-preflight` — warning; молчаливого DONE нет.
- **Evidence v3 и scope-зоны.** v2-ключи сохранены; добавлены
  `scope_digest_algo: "v2"` и `scope_dirty` (attested на момент прогона). v2
  остаётся читаемым: под `hybrid` отсутствие algo — stale; под `scope` —
  digest, если он есть, иначе HEAD; под `head` — legacy. `scope_digest`
  считается по tracked-файлам, покрытым `scope`, и **всегда** исключает
  `.slim/spec/**`, `.slim/drafts/**`, `verify/**`; `scope=None` — все tracked,
  кроме governance. `scope_dirty` — tracked+untracked non-ignored изменения в
  scope (`git status --porcelain -z --untracked-files=all`; rename/delete
  проверяются по обоим путям; ignored и governance не считаются; без git —
  `true`, fail-closed).
- **Что это меняет.** Под `hybrid` коммит `verify/**` и коммиты вне scope
  больше **не** старят DONE. Старят: изменение tracked-файла в scope,
  untracked non-ignored файл в scope, грязный scope сейчас, `tree_dirty` или
  `scope_dirty` на момент evidence, rebase/force-push/squash (`X` не предок),
  отсутствие/чужой `scope_digest_algo`, отсутствие git. `spec-status` печатает
  `freshness.model` и по каждому чеку `scope_digest_algo`, attested
  `scope_dirty` и `stale_reason`; `spec-retire --done` работает после коммита
  evidence под `hybrid`, а `spec-approve --all` такой DONE пропускает.

- **Кто что может.** Агентам: `spec-new`, `spec-status` (`--brief`,
  `--aging-days`, `--approvals-dir`; freshness/`stale_reason`), `spec-retire
  --done` (DONE/non-standing; under `hybrid` after the evidence commit),
  `dod-run`, `docs-lint`, `spec-preflight`, `wave-run`. Только человеку:
  `spec-approve` (`--restamp`, `--record-missing`, `--include-done`),
  `spec-revoke`, `spec-retire --force`/standing, `gate-off`/`gate-on`,
  `/spec-approve` и `/spec-retire` в TUI.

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
машины. Перед переносом замените (номера строк — на текущем working tree;
сверяйтесь с файлом, они сдвигаются при правках):

| `файл:line` | Что заменить |
|---|---|
| `config/command/spec-approve.md:9` | Абсолютный путь в `!`-строке TUI-команды — на путь целевой машины. **Правит только человек**: файл лежит в `deny`-зоне `config/command/**`, агент писать в него не вправе (GOV-2). |
| `config/AGENTS.md:527,529` | Пути Python-окружения (`~/ml_base/.venv`, `uv pip …`) |
| `config/AGENTS.md:530,532` | Локальные проекты/conda (`~/Projects/…`, `~/.conda/envs/…`) |
| `config/AGENTS.md:349-360` | Таблица моделей/ролей (`opencode-go/*`) и их варианты |
| `config/AGENTS.md:403-407` | Таблица councillors (`@council`) |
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
Чекер даёт `rc=0` — `0` нарушений; информационные `note:` делятся на
`[doctrine]` (упоминания `~/.config/opencode`), `[code]` и
`[evidence-inactive]` (доказательства архивных контрактов). Как нарушения они не
засчитываются, и их число растёт с `verify/**`.

---

## 5. Состояние и честность

**Проверено командами (числа в тексте не фиксируются — они гниют):**

- `python3 -m pytest config/bin/tests -q` — изоляция тестов; пути CLI
  резолвятся от `__file__`, не от живой машины.
- `node --test config/plugins/__tests__/spec-gate.test.ts` — TS-паритет гейта.
- `python3 config/tools/gov/kit.py build --check` — сверка source-манифеста с
  деревом; после правок managed-файлов сначала `kit.py build`, иначе `--check`
  красный (манифест не обновляется этим docs-изменением).
- `python3 config/tools/gov/check_portability.py config` — снапшот харденизирован:
  в `permission.external_directory` нет каталогов живой конфигурации OpenCode;
  `bash` всех агентов — объектные карты без human-only CLI.
- `python3 config/tools/gov/check_portability.py paths` — `rc=0`: жёстких
  нарушений нет; информационные `note:` про `~/.config/opencode` и архивные
  evidence не влияют на код возврата.
- `python3 config/bin/docs-lint` — без ERROR.

**Почему `verify/**` трекается.** `.gitignore` существует и намеренно **не**
игнорирует `verify/**`: это доказательство прогонов DoD (schema v3), а не мусор.
Feedback-правило источника: editing spec invalidates approval **и** evidence, поэтому
и то, и другое коммитится. Под `hybrid` коммит `verify/**` больше не старит
DONE: evidence привязано к коммиту-предку, а governance-зоны исключены из
scope-digest.

**Freshness (0.5.0).** Kit default — `hybrid`; `ARCH.md` может объявить
`freshness.model: scope` (live `optflow-seg`) или `head` (legacy), и проектное
значение важнее default. `optflow-seg` не модифицируется и не переустанавливается:
его `documentation/agents/workflow.md`/`scope_sha256` остаются авторитетными, а
при установке kit туда проект обязан объявить `scope` — `hybrid` не перебивает
policy. Решение и формула зафиксированы в
`.slim/spec/notes/freshness-hybrid-decision-2026-11-30.md`; human-owned ADR в
`docs/**` не создавался.

**Не решено (честно).**
- **Worktree/manifest — вне 0.5.0.** Worktree lanes, repo-scoped approvals,
  namespaced evidence (`verify/<slug>/<id>.json`) и manifest selection/verify
  (`managed-supply-fix-p0`) этот релиз не меняет.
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

- Гейт даёт **трение и аудит-след**, не безопасность. 0.5.0 закрывает
  **tool-path trust** для собственных якорей гейта: `write`/`edit`/MCP-writer
  больше не подменяют approval-запись, плагин, human-only CLI и audit-журнал
  (`trust-anchor`), а также не правят `GATE-OFF`/`ARCH.md` (`gate-control`). Но
  `bash` (в т.ч. `python -m *`), Code-Mode `execute` и shell-пути
  `spec-new`/`dod-run` остаются честным обходом: записать approval-файл через
  shell по-прежнему можно. `docs/**` защищён от файловых инструментов (включая
  symlink alias), но не от shell. Для устойчивости к противнику нужна
  ОС-изоляция (`bwrap`, uid-split), а не ещё один слой паттернов.
- **Hybrid freshness — не сертификация безопасности.** Модель требует git:
  без git evidence stale (`VERIFY`). Rebase/squash/force-push меняет ancestry —
  `X` перестаёт быть предком `HEAD`, evidence нужно перезапустить. `scope` —
  project-policy override с известным риском research M4/H2, **не** заявление о
  safety-equivalence глобальному cert. Same-uid и `bash` остаются вне гарантий.
- **0.5.0 не чинит** worktree lanes, repo-scoped approvals, namespaced evidence
  и manifest selection/verify (`managed-supply-fix-p0`). Это отдельные
  контракты; здесь менялась freshness-модель и согласованность CLI.
- **Что гейт не держит.** Вложенный `.git` под gated root создаёт намеренную
  repo-границу и может работать как agent-writable off-switch (`findRoot`
  останавливается на `.git`); непокрытая конфигурация (`opencode.json`,
  `skills/**`, `AGENTS.md`) не является tool-gate anchor; `bash` остаётся общим
  обходом. Это ограничения модели, а не новые гарантии.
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
  (schema v3): «релиз — это релиз только после `git push`». Удалённый репозиторий —
  граница доверия; локальный `.git` перезаписываем тем же пользователем.
- **Одобрения host-local.** Записи одобрений
  (`~/.local/share/opencode/approvals/<rootHash>/<16hex>-<slug>.json`, где
  `rootHash = sha256(str(root))[:16]`, а `<16hex> = sha256(absolute spec path)[:16]`)
  привязаны к абсолютному пути корня проекта и к абсолютному пути спеки в имени
  файла. Клон или перемещение репозитория ⇒
  одобрения не видны ⇒ контракт в `SPEC_DESIGN`. Восстановление — только
  человеком: `~/.config/opencode/bin/spec-approve --all`. Портируемый артефакт —
  `verify/**`: поле `spec` хранится root-relative (POSIX), чтение dual-accept
  (legacy-абсолютный + относительный), первичная идентичность — `spec_sha256`.
  Проверяется только совпадение `sha256` байтов спеки: approval-файл,
  записанный в обход tool-гейта (shell), ничем не отличается от человеческого.
- `DONE` зарабатывается артефактами (`verify/<id>.json`), а не заявлением;
  состояние никогда не хранится файлом — только выводится.
- Снапшот `config/` — не «настройка по умолчанию»: это рабочая конфигурация
  конкретной машины, требующая ревизии перед переносом (§4).
