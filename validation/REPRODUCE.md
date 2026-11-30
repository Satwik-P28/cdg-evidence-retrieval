# Resolved reproduction record (R237)

This file resolves the rounds the paper's evidence rests on to exact commits and
exact commands, and states what each command actually verifies when it is run
here. It supersedes the prose in `research/REPRODUCE.md` where the two disagree;
the differences are listed at the end.

* Base branch: `publication/acmse-2027` at **`54e9ac1436f7b1a9630da6acb209999c138d4346`**
  (frozen; not moved or rewritten).
* Work branch: `research/round-237-repro-verification`, round number **237** (the
  highest round directory on any branch before this work was 236).
* Tooling commit: **`a67259b544216693de1184ecfa70cd5fcba34976`**.

Nothing below rewrites history, force-pushes, or edits a historical result JSON.
Where this round could not execute a step, it says so and points at the artifact
that records the failure.

## 1. Round commits (last commit touching the round directory)

| round | what it established | commit | date |
|---|---|---|---|
| R129 | CPython/BIPs matched snapshot vs bounded-anchor archives | `cc7f92418a3c90b0dc1ff9b0ce502414e9cdc100` | 2026-11-24 |
| R131 | budget sensitivity, source codec screening | `42b928af58e5d078eda675a27a7b3f52e32bbae9` | 2026-11-24 |
| R132 | fresh Git/Kubernetes histories, runner re-execution | `b7f326974a5a3411a3c2336b4f8e22a2ee8e4100` | 2026-11-24 |
| R135 | packed layout and published WikECD control | `465717d2dbe913f57e2671c98d9eb63fbc1ecccc` | 2026-11-24 |
| R140 | pinned TimIR DAO SQL on MonetDB, native Lucene oracle | `a53d41ec18696c935f9a51783a4f6cdd2663f5bb` | 2026-11-24 |
| R148 | final matched v2 snapshot/bounded control | `cd24e2608ab0cd8608d107011e026db38fff0798` | 2026-11-25 |
| R151 | joint marginal + quotient integrated archive | `b971de51b25ea4ea9fe6dc9b88d02bf479f78c38` | 2026-11-26 |
| R152 | native token equivalence; `cdgfts.c` | `90ba9a8c96c27e895af2de92e3f96fb8d151f532` | 2026-11-26 |
| R153 | fair receipt timing (fast revision vs quotient) | `7f6b4e96939afdf4f11cf5e63641d6a7f9ad7121` | 2026-11-26 |
| R159 | matched quotient snapshot + process IO, full AP | `df2e30d87ac4f76c26b90fc0e6aed6c7284e78e1` | 2026-11-26 |
| R160 | four real first-parent Git cohorts | `df2e30d87ac4f76c26b90fc0e6aed6c7284e78e1` | 2026-11-26 |
| R173 | block-addressable positions; `cdgbp.c` | `6537be412f353cd47abba64853ade63b26e7a555` | 2026-11-27 |
| R181 | query-independent phrase rejection at matched budgets | `d2392303de0940468f495314fa228c2846c9fdbe` | 2026-11-28 |
| R206 | pre-publication audit, two unseen histories, packs, drift | `54e9ac1436f7b1a9630da6acb209999c138d4346` | 2026-11-28 |

R159 and R160 were archived in the same commit; they are separate rounds with
separate result files.

## 2. Exact commands

Environment for every command below: Python 3.12.3, SQLite 3.45.1 (FTS5 + dbstat),
zstandard 0.25.0, Git 2.43.0, gcc 13.3.0, Linux amd64. The two extensions must be
built first (they are **not** committed — see §5):

```bash
make -f artifact/Makefile extensions
export CDG_FTS_EXTENSION="$PWD/artifact/build/cdgfts.so"
export PYTHONPATH=experiments/round-206:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117
```

### R206 — two unseen documentation histories (Executed twice in R237)

```bash
.venv/bin/python validation/run_record.py --id R237-C1-flask --result /tmp/flask.json -- \
  .venv/bin/python experiments/round-206/corpus.py \
    --root <clone of pallets/flask at 49943b5a94413a530761350f04e896f76e8d620e> \
    --corpus flaskdocs --extension "$CDG_FTS_EXTENSION" --out /tmp/flask.json
# same, with djangodocs and c896b3e536e55ca6cf55515b236ba11cfda072b0
```

