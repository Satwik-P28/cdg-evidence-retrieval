# R237 evidence report

Status: **partial, executed, and explicit about what is missing.** Every number
below was produced by a command recorded in `validation/evidence/runs/`, or is a
committed number that an audit re-derived. Nothing is projected, inferred from a
trend, or copied from the manuscript.

| | |
|---|---|
| base branch | `publication/acmse-2027` @ `54e9ac1436f7b1a9630da6acb209999c138d4346` (frozen) |
| work branch | `research/round-237-repro-verification` |
| round number | 237 (highest existing round on any branch was 236) |
| tooling commit | `a67259b544216693de1184ecfa70cd5fcba34976` |
| evidence commit | the commit that adds `validation/evidence/**` and this file |
| primary claim | the R206 Flask/Django measurements and the R160 four cohorts re-execute byte-exactly from fresh clones at the same pins |

## 1. Environment fingerprint

Recorded per run in `validation/evidence/runs/*/metadata.json`
(`environment`), including the SQLite compile options and the extension digest.

* Python 3.12.3 (CPython), 2 vCPU, 3 GiB RAM, Linux x86-64, kernel 7.0.0-38-generic
* SQLite 3.45.1 with FTS5 and dbstat; `loadable extensions` enabled
* zstandard 0.25.0, pytest 9.2.0 (hash-locked in `artifact/requirements.lock`)
* Git 2.43.0; gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0
* SQLite amalgamation used for the extension build: 3.45.1, vendored,
  SHA-256 `5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4`
* `cdgfts.so` = `6e432d94b5e9a9bff48307a7deec865e8f6d34394965595c8da429e04f53a9b4`
  (two independent builds identical, including from different include paths);
  `cdgbp.so` = `96ce3e05142770f755926cd9d8edd7a8cd608763313323042cb69636b3a1850a`

Only **Linux amd64** was tested. Untested: arm64, macOS, Windows, any SQLite
without FTS5/dbstat, and the container image (never built).

## 2. Gate 0 — freeze and package

### 2.1 The audit now fails closed

`experiments/round-206/audit.py` previously printed `AUDIT_ISSUE` and exited 0.
It now exits **1** on any `MISMATCH`/`FAIL`/`NOT FOUND` and **2** when an input
cannot be read or parsed, and takes `--root`/`--out` so tests mutate copies, never
the evidence.

Observed: `{"MET": 36, "LOCATED": 8}`, exit 0, 44 claims, no duplicate ids
(`validation/evidence/audit/FINAL_RESULTS.json`).

Eleven new tests pin the behaviour
(`experiments/round-206/tests/test_{audit,evidence}_failclosed.py`): altered
metric → exit 1; removed located integer → exit 1; failing predicate → exit 1;
missing file → exit 2; corrupt JSON → exit 2; altered arm receipt digest → exit 1;
altered dataset manifest → exit 1; deleted cohort file → exit 1; missing freeze
file → exit 2. Full suite: **24 passed**.

### 2.2 Ledger reconciliation (no historical evidence edited)

`research/REPRODUCE.md` said the audit expected `{"MET": 34, "LOCATED": 8}`. The
raw ledger has **36 + 8 = 44**. The two extra recomputed claims are `M21B`
(10.39% at fixed revision index) and `M21C` (28.50% quotient at fixed marginal
coding), added by A16 without updating the prose. The ledger is authoritative; the
prose is corrected, and the count is now asserted by a test. No result JSON was
modified. A second correction: `REPRODUCE.md` claimed the two `.so` files were
committed; they never were (`*.so` is gitignored), so they are now built from
source.

### 2.3 Seven cohort identities and seven receipt sets

`validation/cohort_manifest.json` freezes, per cohort, the dataset manifest digest,
query-plan digest, pin, revision count, the result file's commit and its SHA-256:

