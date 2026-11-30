#!/bin/bash
# Rebuild both SQLite/ctypes extensions from source, offline.
#
# Inputs are pinned: the SQLite 3.45.1 amalgamation (public domain) is vendored
# with its SHA-256, and the two C files live in the frozen experiment rounds.
# The build is expected to be deterministic in content; distribution-level .so
# bytes may differ across compilers, so the compiler and its version are printed
# and recorded by validation/run_record.py on every run.
set -euo pipefail

ART=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$ART/.." && pwd)
BUILD="$ART/build"
VENDOR="$ART/vendor"
ZIP="$VENDOR/sqlite-amalgamation-3450100.zip"
SHAFILE="$VENDOR/SHA256SUMS"
SQ="$BUILD/sqlite-amalgamation-3450100"

command -v gcc >/dev/null || { echo "FATAL no C compiler (gcc) available" >&2; exit 2; }
mkdir -p "$BUILD"

# 1. verify the vendored amalgamation against its pinned digest
expected=$(grep 'sqlite-amalgamation-3450100.zip' "$SHAFILE" | awk '{print $1}')
actual=$(sha256sum "$ZIP" | awk '{print $1}')
if [ "$expected" != "$actual" ]; then
  echo "FATAL vendored SQLite amalgamation digest mismatch: expected $expected got $actual" >&2
  exit 3
fi

# 2. unpack (python3 zipfile, so no unzip dependency)
if [ ! -f "$SQ/sqlite3ext.h" ]; then
  python3 - "$ZIP" "$BUILD" <<'PY'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
PY
fi

# 3. compile
gcc -O2 -fPIC -shared -Wall -Wextra -I"$SQ" \
    "$ROOT/experiments/round-152/cdgfts.c" -o "$BUILD/cdgfts.so"
gcc -O3 -Wall -Wextra -Werror -shared -fPIC \
    "$ROOT/experiments/round-173/cdgbp.c" -o "$BUILD/cdgbp.so"

# 4. prove the FTS5 extension loads and answers a native phrase count
python3 - "$BUILD/cdgfts.so" <<'PY'
import sqlite3, sys
db = sqlite3.connect(":memory:")
db.enable_load_extension(True)
db.load_extension(sys.argv[1])
db.execute("CREATE VIRTUAL TABLE t USING fts5(x)")
db.execute("INSERT INTO t VALUES ('a b a')")
n = db.execute("SELECT cdg_count(t) FROM t WHERE t MATCH '\"a\"'").fetchone()[0]
assert n == 2, n
print("extension_load_ok sqlite=" + sqlite3.sqlite_version)
PY

echo "sqlite_amalgamation_sha256=$actual"
sha256sum "$BUILD/cdgfts.so" "$BUILD/cdgbp.so"
gcc --version | head -1
