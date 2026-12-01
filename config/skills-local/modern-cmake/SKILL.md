---
name: modern-cmake
description: Target-based modern CMake (3.20+) for C++17/20/23 projects. Use for CMakeLists.txt, CMakePresets.json, add_library/target_link_libraries, generator expressions, FetchContent, find_package config packages, CTest, install/export, and compile_commands.json for clangd.
---

# Modern CMake

## Overview

Write CMake as a dependency graph of targets, not a pile of global variables. Every requirement (include dirs, standard, definitions, flags) belongs to a target and propagates transitively through usage requirements (`PUBLIC`/`INTERFACE`/`PRIVATE`). The result builds identically in-tree and via `find_package`.

Check the project toolchain (`cmake`, `ninja`, compiler versions) before configuring. Current CMake releases reject `cmake_minimum_required(VERSION <3.5)`; declare a real floor (`3.20`+).

## When to Use

- Creating or restructuring `CMakeLists.txt` for a library, executable, or header-only target
- Wiring `CMakePresets.json` for debug / release / ASan / TSan builds
- Adding dependencies via `FetchContent`, `find_package`, vcpkg, or Conan
- Setting up CTest, `add_test`, and export/install of a config package
- Enabling `compile_commands.json` for clangd/LSP
- Reviewing CMake for anti-patterns (global flags, `include_directories`, `file(GLOB)`)

## When NOT to Use

- The project uses a non-CMake build (Bazel, Meson, hand-rolled Makefile) and no migration was requested
- Compiling a single scratch `.cpp` — a direct `g++ -std=c++20` is faster
- Adding a dependency the project pins through a lockfile you should not bypass (check `vcpkg.json` / `conanfile.py` first)

## Core Rules

1. One target per deliverable: `add_library(foo ...)`, `add_executable(app ...)`.
2. Never use `include_directories`, `link_libraries`, `add_definitions`, or `add_compile_options` project-wide. Scope to targets.
3. Set the standard with `target_compile_features(foo PUBLIC cxx_std_20)` — never hand-write `-std=`.
4. `PUBLIC` = target + consumers; `PRIVATE` = build-only; `INTERFACE` = consumers only (header-only).
5. Prefer `find_package` for system deps, `FetchContent` for source-pinned deps, vcpkg/Conan when the org standardizes.
6. Use generator expressions, not `if()`, for config/target-dependent values: `$<$<CONFIG:Debug>:-Og>`.

## Minimal Modern CMakeLists

```cmake
cmake_minimum_required(VERSION 3.20)

project(mathkit
  VERSION 1.2.0
  DESCRIPTION "Small numerics library"
  LANGUAGES CXX)

option(MATHKIT_BUILD_TESTS "Build unit tests" ON)
option(MATHKIT_WARNINGS_AS_ERRORS "Treat warnings as errors" OFF)

add_library(mathkit
  src/vector.cpp
  src/matrix.cpp)
add_library(mathkit::mathkit ALIAS mathkit)   # namespaced alias for consumers

target_compile_features(mathkit PUBLIC cxx_std_20)
target_include_directories(mathkit
  PUBLIC
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>)
target_compile_definitions(mathkit PRIVATE MATHKIT_EXPORTS)
target_compile_options(mathkit PRIVATE
  $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Wall;-Wextra;-Wpedantic>
  $<$<CXX_COMPILER_ID:MSVC>:/W4>)

find_package(Eigen3 3.4 REQUIRED CONFIG)
target_link_libraries(mathkit PUBLIC Eigen3::Eigen)

if(MATHKIT_WARNINGS_AS_ERRORS)
  target_compile_options(mathkit PRIVATE
    $<$<CXX_COMPILER_ID:GNU,Clang,AppleClang>:-Werror>)
endif()

if(MATHKIT_BUILD_TESTS)
  enable_testing()
  add_subdirectory(tests)
endif()

include(GNUInstallDirs)
install(TARGETS mathkit
  EXPORT mathkitTargets
  ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
  LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
  RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(DIRECTORY include/ DESTINATION ${CMAKE_INSTALL_INCLUDEDIR})
install(EXPORT mathkitTargets
  FILE mathkitTargets.cmake
  NAMESPACE mathkit::
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/mathkit)
```