| cohort | dataset manifest SHA-256 | plan digest | receipts |
|---|---|---|---|
| flaskdocs | `afd3f992…e588` | `33898d1d…` | `5459d17e…` |
| djangodocs | `840b3744…9efe` | yes | `19943eef…` |
| gitdocs | `bc37ab84…` (asserted in-run) | `b7ee4514…` | `c64aa3c1…` |
| k8sdocs | `971413e7…` (asserted in-run) | `caf16ca5…` | `c817e0e0…` |
| cpython | `b385e695…` (asserted in-run) | `8a4f7f1b…` | `0a55f7dd…` |
| bips | `4108f00c…` (asserted in-run) | `f3eacc33…` | `791b017a…` |
| ap-74364 | `e12f3c39…` | **not recorded by R148/151/159** | `07f330cc…` (2 arms) |

Six four-arm sets (R160 ×4, R206 ×2) each agree across all four arms; the AP
cohort adds a two-arm set. `verify_evidence.py` fails nonzero on drift, a missing
file, or an arm whose digest disagrees.

One reconciliation, recorded rather than hidden: the R160 result files contain a
field named `manifest_sha256` that is **not** the dataset manifest — the arm loop
rebinds the name to a prefix-set manifest. The dataset digest is asserted before
any arm is built, and `validation/verify_reproduction.py --corpora <dir>`
recomputes it independently from the checkout (all four matched: `dataset_source:
"recomputed from checkout"`).

### 2.4 Blob and tree verification

Every ingested source blob is re-read from Git and checked inside each arm: the
per-revision SHA-256 in the version row and the Git blob SHA-1 in the origin row
(`source_checks` equals the revision count for every arm), and independent tree
snapshots compare the active path set to `git ls-tree`:

| cohort | tree snapshots | path checks | deleted paths excluded | timestamp regressions |
|---|---:|---:|---:|---:|
| flaskdocs | 16 | 608 | 22 | 0 |
| djangodocs | 17 | 2,703 | 1 | 0 |
| cpython | 16 | 1,280 | — | — |
| bips | 17 | 1,360 | — | — |
| gitdocs | 17 | 2,720 | — | — |
| k8sdocs | 17 | 2,397 | — | — |

For the two unseen corpora this is exactly the 608/2,703 path checks the
manuscript reports.

The repository's own `MANIFEST.json` was checked as well: 246 entries, 241 still
match size and SHA-256, 0 missing, 5 changed (`.gitignore`, `LICENSE-NOTE.md`,
`README.md`, `docs/focus-project-description.md`, `docs/research-decisions.md`).
Those five changed in commits after the manifest was generated on 2026-11-12; the
manifest is stale, not tampered evidence, and it is left untouched. It also lists
only 11 experiment files, so it is not a complete record of later rounds.

### 2.5 Packaging

`artifact/` holds: licence status and third-party notices, data acquisition with
pins, the vendored SQLite amalgamation with its SHA-256, an offline extension
build, hash-locked dependencies (installed successfully in a clean venv with
`pip --require-hashes`), a `Dockerfile` pinned to
`ubuntu:24.04@sha256:9a04f13b3f80ef…`, and `make smoke|audit|reproduce-small|reproduce-all|baselines|tables|reviewer-archive|docker-build`.

**Docker was not built.** No Docker CLI, daemon, podman or buildah exists here.
`artifact/docker-build-attempt.log` records the attempt verbatim
(`DOCKER_BUILD=NOT_RUN (no docker executable)`). The Dockerfile is therefore
**unverified**, not "working".

The reviewer archive builds and passes its own anonymity audit. Verified at commit
`c884113` (`dist/reviewer-archive-c8841139b865.tar.gz`, SHA-256
`61523c221097c90d68e6c611e2660adbedf4afe88664c95ab6b8a3ae7c73d9d5`, 1,257 files,
1,233 text files scanned, **0 identity hits**). It contains no `.git`, no remote
URL, no absolute workspace path; third-party notices and DOIs are retained; the
redaction map stays outside the archive. It was extracted to a different directory
and run there with the hash-locked environment: 24 tests, the audit (`36 + 8`) and
the cohort/receipt check all passed. The archive filename follows the head commit,
so rebuilding on a later commit intentionally yields a different digest. It has
**not** been uploaded anywhere: conference rules for public artifact hosting have
not been checked.

