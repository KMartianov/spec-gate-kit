# spec-gate-kit — переносимый комплект управления спецификациями для OpenCode

**Версия `0.9.1` · состояние контрактов — `config/bin/spec-status` · ревизии — `git log`**

**Live-совместимость (2026-12-02):** OpenCode 2.4.3, OMOS 3.0.6; upstream
OMOS-выравнивание — 3.0.8. OpenCode 2.2.5 — исторический baseline, не текущий
таргет.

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
| `config/` | source managed-поставки | CLI, плагин, тесты, шаблоны, доктрина; какие именно файлы ставятся — `kit.json` (см. ниже); legacy-снапшоты вынесены в `examples/legacy/` |
| `kit.json` | логические packs поставки | `core` (`bin/**`), `skills` (4 kit-specific), `skills-local` (9 optional), `agents` (5 built-in), `agents-custom` (5 optional); `project_owned` (`.slim/**`, `.gitignore`, `.github/**`); `executable ["bin/*"]` |
| `MANIFEST.json` | source-манифест schema v2 | payload-only (`files`/`symlinks`), без `source`/`layout`; число файлов определяет `kit.py build` (не хардкодится в тексте); проверяется `kit.py build --check` |
| `docs/` | human-owned документация | ADR, guides/notes, опциональные Diátaxis-страницы; `docs/**` — GOV-2 (tool-immutable), `documentation/**` — opt-in non-GOV2; `docs-lint` проверяет только контракты, `docs-fresh` — read-only freshness |
| `research/` | исследовательские материалы + симуляция `research/sim/` | `M1…M4`, `S1…S6`, `SYNTHESIS.md`, `sim/` (скрипты + результаты) |
| `.slim/spec/` | контракты самого кита, `notes/`, `archive/` | активные и архивные контракты — `config/bin/spec-status --brief`; очередь и назначение — `.slim/spec/ROADMAP.md` (индекс, не контракт); `notes/` — аудит |
| `verify/` | DoD-evidence прогонов (`<id>.json`, schema v3) | **доказательство, не мусор**; число файлов не фиксируется |
| `examples/` | сквозные примеры контрактов | `minimal/` (см. `examples/README.md`) и `legacy/` — старые конфиги, **не** дефолт |
| `VERSION` | semver кита | `0.9.1` |
| `CHANGELOG.md` | история изменений | Keep a Changelog |
| `DEBT.md` | отложенный долг | supply: file↔dir, lockfile, Napalm, `--empty-trash`, concurrency, case-insensitive; lanes: namespaced evidence, cross-lane id merge, removed-lane legacy, path/preflight follow-ups; docs: consumer/ADR render limits |
| `install.sh` | managed-supply installer: plan / apply / verify / adopt | bash ≥ 4.4; plan по умолчанию; см. §3 |
| `.github/workflows/ci.yml` | CI: pytest + `node --test` + manifest + чекеры + `install` + install-smoke | см. §3 |
| `.gitignore` | игнор кэшей (`__pycache__/`, `.pytest_cache/`, `.serena/`, `.spec-gate-kit/`) | `verify/**` **не** игнорируется — см. §5 |
| `.serena/` | локальный кэш serena MCP | не трекается (gitignored) |

### `config/` — CLI, плагин, чекер

LOC здесь не фиксируются (они гниют): `wc -l <path>` или `git log`.

