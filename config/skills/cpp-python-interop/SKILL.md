---
name: cpp-python-interop
description: Bind C++ to Python with pybind11 or nanobind, integrate via CMake, manage the GIL, do zero-copy numpy interop, translate exceptions, and package with scikit-build-core. Use for Python extension modules, pybind11_add_module, nanobind_add_module, gil_scoped_release, py::array_t, and mixed C++/Python debugging.
---

# C++ / Python Interop

## Overview

Expose C++ to Python with a binding layer. Two mature options dominate: **pybind11** (broad ecosystem, mature, heavier per-call overhead, larger binaries) and **nanobind** (same author lineage, ~2–4× lower call overhead, ~50–70% smaller binaries, first-class `nb::ndarray`/ownership, pybind11-compatible API but not ABI-compatible). Pick one per module; never mix binding libraries in one extension.

Local Python env: **`~/ml_base/.venv`** (Python **3.12.12**, numpy/scipy/torch). Build with that interpreter explicitly so the extension matches the ABI — a module built against another Python fails at import.

## When to Use

- Moving a Python hot loop or numeric kernel into C++ for speed
- Exposing an existing C++ library to Python (research code, preprocessing, solvers)
- Sharing memory with numpy without copies (`py::array_t` / `nb::ndarray`)
- Releasing the GIL around CPU-heavy C++ so Python threads run concurrently
- Packaging a mixed C++/Python project with `scikit-build-core`
- Debugging a crash or type error that spans the boundary

## When NOT to Use

- The workload is boundary-dominated (many tiny calls) — batch in Python or use Cython/numba
- Pure-Python optimization (numpy vectorization, numba, polars) solves it — try that first
- Calling a C library with simple scalar args — `ctypes`/`cffi` is simpler
- JIT flows (`cppyy`, `torch.utils.cpp_extension`) are acceptable — different, lighter path

## pybind11 vs nanobind

| Aspect | pybind11 | nanobind |
|--------|----------|----------|
| Maturity / docs | Very mature, huge example corpus | Newer, stable, leaner docs |
| Call overhead | Higher | Lower (optimized dispatch) |
| Binary size | Larger | ~50–70% smaller |
| numpy | `py::array_t<T>` | `nb::ndarray<T, ...>` (zero-copy) |
| Ownership | `py::return_value_policy` | `nb::rv_policy` / `keep_alive` |
| STL conversion | `pybind11/stl.h` | per-header (`.../stl/vector.h`) |
| Exceptions | `py::register_exception`, translator | `nb::register_exception` |
| Best for | Existing code, max compatibility | New modules, minimal overhead |

## Minimal Working Module (pybind11)

`src/mathkit_ext.cpp`:

```cpp
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>
#include <pybind11/numpy.h>
#include <vector>
namespace py = pybind11;

// Release the GIL around pure C++ work; RAII reacquires it.
std::vector<double> scale(std::vector<double> xs, double k) {
  py::gil_scoped_release release;
  for (double& x : xs) x *= k;
  return xs;
}

PYBIND11_MODULE(mathkit_ext, m) {
  m.doc() = "mathkit bindings";
  py::class_<Matrix>(m, "Matrix")
      .def(py::init<int, int>())
      .def("__repr__", [](const Matrix& a) { return a.repr(); })
      .def("at", &Matrix::at);
  m.def("scale", &scale, py::arg("xs"), py::arg("k"));
}
```

```cmake
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(pybind11 CONFIG REQUIRED)   # FetchContent or pip install pybind11
pybind11_add_module(mathkit_ext src/mathkit_ext.cpp)
target_link_libraries(mathkit_ext PRIVATE mathkit::mathkit)
target_compile_features(mathkit_ext PRIVATE cxx_std_20)
```

`pybind11_add_module` sets the suffix, hides symbols, and links the module ABI — do not hand-roll `add_library(... MODULE)`.

## Minimal Working Module (nanobind)

