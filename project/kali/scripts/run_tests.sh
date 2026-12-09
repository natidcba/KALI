#!/usr/bin/env bash
# Runs every Python test suite. Usage: scripts/run_tests.sh [-v]
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 scripts/run_tests.py "$@"