## 3. Gate 1 — primary real-data re-execution

Fresh partial clones, detached at the pins named in `artifact/DATA_ACQUISITION.md`.
Manifest and query-plan digests are compared **before** outcomes; all matched.

### 3.1 R206 Flask and Django (executed; two generations of runs)

| corpus | arm | complete B | payload B | mean decode | max decode | max activation |
|---|---|---:|---:|---:|---:|---:|
| flaskdocs (609 rev) | snapshot/revision | 5,070,188 | 2,506,060 | 1.0000 | 1.0000 | 1.0000 |
| | snapshot/quotient | 5,148,012 | 2,506,060 | 1.0000 | 1.0000 | 1.0000 |
| | marginal/revision | **3,383,025** | 818,897 | 1.8589 | 2.3223 | 1.4668 |
| | marginal/quotient | 3,460,849 | 818,897 | 1.8589 | 2.3223 | 1.4668 |
| djangodocs (621 rev) | snapshot/revision | 11,779,776 | 5,963,424 | 1.0000 | 1.0000 | 1.0000 |
| | snapshot/quotient | 11,845,312 | 5,963,424 | 1.0000 | 1.0000 | 1.0000 |
| | marginal/revision | **6,834,858** | 1,018,506 | 1.8739 | 2.1076 | 1.2590 |
| | marginal/quotient | 6,900,394 | 1,018,506 | 1.8739 | 2.1076 | 1.2590 |

Native Git pack control (matched R132 schema, separate family — never mixed with
the integrated totals): Flask 6,045,696 / 3,776,512 / 3,184,306 / 2,758,620 /
2,750,129 (snapshot, bounded, d1, d8, d50); Django 12,746,752 / 7,344,128 /
6,624,082 / 6,380,199 / 6,375,930. **All ten totals and all eight integrated
totals reproduced byte-exactly** in both the first (dirty-tree) and second
(clean-tree) generation. Per arm: 609/621 source checks, 320 rank comparisons, 80
receipt replays, identical receipt commitments.

### 3.2 R160 four real Git cohorts (executed)

| cohort | revisions | snapshot/revision | marginal/revision | marginal/quotient | marginal vs snapshot | quotient vs marginal |
|---|---:|---:|---:|---:|---:|---:|
| cpython | 355 | 8,601,555 | 4,992,072 | 4,975,688 | 41.96% | −0.33% |
| bips | 395 | 7,033,959 | 4,557,927 | 4,611,175 | 35.20% | +1.17% |
| gitdocs | 667 | 8,440,385 | 5,148,763 | 5,242,971 | 39.00% | +1.83% |
| k8sdocs | 378 | 2,912,939 | 2,036,656 | 2,094,000 | 30.08% | +2.82% |

Bytes, source payloads, receipts and query plans all matched the committed
results. (The paper's 43.16% for CPython compares against the R129 snapshot,
9,166,848 B, not this deduplicated snapshot/revision arm — different denominators,
both correct.)

### 3.3 Independent native-FTS5 oracle (new; executed)

`validation/native_oracle.py` builds a snapshot FTS5 table per cutoff and ranks
with SQL `bm25()`; it imports none of CDG's scorer, IDF, ledger or phrase-count
code, and selects its own queries from the snapshot vocabulary.

| corpus | queries | ranked hits compared | rank mismatches | score errors | df checks / errors | negative control |
|---|---:|---:|---:|---:|---:|---:|
| flaskdocs | 160 | 979 | **0** | **0** | 224 / 0 | 8/8 detected |
| djangodocs | 160 | 974 | **0** | **0** | 224 / 0 | 8/8 detected |

The negative control drops the last oracle hit and requires the comparator to
notice; it did in every case, so the 0-mismatch result is not vacuous.

### 3.4 Negative controls, tampering, interruption