```cpp
#include <nanobind/nanobind.h>
#include <nanobind/stl/vector.h>
#include <nanobind/ndarray.h>
namespace nb = nanobind;
using namespace nb::literals;

std::vector<double> scale(std::vector<double> xs, double k) {
  nb::gil_scoped_release release;
  for (double& x : xs) x *= k;
  return xs;
}

NB_MODULE(mathkit_nb, m) {
  nb::class_<Matrix>(m, "Matrix").def(nb::init<int, int>()).def("at", &Matrix::at);
  m.def("scale", &scale, "xs"_a, "k"_a);
}
```

```cmake
find_package(Python REQUIRED COMPONENTS Interpreter Development.Module)
find_package(nanobind CONFIG REQUIRED)   # pip install nanobind provides nanobind_DIR
nanobind_add_module(mathkit_nb src/mathkit_nb.cpp)
target_link_libraries(mathkit_nb PRIVATE mathkit::mathkit)
target_compile_features(mathkit_nb PRIVATE cxx_std_20)
```

For a pip-installed nanobind, pass `-Dnanobind_DIR=$(python -c "import nanobind, os; print(os.path.dirname(nanobind.__file__))")`.

## GIL Handling

- **Holding the GIL is required** to touch Python objects (create, read attributes, return values, call back).
- **Release it** around long pure-C++ work so other Python threads progress.
- Use RAII: `py::gil_scoped_release` / `nb::gil_scoped_release` releases on construction, reacquires on scope exit. `py::gil_scoped_acquire` is the inverse: C++ called from a non-Python thread must acquire before touching Python.

```cpp
// Scope the release tightly around the computation.
std::vector<double> g(const std::vector<double>& xs) {
  std::vector<double> out(xs.size());
  {
    py::gil_scoped_release rel;
    for (std::size_t i = 0; i < xs.size(); ++i) out[i] = heavy(xs[i]);
  }
  return out;   // GIL held again for the return conversion
}
```

- A `std::thread` that must call Python has to acquire the GIL first and must not outlive the interpreter. Free-threaded Python 3.13+ changes the model; pybind11/nanobind support is experimental, and on 3.12.12 you are on the classic GIL.

## Zero-Copy numpy

pybind11 — operate on the buffer without copying:

```cpp
#include <pybind11/numpy.h>

// In-place, zero copy. forcecast may copy to satisfy dtype/order — drop it to
// require a compatible buffer.
void scale_inplace(py::array_t<double, py::array::c_style | py::array::forcecast> a, double k) {
  auto r = a.mutable_unchecked<1>();    // unchecked skips per-element bounds checks
  py::gil_scoped_release rel;
  for (py::ssize_t i = 0; i < r.shape(0); ++i) r(i) *= k;
}
```

For a read-only view use `py::array_t<T, py::array::c_style>`. `unchecked<>` skips per-element bounds checks (document invariants); `at()`/`mutable_at()` are safe. nanobind:

```cpp
void scale_inplace(nb::ndarray<double, nb::ndim<1>, nb::c_contig> a, double k) {
  double* p = a.data(); std::size_t n = a.shape(0);
  nb::gil_scoped_release rel;
  for (std::size_t i = 0; i < n; ++i) p[i] *= k;
}
```

Never store a raw pointer past the array's lifetime.

## Ownership and Lifetime

- **Return by value** (`std::vector<T>`) — simplest; a copy crosses the boundary.
- **`shared_ptr`** + `py::return_value_policy::take_ownership` — Python owns; C++ must not also delete.
- **`reference_internal`** — Python's view keeps the parent alive (for views into an owner).
- **`py::keep_alive<0, 1>()`** / **`nb::keep_alive<Nurse, Patient>()`** — tie an argument's lifetime to the return value (view + backing buffer).
- Never let Python hold a raw `T*` to data whose owner it does not know about. Virtual classes need a trampoline so Python overrides dispatch back:

```cpp
struct Base { virtual ~Base() = default; virtual int f() const { return 0; } };
struct PyBase : Base {
  using Base::Base;
  int f() const override { PYBIND11_OVERRIDE_PURE(int, Base, f); }  // nanobind: NB_OVERRIDE_PURE
};
py::class_<Base, PyBase>(m, "Base").def("f", &Base::f);
```

## Exception Translation

