---
name: scientific-python
description: Write correct, fast, reproducible numpy, scipy, pandas, polars, scikit-learn code — vectorization, broadcasting, dtypes, memory, np.random.default_rng, pandas 3.0 copy-on-write, polars lazy API, chunked big-data, micro-benchmarks with timeit. Use for any scientific/array/dataframe/ML-pipeline code in this environment.
---

# Scientific Python

## Overview

Use the project Python environment declared in `ARCH.md`/`AGENTS.md` (fallback `python3`). Check the installed versions there with `python -c "import numpy, scipy, pandas, polars, sklearn, sympy; ..."`; exact pins are project-owned. This skill covers the idioms that keep that code correct, fast, and reproducible — and the pitfalls that quietly corrupt results.

**Hard constraint: this is a laptop.** All local work is tiny repros, smoke tests, unit-ish checks, and small benchmarks. Anything touching full datasets, GPUs, or minutes-long compute is written as a cluster-ready script and run by the user manually (see `ml-experiment`).

## When to Use

- Any array, dataframe, or numeric-pipeline code: numpy/scipy/pandas/polars/sklearn
- Data science or ML preprocessing that must be correct and fast
- Writing reproducible analyses, micro-benchmarks, or smoke tests

**When NOT to use:**

- Math proofs and symbolic claims — that's `sympy-verify`
- Notebook re-execution / diffing — that's `notebook-verify`
- Experiment methodology (splits, metrics, training) — that's `ml-experiment`
- C++ numeric hot spots — that's `cpp-expert`

## Vectorization vs Python loops

Loops over numpy arrays are ~50–100× slower and scale worse; vectorize with whole-array ops:

```python
# bad
out = [np.linalg.norm(x - y) for y in rows]

# good — pairwise distances with broadcasting
d = np.sqrt(((rows[:, None, :] - rows[None, :, :]) ** 2).sum(-1))
```

Element-wise via numpy isn't always the fastest path: bulk numeric work belongs in scipy (`cdist` for pairwise, `optimize`, `stats`), and genuinely heavy loops go to numba-or-C++ (not installed locally — note it, don't install silently). If a loop is unavoidable, keep it small and `timeit`-benchmarked.

## Broadcasting pitfalls

- Shape matching is right-to-left; `(3,1)` vs `(1,4)` → `(3,4)`; `(3,)` vs `(3,1)` differ.
- Explicit is better: `x[:, None]` and `x[None, :]` beat implicit promotion.
- Debug surprises with `np.broadcast_shapes(3, 4)`; avoid surprise allocations from accidental broadcast (e.g. `(N,1) + (1,N)` materializes `(N,N)` — check `arr.nbytes`).
- Check the result shape on every risky op before trusting downstream math.

## dtypes and precision

- Default is float64 in numpy, float32 in torch. Mixed precision is a real bug source: `x + y` where one is int8 silently truncates.
- Declare dtypes explicitly in `np.array(..., dtype=...)`, `pd.DataFrame(...).astype(...)`, `pl.col(...).cast(...)`.
- float32 has ~7 digits: accumulate error fast in sums — prefer float64 accumulators for statistics; use float32 only when memory-bound.
- Know the ranges: `np.finfo(np.float32)` / `np.iinfo(np.int64)` before trusting extreme values.
- Integer division / overflow: `np.int8(100) * np.int8(3)` overflows silently — check or widen.

## Memory: views vs copies

- `arr.nbytes` is the ground truth; check it before materializing broadcasts or `np.arange(1e9)`.
- `np.shares_memory(a, b)` tells you if slicing produced a view (slices are views; fancy indexing copies; `arr.T` is a view).
- Avoid `np.array(list_of_things)` on large data; build with preallocated `np.empty` or `np.fromiter`.
- Use in-place `+=`, `*=`, `out=` params to avoid temporaries in hot loops; `.copy()` only when you genuinely need independence.

## RNG: `default_rng`, never the global seed

```python
rng = np.random.default_rng(42)        # local, seedable, reproducible
rng.standard_normal(100); rng.integers(0, 10, 5)
```

Legacy `np.random.seed` + module-level functions mutate global state — races across cells/modules and breaks when code is reordered. Torch: `torch.manual_seed(42)`; Python: `random.seed(42)`. A fixed seed is a *requirement* for every reproducible local check.

