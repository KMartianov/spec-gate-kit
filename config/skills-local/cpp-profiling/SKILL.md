---
name: cpp-profiling
description: Measure C++ performance before optimizing, using perf stat/record/report, callgrind/cachegrind, kcachegrind, Google Benchmark, and allocation tracking. Use for slow code, flamegraphs, cache misses, false sharing, SoA vs AoS layout, and microbenchmark pitfalls like dead-code elimination and missing warmup.
---

# C++ Profiling

## Overview

Optimize only what you have measured. Intuition about hot spots is wrong often enough that acting on it wastes time and sometimes makes code slower. The loop is: **measure → form a hypothesis → change one thing → re-measure**. A profile without a baseline number is a story, not evidence.

Local toolchain: **perf**, **valgrind** (callgrind/cachegrind), **ninja 1.13.2**, **g++ 16.2.1**, **clang++ 22.1.8**. This is a **laptop**: microbenchmarks and short sampling runs are fine. Full-workload profiling, long benchmarks, and multi-minute `perf record` sessions run on the cluster.

## When to Use

- Code is too slow and you need to know *where* time goes before changing anything
- `perf stat` shows high IPC miss/backend stalls → cache/layout work
- Lock contention or false sharing suspected in threaded code
- Adding or reviewing a Google Benchmark microbenchmark
- Choosing between AoS and SoA, `vector` vs `deque` vs custom storage
- Tracking allocation counts/lifetimes on a hot path
- Validating that an optimization actually helped (before/after numbers)

## When NOT to Use

- You have no reproducible workload or baseline — establish that first
- The code is already fast enough for its use case
- Whole-application profiling as routine local work (run sampling locally on a tiny input; scale up on the cluster)
- You are trying to debug correctness — use sanitizers (`cpp-sanitizers` skill)

## Measure-First Discipline

```bash
# 1. Baseline: what is the current cost?
perf stat -r 5 -- ./bench --scenario=hot

# 2. Where does time go?
perf record -g --call-graph dwarf -- ./bench --scenario=hot
perf report

# 3. Change exactly one thing.

# 4. Re-measure with the same command, same input, same machine state.
```

Record both numbers. If the "optimization" does not move a measured metric by more than run-to-run noise, revert it. Noise on a laptop is real: run `-r 5`, report median and spread, and pin CPU where possible.

## perf

`perf stat` — counters for throughput and stalls:

```bash
perf stat -r 5 -e cycles,instructions,branches,branch-misses,\
cache-references,cache-misses,L1-dcache-load-misses,\
LLC-load-misses ./bench
```

Read it as:

- **IPC** (`instructions/cycles`): < ~1.0 with low instruction count suggests stalls (memory, branch).
- **branch-misses** high → unpredictable branches, consider branchless or reordering.
- **L1/LLC misses** high → working-set too large, poor locality, or false sharing.
- **cache-misses / cache-references** — a ratio, not a count; compare before/after.

`perf record` + `perf report`:

```bash
perf record -F 997 -g --call-graph dwarf -o perf.data -- ./bench
perf report --stdio --no-children -g graph,0.5,caller | head -80
perf annotate --stdio -s symbol_name        # line-level, needs -g
```

- Use `-F 997` (a prime) to avoid lockstep sampling artifacts.
- `--call-graph dwarf` gives accurate stacks for optimized/inlined code; `fp` is cheaper and needs `-fno-omit-frame-pointer`.
- `perf report --no-children` shows self time; children view shows cumulative cost (useful to find the hot subsystem, then drill in).

Flamegraph from a recorded run:

```bash
perf script -i perf.data > out.perf
# with Brendan Gregg's FlameGraph checked out:
stackcollapse-perf.pl out.perf > out.folded
flamegraph.pl out.folded > flame.svg
```

Missing symbols: build with `-g`/`-gline-tables-only`, and check `perf_event_paranoid`:

```bash
cat /proc/sys/kernel/perf_event_paranoid   # <=1 for user-space sampling
```

