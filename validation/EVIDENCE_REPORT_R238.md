# R238 evidence report

Status: **executed, and explicit about what is still missing.** Every number here was
produced by a command recorded under `validation/evidence/runs/R238-*`, or is a
committed number that an audit re-derived. This file supersedes
`validation/EVIDENCE_REPORT.md` (the R237 record) for the AP cohort and the archive
claims; the R237 file is preserved unchanged, including the statements R238 proves
were wrong about our environment.

| | |
|---|---|
| base branch | `research/round-237-repro-verification` @ `200d50281825f96a5f7e1eb7260a2a47c5238f0d` |
| work branch | `research/round-238-deadline-repro` |
| round number | 238 |
| driver | `validation/r238_full_rerun.sh`, one `run_record` id per cohort |
| primary claim | seven cohorts — including AP at 74,364 revisions — re-execute byte-exactly from fresh checkouts and a re-acquired upstream database, and the reviewer archive reproduces from its own extraction |

## 1. Environment fingerprint

Recorded per run in `validation/evidence/runs/*/metadata.json`.

* Python 3.12.3, 2 vCPU, 3.9 GiB RAM, Linux x86-64, kernel 7.0.0-38-generic
* SQLite 3.45.1 with FTS5 and dbstat; zstandard 0.25.0, pytest 9.2.0 (hash-locked)
* gcc 13.3.0; Git 2.43.0
* vendored SQLite amalgamation 3.45.1, SHA-256
  `5592243caf28b2cdef41e6ab58d25d653dfc53deded8450eb66072c929f030c4`
* `cdgfts.so` = `6e432d94b5e9a9bff48307a7deec865e8f6d34394965595c8da429e04f53a9b4`,
  `cdgbp.so` = `96ce3e05142770f755926cd9d8edd7a8cd608763313323042cb69636b3a1850a`
  — both identical to R237's builds, from the same pinned source.

Only Linux amd64 was tested. Untested: arm64, macOS, Windows, any SQLite without
FTS5/dbstat, and the container image (still never built — no daemon).

## 2. AP acquisition (new; this was R237's largest gap)

`validation/acquire_ap.py` → `AP_ACQUIRED_OK`, receipt in
`validation/evidence/ap-acquisition.json`:

| field | value |
|---|---|
| upstream | Google Drive folder `17a5S3liA0C91XbgnMBUQBo-NVb22Z9xf`, file id `17hPEVAkTPb72vFSKhhX-v342JkDExUHZ` |
| filename | `matched-sentences/ap-matched-sentences.db.gz` |
| gzip | 184,920,586 B, SHA-256 `af36475baf0ddd9f1e9ec431079e9b5772db437d8b7ba217278893c6ed41b1e6` |
| database | 425,648,128 B, SHA-256 `005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e` |
| frozen `SOURCE_SHA` | identical — `source_sha256_match: true` |
| schema observed | 12,841 eligible articles, 74,364 versions, 2,385,991 sentence rows |
| redistributed | no; `corpora/` is gitignored, only the receipt is committed |

The acquisition fails closed on a digest mismatch and refuses a differently named
file. `experiments/round-136/download_source.py` cannot run against gdown 6.5.2
(`remaining_ok` was removed); it is preserved as historical code and documented as
broken rather than quietly edited.

## 3. Reproduction matrix (verdicts from `verify_reproduction.py`)

`{"EXACT_MATCH": 29, "ORACLE_OK": 5}`, exit 0 — this includes R237's runs, which
remain valid evidence.

### 3.1 Two generations, identical bytes

R238 ran every cohort twice: `R238-C1-*` while the round's tooling was still being
written, and `R238-C2-*` on the clean tree at **`86bad676a873`** after the commit.
All seven cohorts and both oracles produced identical byte totals in both
generations, and the AP four-arm table is identical to the byte between generations
(245,412,623 / 182,743,823 / 219,925,031 / 157,256,231).

One honest detail about `dirty`: `run_record.py` sets it from `git status`, so each
generation's *first* run is clean and every later run sees the earlier runs'
untracked directories under `validation/evidence/runs/`. For all eight C2 runs, every
recorded dirty entry is such an evidence directory — zero code or document paths —
so the measured code is exactly `86bad676a873`.

