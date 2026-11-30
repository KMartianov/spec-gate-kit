# Docs Lifecycle 0 — documentation after the contract, not before it

- **Статус спецификации:** `approved`
- **Утверждено:** 2026-11-30T15:04:48.807330+00:00 (human)
- **Дата создания:** 2026-11-30
- **Автор:** orchestrator
- **Целевая ветка / worktree:** текущая ветка `spec-gate-kit`; без lane
- **Task slug:** `docs-lifecycle-p0`
- **Retention:** `task`

> **Zero-Code Gate.** Пока статус `draft`, писать можно только в `.slim/spec/**`.
> Мандат записи даёт **`scope`**, а не сам факт одобрения. `docs/**` закрыт
> безусловно для tool-записей; `.slim/spec/**` всегда writable.

## Раздел 1. Цели и границы (Scope)

### 1.1 Зачем

Кит заставляет писать документацию **до** готовности проекта:

- `spec-new` создаёт все четыре Diátaxis-каталога, ADR и README-заглушки;
- `docs-lint` считает отсутствие любого из пяти каталогов **ERROR**;
- `docs-lint` требует конкретную ADR-ссылку в каждой спеке; без неё — ERROR;
- у страниц нет метаданных, по которым можно отличить черновик от стабильной
  документации и понять, что страница устарела после изменения спеки.

В результате документация либо пишется слишком рано и гниёт, либо `docs-lint`
перестают запускать. Нужно: не требовать docs до готовности, оставить черновики
в agent-owned зоне, а стабильные страницы привязать к байтам source-спеки и
проверять их read-only.

### 1.2 Цели

- **Docs policy lazy.** `ARCH.md` `kit-policy.docs` (`profile`, `roots`) читается
  отдельным `docs_policy(root, strict=False)`; `read_kit_policy` не меняет
  форму. Default: `profile: none`, `roots: ["docs"]`.
- **Профили:**
  - `none` — docs не обязательны; `docs-lint` не требует каталогов;
    unversioned-страницы — WARNING; stable-страницы всё равно проверяются;
  - `draft` — то же enforcement, что `none`; явная стадия ранних черновиков;
  - `release` — docs root должен существовать и быть непустым; нужна хотя бы
    одна `stable`-страница; unversioned — ERROR; `draft`-страницы — WARNING
    (не release-ready), но не ERROR; missing/empty root — ERROR.
- **`docs-lint` — только контракты.** Убрать обязательные Diátaxis-каталоги и
  empty-quadrant warnings; отсутствие ADR-ссылки — WARNING, отсутствующий
  *упомянутый* ADR или docs-path — ERROR. `DOCS_REF_RE` признаёт только
  file-like токены с расширением; `<...>`, `*`, `{...}` — планы/placeholder,
  не проверяются.
- **`spec-new` по умолчанию docs-free:** `.slim/spec/`, `.slim/drafts/`,
  `README.md`, `.gitignore`, спека; **никаких** `docs/**`. `--docs` — явный
  opt-in: docs index, ADR template + concrete ADR, четыре Diátaxis README с
  `doc-meta {"status":"draft"}`. `--docs` — scaffold-time действие, не
  редактирование существующих docs.
- **`docs-fresh` — read-only проверка зрелости.** Новый `bin/docs-fresh`:
  - `doc-meta`-фенс JSON у страницы (namespaced, не пересекается с примерами
    схемы);
  - `stable` требует `sources` (spec slug + `spec_sha256`) и совпадения хеша
    текущих байтов active/archive спеки;
  - `draft`/`deprecated` не проверяются на hash;
  - страница без `doc-meta` — `unversioned`;
  - invalid policy/slug/hash/fence — fail closed; `docs/**` остаётся human-only.
- **`stable` = pinned bytes, не DONE-сертификация.** `docs-fresh` проверяет
  согласованность страницы с указанными байтами спеки; политика «stable после
  DONE» остаётся человеческим release-правилом, не машинным вердиктом.
  Это сохраняет портируемость docs через клоны, где host-local approvals нет.
- **Совместимость:** `docs/**` по-прежнему закрыт гейтом; `documentation/**` —
  рабочие документы, **не** GOV-2; advisor rules проекта важнее kit defaults;
  `optflow-seg` не устанавливается/не редактируется.