| Путь | Что это |
|---|---|
| `config/plugins/spec-gate.ts` | Сам гейт: `tool.execute.before`, trust anchors (literal + canonical), raw-`..`/symlink пути, linked-worktree fail-closed root, gate-control, allow/block, аудит-JSONL |
| `config/plugins/__tests__/spec-gate.test.ts` | Тесты гейта (`node --test`), включая raw `..`, symlinked anchors, linked worktrees, gate-control |
| `config/bin/spec-approve` | Одобрение человеком: truthful `unchanged`/`recorded`/`needs-record`, `--restamp` diff, `claimed_stamp`; repo-scoped/content-addressed records + `--migrate-approvals`/`--prune-legacy` |
| `config/bin/spec-revoke` | Отзыв: project-relative по repo-key + legacy stores, чистит пустые legacy-каталоги |
| `config/bin/spec-status` | `INTAKE → … → DONE`, `--brief/--aging-days`, `--approvals-dir`; freshness + worktree kind/lane policy/store/`other_worktree`; `INVALID` — exit 1 |
| `config/bin/spec-retire` | `DONE → archive/**`, policy-aware; `--in-lane` only in a genuine linked worktree; печатает `deny` |
| `config/bin/spec-new` | Скаффолд: спека, `.slim/drafts/`, `.slim/worktrees/` + `.slim/worktrees.json` ignore, README, `.gitignore`, `git init`; docs-free, `--docs` adds draft-meta scaffold |
| `config/bin/dod-run` | Исполнение `dod`-чеков → `verify/<id>.json` (v3); approval + fixed store + TOCTOU |
| `config/bin/docs-lint` | Contract-only линт: статус, `scope`, ADR-ссылки, file-like docs paths, коллизии `dod.id`; docs tree не требуется |
| `config/bin/docs-fresh` | Read-only `doc-meta`/hash checker: stable pinned to spec bytes, draft/deprecated, release root/stable, JSON/quiet |
| `config/bin/spec-preflight` | Read-only pre-approval линт: deny-shadow, no-git/pattern warning, dod-history, policy, heavy-дубли |
| `config/bin/wave-run` | Волна; `--execute` representative через sibling `dod-run`, member evidence v3 с guard; fixed store |
| `config/bin/gate-off`, `config/bin/gate-on` | Локальный escape hatch (`<root>/.slim/GATE-OFF`) — только человеку |
| `config/bin/spec_scope.py` | `scope`/glob, `dod`, `approval_conflicts`, `evidence_state`; `repo_key`/`approval_dirs`/`is_linked_worktree`, `lane_policy`, `docs_policy`, freshness |
| `config/tools/gov/check_portability.py` | Исполняемый чекер портируемости: `paths` / `config` / `install` / `agents` / `skills` (stdlib); `install` = target `kit.py verify` + completeness + receipt + independent hash; `agents` = built-in/custom split + prompt budget; `skills` = no OMOS bundled shadowing + no machine tokens |
| `config/tools/gov/kit.py` | CLI managed supply: `build/plan/apply/verify/adopt`, schema v2; default selection from installed; `--select` one-shot; exit 0/1/2/3 |
| `config/tools/gov/kit_manifest.py` | Payload-only schema v2, v1 legacy reader, selection/identity/state, atomic apply, manifest last |
| `config/tools/gov/scope_vectors.json` | Вектор-кейсы glob-семантики `scope` |
| `config/oh-my-opencode-slim/*_append.md` | `agents` = 5 built-in appends; `agents-custom` = 5 role-specific optional appends; compact orchestrator prompt; no `librarian`; `noesis` is a separate future pack, not part of this kit |
| `config/templates/AGENTS.snippet.md` | Минимальный AGENTS-сниппет для проекта (LaTeX, spec-gate, communication, compute) |

**Тесты CLI** — `config/bin/tests/*.py` (21 файл; число строк не фиксируется):
`test_audit_verify.py`, `test_docs_fresh.py`, `test_docs_lint.py`,
`test_dod_run.py`, `test_freshness.py`, `test_gate_marker.py`,
`test_kit_agents_pack.py`, `test_kit_install.py`, `test_kit_manifest.py`,
`test_kit_supply.py`, `test_portable_paths.py`, `test_scope_parity.py`, `test_spec_approve.py`,
`test_spec_new.py`, `test_spec_preflight.py`, `test_spec_retire.py`,
`test_spec_revoke.py`, `test_spec_status.py`, `test_wave_run.py`,
`test_wave_run_real_dod.py`, `test_worktree_lanes.py`.

Остальное в `config/`:
`templates/{spec-template,adr-template,ARCH}.md`,
`command/{spec-approve,spec-retire}.md` (слэш-команды TUI),
`oh-my-opencode-slim/*_append.md` (5 built-in + 5 custom; `agents`/`agents-custom`),
`skills/**` (4 kit-specific; `skills` pack) and `skills-local/**` (9 optional; `skills-local` pack),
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
  `~/.local/share/opencode/approvals/<repo_key>/<sha256(rel_spec)[:16]>-<sha256(bytes)[:16]>-<slug>.json`
  (repo-key = common dir + project subpath; legacy root-key читается dual-accept;
  см. §2 Worktree lanes). `unchanged` печатается только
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