Before any measurement the harness asserts the dataset manifest digest. Frozen
values: `afd3f992…e588` (flaskdocs), `840b3744…9efe` (djangodocs). Observed here:
identical, together with the query-plan digest, all four integrated arm byte
totals, all five pack arm totals, and all receipt commitment digests.

### R160 — four real Git cohorts (Executed in R237)

```bash
.venv/bin/python experiments/round-160/real_histories.py \
  --root <clone at pin> --corpus <cpython|bips|gitdocs|k8sdocs> \
  --extension "$CDG_FTS_EXTENSION" --out /tmp/<corpus>.json
```

Pins: `60403a5…` (CPython), `0d99ffd…` (BIPs), `777489f…` (Git), `cd5dc58…`
(Kubernetes). The harness asserts the dataset manifest before measuring
(`b385e695…`, `4108f00c…`, `bc37ab84…`, `971413e7…`) and then compares the
frozen query plan and every arm's bytes.

### R159 — full AP at 74,364 revisions (**Not executed here**)

```bash
# requires the NewsEdits AP database selected by experiments/round-136/download_source.py
.venv/bin/python experiments/round-159/physical_io.py \
  --source <newsedits root> --target 100000 --extension "$CDG_FTS_EXTENSION" --out /tmp/ap.json
```

The target 100,000 yields 74,364 revisions because the release exhausts at 12,841
eligible articles. The committed result is `experiments/round-159/results-74364.json`
(archived at `df2e30d`) and is audited by `audit.py` (M19–M21C); it was **not**
re-derived. Blockers: the NewsEdits database is not present, the download needs a
Google Drive selection step (`gdown`), and the run needs several GB and about an
hour. `validation/scope_matrix.py` records this as `NOT_RUN` with the probe output.

### R135 / R140 — external controls (**Not executed here**)

```bash
# R135: imports the WikECD package (not vendored)
.venv/bin/python experiments/round-135/layout_archive.py --root <corpus> --corpus <name> \
  --extension "$CDG_FTS_EXTENSION" --out /tmp/r135.json
# R140: needs a MonetDB 11.55.7 server on 127.0.0.1:50000, a JVM, Lucene 8.4.1 jars,
#       and a TimIR checkout at 90df24ba022f18280c30ffcf68fcbd0f4b7685a6
.venv/bin/python experiments/round-140/timir_component.py --root <corpus> --corpus <name> \
  --upstream <TimIR checkout> --classpath <lucene jars> --out /tmp/r140.json
```

Neither is runnable: `import pymonetdb` and `import WikECD` both raise
ModuleNotFoundError, and `java` is absent. Their committed results stay at the
"audited only" tier; `validation/scope_matrix.py` carries the probes.

## 3. Independent oracle (new in R237, Executed)

```bash
.venv/bin/python validation/native_oracle.py --root <clone> --corpus flaskdocs --out /tmp/o.json
```

A separately written oracle builds a native FTS5 snapshot (one row per active
revision, docid = generation) and ranks with SQL `bm25()` over `MATCH`; it imports
none of CDG's scorer, IDF, ledger or phrase-count code. It compares 160
(term / two-phrase AND / two-phrase OR) queries per corpus across four cutoffs,
plus document frequencies, plus a negative control that must detect a dropped hit.

## 4. Audit, tests, and the frozen identities

```bash
.venv/bin/python experiments/round-206/audit.py --out validation/evidence/audit/FINAL_RESULTS.json
.venv/bin/python validation/verify_evidence.py           # 7 cohorts, 7 receipt sets
.venv/bin/python validation/verify_reproduction.py --corpora <dir>
.venv/bin/python -m pytest -q experiments/round-206/tests   # 24 tests
```

`audit.py` exit codes: 0 all `MET`/`LOCATED`; 1 any `MISMATCH`/`FAIL`/`NOT FOUND`;
2 an unreadable input.

