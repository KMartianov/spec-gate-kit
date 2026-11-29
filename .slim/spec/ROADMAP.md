# spec-gate-kit — портфель контрактов (индекс)

- **Статус спецификации:** `roadmap`
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator
- **Роль файла:** индекс портфеля. Это **не контракт**: он не несёт ни
  `scope`-мандата, ни `dod`-контура и не даёт права писать код.

## Активные

| Slug | Состояние | Назначение |
|---|---|---|
| `gate-integrity-p0` | `draft` (ожидает human approve) | approval truthfulness, trust anchors, logical path, DoD-id, drafts/orphans/state parity |
| — | — | после неё — `managed-supply-fix-p0`; freshness — только после ADR |

## Очередь

| Slug | Назначение |
|---|---|
| `managed-supply-fix-p0` | MS-01/02/03: selection, verify kind, полнота source-манифеста |
| `freshness-decision` (ADR) | global cert / scope cert / hybrid ancestry; код — только после решения |
| `worktree-lanes-p0` | repo-scoped approvals, root-relative spec, namespaced evidence, lane-check |
| `docs-lifecycle-p0` | `docs_profile` из `ARCH.md`, минимальный `spec-new`, docs-fresh только при потребителе |

## Архив

| Slug | Причина |
|---|---|
| `lifecycle-conflicts-p0` | завершён (HEAD 3761e99); retire/aging/conflicts/drafts отгружены |
| `managed-supply-p0` | завершён (HEAD 4b70189); манифест поставки отгружен |
| `audit-chain-p0` | завершён в 0.2.0; tamper-evident журнал отгружен |
| `p0-portability-sprint` | завершён в 0.1.0/0.2.0; портируемое ядро выделено |
| `portable-evidence-paths-p0` | завершён; root-relative evidence и dual-accept отгружены |
| `evidence-atomic-p0` | завершён; атомарная запись evidence |
| `gate-parity-p0` | завершён; TS/Python parity |
| `preflight-0` | завершён; `spec-preflight` и `wave-run` |

Архив — retire без удаления: файлы и `verify/**` остаются на диске, но мандат
не дают. Восстановление — только явным решением человека.