`tests/CMakeLists.txt`:

```cmake
add_executable(mathkit_tests test_vector.cpp test_matrix.cpp)
target_link_libraries(mathkit_tests PRIVATE mathkit::mathkit)
add_test(NAME mathkit.vector COMMAND mathkit_tests --test-suite=vector)
add_test(NAME mathkit.matrix COMMAND mathkit_tests --test-suite=matrix)
set_tests_properties(mathkit.vector mathkit.matrix
  PROPERTIES LABELS "unit" TIMEOUT 60)
```

## CMakePresets.json

Presets remove flag archaeology: everyone runs `cmake --preset asan`, not hand-typed caches. `version 6` needs CMake 3.25+.

```json
{
  "version": 6,
  "cmakeMinimumRequired": { "major": 3, "minor": 25, "patch": 0 },
  "configurePresets": [
    { "name": "base", "hidden": true, "generator": "Ninja",
      "binaryDir": "${sourceDir}/build/${presetName}",
      "cacheVariables": { "CMAKE_EXPORT_COMPILE_COMMANDS": "ON", "CMAKE_CXX_STANDARD": "20", "CMAKE_CXX_STANDARD_REQUIRED": "ON" } },
    { "name": "debug", "inherits": "base", "cacheVariables": { "CMAKE_BUILD_TYPE": "Debug" } },
    { "name": "release", "inherits": "base",
      "cacheVariables": { "CMAKE_BUILD_TYPE": "RelWithDebInfo", "MATHKIT_WARNINGS_AS_ERRORS": "ON" } },
    { "name": "asan", "inherits": "debug",
      "cacheVariables": { "CMAKE_CXX_FLAGS": "-fsanitize=address,undefined -fno-omit-frame-pointer -g3", "CMAKE_EXE_LINKER_FLAGS": "-fsanitize=address,undefined" } },
    { "name": "tsan", "inherits": "debug",
      "cacheVariables": { "CMAKE_CXX_FLAGS": "-fsanitize=thread -fno-omit-frame-pointer -g3", "CMAKE_EXE_LINKER_FLAGS": "-fsanitize=thread" } }
  ],
  "buildPresets": [
    { "name": "debug", "configurePreset": "debug" },
    { "name": "release", "configurePreset": "release" },
    { "name": "asan", "configurePreset": "asan" }
  ],
  "testPresets": [
    { "name": "debug", "configurePreset": "debug",
      "output": { "outputOnFailure": true }, "execution": { "jobs": 2, "stopOnFailure": false } }
  ]
}
```

Typical loop:

```bash
cmake --preset debug
cmake --build --preset debug -j2
ctest --preset debug
cmake --preset asan && cmake --build --preset asan -j2 && ctest --test-dir build/asan --output-on-failure
```

`binaryDir` keys off `${presetName}`, so sanitizer and release trees never collide. Do **not** commit `build/`; do commit `CMakePresets.json`.

## Dependencies: one mechanism per dep

| Mechanism | Use when | Cost |
|-----------|----------|------|
| `find_package(Foo CONFIG REQUIRED)` + `Foo::Foo` | System/vendored dep ships a config file | Needs the dep at configure time |
| `FetchContent` | Pin an exact source tag; hermetic build | Re-fetches; configure-time source build |
| vcpkg (manifest mode) | Org standardizes; one toolchain for many deps | Toolchain-file setup, `vcpkg.json` |
| Conan 2 | Existing recipes; binary caching matters | `conanfile.py`/profile, generator wiring |

`FetchContent` (prefer `FIND_PACKAGE_ARGS` so an installed copy wins):

```cmake
include(FetchContent)
FetchContent_Declare(googletest
  GIT_REPOSITORY https://github.com/google/googletest.git
  GIT_TAG v1.15.2
  FIND_PACKAGE_ARGS NAMES GTest)
FetchContent_MakeAvailable(googletest)
# target_link_libraries(tests PRIVATE GTest::gtest_main)
```