| run | corpus | rev | duration | verdict |
|---|---|---:|---:|---|
| `R238-C1-flaskdocs` | flaskdocs | 609 | 24.19 s | EXACT_MATCH (4 arms, 5 packs) |
| `R238-C1-djangodocs` | djangodocs | 621 | 50.14 s | EXACT_MATCH (4 arms, 5 packs) |
| `R238-C1-cpython` | cpython | 355 | 21.75 s | EXACT_MATCH (4 arms) |
| `R238-C1-bips` | bips | 395 | 18.81 s | EXACT_MATCH (4 arms) |
| `R238-C1-gitdocs` | gitdocs | 667 | 37.34 s | EXACT_MATCH (4 arms) |
| `R238-C1-k8sdocs` | k8sdocs | 378 | 22.14 s | EXACT_MATCH (4 arms) |
| `R238-C1-oracle-flaskdocs` | flaskdocs | 609 | 4.43 s | ORACLE_OK (0 mismatches) |
| `R238-C1-oracle-djangodocs` | djangodocs | 621 | 8.39 s | ORACLE_OK (0 mismatches) |
| `R238-AP-74364` | ap-74364 | 74,364 | 707.58 s | EXACT_MATCH (4 arms + 3 chains) |
| `R238-C2-*` | all six + both oracles | same | 9.9–33.1 s | identical totals to C1 |
| `R238-C2-AP74364` | ap-74364 | 74,364 | 776.82 s | EXACT_MATCH; result SHA-256 `d9032646639e5de1f24e45920c2a35c7e6e5318018acc03d5722e52bf27d2437` |

### 3.2 AP, byte-exact

| arm | payload B | complete B | append median µs | chain |
|---|---:|---:|---:|---|
| snapshot/revision | 77,308,655 | 245,412,623 | 1,091.31 | = R148 `snapshot` 245,412,623 |
| snapshot/quotient | 77,308,655 | 182,743,823 | 1,115.06 | (R159 only) |
| marginal/revision | 51,804,679 | 219,925,031 | 1,410.66 | = R151 219,925,031 |
| marginal/quotient | 51,804,679 | 157,256,231 | 1,140.07 | = R151 157,256,231 |

Dataset manifest `e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319`
matched the frozen value asserted inside the run. Per arm: 74,364 source readbacks,
256 native rank comparisons, 64 receipt replays, and one identical issued receipt set
across all four arms. R159 emits no receipt-commitment digest, so that equality is the
run's own cross-arm assertion (`receipt_basis` in the matrix), not a digest comparison.

Derived: combined reduction 35.9217%; marginal-at-fixed-revision 10.3856%;
quotient-at-fixed-marginal 28.4955%; marginal-at-fixed-quotient 13.9472%.

### 3.3 Process-I/O counters: measured, and not reproducible

| counter | R238 | committed (R159) |
|---|---:|---:|
| ingestion `write_bytes`, snapshot/revision | 13,172,023,296 | 12,808,536,064 |
| ingestion `write_bytes`, marginal/quotient | 10,874,417,152 | 10,874,417,152 |
| reopen-advised rank `read_bytes`, snapshot/revision | 254,758,912 | 74,625,024 |
| reopen-advised rank `read_bytes`, marginal/quotient | 213,794,816 | 58,961,920 |

These are page-cache write-back and page-cache-miss counters; they depend on reclaim
state and are not a reproduction target. Byte totals and commitments are. No I/O
claim, and no cold-cache claim, is made from either column. R237 already labelled
them this way; R238 shows a concrete divergence instead of asserting stability.

## 4. Fail-closed reviewer tooling and extracted-archive reproduction

`validation/make_reviewer_archive.py`: now refuses to build without any of eleven
required members (exit 2), scans non-UTF-8 members and member paths, rejects links,
absolute/traversing paths, `.git` members and empty members, and accepts an `--out`
outside the repository (which previously raised `ValueError`).

`validation/verify_reviewer_archive.py` (new, `make verify-archive`): builds the
tarball, checks the sidecar digest, the sixteen required members, structure, the
byte-identity of eight pinned evidence files inside and outside the archive, and then
runs the extracted copy's own `make -f artifact/Makefile smoke` in place. Result at
this commit: **PASS**, 10 checks, 0 failures. The receipt is
`validation/evidence/archive-verification.json`.

Residual limit, stated rather than hidden: the extraction check rebuilds extensions,
runs the 24 tests, the audit (`{"MET": 36, "LOCATED": 8}`) and the cohort/receipt
check — it cannot re-execute a cohort, because no corpus data is in the archive. It is
also not a reviewer's judgement: one sanitized copy verifying itself is still the
author's tooling.

## 5. Claim → raw file map

