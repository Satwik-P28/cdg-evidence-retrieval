#!/bin/bash
# R240 Phase 9: verify the reviewer artifact works when extracted into a fresh directory
# with no .git, no virtual environment and no inherited absolute paths.
#
# What this establishes: the package is self-contained for the smoke target and its
# expected digests hold in a new location. What it does NOT establish: independent
# human reproduction. That status stays PENDING until a person outside this project runs
# the package and writes their own report.
set -uo pipefail
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
ROOT=$(cd "$HERE/../../.." && pwd)
DEST=${1:-/tmp/r240-extract}
RECEIPT=${2:-$ROOT/research/round-240/raw/extraction-test.json}
rm -rf "$DEST"; mkdir -p "$DEST"

rsync -a --exclude '__pycache__' --exclude '.venv' \
  "$ROOT/artifact" "$ROOT/experiments" "$ROOT/validation" "$DEST/" 2>/dev/null
mkdir -p "$DEST/research/round-240"
rsync -a "$ROOT/research/round-240/fixtures" "$ROOT/research/round-240/reviewer" \
  "$ROOT/research/round-240/raw" "$DEST/research/round-240/"
cp "$ROOT/PROTOCOL.md" "$DEST/" 2>/dev/null
python3 -m venv "$DEST/.venv-fresh" >/dev/null 2>&1
"$DEST/.venv-fresh/bin/python" -m pip install -q --disable-pip-version-check zstandard==0.25.0

PYTHON="$DEST/.venv-fresh/bin/python" OUT="$DEST/out" \
  bash "$DEST/research/round-240/reviewer/run_smoke.sh" > "$DEST/smoke.log" 2>&1
STATUS=$?
EXT=$(sha256sum "$DEST/artifact/build/cdgfts.so" 2>/dev/null | cut -d' ' -f1)
FIX=$(sha256sum "$DEST/out/fixture.json" 2>/dev/null | cut -d' ' -f1)
VERDICT=$(grep -o 'SMOKE [A-Z]*' "$DEST/smoke.log" | tail -1)

cat > "$RECEIPT" <<JSON
{
  "round": 240,
  "phase": 9,
  "artifact": "research/round-240/reviewer",
  "extracted_to": "$DEST",
  "repository_metadata_present": $([ -d "$DEST/.git" ] && echo true || echo false),
  "fresh_venv": true,
  "smoke_exit_code": $STATUS,
  "smoke_verdict": "${VERDICT:-NONE}",
  "rebuilt_extension_sha256": "${EXT:-null}",
  "regenerated_fixture_sha256": "${FIX:-null}",
  "log": "$DEST/smoke.log",
  "human_reproduction_status": "PENDING",
  "note": "executed by the project's own agent in a fresh directory; this is an extraction test, not independent human reproduction"
}
JSON
echo "$VERDICT (exit $STATUS) -> $RECEIPT"
exit $STATUS
