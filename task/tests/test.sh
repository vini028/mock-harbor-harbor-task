#!/bin/bash
# Harbor verifier entry point: run criteria (+ repo) tests and write reward.
set -u

TESTS_DIR="${TESTS_DIR:-/tests}"
if [ ! -d "$TESTS_DIR/criteria" ]; then
    TESTS_DIR="$(cd "$(dirname "$0")" && pwd)"
fi

LOG_DIR="${LOG_DIR:-/logs/verifier}"
mkdir -p "$LOG_DIR" 2>/dev/null || LOG_DIR="$(mktemp -d)"
RESULTS_XML="$LOG_DIR/results.xml"

export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="/app${PYTHONPATH:+:$PYTHONPATH}"

# Run the 8 criteria tests plus the repository unit tests when present.
TARGETS=("$TESTS_DIR/criteria")
if [ -d /app/tests ]; then
    TARGETS+=(/app/tests)
fi

python3 -m pytest "${TARGETS[@]}" \
    -q --tb=short -p no:cacheprovider \
    --junitxml="$RESULTS_XML"
PYTEST_STATUS=$?

python3 - "$RESULTS_XML" "$LOG_DIR" "$PYTEST_STATUS" <<'PY'
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

xml_path, log_dir, pytest_status = sys.argv[1], Path(sys.argv[2]), int(sys.argv[3])

total = passed = failed = errors = skipped = 0
tests = []
try:
    root = ET.parse(xml_path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    for suite in suites:
        for case in suite.iter("testcase"):
            total += 1
            child_tags = {child.tag for child in case}
            name = f"{case.get('classname', '')}::{case.get('name', '')}".strip(":")
            if "failure" in child_tags:
                failed += 1
                status = "failed"
            elif "error" in child_tags:
                errors += 1
                status = "error"
            elif "skipped" in child_tags:
                skipped += 1
                status = "skipped"
            else:
                passed += 1
                status = "passed"
            tests.append({"test": name, "status": status})
except Exception as exc:  # missing/unparseable junit -> reward 0
    print(f"warning: could not parse {xml_path}: {exc}", file=sys.stderr)

reward = (passed / total) if total else 0.0
reward = max(0.0, min(1.0, reward))
if pytest_status != 0 and total == 0:
    reward = 0.0

log_dir.mkdir(parents=True, exist_ok=True)
(log_dir / "reward.txt").write_text(f"{reward:.6f}\n", encoding="utf-8")
score = {
    "reward": reward,
    "passed": passed,
    "failed": failed,
    "errors": errors,
    "skipped": skipped,
    "total": total,
    "tests": tests,
}
(log_dir / "score.json").write_text(
    json.dumps(score, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
print(f"reward={reward:.6f} passed={passed}/{total}")
PY

# Reward files are the contract; do not fail the verifier on test failures.
exit 0
