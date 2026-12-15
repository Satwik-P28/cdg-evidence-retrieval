#!/usr/bin/env bash
# Single entry point: build a pinned virtual environment and reproduce the
# record that can be decided from files committed to this repository.
#
# Usage:
#   ./scripts/reproduce.sh                 # full run, native tier required
#   ./scripts/reproduce.sh --allow-missing-native
#   ./scripts/reproduce.sh --json /tmp/cdg-reproduction.json
#
# Environment:
#   PYTHON            interpreter used to create the venv (default: python3)
#   CDG_REPRO_VENV    venv location (default: .venv-repro in the checkout)
#   SQLITE3EXT_INCLUDE / SQLITE_AMALGAMATION
#                     directory containing sqlite3ext.h, if the system header
#                     is not in /usr/include or /usr/local/include
#
# The script installs only requirements-repro.lock. It never downloads a
# dataset, builds a corpus or calls a network service beyond the package
# index. See docs/reproduction.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3}"
VENV="${CDG_REPRO_VENV:-$ROOT/.venv-repro}"

if [[ ! -x "$VENV/bin/python" ]]; then
    echo "==> creating virtual environment: $VENV"
    "$PYTHON" -m venv "$VENV"
fi

echo "==> installing pinned requirements: requirements-repro.lock"
"$VENV/bin/python" -m pip install --quiet --disable-pip-version-check \
    -r "$ROOT/requirements-repro.lock"

echo "==> running reproduction checks"
exec "$VENV/bin/python" "$ROOT/scripts/reproduce.py" "$@"
