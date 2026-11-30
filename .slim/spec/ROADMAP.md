# spec-gate-kit — портфель контрактов (индекс)

- **Статус спецификации:** `roadmap`
- **Дата создания:** 2026-11-29
- **Автор:** orchestrator
- **Роль файла:** индекс портфеля. Это **не контракт**: он не несёт ни
  `scope`-мандата, ни `dod`-контура и не даёт права писать код.

## Активные

| Slug | Состояние | Назначение |
|---|---|---|
| — | — | активных контрактов нет; очередь пуста |

## Очередь

| Slug | Назначение |
|---|---|
| — | — |

## Архив

| Slug | Причина |
|---|---|
| `managed-supply-fix-p0` | завершён 0.6.0 (DoD b18c698; evidence commit 8ce5cf0, DONE сохранился под hybrid); schema v2/selection/verify/adopt/manage |
| `docs-lifecycle-fix-p0` | завершён 0.8.1 (DoD 2ed3708; evidence commit dd0bfaa, DONE сохранился под hybrid); regex boundary + DEBT handoff |
| `docs-lifecycle-p0` | завершён 0.8.0 (DoD 4ea0a91; evidence commit 2000df8, DONE сохранился под hybrid); docs policy/lint/fresh/spec-new |
| `worktree-lanes-p0` | завершён 0.7.0 (DoD 119e85e; evidence commit 75d3f9d, DONE сохранился под hybrid); repo-scoped approvals, lanes, 0.7.0 |
| `freshness-hybrid-p0` | завершён (DoD 9ff65ed; evidence commit d3d5bf2, DONE сохранился под hybrid); policy hybrid/scope/head, evidence v3 |
| `gate-integrity-p0` | завершён (DoD HEAD 81329c4; fixes b8a8554/10230f5/81329c4); trust anchors, approval truthfulness, logical paths, DoD-id, wave-run/TOCTOU |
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
