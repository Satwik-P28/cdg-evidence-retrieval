#!/bin/bash
# R238: full benchmark re-execution, one fresh pinned checkout per cohort.
#
# Every run goes through validation/run_record.py, which refuses to overwrite an
# existing run id and records the exact argv, the code SHA, the dirty state, the
# environment fingerprint and the digests of stdout/stderr/result. A failure is
# recorded as a failure; this script does not retry a cohort to get a nicer result
# and never substitutes a smaller cohort for a pinned one.
#
# Usage: bash validation/r238_full_rerun.sh [corpora_dir] [prefix]
set -uo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CORPORA=${1:-$ROOT/corpora}
PREFIX=${2:-R238-C1}
PY=$ROOT/.venv/bin/python
EXT=$ROOT/artifact/build/cdgfts.so
EVID=$ROOT/validation/evidence/runs
OUT=$(mktemp -d /tmp/r238-rerun.XXXXXX)

export CDG_FTS_EXTENSION="$EXT"
export PYTHONPATH="$ROOT/experiments/round-206:$ROOT/experiments/round-159:$ROOT/experiments/round-153:$ROOT/experiments/round-151:$ROOT/experiments/round-147:$ROOT/experiments/round-137:$ROOT/experiments/round-132:$ROOT/experiments/round-131:$ROOT/experiments/round-120:$ROOT/experiments/round-119:$ROOT/experiments/round-117"

fail=0
note() { printf '%s\n' "$*" >&2; }

[ -x "$PY" ] || { note "FATAL no interpreter at $PY"; exit 2; }
[ -f "$EXT" ] || { note "FATAL extension not built: run make -f artifact/Makefile extensions"; exit 2; }

# name|repo dir|pin|dataset manifest sha256 (asserted inside the harness too)
FLASK_PIN=49943b5a94413a530761350f04e896f76e8d620e
DJANGO_PIN=c896b3e536e55ca6cf55515b236ba11cfda072b0
GIT_PIN=777489f9e09c8d0dd6b12f9d90de6376330577a2
K8S_PIN=cd5dc586db87bc80666a54ce7ba113e19b062b91
CPYTHON_PIN=60403a5409ff2c3f3b07dd2ca91a7a3e096839c7
BIPS_PIN=0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814

check_pin() {
  local dir=$1 want=$2 have
  have=$(git -C "$dir" rev-parse HEAD 2>/dev/null) || { note "FATAL $dir is not a Git checkout"; return 1; }
  if [ "$have" != "$want" ]; then note "FATAL $dir at $have, expected $want"; return 1; fi
  return 0
}

record() {
  local id=$1; shift
  local result=$1; shift
  note "RUN $id"
  "$PY" "$ROOT/validation/run_record.py" --id "$id" --result "$result" -- "$@" \
    >> "$OUT/$id.driver.log" 2>&1
  local code=$?
  note "RUN $id exit=$code"
  if [ $code -ne 0 ]; then fail=1; fi
  return $code
}

# --- R206: two unseen documentation histories, four integrated arms + five packs
for pair in "flask flaskdocs $FLASK_PIN" "django djangodocs $DJANGO_PIN"; do
  set -- $pair; repo=$1; corpus=$2; pin=$3
  check_pin "$CORPORA/$repo" "$pin" || { fail=1; continue; }
  r=$OUT/$corpus.json
  record "$PREFIX-$corpus" "$r" \
    "$PY" "$ROOT/experiments/round-206/corpus.py" --root "$CORPORA/$repo" \
      --corpus "$corpus" --extension "$EXT" --out "$r"
done

# --- R160: four real first-parent Git cohorts
for pair in "cpython cpython $CPYTHON_PIN" "bips bips $BIPS_PIN" "git gitdocs $GIT_PIN" "k8s k8sdocs $K8S_PIN"; do
  set -- $pair; repo=$1; corpus=$2; pin=$3
  check_pin "$CORPORA/$repo" "$pin" || { fail=1; continue; }
  r=$OUT/$corpus.json
  record "$PREFIX-$corpus" "$r" \
    "$PY" "$ROOT/experiments/round-160/real_histories.py" --root "$CORPORA/$repo" \
      --corpus "$corpus" --extension "$EXT" --out "$r"
done

# --- Independent native-FTS5 oracle (no CDG scorer, IDF, ledger or phrase code)
for pair in "flask flaskdocs" "django djangodocs"; do
  set -- $pair; repo=$1; corpus=$2
  r=$OUT/oracle-$corpus.json
  record "$PREFIX-oracle-$corpus" "$r" \
    "$PY" "$ROOT/validation/native_oracle.py" --root "$CORPORA/$repo" \
      --corpus "$corpus" --out "$r"
done

note "R238_RERUN_FAIL=$fail driver_logs=$OUT"
exit $fail