Short local captures only (a few seconds, tiny input). Long captures go to the cluster.

## callgrind + cachegrind

Deterministic instruction/cache simulation — no sampling noise, but very slow (~50–100×). Perfect for small, deterministic kernels; unusable for long workloads locally.

```bash
valgrind --tool=callgrind --callgrind-out-file=callgrind.out \
         --dump-instr=yes --collect-jumps=yes ./bench --scenario=hot
kcachegrind callgrind.out        # GUI; or:
callgrind_annotate callgrind.out | head -60
```

```bash
valgrind --tool=cachegrind --cachegrind-out-file=cachegrind.out \
         --branch-sim=yes ./bench --scenario=hot
cg_annotate cachegrind.out
```

- callgrind counts **instructions**, so use it to compare algorithms, not wall time.
- cachegrind reports `I1/D1/LL` miss rates; `--branch-sim=yes` adds mispredictions.
- Run on a tiny input and let it complete. Distinct from perf: callgrind is exact, perf is statistical.

## gprof caveats

`-pg` instrumentation is legacy and misleading for modern C++:

- Needs `-pg` on **every** TU and the link; misses shared libraries.
- Function-level flat profile only; inlining/lambdas/templates distort attribution badly.
- Instrumentation overhead skews the relative costs.
- No line-level or off-CPU information.

Use `perf` or callgrind instead. Reach for gprof only when profiling a prebuilt `-pg` binary and nothing else is possible.

## Google Benchmark

```cpp
#include <benchmark/benchmark.h>
#include <vector>

static void BM_VectorPushBack(benchmark::State& state) {
  for (auto _ : state) {
    std::vector<int> v;
    v.reserve(static_cast<std::size_t>(state.range(0)));
    for (int i = 0; i < state.range(0); ++i) v.push_back(i);
    benchmark::DoNotOptimize(v.data());
    benchmark::ClobberMemory();
  }
}
BENCHMARK(BM_VectorPushBack)->Arg(64)->Arg(4096)->RangeMultiplier(4)->Range(64, 1 << 16);
BENCHMARK_MAIN();   // or Initialize/RunSpecifiedBenchmarks/Shutdown for custom setup
```

Rules:

- `benchmark::DoNotOptimize(x)` prevents the compiler from deleting work; `ClobberMemory()` forces visible memory effects.
- Keep the timed region to exactly what you are measuring; setup goes outside the `for (auto _ : state)` loop.
- Use `state.PauseTiming()`/`ResumeTiming()` around expensive setup **sparingly** — it distorts caches.
- Let the library handle iterations and warmup; do not hard-code loop counts.
- Return real units (`state.SetItemsProcessed`, `SetBytesProcessed`) so throughput is comparable.
- Build the benchmark at the **same optimization level** you care about (usually Release, `-O2`/`-O3 -DNDEBUG`). Benchmarking Debug is a common, costly mistake.
- `--benchmark_min_time=0.5s --benchmark_repetitions=5 --benchmark_report_aggregates_only=true` for stable local numbers.

CMake:

```cmake
include(FetchContent)
FetchContent_Declare(benchmark
  GIT_REPOSITORY https://github.com/google/benchmark.git
  GIT_TAG v1.9.1
  FIND_PACKAGE_ARGS NAMES benchmark)
FetchContent_MakeAvailable(benchmark)
add_executable(bench bench.cpp)
target_link_libraries(bench PRIVATE benchmark::benchmark mathkit::mathkit)
target_compile_options(bench PRIVATE $<$<CONFIG:Release>:-O3;-DNDEBUG>)
```

## Microbenchmark Pitfalls

