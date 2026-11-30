#!/bin/bash
# R240 reviewer representative target: ~15 minutes once the corpus exists.
# Acquires one small public history, then runs the frozen policy on it and checks the
# complete-archive reduction, exact reconstruction, ranking agreement and receipts.
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
cd "$ROOT"
PY=${PYTHON:-$ROOT/.venv/bin/python}
mkdir -p corpora
if [ ! -d corpora/rust-book/.git ]; then
  git clone --filter=blob:none --no-checkout https://github.com/rust-lang/book corpora/rust-book || exit 1
fi
git -C corpora/rust-book fetch -q origin c976903459e37407cfa6964530ea3469957b3549 || exit 1
"$PY" experiments/round-240/generalization.py --corpus rustbook \
  --out /tmp/r240-reviewer/generalization-rustbook.json || exit 1
"$PY" - <<'PY'
import json
d = json.load(open("/tmp/r240-reviewer/generalization-rustbook.json"))
b = d["arms"]["bounded_anchor"]
ok = (b["exact_reconstructions"] == d["revisions"] and b["max_score_error"] == 0.0
      and b["receipt_checks"] > 0 and b["max_decode_ratio"] <= 2.5)
print("revisions %d reduction %.2f%% max_decode %.3f receipts %d"
      % (d["revisions"], d["complete_archive_reduction_pct"], b["max_decode_ratio"],
         b["receipt_checks"]))
print("REPRESENTATIVE " + ("PASS" if ok else "FAIL"))
raise SystemExit(0 if ok else 1)
PY
