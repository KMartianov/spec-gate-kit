---
name: notebook-verify
description: Deterministically verify agent-made edits to Jupyter .ipynb notebooks via clean top-to-bottom execution (jupyter nbconvert, nbval, papermill, jupytext, nbstripout). Use whenever a notebook was created or modified, cell order/outputs are in doubt, or notebook changes are about to be committed.
---

# Notebook Verification

## Overview

Notebooks lie: cells can run out of order, variables persist between runs, and committed outputs drift from the code. This skill makes verification deterministic: re-execute the notebook top-to-bottom from a fresh kernel and fail fast on any error, so only code that actually runs is trusted.

All commands use the `ml_base` venv: `~/ml_base/.venv` (Python 3.12.12, jupyterlab 4.6.3, ipykernel 7.3.0). The registered kernel `uv-ml-base` ("UV: Machine Learning Base") is the one notebooks must run against.

## When to Use

- An agent created or edited any `.ipynb` file
- A notebook is about to be committed and its outputs have not been freshly executed
- Cell execution order, undefined variables, or stale outputs are suspected
- You need to run the same notebook with different parameter values
- You need readable git diffs of notebook changes

## When NOT to Use

- Notebooks that train models or run heavy GPU/data jobs — those must never be re-executed on this laptop (see Hard Constraint below); execute them once on the cluster, or verify their code paths in a stripped-down repro instead
- The only change was markdown text — a syntax-level check is enough
- Parquet/CSV pipelines that need the full dataset — their size is a cluster problem, not a notebook-execution problem

## Hard Constraint

This is a laptop. Never execute notebooks that train, use a GPU, or process large data. Verification only covers tiny repros, smoke tests, and unit-ish checks. Rename heavy notebooks to `*_cluster.ipynb`, keep them un-executed locally, and run them on the cluster.

## Workflow: Clean Top-to-Bottom Execution

### 1. Pin the kernel and inspect the notebook

```bash
~/ml_base/.venv/bin/jupyter kernelspec list
```

Check the notebook's `metadata.kernelspec` matches `uv-ml-base`. A notebook whose kernel is uninstalled or stale is already suspicious — rewrite the kernelspec before executing:

```bash
~/ml_base/.venv/bin/jupyter nbconvert nb.ipynb \
  --to notebook --ExecutePreprocessor.kernel_name=uv-ml-base \
  --output nb.ipynb
```

### 2. Execute top-to-bottom, fail-fast

```bash
cd /path/to/notebook
~/ml_base/.venv/bin/jupyter nbconvert --to notebook --execute --inplace nb.ipynb \
  --ExecutePreprocessor.timeout=600 \
  --ExecutePreprocessor.kernel_name=uv-ml-base
```

This starts a **fresh kernel**, runs cells in order, and raises on the first cell error — no partial trust. A long-running cell must be a red flag on a laptop: shrink the data before re-running.

### 3. Fail-fast cell-level checks with nbval

`pytest` is not in the venv — install once:

```bash
uv pip install --python ~/ml_base/.venv/bin/python pytest nbval
```

Then:

```bash
~/ml_base/.venv/bin/python -m pytest --nbval nb.ipynb          # strict: outputs must match
~/ml_base/.venv/bin/python -m pytest --nbval-lax nb.ipynb      # loose: only no-error + no warning
```

Strict nbval is brittle for float output; `--nbval-lax` is the right default for agent-made edits. Run it inside a fresh venv-less directory or use `--sanitize-with` when paths/timestamps leak into outputs.

### 4. Parameterized runs with papermill

```bash
uv pip install --python ~/ml_base/.venv/bin/python papermill
~/ml_base/.venv/bin/papermill in.ipynb out.ipynb -p name value -p n_batches 2
```

The input notebook stays pristine; the output notebook records the run. Use for smoke-testing the same notebook on tiny subsets (e.g. `-p max_rows 1000`) before trusting the full run.

### 5. Paired source + git-friendly diffs with jupytext

```bash
uv pip install --python ~/ml_base/.venv/bin/python jupytext
~/ml_base/.venv/bin/jupytext --set-formats ipynb,py --sync nb.ipynb
# after that:
~/ml_base/.venv/bin/jupytext --sync nb.ipynb
```

`nb.py` becomes the reviewable diff surface in git while `nb.ipynb` stays the executable artifact. In CI or pre-commit, a sync mismatch means the paired files drifted. Keep both in sync after every edit round.

### 6. Output hygiene before commit

```bash
# strip all outputs + execution counts in place:
~/ml_base/.venv/bin/jupyter nbconvert --to notebook --clear-output --inplace nb.ipynb
# or nbstripout (also strips metadata like execution counts):
uv pip install --python ~/ml_base/.venv/bin/python nbstripout
~/ml_base/.venv/bin/nbstripout nb.ipynb
```

Policy: **never leave freshly-executed outputs in a committed notebook unless explicitly asked.** Clear outputs after verification passes. Outputs hid diffs, bloat the repo, and invite "trust the output" bugs.

## Policy

- Never rely on out-of-order execution. If a cell needs a variable defined later, that is a bug — reorder the cells.
- Treat hidden state as a bug: a notebook that only works because of `%run` history, cached variables, or previous sessions is not verified. Fresh-kernel execution is the only valid verdict.
- Never trust committed outputs as evidence. Only outputs produced by your own clean execution count.
- Report the verdict: `executed cleanly (fresh kernel, kernel=uv-ml-base, timeout=600)` or the exact cell/error that failed.
- If execution needs packages not in the venv, add them explicitly: `uv pip install --python ~/ml_base/.venv/bin/python <pkg>` (or a one-off `uv run --with <pkg>`), never silently.
- `jupyter_collaboration` is NOT installed and must not be assumed available; live-sync Jupyter MCP is out of scope for verification.

## Final-state verification

After edits and clean execution, run `--nbval-lax` once more, clear outputs, confirm the kernelspec is `uv-ml-base`, and report execution + nbval results in the summary.