```cpp
// pybind11: std::exception subclasses translate automatically; custom mappings:
static py::exception<MyError> exc(m, "MyError");
py::register_exception_translator([](std::exception_ptr p) {
  try { if (p) std::rethrow_exception(p); }
  catch (const std::invalid_argument& e) { PyErr_SetString(PyExc_ValueError, e.what()); }
});
nb::register_exception<MyError>(m, "MyError");   // nanobind
```

- `std::bad_alloc` → `MemoryError`; `std::out_of_range`/`std::invalid_argument` → `ValueError` in pybind11's defaults (verify per version).
- Catch and convert at the boundary; never throw across the C ABI or let exceptions escape C++ callbacks.

## Packaging with scikit-build-core

`pyproject.toml`:

```toml
[build-system]
requires = ["scikit-build-core>=0.10", "pybind11>=2.13", "nanobind>=2.0"]
build-backend = "scikit_build_core.build"
[project]
name = "mathkit"
version = "1.2.0"
requires-python = ">=3.10"
dependencies = ["numpy>=1.26"]
[tool.scikit-build]
cmake.build-type = "Release"
wheel.packages = ["python/mathkit"]
sdist.include = ["src/**", "include/**", "CMakeLists.txt"]
```

Layout: `pyproject.toml`, `CMakeLists.txt`, `include/mathkit/`, `src/mathkit/`, `python/mathkit/__init__.py`, `tests/`.

```bash
~/ml_base/.venv/bin/python -m pip install -U scikit-build-core pybind11 nanobind
~/ml_base/.venv/bin/python -m pip install -e . --no-build-isolation
~/ml_base/.venv/bin/python -m pytest tests/test_mathkit.py -q
```

`--no-build-isolation` reuses the venv's pinned bindings. Full wheel/sdist matrices and large-array/GPU benchmarks belong in CI/cluster; enable `MATHKIT_BUILD_TESTS` via `-DMATHKIT_BUILD_TESTS=ON` for local C++ tests. Match the NumPy C-API level to the venv — a wheel built against numpy 2.x will not import under 1.x.

## Debugging Mixed Stacks

- `undefined symbol: Py...` on import → interpreter ABI mismatch: rebuild with `-DPython_EXECUTABLE=~/ml_base/.venv/bin/python`.
- Segfault touching Python objects without the GIL → add `gil_scoped_acquire` or narrow the release scope.
- C++ crash in a callback: build `-g`, run under gdb; enable `faulthandler.enable()` on the Python side.
- ASan with Python is noisy (uninstrumented interpreter). Test the kernel standalone under ASan; for the module set `ASAN_OPTIONS=detect_leaks=0` and expect Python-internal false positives.
- Confirm actual flags via `compile_commands.json` / `ninja -t commands`.
- `py::print`/`nb::print` for boundary debugging; `std::cout` interleaves badly with Python buffering.

## Performance Notes

- **Call overhead often dominates**: each crossing costs ~0.1–1 µs. Batch (`scale(array)`, not `m.at(i)` in a loop).
- Zero-copy arrays beat `list`↔`std::vector` conversion, which boxes and copies per element.
- Release the GIL around compute so Python threads are not serialized.
- Keep hot data in numpy/C++ buffers; avoid round-tripping through Python objects in inner loops.
- Split profiles into boundary vs compute (see `cpp-profiling`); if crossing cost dominates and migration is acceptable, nanobind is the higher-leverage switch.

## Local vs Cluster

- Local: build one extension, small pytest, tiny-array benchmark. Cluster/CI: multi-Python wheel matrices, large-array and GPU/torch-linked benchmarks.

## Verification Checklist

- [ ] Built against `~/ml_base/.venv` Python 3.12.12 (explicit `Python_EXECUTABLE`)
- [ ] One binding library per module (no pybind11 + nanobind together)
- [ ] GIL released only around pure-C++ regions, RAII-scoped
- [ ] numpy interop is zero-copy; `keep_alive` where a view outlives its buffer
- [ ] C++ exceptions mapped to meaningful Python types
- [ ] `import` succeeds and a small pytest passes
- [ ] Kernel correctness verified by a standalone sanitizer build (`cpp-sanitizers`)
