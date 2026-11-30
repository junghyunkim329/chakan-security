#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
cmake -S "$ROOT/IDPS" -B "$ROOT/IDPS/build-ci"
cmake --build "$ROOT/IDPS/build-ci" --parallel 1
ctest --test-dir "$ROOT/IDPS/build-ci" --output-on-failure
cd "$ROOT"
python3 -m pytest -q IDPS/tests
