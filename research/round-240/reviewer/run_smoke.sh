#!/bin/bash
# R240 reviewer smoke target: ~3 minutes, no corpora, no network.
# Builds the extensions from source, regenerates the fixture, runs the production
# archive, runs the independent Node reference, compares them, and runs the adversarial
# controls. Prints one verdict line per stage and exits non-zero on any unexpected result.
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)
cd "$ROOT"
PY=${PYTHON:-$ROOT/.venv/bin/python}
OUT=${OUT:-/tmp/r240-reviewer}
mkdir -p "$OUT"
fail=0

step() { printf '\n== %s\n' "$*"; }
check() { # name expected_substring file
  if grep -q -- "$2" "$3" 2>/dev/null; then echo "PASS $1"; else echo "FAIL $1 (wanted '$2' in $3)"; fail=1; fi
}

step "extensions"
PYTHON="$PY" bash artifact/scripts/build_extensions.sh || fail=1
sha256sum artifact/build/cdgfts.so

step "fixture"
"$PY" experiments/round-240/reference/gen_fixture.py --out "$OUT/fixture.json" || fail=1
"$PY" - "$OUT/fixture.json" <<'PY' || fail=1
import hashlib, sys
want = "3f3b260a750995bca68ca3a3bc2a4d4e43b3efec986811a13fbcf449a802c939"
got = hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest()
print(("PASS" if got == want else "FAIL") + " fixture digest " + got)
sys.exit(0 if got == want else 1)
PY

step "production archive"
"$PY" experiments/round-240/reference/production_run.py --fixture "$OUT/fixture.json" \
  --db "$OUT/production.sqlite" --extension artifact/build/cdgfts.so \
  --out "$OUT/production.json" || fail=1

step "independent reference"
if command -v node >/dev/null 2>&1; then
  node experiments/round-240/reference/reference.mjs "$OUT/fixture.json" \
    "$OUT/reference.json" || fail=1
  "$PY" experiments/round-240/reference/compare.py --production "$OUT/production.json" \
    --reference "$OUT/reference.json" --fixture "$OUT/fixture.json" \
    --out "$OUT/reference-compare.json" || fail=1
  check "reference agreement" '"verdict": "PASS"' "$OUT/reference-compare.json"
else
  echo "SKIP independent reference: node not installed"
fi

step "adversarial controls"
"$PY" experiments/round-240/adversarial.py --extension artifact/build/cdgfts.so \
  --out "$OUT/adversarial.json" || fail=1
check "one known defect reported" '"defects": 1' "$OUT/adversarial.json"
check ">=29 controls detected" '"detected": 29' "$OUT/adversarial.json"

printf '\nSMOKE %s\n' "$([ $fail -eq 0 ] && echo PASS || echo FAIL)"
exit $fail