## 5. Corrections to `research/REPRODUCE.md`

| earlier statement | corrected |
|---|---|
| "The two SQLite extensions are committed as Linux x86-64 shared objects" | They never were: `*.so` is in `.gitignore`. Build them from source; `artifact/scripts/build_extensions.sh` does it offline and deterministically (`cdgfts.so` = `6e432d94…` on two independent builds, including from different include paths). |
| "Expected: `{"MET": 34, "LOCATED": 8}`" | The ledger has 44 claims: **36 + 8**. A16 added M21B and M21C without updating this line. Pinned by `test_audit_failclosed.py`. |
| "the script ... exits 0 either way" | It now fails closed (exit 1 on a defect, 2 on an unreadable input). |
| "Expected: `13 passed`" | There are 24 tests (13 formal + 11 fail-closed). |
| `git clone` of Django at `rev-parse HEAD` "must be c896b3e…" | Django's default branch has moved on; check out the pinned commit explicitly (`git switch --detach c896b3e…`). The harness asserts the pin, so a moved HEAD cannot silently change the corpus. |

## 6. What is *not* reproduced, stated plainly

* AP/NewsEdits at 74,364 revisions — **R237 only**; see §7, where R238 executes it.
* TimIR/MonetDB/Lucene and WikECD component baselines (no JVM, no MonetDB server, no WikECD package).
* The Docker image (no daemon or CLI in this environment). `artifact/docker-build-attempt.log` holds the attempt.
* Cold-cache or device-level I/O (no root instrumentation; the harness only reports process-accounted I/O).
* Independent human reproduction. Everything above is an automated re-execution by the same tooling.

---

# R238 (appended; nothing above was edited)

Base `200d50281825f96a5f7e1eb7260a2a47c5238f0d`, branch
`research/round-238-deadline-repro`. R238 supersedes R237 on two points — the AP
cohort now executes, and the reviewer archive is verified from its own extraction —
and leaves every other R237 statement standing.

## 7.1 AP acquisition

```bash
.venv/bin/pip install gdown
.venv/bin/python validation/acquire_ap.py --out corpora/ap \
    --receipt validation/evidence/ap-acquisition.json
```

Fails closed unless the decompressed database hashes to
`005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e` (observed:
425,648,128 B, 12,841 articles, 74,364 versions). `experiments/round-136/download_source.py`
is historical and raises `TypeError` against gdown 6.x (`remaining_ok` was removed).

## 7.2 Full re-execution

```bash
bash validation/r238_full_rerun.sh "$PWD/corpora" R238-C2   # six cohorts + two oracles
make -f artifact/Makefile ap                                # AP at 74,364 revisions
.venv/bin/python validation/verify_reproduction.py --corpora "$PWD/corpora"
```

Each cohort is a separate `run_record` id; ids are never reused, so a second
generation (`R238-C2-*`) sits beside the first (`R238-C1-*`) instead of replacing it.
Expected: `{"EXACT_MATCH": 29, "ORACLE_OK": 5}` on the AP-inclusive matrix, exit 0.
R159's AP run records no query-plan digest — that absence is a property of the R159
harness, reported as `plan_match: null`, not silently treated as a pass.

## 7.3 Archive

```bash
make -f artifact/Makefile reviewer-archive
make -f artifact/Makefile verify-archive
```

`verify-archive` builds the tarball, extracts it to a temporary directory, compares
eight pinned evidence files by digest inside and outside the archive, and runs the
extracted copy's own `smoke`. Receipt:
`validation/evidence/archive-verification.json`. It cannot re-execute a cohort: no
corpus data is in the archive.

## 7.4 Corrections to R237's text

| R237 statement | corrected by R238 |
|---|---|
| "The NewsEdits AP database is not present and is not obtainable in this environment" | not present, but obtainable: it is a public Google Drive release. R238 acquired it and executed the cohort. |
| "`make reproduce-all` exits 3 … AP not executed" | exits 0 when the database is present; exit 3 now means AP genuinely did not run. |
| reviewer archive "extracted to a different directory and run there" (one manual check) | now a repeatable fail-closed target, `make verify-archive`, plus a CI job. |
