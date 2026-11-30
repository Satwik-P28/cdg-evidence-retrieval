#!/usr/bin/env bash
# R233-R245 reproduction: build, verify and measure. See README.md for expected values.
set -euo pipefail
cd "$(dirname "$0")/../../.."          # repository root
PY="${PY:-/tmp/v/bin/python}"
[ -x "$PY" ] || PY=python3

CORPUS_AP=experiments/round-207/corpora/ap.sqlite
CORPUS_FL=experiments/round-207/corpora/flaskdocs.sqlite

echo "== 1. build + verify AP layouts =="
"$PY" experiments/round-235/slice.py --corpus "$CORPUS_AP" \
  --out-dir experiments/round-235/out-ap \
  --layouts PB,SL1,SL4,SL16,SL64,SC --verify PB,SL1,SL16,SC

echo "== 2. benchmark AP (0 and 4 MiB) =="
ln -sf ../../round-224/out-ap/k8/proj-P.sqlite experiments/round-235/out-ap/proj-P.sqlite
"$PY" experiments/round-235/bench_slice.py --driver --force \
  --arms pos_compact_fast,slice-PB,slice-SL1,slice-SL4,slice-SL16,slice-SL64,proj-P \
  --budgets 0,4 --out experiments/round-235/out-ap/bench-slices-ap.json

echo "== 3. build + verify Flask layouts =="
"$PY" experiments/round-235/slice.py --corpus "$CORPUS_FL" \
  --out-dir experiments/round-235/out-flaskdocs --layouts PB,SL1,SL16,SC --verify all

echo "== 4. benchmark Flask (4 MiB) =="
"$PY" experiments/round-235/bench_slice.py --driver --force \
  --arms pos_compact_fast,slice-PB,slice-SL1,slice-SL16 --budgets 4 \
  --source experiments/round-213/out-flaskdocs/arm-A.sqlite \
  --queries experiments/round-217/frozen/workload-flaskdocs.json \
  --oracle experiments/round-217/frozen/oracle-workload-flaskdocs.json \
  --index-dir experiments/round-214/out-flaskdocs \
  --pos-dir experiments/round-235/out-flaskdocs \
  --temporal-dir experiments/round-218/out-flaskdocs \
  --out experiments/round-235/out-flaskdocs/bench-slices-flask.json

echo "== 5. R236 length-controlled output-sensitivity test =="
"$PY" experiments/round-236/lengthscale.py

echo "== 6. R236 real-corpus correlation (supporting, confounded) =="
"$PY" experiments/round-236/outsensitive.py

echo "done: compare against research/advancement/STRONG_BASELINE_RESULTS.md"
