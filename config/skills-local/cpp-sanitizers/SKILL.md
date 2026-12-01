---
name: cpp-sanitizers
description: Find memory bugs, undefined behavior, data races, and leaks in C++ with ASan/UBSan/TSan/MSan and valgrind. Use when debugging crashes, heap corruption, use-after-free, integer overflow, race conditions, or leaks, and for sanitizer flags, ASAN_OPTIONS/UBSAN_OPTIONS, suppression files, and report triage.
---

# C++ Sanitizers

## Overview

Sanitizers are compiler-instrumented dynamic analyzers. They catch bugs at the moment they execute, with a stack trace pointing at the culprit — far more actionable than a bare segfault. Treat them as the default way to investigate any memory, UB, or concurrency report.

Check the project toolchain (`g++`, `clang++`, valgrind, CMake) before building. GCC and Clang both support ASan/UBSan/TSan; MSan is **Clang-only**.

Sanitizers make execution 2–20× slower and use far more memory. **Keep sanitizer runs small and targeted.** Large suites and long benchmarks belong on the cluster, not this laptop.

## When to Use

- A crash, `SEGV`, `abort`, `double free`, or "corrupted size vs. prev_size"
- Suspected use-after-free / use-after-return / heap or stack buffer overflow
- Signed integer overflow, shift UB, null deref, misaligned access, bad `reinterpret_cast`
- ASan is not enough: intermittent races in multithreaded code → TSan
- Reading uninitialized memory → MSan (Clang)
- Leak hunting including in third-party code → valgrind memcheck + suppressions
- CI wants a memory-safety gate on a small subset of tests

## When NOT to Use

- Whole-repo full-suite sanitizer runs as routine local work (run a focused subset; hand the full matrix to the cluster)
- Replacing unit tests: sanitizers prove absence of executed bugs, not correctness
- Measuring performance — sanitized timings are meaningless
- Production binaries: never ship `-fsanitize` builds

## Flags

One sanitizer per binary for ASan/TSan/MSan; UBSan composes with ASan.

```bash
# Address + UB (the everyday combination) — GCC or Clang
g++ -std=c++20 -g3 -O1 -fno-omit-frame-pointer \
    -fsanitize=address,undefined \
    main.cpp -o app_asan

# Thread sanitizer (races) — separate binary, do NOT mix with ASan
g++ -std=c++20 -g3 -O1 -fno-omit-frame-pointer \
    -fsanitize=thread main.cpp -o app_tsan

# Memory sanitizer (uninitialized reads) — Clang only
clang++ -std=c++20 -g3 -O1 -fno-omit-frame-pointer \
    -fsanitize=memory -fno-omit-frame-pointer main.cpp -o app_msan
```

Rules that prevent most false leads:

- `-g3` (not just `-g`) plus `-fno-omit-frame-pointer`: accurate, symbolized traces.
- Use `-O1`: keeps code close enough to source while staying fast. `-O2` can inline away frames and reorder.
- Use `-O0` only if `-O1` traces are confusing; it makes races far slower to surface.
- Link each translation unit with the same `-fsanitize=` list; mixed sanitized/unsanitized TUs cause link errors or silently lose coverage.
- For ASan with static libs, compile and link everything with ASan; an unsanitized library can still hide bugs.
- ASan and TSan are mutually exclusive; build them as separate trees.

## CMake Integration

Per-target, opt-in via an interface library so it composes with presets:

```cmake
option(ENABLE_SANITIZERS "Build with ASan+UBSan" OFF)

add_library(sanitizers INTERFACE)
if(ENABLE_SANITIZERS)
  target_compile_options(sanitizers INTERFACE
    -fsanitize=address,undefined -fno-omit-frame-pointer -g3)
  target_link_options(sanitizers INTERFACE
    -fsanitize=address,undefined)
endif()

add_library(mathkit src/vector.cpp)
target_link_libraries(mathkit PUBLIC sanitizers)
```

Preset variant (see the `modern-cmake` skill for the full preset file):

```json
{
  "name": "asan",
  "inherits": "debug",
  "cacheVariables": {
    "ENABLE_SANITIZERS": "ON",
    "CMAKE_BUILD_TYPE": "RelWithDebInfo",
    "CMAKE_CXX_FLAGS_RELWITHDEBINFO": "-O1 -g3 -fno-omit-frame-pointer"
  }
}
```

