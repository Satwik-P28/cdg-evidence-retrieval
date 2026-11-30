#!/bin/bash
# Build the sanitized reviewer tarball and verify it contains no identity leaks.
set -euo pipefail
ART=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$ART/.." && pwd)
PY=${PY:-$ROOT/.venv/bin/python}
exec "$PY" "$ROOT/validation/make_reviewer_archive.py" --out "$ROOT/dist" "${@}"