| Pitfall | Symptom | Fix |
|---------|---------|-----|
| Dead-code elimination | "optimized" code becomes instant | `DoNotOptimize` + `ClobberMemory` |
| No warmup | first iteration includes allocation/page faults | GBench iterations; separate warmup run |
| Timer too coarse | 0 ns or absurd variance | benchmark a bigger unit, use GBench |
| Debug build | everything looks slow and ranking is wrong | `-O2/-O3 -DNDEBUG`, match production |
| Missing variance | one run, one number, overfitting | `-r`/repetitions, report median + spread |
| CPU migration / turbo | run-to-run drift | `taskset -c 2`, disable turbo if permitted, `perf stat -r` |
| Measuring I/O | dominated by disk, not code | cache/preload data, or benchmark I/O separately |
| Aliasing/allocator noise | syscall/alloc dominates | reuse buffers; measure allocations separately |

Pinning and isolation locally:

```bash
taskset -c 2 ./bench --benchmark_repetitions=5
perf stat -r 5 -e task-clock,cycles,instructions taskset -c 2 ./bench
```

## Cache-Friendly Layout

AoS: `struct Particle { float x,y,z,w; }; std::vector<Particle>` — good when a loop touches all fields together.

SoA — streams one hot field over contiguous memory, enabling auto-vectorization:

```cpp
struct Particles { std::vector<float> x, y, z; std::size_t size() const { return x.size(); } };
void integrate_x(Particles& p, float dt) {
  for (std::size_t i = 0; i < p.size(); ++i) p.x[i] += dt;  // one cache line per 16 floats
}
```

- Pick SoA when a hot loop touches a **subset** of fields, or when vectorizing: contiguous data lets the compiler auto-vectorize (`-O3 -march=native`).
- Pick AoS when you consume whole objects together; SoA splits them across cache lines.
- AoS with `float x,y,z,w` (16 bytes) is fine; a 96-byte struct touched sparsely is where SoA wins.
- Prefer contiguous `std::vector` on hot paths; reserve to avoid reallocation; avoid pointer-chasing linked structures.
- Alignment/padding: pack hot fields together, keep cold/rare fields out of the hot struct.

False sharing (threads writing distinct variables in the **same cache line**):

```cpp
struct alignas(64) PaddedCounter { std::atomic<uint64_t> v{0}; };
PaddedCounter counters[kThreads];   // each on its own cache line
```

Detect with `perf c2c record -g -- ./app` then `perf c2c report --stdio` (needs hardware support), or infer from stalled scaling plus high LLC/RFO traffic in `perf stat`.

## Measuring Allocations

- Count with a global `operator new`/`delete` override in a test build:

```cpp
static std::atomic<std::size_t> g_allocs{0}, g_bytes{0};
void* operator new(std::size_t n) {
  g_allocs.fetch_add(1, std::memory_order_relaxed);
  g_bytes.fetch_add(n, std::memory_order_relaxed);
  if (void* p = std::malloc(n)) return p;
  throw std::bad_alloc{};
}
```

- `valgrind --tool=massif --pages-as-heap=yes ./app && ms_print massif.out.*` shows peak heap and growth sites.
- `heaptrack ./app` (if available) gives allocation call stacks and hot allocation sites.
- Reduce allocation by reserving up front, reusing buffers/arenas, `pmr` pools for many small objects, and removing per-iteration temporaries.

## Local vs Cluster

- Do locally: `perf stat -r 5` on a tiny input; a few-second `perf record`; callgrind on a small deterministic kernel; Google Benchmark microbenchmarks.
- On the cluster: full-workload `perf record`, long-running benchmarks, hardware-counter studies, scaling/node studies, turbo/lockdown-controlled measurements.
- Always state the command, input size, and machine when reporting a number; a laptop number is only comparable to another laptop number under the same conditions.

## Verification Checklist

- [ ] Baseline recorded before any change
- [ ] Same command/input/machine used for before and after
- [ ] Benchmark built at production optimization level (`-O2/-O3 -DNDEBUG`)
- [ ] `DoNotOptimize`/`ClobberMemory` prevent dead-code elimination
- [ ] Repetitions reported as median + spread, not a single run
- [ ] Only one change per measurement; reverted if within noise
- [ ] Heavy/long profiling delegated to the cluster
