---
name: sympy-verify
description: Rigorously verify mathematical claims, identities, and derivations with sympy (simplify, expand, factor, solve, solveset, dsolve, limit, integrate, series, Matrix, assumptions) plus numeric cross-checks via lambdify. Use whenever a math claim will be trusted or committed — "is this identity true?", algebra, calculus, ODEs, linear algebra, series.
---

# Symbolic + Numeric Verification

## Overview

Never assert a math result because it "looks right". Every claim gets an actual computation: a symbolic answer from sympy 1.14.0 (in `~/ml_base/.venv`), cross-checked numerically on a domain with random and edge points, and reported with a verdict and the code that produced it.

The verification script is a throwaway file under `/tmp/opencode` run with the ml_base Python. Nothing goes into the user's repo unless it is the final verdict.

## When to Use

- A derivation, identity, or simplification appears in a notebook, docstring, or paper and will be trusted
- Checking whether `simplify(expr)`-style claims hold, e.g. trig identities, log/exp manipulations
- Solving equations, ODEs, limits, integrals, or series — symbolic or numeric
- Linear algebra claims: determinants, inverses, eigenvalues, rank
- Verifying math embedded in Python docstrings (via doctests)

**When NOT to use:**

- Pure trivial arithmetic (2+2, 5*7) — that's not a claim, just a computation
- The real need is a citation or documentation lookup — that is librarian work, not verification
- Numerically intensive work better served by numpy/scipy directly (that's `scientific-python`)
- When the assertion is about observed data, not math — that's statistics (`ml-experiment`)

## Workflow

### 1. Write a throwaway script

```bash
mkdir -p /tmp/opencode
cat > /tmp/opencode/verify_XXXX.py <<'EOF'
import sympy as sp
x = sp.Symbol('x', real=True)
claim = sp.sin(x)**2 + sp.cos(x)**2
print(sp.simplify(claim))
EOF
~/ml_base/.venv/bin/python /tmp/opencode/verify_XXXX.py
```

One claim per script or per clearly-labeled section. Print the claim, the symbolic result, and the numeric checks.

### 2. Do the symbolic work

Pick the tool that matches the claim:

```python
sp.simplify(expr)            # general
sp.expand(expr); sp.factor(expr); sp.apart(expr); sp.cancel(expr)
sp.solve(eq, x); sp.solveset(eq, x, domain=sp.Reals)   # note solutions sets
sp.dsolve(ode, f(x))                                  # ODEs, check ics=
sp.limit(expr, x, 0, dir='+'); sp.integrate(expr, (x, 0, 1)); sp.diff(expr, x)
sp.series(expr, x, 0, 6)                              # check convergence radius
sp.Matrix([[a,b],[c,d]]).det(); .inv(); .eigenvals(); .rank()
```

Use assumptions to make results valid — and state them in the verdict:

```python
x = sp.Symbol('x', positive=True)          # changes simplify() output
a = sp.Symbol('a', real=True)
sp.refine(sp.sqrt(x**2), sp.Q.positive(x)) # x, not |x|
```

Beware the two classic failure modes: (1) `solve` returns branch-only or empty sets — inspect `solveset` output before concluding; (2) `simplify` can silently push assumptions — never trust a result you didn't request with explicit assumptions.

### 3. Always cross-check numerically

Symbolic equality tools are good, but a numeric sweep catches branch cuts, degenerate matrices, and sign errors:

```python
import numpy as np
f = sp.lambdify(x, result, 'numpy')        # or modules=['numpy'] for matrices
rng = np.random.default_rng(42)
pts = np.concatenate([
    np.linspace(-10, 10, 501),             # domain sweep incl. edges
    rng.uniform(-10, 10, 250),             # random interior
    np.array([0.0, 1e-300, -1e-300, 1.0]), # edge/degenerate points
])
err = np.abs(f(pts) - expected(pts))
print("max abs err:", err.max())           # want ~1e-12..1e-9 for float64
print("fail points:", pts[err > 1e-6][:5])
```

Rules:

- Sweep the **domain you claimed**, plus O edges, zeros, infinities, branch points.
- Use `np.random.default_rng(seed)` (fixed seed → reproducible).
- For matrices/ODE solutions, evaluate components or solution functions at representative points instead of plotting.
- If the numeric check contradicts the symbolic result, the symbolic result is wrong until proven otherwise — fix assumptions or the derivation, then re-run.

### 4. Classify the verdict — always

Every claim gets exactly one of:

- `verified (symbolic)` — closed-form proof e.g. `simplify(lhs - rhs) == 0`, assumptions stated
- `verified (numeric on <domain>)` — e.g. `verified (numeric on x in [0, 2π], float64 max err 3.2e-15)`
- `UNVERIFIED` — anything that did not survive an actual computation, or no computation was run

Never emit a claim without a verdict. Never write `verified` without showing the script that produced it — paste the code into the report.

### 5. Math in docstrings: doctest

```bash
uv pip install --python ~/ml_base/.venv/bin/python pytest
~/ml_base/.venv/bin/python -m pytest --doctest-modules path/to/module.py
```

Put the example and expected value in the docstring; the doctest *is* the verification. If the docstring math needs sympy, import it in the doctest setup line or keep the doctest numeric.

## Reporting

Report format:

```
Claim: sin²x + cos²x == 1 for all real x
Verdict: verified (symbolic) — simplify(sin(x)**2 + cos(x)**2) == 1
Assumptions: x real
Numeric: max |err| over [-10,10] ∪ random ∪ {0} : 0.0 (float64)
Code: /tmp/opencode/verify_sin2cos2.py
```

## Final-state verification

Rerun the script after any edit; numeric check must still pass. If the claim was UNVERIFIED, say exactly what is missing (assumption, domain, or the actual computation) and do not let it ship as fact.