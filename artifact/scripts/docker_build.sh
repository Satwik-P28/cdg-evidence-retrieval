#!/bin/bash
# Build the review image. The result is recorded either way: a failed build is a
# finding, not something to hide, and the log is kept in the artifact.
set -uo pipefail
ART=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ROOT=$(cd "$ART/.." && pwd)
LOG="$ART/docker-build-attempt.log"
{
  echo "# docker build attempt $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "# host: $(uname -srm)  docker: $(command -v docker || echo 'not installed')"
} > "$LOG"

if ! command -v docker >/dev/null 2>&1; then
  echo "docker CLI is not installed on this host" | tee -a "$LOG" >&2
  echo "DOCKER_BUILD=NOT_RUN (no docker executable)" | tee -a "$LOG"
  exit 2
fi
if ! docker info >/dev/null 2>&1; then
  echo "docker daemon is not reachable" | tee -a "$LOG" >&2
  echo "DOCKER_BUILD=NOT_RUN (no daemon)" | tee -a "$LOG"
  exit 2
fi

docker build --platform linux/amd64 -f "$ART/Dockerfile" -t cdg-r237:local "$ROOT" 2>&1 | tee -a "$LOG"
rc=${PIPESTATUS[0]}
echo "DOCKER_BUILD=$([ "$rc" -eq 0 ] && echo SUCCEEDED || echo FAILED rc=$rc)" | tee -a "$LOG"
exit "$rc"
