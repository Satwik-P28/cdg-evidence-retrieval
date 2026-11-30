# R237 review image (linux/amd64).
#
# The base image is pinned by digest to the amd64 manifest of ubuntu:24.04
# (resolved 2026-11-30 from registry-1.docker.io, 12-entry index). Rebuilding on
# another architecture requires re-resolving this digest for that platform.
#
# NOT VERIFIED IN THIS ENVIRONMENT: no Docker daemon is available, so this file
# has never been built. artifact/docker-build-attempt.log records the attempt and
# its failure. Treat the image as unbuilt until someone runs `make docker-build`.
FROM ubuntu:24.04@sha256:9a04f13b3f80ef056361e30868593b1cfd2279fe19e4081cb93a90bf56819d6a

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    LANG=C.UTF-8

# System packages are not version-pinned; apt is the only practical path on this
# base and the report says so rather than implying a bit-reproducible userland.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      python3 python3-venv python3-pip gcc libc6-dev git ca-certificates make unzip \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /cdg
COPY . /cdg

RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --require-hashes -r /cdg/artifact/requirements.lock

ENV PY=/opt/venv/bin/python

# Offline smoke: build both extensions from the vendored amalgamation, run the
# 24 tests, then the fail-closed audit and the frozen cohort/receipt checks.
RUN make -f /cdg/artifact/Makefile smoke

CMD ["make", "-f", "/cdg/artifact/Makefile", "audit"]