The 13 formal tests still pass on the source-built extension (R237 rebuilt it):
identical contents stored once, inactive revisions separated by validity, tiny
child with large parent refused, Unicode/NFC/NFD parity, overlapping phrases and
ties, quotient multiplicity, corrupted frame rejected, tampered receipt rejected,
interrupted append leaves committed state visible, deterministic bytes.

### 3.5 AP / NewsEdits at 74,364 revisions — **not executed**

The NewsEdits AP database is not present and is not obtainable in this
environment; the run needs it plus several GB and roughly an hour. Its input
identity and two-arm receipt set are verified as committed artifacts only. **No AP
number in this report is presented as newly executed.**

## 4. Gate 2 — external baselines

`validation/scope_matrix.py` records 2 `EXECUTED` and 8 `NOT_RUN` rows with the
real probe output (`validation/evidence/gate2-attempts.json`):

* EXECUTED: native Git pack depth 1/8/50 on the matched schema; independent
  Zstandard-6 screens and the four bounded CDG arms.
* NOT_RUN: TimIR DAO SQL on MonetDB (`ModuleNotFoundError: pymonetdb`, no server),
  native Lucene (`java: executable not found`), WikECD (`ModuleNotFoundError:
  WikECD`), a licensed prospectively frozen Wikipedia cohort (no data), the 24-cell
  alpha×beta sweep (knobs do not exist in the frozen writer; adding them would be
  new code, so no frontier is claimed), the container image, AP, and independent
  human review.

No baseline is assigned zero bytes, no proxy is reported as traffic, and no
engine's numbers are reconstructed from memory. Where R140/R135 results are cited
in the paper, they remain at the "audited only" tier.

## 5. Gate 3 — timing and review

Five fresh builds per corpus, each in a new process, captured as
`R237-C2-{flask,django}-build{1..5}`; summary in
`validation/evidence/timing_summary.json`. **Byte totals were identical in all 5
builds for all 4 arms** in both corpora.

| corpus | arm | append median (µs, build range) | warm rank median (µs) | advisory-reopen rank median (µs) |
|---|---|---|---:|---:|
| flaskdocs | snapshot/revision | 1,386.8 (1,246–1,761) | 369.4 (352–409) | 1,631.2 (1,236–1,701) |
| flaskdocs | marginal/revision | 1,747.7 (1,609–1,840) | 437.0 (416–571) | 1,529.2 (1,292–1,712) |
| djangodocs | snapshot/revision | 2,506.0 (2,314–2,579) | 608.8 (531–890) | 1,522.6 (1,476–2,629) |
| djangodocs | marginal/revision | 2,589.8 (2,305–3,081) | 716.7 (660–1,195) | 2,069.8 (1,702–3,241) |

Build durations: Flask 19.98–22.90 s, Django 38.99–47.38 s. Peak RSS (process
maximum at arm end): Flask 50,108–50,220 KiB, Django 180,680–181,008 KiB.

Labels that must travel with these numbers: arm order is **fixed**, not
randomised; 32 rank samples and 3 batch replays per condition cannot support p99,
so none is reported; "advisory reopen" is `POSIX_FADV_DONTNEED`, which is advice,
not a cold cache; `read_bytes`/`write_bytes` are page-cache-miss/write-back
counters from `/proc/self/io`, not device traffic. These are descriptive
measurements on one 2-vCPU machine, not confidence intervals and not a speed
claim. No paired bootstrap is computed, because the independent unit here is a
fixed-order build.

**Independent review: PENDING.** `validation/INDEPENDENT_REVIEW.md` is a handoff
for an unaffiliated person; nobody has executed it. No AI can stand in for that,
and this report claims no ACM badge.

## 6. Claim → raw file map