### Worktree lanes (0.7.0)

- **Repo-scoped approvals.** Store — `<approvals>/<repo_key>/`, где
  $\operatorname{repoKey}(r) = \operatorname{SHA256}\bigl(\operatorname{realpath}(\operatorname{gitCommonDir}(r)) \;\|\; \texttt{0x00} \;\|\; \operatorname{rel}(r,\operatorname{gitTopLevel}(r))\bigr)[:16]$
  (`rel="."→""`, fallback `root_hash`). Main и каждый lane
  одного проекта делят store; два gated-подпроекта одного репозитория и клоны —
  нет. Readers additionally scan the legacy root-key store (repo-key wins). New
  records write repo-key with root-relative `spec` and content-addressed name
  `<sha256(rel_spec)[:16]>-<sha256(bytes)[:16]>-<slug>.json`; normal approval
  removes only the same spec+digest inside repo-key, never another version or a
  legacy record.
- **Migration/revoke.** `spec-approve --migrate-approvals` — human-only,
  copy-only, сохраняет `approved_at`/additive fields; `--prune-legacy` удаляет
  только перенесённый legacy-source; сканирует legacy текущего project root
  (main или lane), идемпотентен, stale-запись не мигрирует. `spec-revoke`
  сопоставляет project-relative и удаляет из repo-key **и** всех достижимых
  legacy-stores, чистит пустые legacy-каталоги и предупреждает о нескольких
  stores/запуске из lane; lane, удалённый до cleanup, оставляет недостижимый
  legacy (см. §6).
- **`spec-status`.** `worktree.kind/linked/branch/common_root/worktree_top/
  project_root/main_project_root`, `store=repo|legacy|both|none`,
  `orphans.other_worktree`, `lane: main|linked|other` и
  `policy: lane=none|worktree|invalid` + `lane_error`; `--brief` печатает
  lane/policy и `other-worktree=K`.
- **`spec-retire`.** Использует `is_linked_worktree` (common != git). В
  настоящем lane без `--in-lane` — exit 2 с main project root; `--in-lane`
  допустим только в lane (в main — отказ до проверки state); архив —
  `<project_root>/.slim/spec/archive/`, для подпроекта lane это
  `<lane>/sub/proj/.slim/spec/archive/`.
- **Plugin.** На `.git`-boundary `spec-gate.ts:findRoot` возвращает linked
  worktree даже без `.slim/spec` → fail-closed `no-approval`. Для top-level lane
  writable остаётся `.slim/spec/**`; для subproject lane — `<lane>/<rel>/.slim/spec/**`.
  Если этот вложенный project spec dir отсутствует целиком, fail-closed root —
  lane top, и вложенный путь тоже блокируется: lane не tool-fixable, recreate
  из approved commit или bash/human. Submodule/`--separate-git-dir` сохраняют
  boundary; Python CLI `spec_scope.find_root` остаётся spec-directory-based.
- **Policy/skill.** `ARCH.md` `kit-policy.lane.mode=none|worktree` (legacy
  `mode: branch` — deprecated alias), `path`, `branch`; валидация lazy,
  `spec-status` показывает invalid без падения. `lane.path` не может быть
  absolute/`~`/`..`/backslash и не может жить под `.slim/spec/**`, `verify/**`,
  `.git/**`, `docs/**`; `branch` обязан содержать `{slug}`. `worktrees` skill
  читает policy, требует migration/approval precondition,
  `git check-ignore`/`check-ref-format`, один контракт на lane, merge-time
  `docs-lint`, migrate/prune до удаления lane и **не** запускает
  `git worktree add/remove/merge` автоматически. `optflow-seg` не
  устанавливается и не редактируется; его advisor/workflow rules важнее
  kit-политики.
- **`spec-new`.** Добавляет `.slim/worktrees/` и `.slim/worktrees.json` в
  labeled ignore block (идемпотентно, сохраняя custom `.gitignore`); сам
  каталог не создаёт.

### Documentation lifecycle (0.8.0)

