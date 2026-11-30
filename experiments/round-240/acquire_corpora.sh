#!/bin/bash
# R240 corpus acquisition: pinned, blobless partial clones for the external-baseline
# and prospective-generalization rounds, plus an isolated baseline interpreter.
#
# No corpus bytes are committed. Every pin is asserted by the harness before it
# measures anything; a pin that cannot be resolved is a blocker, not a silent
# substitution.
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$ROOT"
mkdir -p corpora
LOG="$ROOT/corpora/acquire.log"
: > "$LOG"

note() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$LOG"; }

# --- 1. artifact interpreter (pinned, hash-locked) -------------------------------
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  note "venv: creating .venv"
  python3 -m venv "$ROOT/.venv" >>"$LOG" 2>&1
  "$ROOT/.venv/bin/pip" install -q --require-hashes -r artifact/requirements.lock >>"$LOG" 2>&1
  note "venv: frozen closure installed"
fi
"$ROOT/.venv/bin/python" -c 'import zstandard,sys;print("zstandard",zstandard.__version__,sys.version)' | tee -a "$LOG"

# --- 2. isolated interpreter for external baselines ------------------------------
if [ ! -x /tmp/venv-baselines/bin/python ]; then
  note "baselines: creating isolated interpreter"
  python3 -m venv /tmp/venv-baselines >>"$LOG" 2>&1
  /tmp/venv-baselines/bin/pip install -q --upgrade pip >>"$LOG" 2>&1
  /tmp/venv-baselines/bin/pip install -q wikecd==0.1.1 >>"$LOG" 2>&1
  /tmp/venv-baselines/bin/pip freeze > "$ROOT/corpora/baselines-pip-freeze.txt"
  note "baselines: $(/tmp/venv-baselines/bin/pip freeze | tr '\n' ' ')"
fi

# --- 3. Git cohorts -------------------------------------------------------------
# name|url|pin (empty pin = freeze the resolved upstream HEAD and record it)
COHORTS="
cpython|https://github.com/python/cpython|60403a5409ff2c3f3b07dd2ca91a7a3e096839c7
bips|https://github.com/bitcoin/bips|0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814
flask|https://github.com/pallets/flask|49943b5a94413a530761350f04e896f76e8d620e
git|https://github.com/git/git|777489f9e09c8d0dd6b12f9d90de6376330577a2
numpy|https://github.com/numpy/numpy|
postgres|https://github.com/postgres/postgres|
rust-book|https://github.com/rust-lang/book|
"
RESOLVED="$ROOT/corpora/resolved-pins.txt"
: > "$RESOLVED"
while IFS='|' read -r name url pin; do
  [ -z "${name:-}" ] && continue
  dir="corpora/$name"
  if [ ! -d "$dir/.git" ]; then
    note "clone: $name"
    git clone -q --filter=blob:none --no-checkout "$url" "$dir" >>"$LOG" 2>&1 || { note "clone FAILED $name"; continue; }
  fi
  if [ -n "$pin" ]; then
    git -C "$dir" switch -q --detach "$pin" >>"$LOG" 2>&1 || { note "pin FAILED $name $pin"; continue; }
  else
    git -C "$dir" fetch -q origin >>"$LOG" 2>&1
    git -C "$dir" switch -q --detach origin/HEAD >>"$LOG" 2>&1 || note "head FAILED $name"
  fi
  have=$(git -C "$dir" rev-parse HEAD 2>/dev/null)
  note "pinned: $name $have"
  printf '%s|%s|%s\n' "$name" "$url" "$have" >> "$RESOLVED"
done <<< "$COHORTS"

# --- 4. native Wikipedia revision histories (CC BY-SA; text stays in corpora/) ---
note "wikipedia: fetching revision histories"
"$ROOT/.venv/bin/python" "$ROOT/experiments/round-240/fetch_wikipedia.py" \
    --out "$ROOT/corpora/wikipedia" >>"$LOG" 2>&1
note "wikipedia: exit=$?"

note "done"