- **Версия:** 0.8.0; README/AGENTS/orchestrator/CHANGELOG/ARCH/MANIFEST.
- **Тесты/DoD:** docs-lint (no dirs, ADR warning, placeholder docs path),
  docs-fresh (stable/stale/draft/release/invalid policy/symlink/JSON),
  spec-new (default docs-free, `--docs` draft-meta, `--docs` + docs-lint),
  docs_policy (default/valid/invalid/roots), full pytest/build/preflight/paths.

### 1.3 Non-goals

- Не менять `docs/**`-immutability, gate, approvals, freshness, worktree lanes.
- Не позволять агенту **редактировать существующие** `docs/**`; `spec-new
  --docs` — разрешённый scaffold-time writer нового проекта (только по явному
  запросу человека; не редактирует существующий docs tree).
- Не вводить обязательную документацию для каждого контракта.
- Не генерировать stable-страницы из спеки.
- Не проверять текст, внешние ссылки, ADR-содержание; только наличие,
  метаданные и hash.
- Не менять `spec-template` ADR-ссылку на обязательную: `--docs` создаёт ADR,
  default docs-free оставляет ADR-отсутствие WARNING.
- Не добавлять `docs-fresh` в гейт или обязательный DoD всех проектов; это
  release-инструмент/чекер.
- Не делать `documentation/**` публичной GOV-2-зоной; только `docs/**`.

## Раздел 2. Архитектурное решение (Mini-ADR)

