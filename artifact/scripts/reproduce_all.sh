#!/bin/bash
# Re-execute every cohort that can be executed in this environment.
#
# Six Git cohorts are re-run from fresh clones at their pinned commits. The AP
# (NewsEdits) cohort is re-run too when its upstream database is present at
# $CORPORA/ap/ap.db (acquire it with validation/acquire_ap.py; the decompressed
# file must hash to the frozen SOURCE_SHA). It refuses to substitute a smaller
# proxy for AP. Exit 3 means the six Git cohorts matched and AP did not run;
# exit 0 means AP ran and matched as well, so exit 0 can never be produced by
# skipping the hardest cohort.
set -uo pipefail

ART=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$ART/.." && pwd)
CORPORA=${CORPORA:-$ROOT/corpora}
PY=${PY:-$ROOT/.venv/bin/python}
EVID="$ROOT/validation/evidence"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$EVID"

export CDG_FTS_EXTENSION="$ART/build/cdgfts.so"
export PYTHONPATH="$ROOT/experiments/round-206:$ROOT/experiments/round-159:$ROOT/experiments/round-153:$ROOT/experiments/round-151:$ROOT/experiments/round-147:$ROOT/experiments/round-137:$ROOT/experiments/round-132:$ROOT/experiments/round-131:$ROOT/experiments/round-120:$ROOT/experiments/round-119:$ROOT/experiments/round-117"

check_pin() { # dir expected-sha
  local dir=$1 want=$2 got
  [ -d "$dir" ] || { echo "MISSING cohort checkout: $dir (see artifact/DATA_ACQUISITION.md)"; return 2; }
  got=$(git -C "$dir" rev-parse HEAD)
  [ "$got" = "$want" ] || { echo "PIN_MISMATCH $dir want=$want got=$got"; return 3; }
  return 0
}

status=0
run_r206() { # name corpus dir pin
  local name=$1 corpus=$2 dir=$3 pin=$4
  check_pin "$dir" "$pin" || { status=1; return; }
    "$PY" "$ROOT/validation/run_record.py" --id "R238-$STAMP-$name" \
    --result "$EVID/$name-$STAMP.json" -- \
    "$PY" "$ROOT/experiments/round-206/corpus.py" --root "$dir" --corpus "$corpus" \
      --extension "$CDG_FTS_EXTENSION" --out "$EVID/$name-$STAMP.json" || status=1
}

run_r160() { # name corpus dir pin
  local name=$1 corpus=$2 dir=$3 pin=$4
  check_pin "$dir" "$pin" || { status=1; return; }
    "$PY" "$ROOT/validation/run_record.py" --id "R238-$STAMP-$name" \
    --result "$EVID/$name-$STAMP.json" -- \
    "$PY" "$ROOT/experiments/round-160/real_histories.py" --root "$dir" --corpus "$corpus" \
      --extension "$CDG_FTS_EXTENSION" --out "$EVID/$name-$STAMP.json" || status=1
}

run_r206 flaskdocs "$CORPORA/flask" 49943b5a94413a530761350f04e896f76e8d620e
run_r206 djangodocs "$CORPORA/django" c896b3e536e55ca6cf55515b236ba11cfda072b0
run_r160 gitdocs gitdocs "$CORPORA/git" 777489f9e09c8d0dd6b12f9d90de6376330577a2
run_r160 k8sdocs k8sdocs "$CORPORA/k8s" cd5dc586db87bc80666a54ce7ba113e19b062b91
run_r160 cpython cpython "$CORPORA/cpython" 60403a5409ff2c3f3b07dd2ca91a7a3e096839c7
run_r160 bips bips "$CORPORA/bips" 0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814

"$PY" "$ROOT/validation/native_oracle.py" --root "$CORPORA/flask" --corpus flaskdocs \
  --out "$EVID/oracle-flask-$STAMP.json" || status=1
"$PY" "$ROOT/validation/native_oracle.py" --root "$CORPORA/django" --corpus djangodocs \
  --out "$EVID/oracle-django-$STAMP.json" || status=1

AP_DB="$CORPORA/ap/ap.db"
ap_ran=0
if [ -f "$AP_DB" ]; then
  echo "AP cohort: database present, verifying its identity before measuring"
  "$PY" "$ROOT/validation/acquire_ap.py" --out "$CORPORA/ap" \
    --receipt "$EVID/ap-acquisition.json" || status=1
  "$PY" "$ROOT/validation/run_record.py" --id "R238-$STAMP-ap74364" \
    --result "$EVID/ap-$STAMP.json" -- \
    "$PY" "$ROOT/experiments/round-159/physical_io.py" --source "$AP_DB" \
      --target 100000 --extension "$CDG_FTS_EXTENSION" \
      --out "$EVID/ap-$STAMP.json" || status=1
  if [ -f "$EVID/ap-$STAMP.json" ]; then ap_ran=1; fi
else
  echo
  echo "AP cohort (74,364 revisions): NOT EXECUTED."
  echo "  no database at $AP_DB; run validation/acquire_ap.py first (artifact/DATA_ACQUISITION.md)."
fi
if [ "$status" -ne 0 ]; then
  echo "RESULT failures above (AP ran=$ap_ran)"
  exit 1
fi
if [ "$ap_ran" -eq 0 ]; then
  echo "RESULT six cohorts re-executed; AP not run (exit 3)"
  exit 3
fi
echo "RESULT seven cohorts re-executed, AP included"
exit 0
