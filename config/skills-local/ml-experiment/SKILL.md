---
name: ml-experiment
description: Sound CV/ML/DL experiment methodology — leakage-free train/val/test splits, cross-validation, baselines first, per-task metrics, ablations, seeds and torch determinism flags, AMP and grad-accumulation, dataloader hygiene, config/checkpoint/logging with file-based fallback, and cluster-ready scripts with SLURM/sbatch hints. Use for experiment design, training script review, or model comparisons.
---

# ML Experiment Methodology

## Overview

Most ML failures are methodological, not code-level: leakage, no baseline, wrong metric, irreproducible seeds, or training on a laptop that can't train. This skill enforces the process: design splits and metrics before writing a model, prove a baseline, keep every run deterministic and logged, and emit **cluster-ready scripts** — heavy compute never runs locally.

**Hard constraint:** this is a laptop (use the project Python environment declared in `ARCH.md`/`AGENTS.md`; fallback `python3`; no GPU guarantees). Never run training, large-data, or GPU jobs here. Local work is: smoke tests (1–3 steps, tiny synthetic batches), pipeline unit checks, and script writing. Full runs happen on the cluster via SLURM/sbatch by the user.

## When to Use

- Designing or reviewing any CV/ML/DL experiment, training run, or model comparison
- Choosing metrics, splits, or validation strategy
- Writing training scripts that must be reproducible and cluster-runnable

**When NOT to use:**

- Pure data munging / numeric correctness — that's `scientific-python`
- Symbolic math claims — that's `sympy-verify`
- Notebook execution and diffs — that's `notebook-verify`
- C++ model hot spots — that's `cpp-expert`

## 1. Splits and leakage first

```python
from sklearn.model_selection import train_test_split, StratifiedKFold, GroupKFold

X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y, random_state=42)
```

- Train / val / test (or nested CV). The test set is touched **once**, at the end.
- Fit scalers/encoders/transformers on **train only** — never before splitting:
  ```python
  # BAD:  scaler.fit(X_all) → leakage
  # GOOD: sklearn Pipeline fit on X_tr; transform X_te with the fitted pipeline
  ```
- Leakage red flags: statistics (mean/std, class priors) computed on full data; target-derived features; resampling/augmentation applied across split boundaries; near-duplicate images in both train and test (dedupe first, e.g. by perceptual hash — check before assuming).
- Time series: no shuffling — `TimeSeriesSplit` or a strict temporal cut; keep the newest observations for test.
- Grouped data (multi-image per patient/scene): `GroupKFold`, never `KFold` — a single group must not span folds.

## 2. Baselines first

Before any neural net: majority-class, mean-predictor, and a solid classic model (`LogisticRegression` / `RandomForest` on the same features). If the baseline beats your model, the problem or the metric is wrong — diagnose before tuning. Report baseline numbers in every experiment log; "better than random" is not a claim.

## 3. Metrics per task

| Task | Metrics |
|------|---------|
| Classification, balanced | accuracy |
| Classification, imbalanced | precision/recall/F1 (macro/weighted), ROC-AUC, PR-AUC, log loss; report the confusion matrix |
| Regression | RMSE, MAE, R²; report on the original scale |
| Detection / segmentation | mAP@[0.5:0.95], IoU/mean-IoU (CV) |
| Ranking / retrieval | NDCG, recall@k, mAP |
| Probabilistic | Brier score, log loss, calibration curve |

Pick the metric **before** training and state it in the config. Never cherry-pick after seeing results; if a metric surprises you, re-examine the data, not the leaderboard.

## 4. Cross-validation and ablations

- `cross_validate(model, X, y, cv=StratifiedKFold(5, shuffle=True, random_state=42), scoring=...)`; report mean ± std across folds.
- Nested CV (or a fixed holdout) when you tune hyperparameters — tuning on the same CV you report is optimistic.
- Ablations: **one change at a time** from a fixed baseline config; keep a table: config hash → metric. Change the model, data, or loss — never two at once.
- Every split and every fold uses a **fixed random_state**, logged in the config.

## 5. Determinism

```python
import os, random, numpy as np, torch
seed = int(os.environ.get("SEED", 42))
rng = np.random.default_rng(seed)       # new numpy code takes this generator
subset = rng.choice(1024, size=128, replace=False)  # deterministic subsample example
random.seed(seed)                       # legacy random.*
np.random.seed(seed)                    # legacy np.random.* only
torch.manual_seed(seed)
if torch.cuda.is_available():
    torch.cuda.manual_seed_all(seed)
    torch.use_deterministic_algorithms(True)          # raises on non-deterministic ops
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False            # disable autotuning
os.environ["PYTHONHASHSEED"] = str(seed)              # set before interpreter start
```