- **Контекст:** docs-lint требует раннюю документацию; stable docs стареют без
  метаданных; docs/** human-only; `docs.profile` объявлен, но не потребляется.
- **Принятое решение:**
  1. `docs_policy(root, strict=False)` — lazy reader, default
     `{"profile":"none","roots":["docs"]}`; invalid non-strict →
     `profile:"invalid"` + `invalid` reason; strict → `PolicyError`;
     `read_kit_policy` shape frozen.
  2. `docs-lint` не требует каталогов; ADR-отсутствие — WARNING; missing
     referenced ADR/path — ERROR; placeholder/planned docs path не проверяется.
  3. `spec-new` default docs-free; `--docs` full scaffold with draft-meta stubs.
  4. `docs-fresh` + `doc-meta`; read-only; stable hash; `release` требует
     непустой root и stable page; unversioned/draft severity.
  5. `docs/**` остаётся human-only; `.slim/drafts` — черновики; `documentation`
     — рабочие документы без GOV-2.
  - Базовые ADR: `docs/adr/0001-gate-as-soft-guardrail.md`,
    `docs/adr/0003-derived-lifecycle-state.md`.
- **Отвергнутые альтернативы:**
  - Оставить обязательные Diátaxis-каталоги — ровно та проблема; отклонено.
  - Автогенерировать stable docs — человеческая публикация/редактура; отклонено.
  - Разрешить агенту писать `docs/**` — ломает GOV-2; отклонено.
  - Требовать ADR в каждой спеке — decision log ≠ user docs; WARNING.
  - Отдельный docs store — docs-fresh выводит всё из `doc-meta` + bytes.
  - Проверять DONE в docs-fresh — host-local approvals сделают docs
    непортируемыми; stable = pinned bytes, release — human rule.
- **Последствия:**
  - Positive: docs не обязательны до готовности; stable имеют source hash;
    unversioned/draft/release видны; docs-lint снова полезен.
  - Negative: stable-страницы нужно помечать `doc-meta`; старые docs дают
    warning; release требует миграции; `docs/**` human-only; `--docs` — только
    scaffold.

---

## Раздел 3. Спецификация контрактов и интерфейсов (Reference)

### 3.1 `docs_policy` (`spec_scope.py`)

```python
def docs_policy(root: Path, *, strict: bool = False) -> dict[str, object]
```

- Read `ARCH.md` first `kit-policy` fence directly (not via `read_kit_policy`);
  same fence parser as lane/freshness.
- Absent file/fence/docs → `{"profile":"none","roots":["docs"]}`.
- `docs.profile`: `none|draft|release` (default none).
- `docs.roots`: list of safe relative POSIX paths; default `["docs"]`; must be
  existing or prospective directories, not files; reject absolute/`~`/`..`/
  backslash/NUL/empty/`.` components, `.git/**`, `.slim/**` (all), `verify/**`;
  normalize trailing slashes, dedupe exact resolved duplicates; reject a root
  when it is a strict prefix of **any other** root or any other root is a strict
  prefix of it, independent of input order (sort/normalize resolved roots before
  the check). `PolicyError` in strict mode, `profile:"invalid"` + reason in
  non-strict. `docs` is the only GOV-2 root; `documentation` is allowed but
  explicitly non-GOV-2.
- Invalid JSON/type/value: `strict=False` → `{"profile":"invalid","roots":[],
  "invalid": reason}`; strict → `PolicyError` with the same reason.
- Unknown top-level/docs keys preserved/ignored; broken docs policy never breaks
  retention/freshness/lane; `read_kit_policy` exact shape unchanged.

### 3.2 `docs-lint` (contract-only)

- Remove `DIATAXIS_DIRS`/`DIATAXIS_QUADRANTS` checks and empty-quadrant warnings;
  no required docs directories. Docs framework is optional.
- Contract checks remain: status line, `dod` WARNING, `scope` as today, and every
  **file-like** referenced docs path must exist (ERROR if missing).
- `DOCS_REF_RE`: only `docs/...` tokens with a file extension
  (`.[A-Za-z0-9]+`), no whitespace and no `< > * { }`; a placeholder or planned
  path is ignored. The ADR placeholder in the spec template is not an error.
- ADR:
  - no concrete `docs/adr/<NNNN>-*.md` reference → **WARNING** `adr-reference`;
  - a referenced ADR file missing → **ERROR** `adr-reference`.
- Index/undeclared behavior unchanged; `--spec`/`--json`/`--quiet`/exit codes
  unchanged. `docs-lint` is contract-only and read-only.
- `docs-lint` does not read `docs_policy`; it never requires docs to exist.

### 3.3 `spec-new` (docs-free by default)

```text
spec-new <name> [--title TITLE] [--base DIR] [--no-git] [--force] [--docs] [--help]
```

- Default creates:
  - `.slim/spec/<slug>.md`, `.slim/drafts/`;
  - `README.md`, `.gitignore` (drafts/worktrees block);
  - **no** `docs/**` entries.
- `--docs` explicitly adds:
  - a docs index page;
  - an ADR template and one concrete ADR under `docs/adr/`;
  - four Diátaxis quadrant README pages, each starting with
    `doc-meta {"status":"draft"}` **before** its `#` heading, so the metadata is
    recognized. `release` still requires a stable page; under `release` a fresh
    `--docs` scaffold yields `doc-draft` warnings plus the stable-page error.
- `--docs` is a scaffold-time writer for a **new** project only; it never edits
  an existing docs tree. The human requests it; an agent may run it only as part
  of that explicit scaffold request.
- The spec template's ADR placeholder is rendered only when `--docs`; without
  `--docs`, docs-lint reports ADR absence as WARNING and no docs path is
  required. `spec-template` docs checklist becomes path-free (see §3.2).
- Idempotent under `--force`; `--no-git`; existing `.gitignore` preserved.
- Default project docs profile is not written into ARCH; absence means `none`.

### 3.4 `docs-fresh` (new read-only CLI)

```text
docs-fresh [<path-inside-project>] [--json] [--quiet] [--help]
```

- Resolve root as nearest ancestor with `.slim/spec`; call
  `docs_policy(strict=True)`; a policy error is exit 2 with a single clean
  message (never a silent empty scan).
- Scan each existing `docs.roots` recursively with `os.walk(followlinks=False)`
  for `*.md`; resolve every root/page and require containment under the project
  root. Skip, relative to each root:
  - `adr/**` (decision log) and `README.md` (index);
  - any component `_archive`, `archive`, `.git`, `node_modules`, `__pycache__`.
- Each page may carry exactly one **leading** `doc-meta` fenced block (JSON):
  it is metadata only when it is the **first fenced block and appears before the
  first Markdown heading**. A page that documents this schema puts its example
  after the title (or uses another info string), so the example is not parsed as
  metadata. Any later `doc-meta` block is prose/an example and is ignored.

  ```doc-meta
  {
    "status": "stable",
    "sources": [
      {"spec": "audit-chain-p0", "spec_sha256": "<64hex>"}
    ],
    "reviewed": "2026-11-30"
  }
  ```

  - `status`: `draft|stable|deprecated`; missing/invalid status inside the
    **leading metadata** `doc-meta` fence is invalid → ERROR; a later example is
    ignored; no metadata fence at all → `unversioned`.
  - `stable` requires non-empty `sources`; every source `spec` matches
    `[A-Za-z0-9][A-Za-z0-9._-]*` and resolves to `.slim/spec/<slug>.md` or
    `.slim/spec/archive/<slug>.md`; `spec_sha256` is exactly 64 lowercase hex
    and equals the current bytes.
  - `draft`/`deprecated`: no freshness/hash check (still reported in JSON).
  - Two `doc-meta` fences before the first heading (ambiguous metadata) → ERROR;
    a later block is an example and ignored. `reviewed` optional (ISO date, not
    enforced).
  - `stable` means “pinned to these spec bytes”, not a DONE re-certification;
    the release policy remains human.
- Results:
  - `stale`: missing source, hash mismatch, invalid source/slug/hash/fence →
    ERROR `doc-stale`/`doc-invalid`;
  - `unversioned`: WARNING for `none|draft`, ERROR for `release`;
  - `draft` page under `release`: WARNING `doc-draft` (not release-ready);
  - `release`: docs root missing/empty → ERROR `release-root`; at least one
    `stable` page required, otherwise ERROR `release-stable`;
  - `none|draft`: missing root is OK; no stable required.
- JSON schema:

  ```json
  {
    "root": "/abs/project",
    "profile": "none|draft|release|invalid",
    "roots": [{"path": "docs", "exists": true}],
    "pages": [{"path": "docs/reference/README.md", "status": "stable",
               "result": "ok|stale|unversioned|draft|deprecated|invalid"}],
    "errors": [{"file": "docs/reference/README.md", "check": "doc-stale",
                "message": "..."}],
    "warnings": [{"file": "docs/guides/spec-driven-development.md", "check": "doc-unversioned",
                  "message": "..."}]
  }
  ```

- `--quiet` suppresses warnings/info, still prints errors; `--json` is one
  object; `--json --quiet` includes errors and summary, no warning records.
- Exit codes: 0 clean/warnings, 1 any doc error, 2 policy/usage/read error.
- `sys.dont_write_bytecode = True`; read-only; no network; no docs write.
- `docs-fresh` is a release/check tool, not a gate; projects with
  `docs.profile=release` are the first consumers. The kit's own docs are
  unversioned under `none`; its DoD `--quiet` is a smoke, not stable evidence.

### 3.5 `ARCH.md` docs policy

```kit-policy
{
  "docs": {
    "profile": "none",
    "roots": ["docs"]
  }
}
```

- `profile`: `none` (default), `draft` (header-only early stage), `release`
  (non-empty root + stable page; unversioned ERROR).
- `roots`: safe relative roots; default `["docs"]`; `documentation` is opt-in
  and explicitly **not** GOV-2 (agent-writable working docs). Only `docs/**`
  remains human-only.
- The template table matches §3.4; the old `docs_profile` wording is removed.
- `docs_policy` validates lazily; `docs-lint` does not depend on it.

### 3.6 Governance and docs timing

- `docs/**` remains tool-immutable (GOV-2); only a human edits an **existing**
  `docs/**` tree. The only scripted `docs/**` writer is `spec-new --docs` on a
  **new** project, explicitly requested; it never edits an existing tree.
- Agent docs drafts live in `.slim/drafts/<slug>/`; non-authoritative and outside
  docs roots by default.
- Stable docs are created/updated when the human releases the source contract;
  a stable page records the source spec hash. Re-editing the spec makes the page
  stale until the human updates it.
- ADRs remain decision records; they may exist before code and are not subject to
  `docs-fresh` (skipped under each root’s `adr/**`).
- `docs-lint` no longer forces early documentation; it validates contract
  references and existing file-like paths only.

### 3.7 Scope fence

```scope
{
  "allow": [
    "config/bin/docs-lint",
    "config/bin/docs-fresh",
    "config/bin/spec-new",
    "config/bin/spec_scope.py",
    "config/bin/tests/test_docs_lint.py",
    "config/bin/tests/test_docs_fresh.py",
    "config/bin/tests/test_spec_new.py",
    "config/templates/ARCH.md",
    "config/templates/spec-template.md",
    "config/AGENTS.md",
    "config/oh-my-opencode-slim/orchestrator_append.md",
    "README.md",
    "CHANGELOG.md",
    "VERSION",
    "MANIFEST.json",
    "DEBT.md"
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

`docs/**` remains human-owned. `kit.json` is unchanged; `MANIFEST.json` is
regenerated after shipped edits. `docs_policy` tests live in
`config/bin/tests/test_docs_fresh.py`.

## Раздел 4. Evidence Path (план доказательства)

- **Стратегия:** `verification-planning` + temp projects with `spec-new` and
  docs pages.
- **Сценарии:**
  1. `docs_policy` default; valid `draft/release`; invalid profile/roots
     non-strict/strict; `.`/`.slim`/file roots; overlapping roots in **both
     orders** (`docs` then `docs/reference` and the reverse) have the same
     reject outcome; `read_kit_policy` shape unchanged.
  2. `docs-lint`: project with no docs dirs → rc 0; no ADR ref → WARNING;
     missing referenced ADR → ERROR; empty quadrant no warning; missing
     file-like docs path → ERROR; raw template placeholder/planned path →
     ignored; minimal `spec-new` output → `docs-lint` rc 0.
  3. `spec-new` default: no docs/** entries; `--docs`: docs index, ADR template
     + concrete ADR, four leading draft-meta stubs; `--docs` output → docs-lint
     rc 0; docs-fresh under `none|draft` → rc 0 (draft pages); under `release`
     → rc 1 with four `doc-draft` warnings and `release-stable` until a stable
     page is added; `--force` idempotent.
  4. `docs-fresh`: stable matching active/archived spec → OK; edit → stale ERROR;
     missing source → ERROR; invalid policy/slug/hash/leading fence/duplicate
     leading fence → ERROR/exit2; a post-heading `doc-meta` example with an
     invalid status is ignored (not `doc-invalid`); draft/deprecated ignored;
     unversioned warning none/draft and ERROR release; release missing/empty
     root (`release-root`) and no stable page (`release-stable`); ADR/index
     skipped; symlink/outside page blocked; root from ARCH; read-only byte
     snapshot incl. `__pycache__`.
  5. `docs-fresh --json` schema/exit codes/quiet; no writes.
  6. `spec-new → docs-lint` integration and full suite.
- **Численный свип:** none; semantics/integration.
- **Владелец тяжёлого прогона:** один; pytest/docs-fresh only, no GPU.

## Раздел 5. Definition of Done

- [ ] `docs_policy` lazy in `spec_scope`; default/valid/invalid/strict/root
      validation; `read_kit_policy` untouched.
- [ ] `docs-lint` no mandatory dirs/empty warnings; ADR absence WARNING;
      missing referenced ADR/path ERROR; placeholder/planned docs ignored;
      template updated path-free.
- [ ] `docs-fresh` with `doc-meta`, strict policy/slug/hash/symlink, stable,
      draft/deprecated, unversioned profile severity, release requirements,
      JSON/quiet/exit codes, read-only.
- [ ] `spec-new` default docs-free; `--docs` full with draft-meta stubs; ADR
      decision record; idempotent; no existing docs edits.
- [ ] `ARCH.md` docs policy/table; docs timing in README/AGENTS/orchestrator.
- [ ] Tests: docs-lint, docs-fresh/docs_policy, spec-new, integration;
      existing green.
- [ ] README/AGENTS/orchestrator/CHANGELOG; VERSION 0.8.0; MANIFEST rebuilt.
- [ ] `docs-lint`/`spec-preflight` for this spec rc=0; docs-fresh on kit rc0
      (profile none, warnings only); `docs-fresh` release fixtures tested.

```dod
{
  "checks": [
    {"id": "docs-lifecycle-p0-pytest", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 -m pytest config/bin/tests -q"},
    {"id": "docs-lifecycle-p0-docs-lint", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/docs-lint"},
    {"id": "docs-lifecycle-p0-docs-fresh", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/docs-fresh --quiet"},
    {"id": "docs-lifecycle-p0-preflight", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/bin/spec-preflight --spec docs-lifecycle-p0"},
    {"id": "docs-lifecycle-p0-build", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/kit.py build --check"},
    {"id": "docs-lifecycle-p0-paths", "cmd": "nice -n 19 taskset -c 0,1 ionice -c3 python3 config/tools/gov/check_portability.py paths"}
  ]
}
```

## Раздел 6. Автономные фазы

1. **policy + docs-fresh core** — `docs_policy`, `docs-fresh`, strict validation,
   tests. Владелец: python-expert.
2. **docs-lint/spec-new** — contract-only lint, docs-free default, `--docs`,
   template, integration tests. Владелец: python-expert.
3. **ARCH/docs** — README/AGENTS/orchestrator/template/CHANGELOG/DEBT, VERSION
   0.8.0, MANIFEST; docs-writer.
4. **review/DoD** — @council/@oracle, DoD at clean HEAD, evidence, retire.