- **Policy.** `ARCH.md` `kit-policy.docs` reads lazily via `docs_policy`:
  `profile: none|draft|release`, `roots: ["docs"]` default. `none` requires no
  docs; `draft` is the same enforcement with an early-stage name; `release`
  requires an existing non-empty root and at least one `stable` page.
  `docs/**` remains the only GOV-2 (human-only) docs zone; `documentation/**` is
  an explicit opt-in and is **not** GOV-2. Invalid policy is
  `profile: invalid` for display, while `docs-fresh` calls the strict reader and
  exits 2 with a clean policy error.
- **`docs-lint` is contract-only.** It does not require Diátaxis directories or
  warn on empty quadrants, and it does not read the docs policy. Missing concrete
  ADR reference — WARNING; a referenced ADR or file-like `docs/...` path that is
  missing — ERROR. Placeholders/planned paths (`<...>`, `*`, `{...}`) are
  ignored. `docs-lint` remains read-only.
- **`spec-new` is docs-free by default.** It creates the spec, `.slim/drafts/`,
  `README.md`, `.gitignore` and no `docs/**`. `--docs` is an explicit
  new-project scaffold: docs index, ADR template + concrete ADR, four Diátaxis
  READMEs whose **leading** `doc-meta {"status":"draft"}` fence precedes the
  heading. It never edits an existing docs tree.
- **`docs-fresh` is read-only.** It scans configured roots for `*.md` (skipping
  `adr/**`, indexes, archives/cache dirs), reads only a leading `doc-meta`
  fence, and reports `ok|stale|unversioned|draft|deprecated|invalid`. `stable`
  requires `sources` with a spec slug and a matching 64-hex `spec_sha256` of the
  current active/archive bytes; `draft`/`deprecated` are not hash-checked.
  `unversioned` is a WARNING under `none|draft` and ERROR under `release`;
  `draft` pages are `doc-draft` warnings under `release`; `release` also errors
  on a missing/empty root (`release-root`) and no stable page
  (`release-stable`). `--json` is one object, `--quiet` suppresses warnings,
  exit is 0 clean/warnings, 1 doc error, 2 policy/usage/read error. Invalid
  leading metadata/slug/hash is a doc error (exit 1); invalid policy or a
  symlink/outside page is a read/policy error (exit 2).
- **`stable` means pinned bytes, not DONE certification.** `docs-fresh` checks
  page↔spec-byte consistency; “stable after release” remains a human rule, not a
  machine verdict. It is a release/check tool, **not** a gate or mandatory DoD.
- **Timing.** Agent drafts live in `.slim/drafts/<slug>/`; a human writes or
  updates **stable** docs after the source contract is released; re-editing the
  spec makes a pinned page stale until the human updates it. ADRs are decision
  records, may precede code, and are skipped by `docs-fresh`. Existing `docs/**`
  is never tool-written; `documentation/**` is agent-writable working docs and
  not GOV-2.

- **Кто что может.** Агентам: `spec-new`, `spec-status` (`--brief`,  `--aging-days`, `--approvals-dir`; freshness/`stale_reason`), `spec-retire
  --done` (DONE/non-standing; under `hybrid` after the evidence commit),
  `dod-run`, `docs-lint`, `spec-preflight`, `wave-run`, `spec-approve --list`
  (read-only). Только человеку: `spec-approve` (write modes;
  `--restamp`, `--record-missing`, `--include-done`,
  `--migrate-approvals`/`--prune-legacy`; mutating modes require an interactive
  TTY and are refused non-interactively; the TUI command passes its explicit
  `--human-tui` path), `spec-revoke`,
  `spec-retire --force`/standing, `gate-off`/`gate-on`, `/spec-approve` и
  `/spec-retire` в TUI.

---

## 3. Установка

**Требования:** bash ≥ 4.4 (`install.sh` проверяет `BASH_VERSINFO` явно),
Python ≥ 3.11. Node ≥ 22 нужен только для тестов гейта, не для установки.

Установка — **managed supply** с манифестом. По умолчанию `install.sh` только
показывает план и ничего не пишет.

```bash
bash install.sh --help
bash install.sh --target DIR                          # plan only (ничего не пишет)
bash install.sh --target DIR --json                   # машиночитаемый план
bash install.sh --target DIR --apply                  # записать чистый план
bash install.sh --target DIR --verify                 # target ↔ installed manifest
bash install.sh --target DIR --adopt                  # явная миграция/rebind
bash install.sh --target DIR --apply --select core,skills
bash install.sh --target DIR --apply --layout user --select core,skills,agents
bash install.sh --target <repo>/.opencode --apply --layout project --select core,skills,agents --init-agents
bash install.sh --target DIR --apply --manage bin/spec-status
bash install.sh --target DIR --apply --replace bin/spec-status --backup
```

