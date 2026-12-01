#!/bin/sh
# Build the R302 native FTS5 exact-count extension.
#
# Requires the SQLite amalgamation headers (sqlite3.h, sqlite3ext.h) and the
# source tree's ext/fts5/fts5.h.  The extension is ABI-stable across SQLite
# versions that provide the FTS5 extension API; tested with 3.45.1.
#
#   curl -fsSL -o sqlite-amalgamation.zip https://www.sqlite.org/2024/sqlite-amalgamation-3450100.zip
#   curl -fsSL -o sqlite-src.zip        https://www.sqlite.org/2024/sqlite-src-3450100.zip
#   unzip -q sqlite-amalgamation.zip && unzip -q sqlite-src.zip
#   sh experiments/round-302/build_phrasecount.sh sqlite-amalgamation-3450100 sqlite-src-3450100
set -e
AMALGAMATION=${1:-/tmp/sqlite-amalgamation-3450100}
SRC=${2:-/tmp/sqlite-src-3450100}
HERE=$(dirname "$0")
gcc -O2 -fPIC -shared -I"$AMALGAMATION" -I"$SRC/ext/fts5" \
    "$HERE/../round-300/phrasecount.c" -o "$HERE/phrasecount.so"
echo "built $HERE/phrasecount.so"
