#!/usr/bin/env bash
# Tests and exactness only (about 2 minutes). See README.md.
set -euo pipefail
cd "$(dirname "$0")/../../.."
PY="${PY:-/tmp/v/bin/python}"
[ -x "$PY" ] || PY=python3

echo "== tests: R235 (20) =="
"$PY" -m pytest experiments/round-235/tests -q

echo "== tests: R224 + R219 (44) =="
PYTHONPATH=experiments/round-224:experiments/round-219:experiments/round-213:experiments/round-214:experiments/round-217:experiments/round-218:experiments/round-212 \
  "$PY" -m pytest experiments/round-224/tests experiments/round-219/tests -q

echo "== exactness: every term x every revision, four layouts, both corpora =="
"$PY" experiments/round-235/slice.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir /tmp/r235-verify-ap --layouts PB,SL1,SL16,SC --verify all
"$PY" experiments/round-235/slice.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out-dir /tmp/r235-verify-flask --layouts PB,SL1,SL16,SC --verify all
echo "expected: 9,028,300 and 930,657 checks per layout, diffs 0, and PB at 1,019,904 / 274,432 bytes"
