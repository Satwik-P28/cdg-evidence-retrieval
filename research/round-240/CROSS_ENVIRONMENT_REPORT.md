# R240 cross-environment re-execution

Raw evidence: `raw/cross-environment.json`, `raw/timir.json`,
`research/round-240/logs/timir-build-*.log`. Code:
`experiments/round-240/cross_environment.py`.

## 1. Environment

| item | value |
|---|---|
| host | Ubuntu 24.04.5 LTS, Linux 7.0.0-38-generic, x86-64, 2 vCPU, 4,100,808,704 B RAM |
| Python | 3.12.3 (CPython), SQLite 3.45.1, FTS5 + dbstat |
| compiler | gcc 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1) |
| Git | 2.43.0 |
| Node | v24.22.1 (used only by the independent reference) |
| Docker | **not installed** — no daemon, so no container build and no second image |
| source | commit `4af4e4a6b42b388bff37cf6ca4185d1ae96f1c15`, working tree dirty (the round's results were not yet committed when Phase 8 ran) |

## 2. What was executed

A copy of the tree with **no `.git`, no virtual environment, no prebuilt extension and
no corpora** was made in `/tmp/r240-env2`; a fresh interpreter and venv were created
there; `zstandard==0.25.0` was installed; `artifact/scripts/build_extensions.sh` was run
with that interpreter; the fixture was regenerated; and the production archive, ranking,
receipt issuance and source reconstruction were re-run from the copy. All seven steps
returned 0.

| check | result |
|---|---|
| `cdgfts.so` rebuilt from source | SHA-256 `6e432d94b5e9a9bff48307a7deec865e8f6d34394965595c8da429e04f53a9b4` — **byte-identical** to the development build |
| `cdgbp.so` rebuilt from source | SHA-256 `96ce3e05…1850a` — identical to the development build |
| fixture regenerated (`gen_fixture.py`) | `3f3b260a750995bca68ca3a3bc2a4d4e43b3efec986811a13fbcf449a802c939` — identical |
| archive bytes | identical |
| correlation id | identical |
| every receipt body | identical |
| rejected queries | identical |
| every reconstructed source digest | identical |

So: the deterministic parts of the artifact (extension bytes, fixture, archive size,
ranking, receipts, source bytes) reproduce exactly in a fresh directory without
repository metadata or inherited absolute paths. Timings were recorded and are not
compared.

## 3. A second environment for the TimIR pin

The TimIR backend was compiled twice on this host with the same source:

| toolchain | outcome |
|---|---|
| JDK 11.0.33.1 + Maven 3.9.9 | `BUILD SUCCESS`, jar 60,915,189 B, SHA-256 `245be866…f0e1` |
| JDK 17.0.21.1 + Maven 3.9.9 | `FAILED` at compile: Lombok cannot access `com.sun.tools.javac.processing` |
| JDK 11 + Maven 3.9.9 from the repository root (aggregator) | `FAILED` at dependency resolution: `com.fasterxml.jackson:jackson-base:jar:2.10.3` is pom-only |
| JDK 11 + Maven 3.9.9 from `backend/` (as upstream CI does) | `BUILD SUCCESS` |

This is a toolchain observation, and it matters for reproduction instructions: a reader
who builds the aggregator or uses a modern JDK will see a failure that has nothing to do
with CDG or with TimIR's correctness. It is not a claim about TimIR's quality.

## 4. Not executed, and why

| target | status | blocker |
|---|---|---|
| Docker image from `artifact/Dockerfile` | not built | no daemon (`docker: not installed`) |
| Container digest reproduction | not executed | same |
| Second Linux distribution | not executed | single host, no package manager access to a second rootfs |
| ARM64 | not executed | x86-64 host, no emulation |
| GitHub-hosted runner | not executed | workflow written (`ci/r240-cross-environment.yml`), not run in this round; its conclusions are unknown and are not claimed |
| TimIR service (MariaDB + MonetDB) | not executed | no Docker, no MonetDB, no root |

The R140 recorded CI evidence (576 comparisons, MonetDB 11.55.7, Lucene 8.4.1, image
`sha256:a71e6e8c…`) remains the only executed full-component run and is recounted, not
replaced, in `LITERATURE_AND_BASELINE_AUDIT.md` §3.

## 5. Determinism versus timing

Storage, ranking, receipts and digests are deterministic here and matched exactly.
Latency is not: this host shares two vCPUs with other work, arms are single-run, and no
counterbalancing was performed. **No latency, throughput or tail-percentile claim is
made from R240 data**, and `POSIX_FADV_DONTNEED` is not described anywhere in this round
as guaranteed cold-cache execution.