- **Selection.** Default — `selection` из installed-манифеста (`core` на чистом
  target). `--select` — **one-shot filter** этого запуска: он не сужает
  записанный `selection`, а warning сообщает, какой installed pack исключён.
  Неизвестный installed pack — explicit error с восстановлением
  `adopt --select <known>`; «все packs» не добавляются.
- **Manifest schema v2.** Source и installed — payload-only; installed
  добавляет `target.path`, `installed_at`, `selection`, `local_overrides`,
  `source_manifest_sha256`; полей `source`/`layout` нет. v1 **installed**
  читается как legacy; v1 **source** требует `kit.py build` до plan/apply, а
  `verify` source-манифест отвергает (exit 2).
- **Verify.** `kit.py verify` сравнивает target только с **installed**
  манифестом: `kind=installed`, `target.path`, payload и непустое `name`.
  Receipt/completeness он не доказывает — это делает
  `check_portability.py install`.
- **Filtered apply.** `apply --select core` обновляет только core; уже
  установленные невыбранные packs остаются на старых bytes, а
  `source_manifest_sha256` — это digest **снимка source**, не per-run applied
  set. Warning перечисляет исключённые packs; обычный `apply` без `--select`
  дообновляет их и сходится. `check_portability install` (core+skills) ловит
  неполный target.
- **Plan/apply/adopt.** `plan` печатает план до записи; `apply` пишет только
  чистый план и манифест **последним**; `--json` для apply — один объект
  `{plan, result}`. Plan/apply/adopt сверяют identity с `kit.json` (`name`,
  `target.path`; `adopt` перебиндивает target); `--manifest` — assertion против
  fresh build, не второй source. State-dir `.spec-gate-kit` должен быть реальным
  каталогом (symlink/файл — hard error); `.spec-gate-kit/.gitignore` = `*`
  пишется до манифеста. File→dir restructure — explicit refusal.
- **Adopt.** Selection берётся из installed, если он читается; иначе packs
  **доказанные на диске** совпадающим source-путём/типом/hash/mode (пустой
  посторонний `skills/` не детектируется); неоднозначность требует `--select`.
  Unknown installed pack: `adopt --select <known>` убирает его из selection, а
  его файлы записывает в `local_overrides` (ничего не удаляет).
- **Overrides.** `--keep-local PATH` записывает override; `--manage PATH`
  снимает override и делает normal re-classification (restore/clean/upgrade/
  conflict-local); `--replace PATH` перезаписывает конфликт, а на override —
  снимает override и пишет payload. `--backup` сохраняет `<path>.bak` перед
  перезаписью; без этого флага backup не создаётся. «force» нет. `--prune`
  переносит removed в `.spec-gate-kit/trash/`, `--strict` считает лишние файлы
  под managed roots ошибкой.
- **Managed layout.** `plugins/`, `bin/**` (рекурсивно; executable — `bin/*`,
  вложенные библиотеки `0644`), `tools/gov/`, `command/`, `templates/`,
  `.spec-gate-kit/manifest.json` (schema v2). `--layout user` (default) treats
  `--target` as the OpenCode config root; `--layout project` requires
  `<repo>/.opencode` and writes `AGENTS.md` to `<repo>/AGENTS.md`. Optional packs
  add `skills/**`: `skills` (4 kit-specific) and `skills-local` (9 optional);
  `oh-my-opencode-slim/**`: `agents` (5 built-in) and `agents-custom` (5
  optional). Only selected packs are written. `install.sh` is not shipped.
- **`agents` pack.** Installs exactly 5 built-in appends (`orchestrator`,
  `explorer`, `oracle`, `fixer`, `council`). **`agents-custom`** installs
  role-specific `docs-writer`, `cpp-expert`, `python-expert`, `math-verifier`,
  `ml-expert` appends and `templates/custom-agents.example.json` (skills,
  permissions, routing, `inheritModelFrom: "orchestrator"`). Without the merge
  into project-owned `oh-my-opencode-slim.json`, custom appends are inert;
  `math-verifier` is read-only only after the example merge. No `librarian`;
  no project-owned `AGENTS.md`/`opencode.json`/`oh-my-opencode-slim.json`.
  `agents` requires `skills`; custom agents require `skills-local` for their
  science/C++ skills.
