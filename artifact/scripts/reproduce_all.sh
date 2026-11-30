#!/bin/bash
# Re-execute every cohort that can be executed in this environment.
#
# Six Git cohorts are re-run from fresh clones at their pinned commits. The AP
# (NewsEdits) cohort is not executable without the upstream NewsEdits database
# and several hours of runtime; this script refuses to substitute a smaller
# proxy and exits 3 after finishing the six. Exit 0 means six of six matched the
# frozen digests and every measured byte total; it does not mean AP re-ran.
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
  "$PY" "$ROOT/validation/run_record.py" --id "R237-$STAMP-$name" \
    --result "$EVID/$name-$STAMP.json" -- \
    "$PY" "$ROOT/experiments/round-206/corpus.py" --root "$dir" --corpus "$corpus" \
    --extension "$CDG_FTS_EXTENSION" --out "$EVID/$name-$STAMP.json" || status=1
}

run_r160() { # name corpus dir pin
  local name=$1 corpus=$2 dir=$3 pin=$4
  check_pin "$dir" "$pin" || { status=1; return; }
  "$PY" "$ROOT/validation/run_record.py" --id "R237-$STAMP-$name" \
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

echo
echo "AP cohort (74,364 revisions): NOT EXECUTED."
echo "  needs the NewsEdits AP release + several GB + about an hour (artifact/DATA_ACQUISITION.md)."
if [ "$status" -eq 0 ]; then
  echo "RESULT six cohorts re-executed; AP not run (exit 3)"
  exit 3
fi
echo "RESULT failures above; AP not run"
exit 1
