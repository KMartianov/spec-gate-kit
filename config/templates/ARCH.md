# ARCH.md — политика проекта для spec-gate-kit

- **Статус:** `draft`
- **Владелец:** человек (проект); агент не перезаписывает этот файл
- **Назначение:** объявить проектные значения, которые kit **читает**, но не
  подменяет своими defaults.

> `ARCH.md` — project-owned. Установщик кита не создаёт, не хеширует и не
> обновляет его. Шаблон копируется человеком; отсутствие файла означает
> безопасные defaults (без issue-gate, без lane, `docs_profile: none`).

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
    "roots": ["docs", "documentation"]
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
| `lane.mode` | `none`, `worktree`, `branch` | разрешён ли параллельный lane |
| `lane.path` | POSIX-путь | где создавать worktree |
| `lane.branch` | шаблон с `{slug}` | имя ветки; проект может переопределить |
| `docs.profile` | `none`, `draft`, `release` | когда разрешены stable docs |
| `docs.roots` | список путей | где живёт публикуемая документация |
| `freshness.model` | `hybrid`, `scope`, `head` | как проверяется свежесть evidence: hybrid ancestry (default kit), live `scope_sha256` (например `optflow-seg`), legacy HEAD |
| `retention.default` | `task`, `standing` | можно ли агенту архивировать DONE-контракт |

`freshness.model` — **проектное** значение. Если проект (например,
`optflow-seg`) объявляет `scope`, kit обязан использовать его, а не default
`hybrid`: правила владельца важнее kit. `hybrid` не переопределяет проект.

## Правила конфликта

Если проектное правило и правило кита защитные и противоречат друг другу,
**останови зависимую работу и спроси владельца**. Приоритет текста не делает
запрет разрешением; `ARCH.md` не отменяет `docs/**`-immutability, approvals
human-only и read-only зоны.