| claim | raw artifact |
|---|---|
| Flask/Django four-arm complete bytes | `validation/evidence/runs/R237-C1-{flask,django}/result.json`; committed: `experiments/round-206/results-{flaskdocs,djangodocs}.json` |
| Git pack depth 1/8/50 totals | same files, `external_packs.policies` |
| R160 four cohorts | `validation/evidence/runs/R237-C1-{cpython,bips,gitdocs,k8sdocs}/result.json`; committed `experiments/round-160/results-*.json` |
| 36 recomputed + 8 located claims | `validation/evidence/audit/FINAL_RESULTS.json` |
| cohort manifests and plan digests | `validation/cohort_manifest.json` |
| receipt commitment sets | properties of the eight result files above, frozen in `validation/cohort_manifest.json` |
| independent oracle | `validation/evidence/runs/R237-C1-oracle-{flask,django}/result.json` |
| reproduction verdicts | `validation/evidence/reproduction_matrix.json` |
| timing | `validation/evidence/timing_summary.json`, runs `R237-C2-*` |
| baseline scope and blockers | `validation/evidence/gate2-attempts.json` |
| failures | `artifact/docker-build-attempt.log`, `validation/evidence/gate2-attempts.json` |

## 7. Verified vs not run

| item | status |
|---|---|
| audit fail-closed behaviour, 44 claims | **verified** |
| 24 tests (13 formal + 11 fail-closed) | **verified** |
| seven cohort identities + seven receipt sets | **verified** |
| extension build from pinned source, reproducible | **verified** |
| Flask + Django four-arm archives + five pack arms | **verified, byte-exact** |
| four R160 cohorts | **verified, byte-exact** |
| independent native-FTS5 oracle (320 queries) | **verified, 0 mismatches** |
| 5 fresh builds per corpus, timing + byte determinism | **verified, descriptive** |
| reviewer archive anonymity | **verified** (local archive only) |
| Docker image build | **NOT RUN** — no daemon; Dockerfile unverified |
| AP/NewsEdits 74,364 re-run | **NOT RUN** — data unavailable |
| TimIR/MonetDB/Lucene, WikECD | **NOT RUN** — dependencies unavailable |
| Wikipedia holdout cohort, alpha×beta sweep | **NOT RUN** — data / code not present |
| cold-cache or device-level I/O | **NOT RUN** — no instrumentation |
| independent human reproduction | **PENDING** — no reviewer |

### 7.1 CI status (actual, not predicted)

Pushed branch `research/round-237-repro-verification`. Two GitHub Actions
workflows ran and **both passed**:

| workflow | head | conclusion | run |
|---|---|---|---|
| R237 artifact checks (new) | `2271506` | **success** | https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46376988494 |
| CDG research checks (pre-existing suite) | `2271506` | **success** | https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46376988445 |
| CDG research checks (pre-existing suite) | `c44eae8` | **success** | https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46376660128 |

The new job installs the hash-locked dependencies and runs `make smoke` on
`ubuntu-latest`/Python 3.12, so the offline core is verified on a machine that is
not this one. It does **not** run the corpus cohorts (no corpus data in CI), so CI
success is not a reproduction claim.

## 8. Limits and disclosure

* This is **automated re-execution** by the same tooling that produced the
  original results. It is not independent reproduction, and no second person has
  checked it.
* AI assistance is substantial and is disclosed in
  `research/AI_RESEARCH_DISCLOSURE.md`; this round adds tooling and re-execution,
  not a new scientific claim.
* No copyrighted news text is redistributed; the AP cohort stays upstream.
* The manifest digest is the only gate against silent corpus drift. It covers
  selection and blob identities, not the truth of upstream content.
* Timings are warm and descriptive; nothing here supports a latency or I/O claim.

## 9. How to re-run everything in this report

```bash
make -f artifact/Makefile smoke        # extensions + 24 tests + audit + cohort/receipt check
make -f artifact/Makefile tables       # regenerate CSV/LaTeX from raw JSON
.venv/bin/python validation/verify_reproduction.py --corpora <checkouts>
.venv/bin/python validation/timing_summary.py
bash artifact/scripts/make_reviewer_archive.sh
```

Corpus acquisition and pins: `artifact/DATA_ACQUISITION.md`. Resolved round
commits and exact commands: `validation/REPRODUCE.md`. Manuscript sentence
changes: `validation/PAPER_CHANGES.md`.
