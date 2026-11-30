# Freshness Hybrid 0 — ancestry-certified DONE with project-policy override

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-29T23:16:28.653010+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка репозитория `spec-gate-kit` (без отдельного worktree)
- **Task slug:** `freshness-hybrid-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, разрешена запись только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

1. **`DONE` несовместим с коммитом evidence.** `gate-integrity-p0` оставил
   HEAD-rule: passing требует `git_head == HEAD` и `tree_dirty == false`.
   Документированный flow «закоммить код → `dod-run` → закоммить `verify/`»
   сдвигает HEAD и делает все checks stale. На `gate-integrity-p0` evidence
   снято на `81329c4`, а HEAD после evidence-коммита — `9f031e6`; `DONE`
   существует только в окне между `dod-run` и коммитом.
2. **Research vs project policy.** Собственное исследование кита
   (`research/SYNTHESIS.md`, M4/H2) отвергло scope-shallow как **сертификацию**
   (`+1.1` п.п. false-DONE за `~3.4` мин) и сохранило глобальный cert
   (ADR-0004). При этом `optflow-seg` уже использует `scope_sha256` как
   freshness, и правила научного руководителя там важнее.
3. **Нужен компромисс, не замена одного другим.** Hybrid ancestry сохраняет
   привязку evidence к конкретному коммиту `X` и проверяет, что `X` — предок
   текущего `HEAD`, а содержимое scope не менялось. Коммит `verify/` больше не
   убивает `DONE`; посторонний коммит вне scope — тоже.
4. **Проект должен уметь выбрать свою модель.** Kit — инструмент автора;
   `optflow-seg` не переустанавливается и не переписывается. `ARCH.md`
   объявляет `freshness.model: hybrid|scope|head`; проектное значение важнее
   default.

### 1.2 Цели

- Ввести `freshness.model` в `ARCH.md` `kit-policy`: `hybrid` (default),
  `scope`, `head`; invalid/unknown — `PolicyError`; отсутствие — `hybrid`.
- Реализовать **hybrid ancestry**:
  - evidence снято на чистом дереве (`tree_dirty=false`);
  - scope-специфичный `scope_dirty=false` на момент evidence;
  - `ev.git_head` — предок текущего `HEAD` (`git merge-base --is-ancestor`);
  - `scope_sha256` совпадает с текущим digest;
  - `scope_dirty` в текущем дереве отсутствует;
  - `spec_sha256` и approval валидны.
- `DONE` переживает коммит `verify/` и коммиты вне scope; ломается при
  изменении scope, dirty scope, rebase/force-push (X не предок) и stale
  evidence.
- Evidence v3: `scope_digest_algo` (`v2`) и `scope_dirty`; `scope_digest`
  исключает governance-зоны (`.slim/spec/**`, `.slim/drafts/**`, `verify/**`).
- `scope` policy сохраняет поведение `optflow-seg`/live: сравнение
  `scope_sha256`, без ancestry; legacy evidence без `scope_sha256` — HEAD
  fallback.
- `head` policy сохраняет текущую HEAD-rule как legacy-режим.
- `spec-status`/`spec-retire`/`spec-approve --all` используют **один**
  `evidence_state` и выбранную policy; `dod-run`/`wave-run` пишут v3.
- `spec-status` показывает `freshness.model`, `scope_digest_algo`,
  `scope_dirty`; stale-причина видна в JSON.
- Версия `0.5.0`; `AGENTS.md`, README, CHANGELOG и MANIFEST синхронизированы.

### 1.3 Non-goals (категорически запрещено менять)

- **Не менять `optflow-seg`**, его `documentation/agents/workflow.md`,
  `.slim`, live `~/.config/opencode/bin` и решения научного руководителя.
  `optflow-seg` остаётся на своей `scope`-модели; kit туда не устанавливается.
- **Не менять глобальный `deny`** (вариант A) и trust anchors.
- **Не делать worktree lanes**, repo-scoped approvals, namespaced evidence.
- **Не менять manifest-механизм** (`kit.json`, selection, verify kind,
  source completeness) — отдельный `managed-supply-fix-p0`.
- **Не менять `docs/**`** и не создавать ADR: `docs/adr/0004-dod-evidence-artifacts.md` остаётся
  человеческим документом; hybrid-решение фиксируется в этой спеке и
  `.slim/spec/notes/`.
- **Не добавлять новый state-store**; состояние выводится.
- **Не менять approval-store key/имя записи.**
- **Не заявлять**, что `scope`-модель safety-equivalent глобальному cert:
  это явный project-policy override с известным риском M4/H2.

---

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** HEAD-rule несовместим с committed evidence; scope-only
  сертификация отвергнута исследованием кита, но уже принята в `optflow-seg`.
- **Принятое решение:** default `hybrid` для kit; `ARCH.md` может выбрать
  `scope` (optflow-seg/live) или `head` (legacy). Hybrid:
  - evidence привязано к коммиту `X`;
  - `DONE` означает «сертифицировано на X, X — предок HEAD, scope не менялся»;
  - `scope_dirty` (tracked+untracked non-ignored в scope) и `scope_sha256`
    закрывают новые/изменённые файлы;
  - governance-зоны исключены из digest/dirty.
  - Базовый ADR: `docs/adr/0004-dod-evidence-artifacts.md` (freshness-клауза
    заменяется этим контрактом; человеческий ADR может быть добавлен позже).
- **Отвергнутые альтернативы:**
  - **Оставить global HEAD cert:** несовместим с commit `verify/`; требует
    менять политику доказательств или оставлять proof незакоммиченным.
  - **Scope-only для kit:** принимает `+1.1` п.п. false-DONE без явного
    project-policy выбора; research M4/H2 против.
  - **Hybrid по patch-id/rebase:** сложнее, не нужен для kit; force-push/rebase
    ⇒ stale и re-run.
- **Последствия:**
  - Позитивные: `DONE` переживает evidence-коммит; `spec-retire --done`
  работает после коммита proof; unrelated commits не ломают DONE; project
  policy сохраняет `optflow-seg`.
  - Негативные: rebase/squash меняет ancestry ⇒ re-run; hybrid — новая
  семантика, требует ADR/README; `scope_dirty` может быть строже live-scope.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `ARCH.md` `freshness`

```kit-policy
{
  "freshness": {
    "model": "hybrid"
  }
}
```

- `model`: `hybrid | scope | head`; отсутствие `freshness`/`model` → `hybrid`;
  неизвестное значение/тип → `PolicyError`.
- `scope` — live-совместимая модель для проектов, где правила владельца
  важнее (например, `optflow-seg`); `head` — legacy; `hybrid` — default kit.
- `read_kit_policy` сохраняет остальные ключи; `spec-preflight` warning при
  invalid policy; `spec-status`/`spec-retire` fail-safe: invalid policy → не
  тихий `DONE`, а ошибка/`VERIFY` согласно policy reader.

### 3.2 Evidence v3

Ключи v2 сохраняются; добавляются:

| Поле | Тип | Смысл |
|---|---|---|
| `scope_digest_algo` | `"v2"` | алгоритм `scope_sha256`; отсутствие/иное — legacy/stale для hybrid |
| `scope_dirty` | bool | в scope на момент прогона были tracked/untracked non-ignored изменения |

Схема v3 (exact keys, плюс `timeout` только при таймауте):

```json
{
  "check": "<id>",
  "cmd": "<cmd>",
  "exit_code": 0,
  "started_at": "<ISO8601>",
  "finished_at": "<ISO8601>",
  "duration_s": 1.23,
  "spec": ".slim/spec/<slug>.md",
  "spec_sha256": "<64-hex>",
  "tail": "<last 2000 chars>",
  "git_head": "<40-hex|null>",
  "tree_dirty": false,
  "scope_sha256": "<64-hex|null>",
  "scope_digest_algo": "v2",
  "scope_dirty": false
}
```

- `dod-run` пишет v3; `wave-run` member evidence копирует эти поля.
- `spec-status` читает v2 legacy: `scope_digest_algo` отсутствует ⇒ для
  `hybrid` stale; для `scope` — использовать `scope_sha256`, если он есть;
  для `head` — HEAD-rule.
- `scope_sha256` — digest tracked-файлов, покрытых `scope`, **исключая**
  `.slim/spec/**`, `.slim/drafts/**`, `verify/**`; `scope=None` означает
  «все tracked, кроме governance».
- `scope_dirty` вычисляется по `git status --porcelain -z --untracked-files=normal`
  с фильтром `scope_allows`; rename/delete проверяются по обоим путям; при
  отсутствии git — `true` (fail-closed) для hybrid.

### 3.3 Формула

Пусть $X = \text{ev.git\_head}$, $H = \text{HEAD}$, $S$ — текущий scope.

$$
\begin{aligned}
\text{ancestry}(X,H) &= [X=H] \lor \operatorname{git\ merge\text{-}base\ --is\text{-}ancestor}(X,H) \\
\text{hybridFresh} &= [\text{ev.tree\_dirty} = \text{false}]
  \land [\text{ev.scope\_dirty} = \text{false}] \\
  &\land [\text{ev.scope\_digest\_algo} = \text{"v2"}]
  \land [\text{ev.git\_head} \ne \text{null}]
  \land \text{ancestry}(\text{ev.git\_head}, H) \\
  &\land [\text{ev.scope\_sha256} = \operatorname{scopeDigest}_2(S)] \\
  &\land \lnot \operatorname{scopeDirty}(S)
\end{aligned}
$$

$$
\text{passing}_c \iff \text{present}_c \land \text{exit}_c=0
  \land [\text{spec\_sha256}_c = \operatorname{sha256}(\text{spec})]
  \land \text{fresh}_c
$$

`DONE` = valid approval ∧ all checks passing. `present` remains spec-hash
match; a stale check is `VERIFY`, never `DONE`.

### 3.4 Policy models

| Model | Freshness rule | Use |
|---|---|---|
| `hybrid` (default) | formula §3.3 | kit; committed evidence; unrelated commits |
| `scope` | `scope_sha256` matches current digest; no ancestry; legacy fallback HEAD if missing | `optflow-seg`/live project policy |
| `head` | v2 HEAD-rule (`ev.git_head==HEAD`, `tree_dirty=false`) | legacy |

`scope` must reproduce live behavior exactly enough for `optflow-seg` evidence:
if `scope_sha256` is present, compare; if absent, fall back to HEAD-rule; do
not require `scope_digest_algo`/ancestry. `hybrid` is not used to override a
project that declares `scope`.

### 3.5 CLI/state behavior

- `spec-status`: `freshness.model` in report; `checks` expose
  `scope_digest_algo`, `scope_dirty`, `stale_reason` (additive). `DONE` uses
  policy; `INVALID` unchanged.
- `spec-retire`: `contract_state` under policy; hybrid allows retire after
  evidence commit; `--done` works when all checks fresh.
- `spec-approve --all`: skip DONE under policy; hybrid keeps DONE after
  evidence commit.
- `dod-run`: writes v3; `scope_dirty` computed; no evidence approval changes.
- `wave-run`: member evidence v3; `scope_digest_algo: "v2"`, `scope_dirty`
  computed for member scope; guard remains.
- `spec-preflight`: policy warning on invalid; no new shape lint.

### 3.6 Инварианты

1. `DONE` never true if any check is `stale`.
2. Hybrid never accepts `git_head` that is not an ancestor of HEAD.
3. Hybrid never accepts a non-empty `scope_dirty`.
4. `scope` policy doesn't use ancestry; `head` policy doesn't use scope.
5. Governance zones (`.slim/spec`, `.slim/drafts`, `verify`) never make
   `scope_dirty`/digest stale.
6. A commit of `verify/**` alone does not stale hybrid evidence.
7. A commit changing a tracked file in scope stales it; an untracked non-ignored
   file in scope stales it.
8. No git ⇒ hybrid stale; never fail-open.

### 3.7 Ограждение `scope`

```scope
{
  "allow": [
    "config/bin/spec_scope.py",
    "config/bin/spec-status",
    "config/bin/spec-retire",
    "config/bin/spec-approve",
    "config/bin/dod-run",
    "config/bin/wave-run",
    "config/bin/tests/**",
    "config/templates/ARCH.md",
    "config/templates/spec-template.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "README.md",
    "CHANGELOG.md",
    "VERSION",
    "MANIFEST.json"
  ],
  "deny": [
    "docs/**",
    "config/command/**",
    "**/approvals/**",
    "**/audit/**",
    ".slim/GATE-OFF",
    "ARCH.md",
    "**/*.db"
  ]
}
```

`docs/**`/`config/command/**` — guardrails; `ARCH.md`/`GATE-OFF` — gate-control.
Non-goals не в `deny`.

---

## Раздел 4. Evidence Path (план доказательства)

- **Стратегия:** `verification-planning`; unit/integration on temp git repos;
  no new QA framework.
- **Ключевые кейсы:**
  1. evidence at X, HEAD X, scope clean → DONE.
  2. commit evidence (HEAD Y, X ancestor) → DONE.
  3. unrelated commit outside scope → DONE.
  4. commit inside scope → VERIFY.
  5. untracked non-ignored file in scope → VERIFY.
  6. rebase/cherry-pick X not ancestor → VERIFY.
  7. `tree_dirty=true` or `scope_dirty=true` at run → VERIFY.
  8. legacy v2 evidence / missing algo → hybrid VERIFY; scope policy behavior.
  9. no git → hybrid VERIFY.
  10. `ARCH.md` model invalid/unknown → PolicyError/warning; `scope` and `head`
      models produce their documented states.
  11. `spec-retire --done` after evidence commit succeeds under hybrid.
  12. `spec-approve --all` skips DONE after evidence commit under hybrid.
  13. wave-run member evidence v3 fields/relative spec.
- **Команды:**
  ```bash
  python3 -m pytest config/bin/tests -q
  node --test config/plugins/__tests__/spec-gate.test.ts
  python3 config/tools/gov/kit.py build --check
  python3 config/bin/docs-lint --spec freshness-hybrid-p0
  python3 config/tools/gov/check_portability.py config
  python3 config/tools/gov/check_portability.py paths
  python3 config/tools/gov/check_portability.py install
  python3 config/bin/spec-preflight --spec freshness-hybrid-p0
  ```
- **Тяжёлый прогон:** один контракт; `heavy --`; строки `cmd` не менять.

---

## Раздел 5. Definition of Done

- [ ] `freshness.model` policy (`hybrid` default/`scope`/`head`), invalid →
      explicit error; optflow-seg policy not overridden.
- [ ] Evidence v3 fields, v2 dual-read, `scope_digest_algo`, `scope_dirty`.
- [ ] `scope_digest` excludes governance; `scope_dirty` covers tracked/untracked
      in scope; no git fail-closed.
- [ ] Hybrid ancestry formula implemented in one renderer; `DONE` survives
      evidence commit and unrelated commits; scope change/rebase/dirty stale.
- [ ] `scope` model matches live behavior; `head` legacy.
- [ ] `spec-status`/`spec-retire`/`spec-approve --all`/`dod-run`/`wave-run`
      consistent; JSON additive.
- [ ] `spec-retire --done` after evidence commit works under hybrid.
- [ ] ARCH/README/AGENTS/orchestrator/CHANGELOG 0.5.0; optflow-seg precedence
      documented; freshness decision note in `.slim/spec/notes/`.
- [ ] MANIFEST rebuilt; build --check clean.
- [ ] pytest/node/docs-lint/preflight/portability green.
- [ ] Evidence committed; contract retired via `spec-retire --done`.

```dod
{
  "checks": [
    {"id": "freshness-hybrid-p0-pytest", "cmd": "python3 -m pytest config/bin/tests -q"},
    {"id": "freshness-hybrid-p0-ts", "cmd": "node --test config/plugins/__tests__/spec-gate.test.ts"},
    {"id": "freshness-hybrid-p0-build", "cmd": "python3 config/tools/gov/kit.py build --check"},
    {"id": "freshness-hybrid-p0-docs-lint", "cmd": "python3 config/bin/docs-lint --spec freshness-hybrid-p0"},
    {"id": "freshness-hybrid-p0-config", "cmd": "python3 config/tools/gov/check_portability.py config"},
    {"id": "freshness-hybrid-p0-paths", "cmd": "python3 config/tools/gov/check_portability.py paths"},
    {"id": "freshness-hybrid-p0-install", "cmd": "python3 config/tools/gov/check_portability.py install"},
    {"id": "freshness-hybrid-p0-preflight", "cmd": "python3 config/bin/spec-preflight --spec freshness-hybrid-p0"}
  ]
}
```

---

## Раздел 6. Фазы автономного исполнения

| # | Фаза | Субагент | Результат |
|---|---|---|---|
| 1 | Policy + digest/dirty helpers | `@python-expert` | `ARCH.md` freshness, `scope_digest_v2`, `scope_dirty`, tests |
| 2 | Hybrid/scope/head renderer | `@python-expert` | `evidence_state`, ancestry, stale reasons; parity tests |
| 3 | Evidence v3 writers | `@python-expert` | `dod-run`, `wave-run`, tests |
| 4 | CLI consistency | `@python-expert` | status/retire/approve --all, tests |
| 5 | Docs/version/manifest | `@docs-writer` + `@fixer` | 0.5.0, policy/precedence docs, MANIFEST |
| 6 | Independent verification | `@oracle` | verdict on formula/edge cases |

**Порядок:** 1 → 2 → 3 → 4 → 5 → 6. `spec_scope.py` один writer на фазу.
`optflow-seg` не трогать.

---

## Approval (одобряет только человек)

Одобрение — только человек: `~/.config/opencode/bin/spec-approve freshness-hybrid-p0`
или `/spec-approve freshness-hybrid-p0`. Агент не пишет approval и не меняет
статусную строку. Правка спеки после одобрения инвалидирует approval и evidence.
