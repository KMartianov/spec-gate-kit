# ROADMAP 0.9 — autonomy lanes

- **Статус спецификации:** `roadmap`
- **Роль:** индекс работ, не контракт; мандата не даёт.
- **Worktree:** `/home/asdcxfrt/TMP_Opencode/spec-gate-kit-autonomy`
- **Gate:** `GATE-OFF` (human-created; не коммитить).

## Цель

Довести kit до состояния, пригодного для self-host и первого пилота, без
вендоринга OMOS и без ослабления gate.

## Лейны

| Lane | Владелец | Scope записи | Результат |
|---|---|---|---|
| A `gate-ts` | fixer | `config/plugins/spec-gate.ts`, `config/plugins/__tests__/spec-gate.test.ts` | DONE: unknown writer, `**`, canonical `.slim`, `findRoot`, gate-control, memory, patch move; 56 TS |
| B `gov-python` | python-expert | `config/bin/spec_scope.py`, `config/tools/gov/check_portability.py`, `config/bin/tests/test_spec_approve.py`, `config/bin/tests/test_portability_paths.py`, `config/tools/gov/scope_vectors.json`, `examples/legacy/**` | DONE: TTY guard, wildcard deny, vectors, checker target/content; 916 pytest |
| C `target-scaffold` | fixer | `config/tools/gov/kit.py`, `install.sh`, `config/bin/spec-new`, `config/templates/spec-template.md`, `config/bin/tests/test_kit_install.py`, `config/bin/tests/test_kit_supply.py`, `config/bin/tests/test_spec_new.py` | layout user/project, generic scaffold, install smoke |
| D `agents-skills` | docs-writer | `config/oh-my-opencode-slim/**`, `config/skills/**`, `config/skills-local/**`, `config/templates/custom-agents.example.json`, `config/bin/tests/test_kit_agents_pack.py` | DONE: role appends/example, local skills, 24 tests |
| E `integration` | orchestrator | `README.md`, `CHANGELOG.md`, `VERSION`, `MANIFEST.json`, `.slim/spec/**` | reconcile, build, full tests, release notes |

## Acceptance gates

- [x] TS gate tests green, including new negative cases (56/56).
- [x] pytest CLI green, including `spec-approve` non-interactive refusal (918).
- [x] `check_portability agents/skills/config/paths/install` clean.
- [x] `kit.py build --check` clean.
- [x] Fresh install `core,skills,agents,agents-custom,skills-local` verify clean (50 files; user + project layouts).
- [x] `--layout project` rejected unless target is `<repo>/.opencode`.
- [x] `agents-custom` appends are not identical; math-verifier example is read-only.
- [x] No `docs/**` edits; `GATE-OFF` is untracked and must not be committed.
- [x] README/CHANGELOG/VERSION/MANIFEST reconciled (0.9.0).

## Known baseline

- Current worktree is dirty with partial orchestrator edits; lanes continue from
  it, do not revert unrelated changes.
- `spec-approve` now has a TTY guard; tests must set
  `SPEC_GATE_TEST_NONINTERACTIVE=1` for non-interactive fixtures.
- TS suite previously had 8 failures caused by missing `import os` in
  `spec-approve`; fixed before lane start.