- **Project-owned** (никогда не пишутся/не удаляются): `AGENTS.md`, `ARCH.md`,
  `PROJECT.md`, `README.md`, `VERSION`, `.slim/**`, `verify/**`, `docs/**`,
  `documentation/**`, `data/**`, `.agent/**`, `.gitignore`, `.github/**`,
  `opencode.json`, `oh-my-opencode-slim.json`, `cli.json`, `tui.json`,
  `dcp.jsonc`. `.spec-gate-kit/**` — self-ignore, не managed payload.
- **`--from-source` удалён**, `--empty-trash` в 0.6.0 не реализован (unknown
  option; см. `DEBT.md`). `check_portability.py install` запускает deployed
  `kit.py verify`, проверяет completeness (core+skills), receipt и независимый
  hash; без `install.sh` в target — «not applicable».
- **Регистрация плагина — project-owned.** Установщик печатает напоминание, но
  **не** редактирует `opencode.json` принимающего проекта; после установки —
  рестарт OpenCode.

CI (`.github/workflows/ci.yml`) гоняет pytest, node-тесты,
`kit.py build --check`, `docs-lint`, portability `config`/`paths`, read-only
`spec-preflight`, `check_portability.py agents`/`skills`, `install` (temp
target, receipt и completeness) и install-smoke (`install.sh`
plan/apply/verify, включая `agents` и `agents-custom`).

---

## 4. Чек-лист подстановок для принимающей машины

`config/` — переносимый source кита, а не снимок конкретной машины. Старые
машинные снапшоты лежат в `examples/legacy/` и не устанавливаются. Перед
переносом проверьте (номера строк — на текущем working tree; сверяйтесь с
файлом, они сдвигаются при правках):

| `файл:line` | Что заменить |
|---|---|
| `config/command/spec-approve.md`, `spec-retire.md` | TUI-команды используют `OPENCODE_CONFIG` (fallback `~/.config/opencode`); для нестандартного target задайте переменную. **Правит только человек**: `config/command/**` — human-owned. |
| `config/AGENTS.md` | **Legacy snapshot**, не дефолт: верхний баннер, старые host/preset/roster. Замените на проектный `AGENTS.md` + `config/templates/AGENTS.snippet.md`. |
| `examples/legacy/opencode.json` | Старые провайдеры/MCP и ключ `plugin`; не копировать. Для проекта — свой `opencode.json` с `plugins`. |
| `examples/legacy/oh-my-opencode-slim.json` | Старый preset `big-pickle`/4 агента; не копировать. Модели и roster — project-owned. |
| `config/oh-my-opencode-slim/*_append.md` | `agents`: 5 built-in; `agents-custom`: 5 optional; без `librarian`; `docs-writer` только в custom. Модели не пинятся. |
| `config/templates/AGENTS.snippet.md` | Минимальные универсальные правила; merge в проектный `AGENTS.md`. |
| `config/bin/spec-new` | Генерирует проектный `README.md` и approval-команду; путей автора больше нет |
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
- `python3 config/tools/gov/check_portability.py config` — legacy-примеры
  харденизированы: в `permission.external_directory` нет каталогов живой
  конфигурации OpenCode; wildcard `"*": "allow"` допустим только при явных
  `deny` для всех human-only CLI; ключи, называющие такой CLI, обязаны быть
  `deny`.
- `python3 config/tools/gov/check_portability.py agents` — built-in/custom
  split, prompt budget, `docs-writer` только в custom, `librarian` нет,
  machine tokens отсутствуют.
- `python3 config/tools/gov/check_portability.py skills` — 4 kit-specific +
  9 local, без vendored OMOS bundled skills и machine tokens.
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
- **Namespaced evidence / cross-lane id merge — вне 0.7.0.** `verify/<id>.json`
  остаётся плоским; один контракт ведётся в одном lane, но два lane могут
  независимо завести один DoD id до merge. После merge `docs-lint` обязателен;
  коллизию лечат переименованием id и повторным DoD, не удалением evidence.
