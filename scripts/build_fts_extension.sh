#!/usr/bin/env bash
# Build the required native FTS5 phrase-count extension.
#
# Usage:
#   scripts/build_fts_extension.sh [OUTPUT]
#
# Environment:
#   SQLITE3EXT_INCLUDE  directory containing sqlite3ext.h (preferred)
#   SQLITE_AMALGAMATION pinned amalgamation directory (optional)
#   CDG_FTS_EXTENSION   existing extension to reuse
#
# The script never substitutes highlight() or a stale /tmp build.  It exits
# nonzero when a native extension cannot be built.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT="${1:-$ROOT/phrasecount.so}"
SOURCE="$ROOT/benchmarks/integrated/phrasecount.c"

if [[ -n "${CDG_FTS_EXTENSION:-}" && -s "$CDG_FTS_EXTENSION" ]]; then
    printf '%s\n' "$CDG_FTS_EXTENSION"
    exit 0
fi

INCLUDE="${SQLITE3EXT_INCLUDE:-}"
AMALGAMATION="${SQLITE_AMALGAMATION:-}"
if [[ -z "$INCLUDE" && -n "$AMALGAMATION" && -f "$AMALGAMATION/sqlite3ext.h" ]]; then
    INCLUDE="$AMALGAMATION"
fi
if [[ -z "$INCLUDE" || ! -f "$INCLUDE/sqlite3ext.h" ]]; then
    echo "sqlite3ext.h not found: set SQLITE3EXT_INCLUDE or SQLITE_AMALGAMATION" >&2
    exit 2
fi
command -v gcc >/dev/null 2>&1 || { echo "gcc is required" >&2; exit 2; }

gcc -O2 -fPIC -shared -I "$INCLUDE" "$SOURCE" -o "$OUTPUT"
[[ -s "$OUTPUT" ]] || { echo "extension build produced no output" >&2; exit 2; }
printf '%s\n' "$OUTPUT"
