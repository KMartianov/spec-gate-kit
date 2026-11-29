# Freshness decision: hybrid ancestry (2026-11-30)

- **Статус:** project decision (human), реализуется контрактом `freshness-hybrid-p0`.
- **Область:** `spec-gate-kit`; **не** `optflow-seg`.

## Решение

1. **`spec-gate-kit` default = `hybrid`.** Evidence привязано к коммиту `X`;
   `DONE` требует, чтобы `X` был предком текущего `HEAD`, scope-файлы не
   менялись, а `tree_dirty`/`scope_dirty` были false. Коммит `verify/**` и
   коммиты вне scope не инвалидируют `DONE`; изменение scope, dirty scope,
   rebase/force-push — инвалидируют.
2. **Проект может выбрать свою модель.** `ARCH.md` `kit-policy`:
   `freshness.model = hybrid | scope | head`. `scope` — live-модель
   `optflow-seg`; `head` — legacy. Проектное значение важнее default.
3. **`optflow-seg` не меняется.** Его `documentation/agents/workflow.md`
   (`scope_sha256`) и правила научного руководителя остаются авторитетными;
   kit туда не устанавливается и не переопределяет policy. Если kit когда-либо
   будет установлен в проект с `scope`-policy, проект должен объявить
   `freshness.model: scope`; default kit не имеет права это перебить.
4. **Почему не scope-only для kit:** research M4/H2 отверг scope-shallow как
   сертификацию (`+1.1` п.п. false-DONE за `~3.4` мин); hybrid сохраняет
   глобальную привязку к коммиту, но снимает несовместимость с committed
   evidence.
5. **Человеческий ADR:** `docs/adr/0004-dod-evidence-artifacts.md` остаётся
   human-owned; его freshness-клауза заменяется hybrid-решением. Полноценный
   ADR в `docs/adr/` при желании добавляет человек.

## Формула

$$
\begin{aligned}
\text{fresh}_{hybrid} &= [\text{ev.tree\_dirty}=\text{false}]
 \land [\text{ev.scope\_dirty}=\text{false}]
 \land [\text{ev.scope\_digest\_algo}=\text{"v2"}] \\
 &\land \text{ancestor}(\text{ev.git\_head}, HEAD)
 \land [\text{ev.scope\_sha256}=\text{scopeDigest}_2(S)]
 \land \lnot\text{scopeDirty}(S)
\end{aligned}
$$

`scope` policy воспроизводит live `optflow-seg`: compare `scope_sha256`, no
ancestry; missing `scope_sha256` → HEAD fallback.

## Ограничения

- Hybrid требует git; no git ⇒ stale (fail-closed).
- Rebase/squash меняет ancestry; evidence нужно перезапустить.
- `scope_dirty` включает tracked+untracked non-ignored в scope; governance
  zones (`.slim/spec/**`, `.slim/drafts/**`, `verify/**`) исключены.
- Это не граница безопасности: `bash` и same-uid остаются вне гарантий.
