# spec-gate-kit — портфель контрактов (индекс)

- **Статус спецификации:** `roadmap`
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator
- **Роль файла:** индекс портфеля. Это **не контракт**: он не несёт ни
  `scope`-мандата, ни `dod`-контура и не даёт права писать код.

## Активные

| Slug | Состояние | Назначение |
|---|---|---|
| `managed-supply-p0` | draft | Манифест поставки: `inspect / apply / verify / adopt`, managed vs project-owned, manifest last |

## Очередь (после managed-supply-p0)

| Slug | Назначение |
|---|---|
| `lifecycle-conflicts-p0` | `spec-retire --done`, `--brief/--aging`, conflict-check при approval, `.slim/drafts/**` |
| `freshness-p0` | `scope_sha256` freshness вместо HEAD-rule |
| `worktree-lanes-p0` | repo-scoped approvals, root-relative spec, content-addressed records, lane-check |
| `docs-lifecycle-p0` | `docs_profile` из `ARCH.md`, `docs-fresh`, минимальный `spec-new` |

## Архив

| Slug | Причина |
|---|---|
| `audit-chain-p0` | завершён в 0.2.0; tamper-evident журнал отгружен |
| `p0-portability-sprint` | завершён в 0.1.0/0.2.0; портируемое ядро выделено |
| `portable-evidence-paths-p0` | завершён; root-relative evidence и dual-accept отгружены |
| `evidence-atomic-p0` | завершён; атомарная запись evidence |
| `gate-parity-p0` | завершён; TS/Python parity |
| `preflight-0` | завершён; `spec-preflight` и `wave-run` |

Архив — retire без удаления: файлы и `verify/**` остаются на диске, но мандат
не дают. Восстановление — только явным решением человека.
