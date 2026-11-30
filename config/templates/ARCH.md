# ARCH.md — политика проекта для spec-gate-kit

- **Статус:** `draft`
- **Владелец:** человек (проект); агент не перезаписывает этот файл
- **Назначение:** объявить проектные значения, которые kit **читает**, но не
  подменяет своими defaults.

> `ARCH.md` — project-owned. Установщик кита не создаёт, не хеширует и не
> обновляет его. Шаблон копируется человеком; отсутствие файла означает
> безопасные defaults (без issue-gate, без lane, `docs.profile: none`).

## Обязательные поля

```kit-policy
{
  "delivery": {
    "system": "none",
    "issue_required": false,
    "commit": "explicit",
    "push": "explicit",
    "merge": "explicit"
  },
  "lane": {
    "mode": "none",
    "path": ".slim/worktrees",
    "branch": "spec/{slug}"
  },
  "docs": {
    "profile": "none",
    "roots": ["docs"]
  },
  "freshness": {
    "model": "hybrid"
  },
  "retention": {
    "default": "task"
  }
}
```

Поля:

| Поле | Значения | Смысл |
|---|---|---|
| `delivery.system` | `none`, `gitlab`, `github`, `custom` | какая внешняя система владеет issue/MR |
| `delivery.issue_required` | `true`, `false` | требуется ли issue до исполнения |
| `delivery.commit/push/merge` | `explicit` | kit не делает доставку сам |
| `lane.mode` | `none`, `worktree` | разрешён ли параллельный lane; `branch` — deprecated alias для `worktree` |
| `lane.path` | POSIX-путь | где создавать worktree; по умолчанию `.slim/worktrees` |
| `lane.branch` | шаблон с `{slug}` | имя ветки; проект может переопределить |
| `docs.profile` | `none`, `draft`, `release` | `none` — docs не обязательны; `draft` — ранняя стадия с тем же enforcement; `release` — непустой root и хотя бы одна stable-страница |
| `docs.roots` | список POSIX-путей | по умолчанию `["docs"]`; `documentation` можно добавить явно — это **не** GOV-2 |
| `freshness.model` | `hybrid`, `scope`, `head` | как проверяется свежесть evidence: hybrid ancestry (default kit), live `scope_sha256` (например `optflow-seg`), legacy HEAD |
| `retention.default` | `task`, `standing` | можно ли агенту архивировать DONE-контракт |

`freshness.model` — **проектное** значение. Если проект (например,
`optflow-seg`) объявляет `scope`, kit обязан использовать его, а не default
`hybrid`: правила владельца важнее kit. `hybrid` не переопределяет проект.

`lane` — **lazy** policy: отсутствие блока означает `mode: none` (lanes
выключены); `spec-status` только показывает `policy: lane=none|worktree|invalid`
(+`lane_error`) и не падает. `lane.mode: branch` — deprecated alias для
`worktree` (warning на один релиз). `lane.path` обязан быть relative POSIX и не
может жить под `.slim/spec/**`, `verify/**`, `.git/**`, `docs/**`; `lane.branch`
обязан содержать `{slug}` и проходить `git check-ref-format --branch` после
подстановки. Реальную проверку `git check-ignore`/`check-ref-format` и создание
lane делает worktrees skill; `spec-status` ничего не создаёт. Если
`mode: none`, skill отказывает в новом lane без явного решения человека.
Правила `optflow-seg`/владельца проекта читаются раньше этого блока; kit не
устанавливается и не редактирует `optflow-seg`.

`docs` — **lazy** policy: отсутствие блока означает `profile: none`,
`roots: ["docs"]`. `profile: none|draft|release`: `none` не требует docs;
`draft` — та же проверка с явной ранней стадией; `release` требует
существующий непустой root и хотя бы одну `stable`-страницу. `docs.roots` —
safe relative POSIX paths; `docs/**` остаётся единственной GOV-2
(human-only) зоной, `documentation/**` можно добавить явно — это рабочие
документы, **не** GOV-2. `docs_policy` валидирует lazy: `docs-fresh` вызывает
strict и падает с exit 2 на invalid; `docs-lint` policy не читает и docs не
требует. Stable-страница несёт leading `doc-meta` с `status: stable` и
`spec_sha256` исходной спеки; `docs-fresh` read-only проверяет hash, но
**не** является гейтом и не удостоверяет DONE. `docs-lint` проверяет только
контракты и не требует docs-каталогов; отсутствие ADR-ссылки — WARNING,
отсутствующий упомянутый файл — ERROR. `docs/**` правит человек;
`spec-new --docs` — только scaffold нового проекта по явному запросу.

## Правила конфликта

Если проектное правило и правило кита защитные и противоречат друг другу,
**останови зависимую работу и спроси владельца**. Приоритет текста не делает
запрет разрешением; `ARCH.md` не отменяет `docs/**`-immutability, approvals
human-only и read-only зоны.
