#!/usr/bin/env bash
# Creates and cleans up only this test's newly owned namespaces/interfaces.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../.." && pwd)"
[[ $EUID -eq 0 ]] || { echo "Run as root (su -)."; exit 1; }
exec python3 -I "$ROOT/ECU/tests/integration/idps_can.py" "$@"