vcpkg manifest (`vcpkg.json`):

```json
{ "name": "mathkit", "version-string": "1.2.0",
  "dependencies": [ "eigen3", { "name": "gtest", "features": [] } ] }
```

```bash
cmake --preset debug -DCMAKE_TOOLCHAIN_FILE=$VCPKG_ROOT/scripts/buildsystems/vcpkg.cmake
```

## CTest

```cmake
enable_testing()                      # top-level, before add_subdirectory(tests)
# or include(CTest), which also defines BUILD_TESTING
add_test(NAME mathkit.smoke COMMAND mathkit_tests)
set_tests_properties(mathkit.smoke PROPERTIES
  TIMEOUT 30 LABELS "unit"
  ENVIRONMENT "MATHKIT_LOG=warn")
```

```bash
ctest --test-dir build/debug -R mathkit --output-on-failure -j2
ctest --test-dir build/debug --rerun-failed --output-on-failure   # or: -L unit
```

Use `-j2` (or the project's throttle wrapper) for small unit binaries; do not chain a multi-hour suite locally (cluster job).

## LSP / clangd

Set `CMAKE_EXPORT_COMPILE_COMMANDS=ON` (already in the preset) and symlink the active build tree — clangd reads one file by default:

```bash
ln -sf build/debug/compile_commands.json compile_commands.json
```

## Install / export for `find_package`

Consumers should write `find_package(mathkit CONFIG REQUIRED)` and link `mathkit::mathkit`.

```cmake
include(CMakePackageConfigHelpers)
set(cfgdir ${CMAKE_INSTALL_LIBDIR}/cmake/mathkit)
configure_package_config_file(cmake/mathkitConfig.cmake.in
  ${CMAKE_CURRENT_BINARY_DIR}/mathkitConfig.cmake INSTALL_DESTINATION ${cfgdir})
write_basic_package_version_file(${CMAKE_CURRENT_BINARY_DIR}/mathkitConfigVersion.cmake
  VERSION ${PROJECT_VERSION} COMPATIBILITY SameMajorVersion)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/mathkitConfig.cmake
              ${CMAKE_CURRENT_BINARY_DIR}/mathkitConfigVersion.cmake DESTINATION ${cfgdir})
```

`cmake/mathkitConfig.cmake.in`:

```cmake
@PACKAGE_INIT@
include(CMakeFindDependencyMacro)
find_dependency(Eigen3 3.4 CONFIG)
include("${CMAKE_CURRENT_LIST_DIR}/mathkitTargets.cmake")
check_required_components(mathkit)
```

## Anti-patterns

| Don't | Do |
|-------|----|
| `include_directories(include)` | `target_include_directories(foo PUBLIC ...)` |
| `link_libraries(fmt)` | `target_link_libraries(foo PRIVATE fmt::fmt)` |
| `set(CMAKE_CXX_FLAGS "-O2 -Wall ...")` | `target_compile_options` + `$<CONFIG:...>` |
| `set(CMAKE_CXX_STANDARD 20)` globally | `target_compile_features(foo PUBLIC cxx_std_20)` |
| `file(GLOB SRCS *.cpp)` | explicit source lists (globs miss added files; CMake won't reconfigure) |
| Plain `foo` in `target_link_libraries` | namespaced imported targets (`Foo::Foo`) |
| In-source builds | always `build/<preset>`, out-of-source |
| `cmake_minimum_required(VERSION 3.0)` | a real floor (≥3.20); CMake 4.x errors on old floors |

## Verification Checklist

- [ ] `cmake --preset debug` configures without old-policy warnings
- [ ] `cmake --build --preset debug -j2` is clean; `-Werror` in release
- [ ] `ctest --preset debug` passes; tests have `TIMEOUT`
- [ ] `compile_commands.json` exists and clangd resolves symbols
- [ ] A consumer can `find_package(... CONFIG)` from `CMAKE_PREFIX_PATH=<install>/`
- [ ] Sanitizer preset builds and its tests run on a **small** target only
