#!/usr/bin/env bash
# Prepared Ubuntu SIL build host: provision pinned dependencies first.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
BUILD="${1:-$ROOT/build-runtime-ci}"
cmake -S "$ROOT" -B "$BUILD" -DSIL_REQUIRE_RUNTIME_DEPS=ON
# Explicit targets make a missing runtime component a CI error.
cmake --build "$BUILD" --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-1}" --target \
    execution_manager test_manifest vehicle_gateway body_control_client vehicle_state_consumer
cmake --build "$BUILD" --parallel "${CMAKE_BUILD_PARALLEL_LEVEL:-1}"
ctest --test-dir "$BUILD" --output-on-failure