```bash
cmake --preset asan && cmake --build --preset asan -j2 -t mathkit_tests
ctest --test-dir build/asan -R 'mathkit.vector' --output-on-failure
```

Iterate on the **one failing test** while triaging; only run the labeled subset once it is clean.

## Runtime Options

`ASAN_OPTIONS` (colon-separated key=value):

```bash
export ASAN_OPTIONS=abort_on_error=0:detect_leaks=1:halt_on_error=1:\
strict_string_checks=1:detect_stack_use_after_return=1:malloc_context_size=20
```

- `detect_leaks=1` — the LeakSanitizer pass (default on Linux) reports allocations with no reachable pointer at exit.
- `halt_on_error=1` — stop at the first error; good for CI, bad for enumerating many bugs.
- `detect_stack_use_after_return=1` — catches returning pointers to stack locals (slower).
- `log_path=/tmp/asan.%p` — one file per PID when parallel tests interleave.
- `suppressions=asan.supp` — silence known third-party issues.

`UBSAN_OPTIONS`:

```bash
export UBSAN_OPTIONS=print_stacktrace=1:halt_on_error=0:report_error_type=1
```

`halt_on_error=0` is the UBSan default and deliberately keeps going so one run reports every UB site; set `1` in CI to fail fast. TSan: `export TSAN_OPTIONS=halt_on_error=0:history_size=7:second_deadlock_stack=1`. MSan needs fully instrumented dependencies and is best reserved for uninitialized-read hunts — ASan covers buffer overflows and most allocator issues.

## Reading a Report

ASan failure shape:

```
==12345==ERROR: AddressSanitizer: heap-use-after-free on address 0x60200000eff0
READ of size 4 at 0x60200000eff0 thread T0
    #0 0x... in Matrix::at(int) matrix.cpp:88
    #1 0x... in run_tests() main.cpp:41
0x60200000eff0 is located 0 bytes inside of 64-byte region freed by thread T0 here:
    #0 0x... in operator delete(void*)
    #1 0x... in Matrix::~Matrix() matrix.cpp:19
```

Triage order:

1. Read the **error kind**: `heap-use-after-free`, `heap-buffer-overflow`, `stack-buffer-overflow`, `double-free`, `SEGV`, `LeakSanitizer: detected memory leaks`.
2. The **first frame in user code** is the access site. Fix there if the access is wrong.
3. For use-after-free, the **allocation/free trace** tells you whether ownership is broken (freeing too early, sharing raw `T*`).
4. Check the reported size and address offset: `0 bytes inside of 64-byte region` vs `64 bytes to the right of 64-byte region` localizes the overrun.
5. Reproduce under `gdb` if you need a live stack: `gdb --args ./app_asan ...`, then inspect the freed object.

Common root causes → fixes:

| Report | Typical cause | Fix |
|--------|---------------|-----|
| `heap-use-after-free` | raw pointer outliving owner; iterator/`string_view` to temp | `shared_ptr`/`unique_ptr`, copy the string, or reorder lifetimes |
| `heap-buffer-overflow` | off-by-one, `<= size()`, missing `reserve` | use `.at()`/iterators in debug, fix bound |
| `stack-buffer-overflow` | C array + `memcpy` size | `std::array`/`std::span`, `std::copy_n` |
| `LeakSanitizer` | forgotten `delete`, exception path skips cleanup | RAII everywhere; no owning raw pointers |
| `runtime error: signed integer overflow` | `int` arithmetic on large values | widen to `int64_t`/`size_t`; check before op |

## UBSan specifics

```bash
./app_asan 2>&1 | grep -E 'runtime error'
```

Sample: `runtime error: load of misaligned address ... for type 'double'` — fix with `memcpy` into a `double` or `alignas`. `runtime error: left shift of negative value` — shift on unsigned types instead. UBSan may be **non-fatal**; a program can print runtime errors and still "work", which is exactly why you run it.

`-fsanitize=undefined` does not cover everything. Add `-fsanitize=integer,implicit-conversion` (Clang) for suspicious narrowing in a separate run; expect false positives on intentional wrapping hash code.