Notes: `use_deterministic_algorithms(True)` will raise on genuinely non-deterministic ops (some scatter/gather, `nn.functional.interpolate` on CUDA) — that's a signal to fix, not to disable. Nondeterministic ops in a pipeline are a bug for experiment comparison.

## 6. Mixed precision and grad accumulation

```python
scaler = torch.amp.GradScaler("cuda")
for i, (x, y) in enumerate(loader):
    with torch.autocast(device_type="cuda", dtype=torch.float16):
        loss = model(x).loss(y) / accum_steps        # divide for accumulation
    scaler.scale(loss).backward()
    if (i + 1) % accum_steps == 0:
        scaler.step(optimizer); scaler.update(); optimizer.zero_grad()
```

- AMP (`float16` autocast) needs the GradScaler — never call `optimizer.step()` unscaled after AMP.
- Grad accumulation divides the loss by the number of micro-batches so the effective LR is unchanged.
- These code paths can't be validated on a CPU-only laptop beyond a dry smoke test — write them, unit-check the shapes, and let the cluster run confirm.

## 7. Dataloader hygiene

```python
DataLoader(ds, batch_size=32, shuffle=True, num_workers=4,
           pin_memory=True, drop_last=True, worker_init_fn=lambda i: np.random.seed(seed + i))
```

- `shuffle=False` for val/test always; `drop_last` on train to avoid ragged last batches.
- `num_workers>0` + `pin_memory=True` on CUDA; set `worker_init_fn` so each worker has its own RNG.
- `persistent_workers=True` when the epoch loop re-creates loaders (cluster only).
- Return `(x, y, index)` from `__getitem__` for debuggability; keep transforms in the dataset, deterministic and reproducible (fixed RNG for augmentation).
- Balance dataloader throughput vs data size: on the laptop, smoke-test with `batch_size=4`, synthetic data, 1–2 steps.

## 8. Configs, checkpoints, logging — file-based fallback

Check which experiment-tracking and dataset packages are installed. Default to files; no remote deps:

```
runs/
  <run_id>/  config.yaml        # full config incl. seed, model, data, metric
            metrics.jsonl      # one JSON line per step/epoch: {epoch, loss, val_f1, ...}
            checkpoint.pt      # {epoch, model_state, optim_state, scheduler_state, seed, config}
            artifact_*.pt      # best val model, saved on improvement
```

```python
import json
with open(runs/run_id/metrics.jsonl, "a") as f:
    f.write(json.dumps({"epoch": e, "val_f1": v, ...}) + "\n")
```

- Every column of `config.yaml` is captured at run start, printed to stdout, and saved with the checkpoint — never rely on memory for what a run did.
- Checkpoint on best val metric (and periodically); include optimizer/scheduler state + seed for exact resume; keep `--resume run_id` support.
- Lightweight optional remote: `mlflow`/`wandb` can be added per-user with `python -m pip install wandb` in the project environment — but file-based logging must keep working regardless.

## 9. Reproducible environment pinning

```bash
python -m pip freeze > requirements.lock.txt
```

Pin the interpreter (the project `.venv/bin/python`, e.g. Python 3.12) and torch build in the repo docs; note in the run log. Cluster runs should use the same env or a container built from the lock file.

## 10. Cluster-ready script outline (write it; the user runs it)

`train.py` must be config-driven with argparse + yaml and zero hardcoded paths:

```bash
# local smoke test (the ONLY thing run on the laptop):
python train.py --config configs/smoke.yaml
# full run (user executes on the cluster):
sbatch run_train.sbatch --config configs/exp1.yaml
```

`run_train.sbatch`:

```bash
#!/bin/bash
#SBATCH --job-name=exp1
#SBATCH --output=logs/exp1_%j.log
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=12:00:00
source .venv/bin/activate  # or the project env declared in ARCH.md/AGENTS.md
python train.py --config configs/exp1.yaml --seed 42
```

Useful SLURM cues for the user: `sbatch run_train.sbatch`, `squeue -u $USER`, `scancel <jobid>`, `scontrol show job <jobid>`, `sacct -j <jobid> --format=JobID,Elapsed,MaxRSS,State`. Keep the script portable: no absolute inputs except the documented env, and write metrics to `runs/<run_id>/` relative to the repo.

## Local-work fence (non-negotiable)

On this laptop, allowed: synthetic 2-step smoke tests, shape/dtype unit checks, config validation, `torch.cuda.is_available()` probes, tiny-data model forward/backward (batch ≤ 8), metric-function unit tests. Not allowed: full training, real datasets beyond a sample, GPU jobs, anything longer than ~1 minute. Everything else is a cluster script for the user.

## Final-state verification

Report: config hash/seed, the smoke-test evidence (loss decreases a few steps on synthetic data, no NaNs, shapes correct), and the exact cluster command (`sbatch run_train.sbatch --config ...`). State clearly that the real run happens on the cluster, not here.