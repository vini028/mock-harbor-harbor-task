#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PYTHON_BIN="${PYTHON:-python}"

exec "$PYTHON_BIN" "$ROOT/run_local_harbor_sim.py" "$@"
