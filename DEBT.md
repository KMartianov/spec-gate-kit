# Deferred supply work

Items deliberately out of scope for `managed-supply-fix-p0` (0.6.0). No ordering
or delivery promise is implied.

- **File↔directory restructure** — `kit.py` refuses it explicitly in 0.6.0; a
  migration/repair design is still needed.
- **Lockfile policy** — the installed manifest is local install state, not a
  reproducible lockfile; pinning policy is undecided.
- **Napalm adapter** — the external manifest/adapter needs its own ADR and is
  not part of the kit installer.
- **`--empty-trash`** — not implemented; `.spec-gate-kit/trash/` retains pruned
  files.
- **Concurrency** — there is no lock; parallel `apply` runs against one target
  are not protected.
- **Case-insensitive filesystems** — no case-folding policy; path matching stays
  case-sensitive.