- **Removed-lane legacy — 0.7.0.** `spec-revoke`/`--migrate-approvals
  --prune-legacy` видят legacy-store только существующего lane: удалённый до
  cleanup lane оставляет недостижимую запись. Детали — `DEBT.md`.
- **Supply debt — 0.6.0.** File→dir restructure (explicit refusal), lockfile
  policy, Napalm adapter, `--empty-trash`, concurrency lock и case-insensitive
  paths не реализованы; см. `DEBT.md`.
- **Docs lifecycle — 0.8.0.** `docs-fresh` остаётся release/check-инструментом,
  не гейтом и не обязательным DoD; в CI он пока не подключён, стабильные
  страницы обновляет человек. `docs-lint` не проверяет ADR-содержание и
  `docs_policy`; рендер/контент ADR — отдельный долг. См. `DEBT.md`.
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

- Гейт даёт **трение и аудит-след**, не безопасность. 0.8.0 сохраняет
  **tool-path trust** для собственных якорей гейта: `write`/`edit`/MCP-writer
  больше не подменяют approval-запись, плагин, human-only CLI и audit-журнал
  (`trust-anchor`), а также не правят `GATE-OFF`/`ARCH.md` (`gate-control`). Но
  `bash` (в т.ч. `python -m *`), Code-Mode `execute` и shell-пути
  `spec-new`/`dod-run` остаются честным обходом: записать approval-файл через
  shell по-прежнему можно. `docs/**` защищён от файловых инструментов (включая
  symlink alias), но не от shell. Для устойчивости к противнику нужна
  ОС-изоляция (`bwrap`, uid-split), а не ещё один слой паттернов.
- **Hybrid freshness — 0.5.0, не сертификация безопасности.** Модель требует
  git: без git evidence stale (`VERIFY`). Rebase/squash/force-push меняет
  ancestry — `X` перестаёт быть предком `HEAD`, evidence нужно перезапустить.
  `scope` — project-policy override с известным риском research M4/H2, **не**
  заявление о safety-equivalence глобальному cert. Same-uid и `bash` остаются
  вне гарантий.
- **0.8.0 не меняет freshness/evidence/supply- или lane-схему** и не реализует
  namespaced evidence, `spec-lane` CLI или автоматические
  `git worktree add/remove/merge`. Плоский `verify/<id>.json` и cross-lane
  same-id merge остаются остаточным риском; удалённый до cleanup lane оставляет
  недостижимый legacy. Детали — `DEBT.md`.
- **Docs lifecycle — 0.8.0, не гейт.** `docs-fresh` — read-only release/check
  инструмент: stable означает «страница привязана к этим байтам спеки», **не**
  DONE-сертификацию; `docs-lint` контрактный и не требует docs-каталогов;
  `docs/**` остаётся human-only, `documentation/**` — opt-in non-GOV2.
  `docs-fresh` не входит в гейт, а его consumer/ADR-render долги — в `DEBT.md`.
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
- **Одобрения host-local и repo-scoped.** Записи одобрений живут в
  `<approvals>/<repo_key>/`, где `repo_key` включает common dir и project subpath;
  `spec` в записи root-relative, имя content-addressed. Main и lanes одного
  проекта делят store; клон/перемещение репозитория и другой gated-подпроект —
  нет. Legacy root-key читается dual-accept; `--migrate-approvals` (copy-only,
  human-only) переносит legacy в repo-key, `--prune-legacy` удаляет только
  source. Клон или перемещение ⇒ одобрения не видны ⇒ `SPEC_DESIGN`.
  Восстановление — только человеком: `spec-approve --all`/`--migrate-approvals`.
  Портируемый артефакт — `verify/**`: поле `spec` хранится root-relative (POSIX), чтение dual-accept
  (legacy-абсолютный + относительный), первичная идентичность — `spec_sha256`.
  Проверяется только совпадение `sha256` байтов спеки: approval-файл,
  записанный в обход tool-гейта (shell), ничем не отличается от человеческого.
- `DONE` зарабатывается артефактами (`verify/<id>.json`), а не заявлением;
  состояние никогда не хранится файлом — только выводится.
- Снапшот `config/` — не «настройка по умолчанию»: это рабочая конфигурация
  конкретной машины, требующая ревизии перед переносом (§4).
