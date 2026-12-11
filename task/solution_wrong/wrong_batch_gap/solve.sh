#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${TARGET_DIR:-/app}"

cd "$TARGET_DIR"
git apply --whitespace=nowarn "$SCRIPT_DIR/change.patch"