## pandas 3.0 copy-on-write

pandas 3.0 enables copy-on-write by default:

- Reads/derivations produce **lazy copies**; mutations never silently touch the parent.
- `df[df.a > 0]["b"] = 1` is chained assignment — raise it and use `.loc`:
  ```python
  df.loc[df.a > 0, "b"] = 1
  ```
- After CoW, a fresh column assignment like `df["c"] = df["a"] * 2` is safe — no more `SettingWithCopyWarning` from that pattern.
- Still avoid aliasing surprises: `df2 = df` shares the frame; mutate through `.copy()` when intended.
- Grouping/merge/join: check `validate=` (e.g. `validate="one_to_one"`) to catch cardinality bugs early.

## polars lazy API

```python
q = (pl.scan_csv("big/*.csv")          # lazy, no eager load
       .filter(pl.col("value") > 0)
       .group_by("key").agg(pl.col("value").mean()))
df = q.collect()                        # eager at the end
```

- `collect(streaming=True)` pipelines big aggregations; `sink_parquet` writes streaming results to disk.
- Lazy as long as possible: filters/pushes down; joins push down too.
- `.lazy()` on an eager DataFrame converts; `.collect()` back. Skipping lazy is fine for tiny data — don't over-engineer smoke tests.

## Chunked processing for big data

Laptop rule: never load the whole dataset if it's > RAM. Patterns:

```python
for chunk in pd.read_csv("big.csv", chunksize=200_000):
    agg = chunk.groupby("key").value.mean()
    acc = acc.add(agg, fill_value=0)   # accumulate across chunks
```

- `pd.read_csv(..., usecols=[...], dtype={...})` cuts memory before reading.
- Large parquet: polars `scan_parquet` + streaming; or `pyarrow.parquet.ParquetFile.iter_batches` (if pyarrow is missing, add it with `python -m pip install pyarrow` in the project environment).
- If the job still exceeds memory or a few minutes, it's a cluster job — stop and escalate.

## scipy for stats / optimization / linear algebra

- Stats: `scipy.stats.ttest_ind`, `mannwhitneyu`, `norm`, `linregress` — don't reimplement.
- Optimization: `scipy.optimize.minimize`, `curve_fit`, `least_squares`.
- Linear algebra: `scipy.linalg.solve`, `svd`, `eigh` (faster/safer than inverting); `scipy.linalg.lstsq` for least squares.
- Sparse: `scipy.sparse` for large matrices — convert to dense only at the end. CV: `scipy.ndimage` for filters/morphology; check whether OpenCV is installed instead of assuming it.
- Validate against a known-answer tiny case first — `scipy.stats` p-values and `curve_fit` covariances are easy to misuse.

## sklearn pipelines

```python
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression

model = make_pipeline(StandardScaler(), LogisticRegression())
```

- Fit transforms **only on training data** — `make_pipeline` handles this; never `scaler.fit(X_all)` before splitting (leakage — see `ml-experiment`).
- `cross_validate(model, X, y, cv=5, scoring="f1_macro")` for honest estimates.
- `train_test_split(..., stratify=y, random_state=42)` for classification.

## Micro-benchmarks (timeit)

Keep benchmarks small and local-only:

```bash
python -m timeit -n 1000 \
  -s "import numpy as np; a = np.random.default_rng(0).random(1000)" "a.sum()"
```

In code: `from timeit import timeit; timeit(lambda: vec_fn(x), number=1000)`. Compare implementations with the **same** input and `number`; report median, not best. A benchmark that takes longer than ~10 s is too heavy for the laptop.

## Reproducibility checklist

- [ ] `np.random.default_rng(seed)` everywhere; `torch.manual_seed(seed)`; `random.seed(seed)`
- [ ] Fixed `dtype`, documented
- [ ] No chained assignment, no global RNG mutation
- [ ] pipeline fits on train only
- [ ] Result of the local smoke test recorded (`max abs err`, shape, timing)
- [ ] `uv pip freeze` → `requirements.lock.txt` for the venv

## Final-state verification

Run the compute, print numbers (shape, dtype, max-err, time), and report them. If a check exceeds laptop limits (RAM, runtime, GPU), stop local execution and hand off to `ml-experiment` for a cluster script.