## TSan specifics

TSan flags **unsynchronized access to shared memory**: data races, lock-order inversions, unlocked `std::atomic` misuse patterns.

```
WARNING: ThreadSanitizer: data race (pid=...)
  Write of size 8 at ... by thread T1:
    #0 Counter::bump() counter.cpp:12
  Previous read of size 8 at ... by main thread:
    #0 main main.cpp:30
  Location is global 'g_counter' of size 8 at ...
```

- The **two stacks are the two racing accesses**; neither is "the bug" alone. Add the synchronization that makes the pair ordered.
- Confirm the fix by rebuilding with TSan and rerunning; a benign-looking race is still UB.
- `std::atomic` fixes atomicity, not ordering/mutual exclusion for multi-variable invariants — use a mutex or a `std::atomic` with proper memory order.
- TSan and ASan cannot coexist. Do not "just add both".
- Keep TSan runs short; if a race needs minutes of interleaving to appear, reduce it to a two-thread reproducer locally.

## Valgrind

When no instrumented rebuild is possible (prebuilt binaries, third-party deps), valgrind works on any binary but is much slower (~20–100×). Use it on small inputs.

```bash
valgrind --tool=memcheck --leak-check=full --show-leak-kinds=all \
         --track-origins=yes --error-exitcode=99 ./app
```

- `--track-origins=yes` traces uninitialized values to their origin (slower, invaluable for `Conditional jump depends on uninitialised value`).
- `--error-exitcode=99` makes CI fail on findings.
- `--gen-suppressions=all` prints suppression stanzas for toolchain/third-party noise.
- `--num-callers=40` for deeper stacks.

Suppression file (`valgrind.supp`):

```
{
   libstdcxx_std_string_pool
   Memcheck:Leak
   match-leak-kinds: reachable
   fun:_Znwm
   fun:_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEE12_M_construct*
}
```

```bash
valgrind --suppressions=valgrind.supp --leak-check=full ./app
```

Thread tools:

```bash
valgrind --tool=helgrind ./app_plain    # lock-based races, lock order
valgrind --tool=drd     ./app_plain     # races + atomic misuse, different engine
```

Helgrind/DRD and TSan are complementary: TSan is faster and catches more on instrumented code; helgrind/DRD work on uninstrumented binaries. If TSan says clean but you still suspect a race, try the other.

## False Positives vs Real Bugs

- **Real**: ASan use-after-free where a `unique_ptr` freed the object while a raw observer still held it. Fix the ownership model.
- **Real**: UBSan signed overflow in release-only path — it is UB regardless of "it works on my machine".
- **Often false**: LeakSanitizer reports for globals/`std::string` internals that are still reachable at exit → suppress with `reachable` kind or `ASAN_OPTIONS=detect_leaks=0` for that binary only.
- **Often false**: MSan on third-party libs you did not instrument (their uninitialized reads are noise). Restrict MSan to your code or instrument the dep.
- **Suspicious but not a bug**: UBSan `implicit-integer-truncation` on deliberate hashing/wrapping → suppress narrowly or run that check separately.
- Never silence a report without understanding it. Document every suppression with a reason and an issue link.

## Local vs Cluster

- Do locally: build one sanitized target, run one failing test, get a trace. Seconds to low minutes.
- Do on the cluster: full suite under ASan+UBSan, long TSan stress runs, MSan over the whole dependency stack, multi-hour fuzzing.
- Local reproducer recipe: cut the failing test to the smallest input, build `-O1 -g3` with ASan+UBSan, run once, read the trace. Only escalate size/time when the local trace is clean but CI fails.

## Verification Checklist

- [ ] Sanitizer builds live in their own preset/tree (`build/asan`, `build/tsan`)
- [ ] No `-fsanitize` in default/Release presets
- [ ] Every sanitizer binary built with `-g3 -fno-omit-frame-pointer -O1`
- [ ] ASan and TSan never combined; one sanitizer family per binary
- [ ] `ASAN_OPTIONS`/`UBSAN_OPTIONS`/`TSAN_OPTIONS` set explicitly in CI
- [ ] Suppressions committed with justification, not blanket-disabled
- [ ] Targeted subset runs green before any full-suite handoff to the cluster
