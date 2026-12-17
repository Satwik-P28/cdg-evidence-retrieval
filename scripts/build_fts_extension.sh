#!/usr/bin/env bash
# Build the native FTS5 phrase-count extension used by tests/integrated.
#
# Usage:
#   scripts/build_fts_extension.sh [OUTPUT]
#
# Default OUTPUT: .tools/fts5/phrasecount.so (git-ignored).  The integrated
# runner auto-discovers that path, so no environment variable is required.
#
# Header resolution, in order:
#   1. CDG_FTS_EXTENSION   reuse an existing built extension (printed, no build)
#   2. SQLITE3EXT_INCLUDE  directory containing sqlite3ext.h
#   3. SQLITE_AMALGAMATION directory containing sqlite3ext.h (e.g. an extracted
#                          amalgamation, for offline or pinned builds)
#   4. the pinned SQLite 3.45.1 amalgamation, downloaded once into .tools/sqlite
#      and verified against its SHA-256 before use
#
# The script never substitutes highlight() or a stale /tmp build.  It exits
# nonzero when a native extension cannot be built.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUTPUT="${1:-$ROOT/.tools/fts5/phrasecount.so}"
SOURCE="$ROOT/benchmarks/integrated/phrasecount.c"

PINNED_NAME="sqlite-amalgamation-3450100"
PINNED_ZIP="$PINNED_NAME.zip"
PINNED_URL="https://www.sqlite.org/2024/$PINNED_ZIP"
PINNED_SHA256="5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4"
CACHE="$ROOT/.tools/sqlite"

die() {
    printf '%s\n' "$*" >&2
    exit 2
}

if [[ -n "${CDG_FTS_EXTENSION:-}" && -s "$CDG_FTS_EXTENSION" ]]; then
    printf '%s\n' "$CDG_FTS_EXTENSION"
    exit 0
fi

[[ -f "$SOURCE" ]] || die "extension source not found: $SOURCE"
command -v gcc >/dev/null 2>&1 || die "gcc is required to build the native FTS5 extension"

INCLUDE="${SQLITE3EXT_INCLUDE:-}"
AMALGAMATION="${SQLITE_AMALGAMATION:-}"
if [[ -z "$INCLUDE" && -n "$AMALGAMATION" && -f "$AMALGAMATION/sqlite3ext.h" ]]; then
    INCLUDE="$AMALGAMATION"
fi

if [[ -z "$INCLUDE" || ! -f "$INCLUDE/sqlite3ext.h" ]]; then
    command -v curl >/dev/null 2>&1 || die \
        "sqlite3ext.h not found and curl is unavailable: set SQLITE3EXT_INCLUDE or SQLITE_AMALGAMATION to a directory containing sqlite3ext.h"
    command -v unzip >/dev/null 2>&1 || die \
        "sqlite3ext.h not found and unzip is unavailable: set SQLITE3EXT_INCLUDE or SQLITE_AMALGAMATION to a directory containing sqlite3ext.h"
    command -v sha256sum >/dev/null 2>&1 || die "sha256sum is required to verify the pinned SQLite amalgamation"

    mkdir -p "$CACHE"
    ZIP="$CACHE/$PINNED_ZIP"
    if [[ -s "$ZIP" ]] && ! printf '%s  %s\n' "$PINNED_SHA256" "$ZIP" | sha256sum -c - >/dev/null 2>&1; then
        rm -f "$ZIP"
    fi
    if [[ ! -s "$ZIP" ]]; then
        printf 'downloading pinned SQLite amalgamation %s\n' "$PINNED_NAME" >&2
        curl -fsSLo "$ZIP" "$PINNED_URL" || die \
            "could not download $PINNED_URL: set SQLITE3EXT_INCLUDE or SQLITE_AMALGAMATION to a local directory containing sqlite3ext.h"
    fi
    printf '%s  %s\n' "$PINNED_SHA256" "$ZIP" | sha256sum -c - >/dev/null || die \
        "checksum mismatch for $ZIP; delete it and retry"
    unzip -qo "$ZIP" -d "$CACHE"
    INCLUDE="$CACHE/$PINNED_NAME"
    [[ -f "$INCLUDE/sqlite3ext.h" ]] || die "extracted amalgamation is missing sqlite3ext.h: $INCLUDE"
fi

mkdir -p "$(dirname "$OUTPUT")"
gcc -O2 -fPIC -shared -I "$INCLUDE" "$SOURCE" -o "$OUTPUT"
[[ -s "$OUTPUT" ]] || die "extension build produced no output"

printf '%s\n' "$OUTPUT"