| claim | raw artifact |
|---|---|
| AP input identity (12,841 articles / 74,364 versions) | `validation/evidence/ap-acquisition.json` |
| AP four-arm byte totals, chains to R148/R151 | `validation/evidence/runs/R238-AP-74364/result.json` |
| Flask/Django four-arm + five pack totals | `validation/evidence/runs/R238-C1-{flask,django}docs/result.json` |
| four R160 cohorts | `validation/evidence/runs/R238-C1-{cpython,bips,gitdocs,k8sdocs}/result.json` |
| dataset digests recomputed from checkout | `validation/evidence/reproduction_matrix.json` (`dataset_source`) |
| independent oracle | `validation/evidence/runs/R238-C1-oracle-*/result.json` |
| baseline scope, including AP now EXECUTED | `validation/evidence/gate2-attempts.json` |
| archive checks and verdict | `validation/evidence/archive-verification.json` |
| every run's argv, code SHA, environment, logs | `validation/evidence/runs/R238-*/metadata.json`, `stdout.log`, `stderr.log` |

## 6. Verified vs not run

| item | status |
|---|---|
| AP/NewsEdits 74,364-revision cohort | **verified, byte-exact** (new) |
| six Git cohorts + five pack arms | **verified, byte-exact** (re-run) |
| dataset digests recomputed from checkouts | **verified** (4 of 4) |
| independent native-FTS5 oracle, 320 queries | **verified, 0 mismatches, control detected** |
| 24 tests, audit 44 claims (36 + 8) | **verified** |
| archive build, structure, pinned digests, extracted smoke | **verified (local + CI)** |
| AP process-I/O counters | **measured; not reproducible, no claim** |
| Docker image | **NOT RUN** — no daemon |
| TimIR/MonetDB/Lucene, WikECD, Wikipedia holdout, alpha×beta sweep | **NOT RUN** — dependencies/data/code absent |
| cold-cache or device-level I/O | **NOT RUN** — no instrumentation |
| independent human reproduction | **PENDING** — no reviewer |

### 6.1 CI status (actual, not predicted)

Pushed branch `research/round-238-deadline-repro` at
**`aa95ee0c6a17bbda5d838dcc1d462063f354312f`**. Both workflows ran and passed:

| workflow | conclusion | run |
|---|---|---|
| R238 artifact checks (new) | **success** | https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46397885014 |
| CDG research checks (pre-existing suite) | **success** | https://github.com/Satwik-P28/cdg-evidence-retrieval/actions/runs/46397884898 |

The new job installs the hash-locked requirements on `ubuntu-latest`/Python 3.12,
runs `make smoke`, regenerates the tables, then runs
`validation/verify_reviewer_archive.py` — so the archive is rebuilt, extracted into a
new directory and **its own smoke executed on a machine that is not the machine that
prepared it**. No corpus data is in CI, so no cohort ran there: CI success is not a
reproduction claim and is not reported as one elsewhere in this file.

The follow-up documentation head `c78f9da` re-ran both workflows and both passed again
(`46398331798`, `46398331721`). These conclusions were read back from the GitHub
Actions API after each push, not predicted; the full job and step records are in
`validation/evidence/ci-r238.json`.

## 7. How to re-run

```bash
python3 -m venv .venv && .venv/bin/pip install --require-hashes -r artifact/requirements.lock
make -f artifact/Makefile smoke                    # offline: extensions, 24 tests, audit
make -f artifact/Makefile verify-archive           # build + extract + re-run there
.venv/bin/pip install gdown
.venv/bin/python validation/acquire_ap.py --out corpora/ap \
    --receipt validation/evidence/ap-acquisition.json
# six Git clones at pins: artifact/DATA_ACQUISITION.md
bash validation/r238_full_rerun.sh "$PWD/corpora" R238-C2   # 6 cohorts + 2 oracles
make -f artifact/Makefile ap                       # AP at 74,364 revisions (~12 min here)
.venv/bin/python validation/verify_reproduction.py --corpora "$PWD/corpora"
```

## 8. Limits

* Automated re-execution by the same tooling, on the same machine class, by the same
  agent. **Not** independent reproduction; no human has executed the handoff.
* The first AP generation (`R238-AP-74364`) was made while this round's documents
  were being written, so its metadata says `dirty: true` with tooling paths listed.
  Cite `R238-C2-AP74364` for code identity: it ran at `86bad676a873` with only
  untracked evidence directories in its dirty list, and reproduced the same four
  byte totals.
* Byte totals are deterministic and were reproduced. Timing and I/O counters are
  descriptive, single-machine, non-randomised and not confidence intervals.
* AP text is derived sentence text on a synthetic round-robin schedule with synthetic
  provenance ids; it is not original news bytes and not real chronology.
* The whole AP cohort is one upstream release; a different release would be a
  different cohort and the pin would reject it.
