# Reproduce

Three levels, in increasing cost. Each level states what it actually verifies. Nothing here
requires a GPU, a service account, or a network connection except the two `git clone`s.

Verification status of everything in this repository is one of:

* **previously verified** — committed result files from earlier rounds (R129–R183).
* **newly verified** — produced by the R206 sprint in this branch, commands below.
* **pending** — designed but not executed (listed at the end).
* **unavailable** — cannot be executed in this environment (listed at the end).

## 0. Environment

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r research/requirements-publication.txt    # pytest==9.2.0, zstandard==0.25.0
```

Pinned versions actually used for the R206 numbers: Python 3.12.3, SQLite 3.45.1, zstandard
0.25.0, Git 2.43.0, Linux x86-64.

The two SQLite extensions are built from source; **no shared object is committed** (`*.so` is in
`.gitignore`, and this document previously claimed otherwise — corrected in R237):

```
experiments/round-152/cdgfts.c    # cdg_count / cdg_length / native token stream, FTS5 extension
experiments/round-173/cdgbp.c     # block-addressable position decoder, ctypes, no SQLite linkage
```

Build them offline against the vendored SQLite 3.45.1 amalgamation:

```bash
make -f artifact/Makefile extensions     # verifies the amalgamation SHA-256, compiles, smoke-loads
```

The extension ABI is SQLite-version-sensitive: load them only with SQLite 3.45.1 (the verified
environment), and record the compiler and binary digest if you rebuild. Repeat builds from the
same pinned inputs were byte-identical here (SHA-256 `6e432d94…` for `cdgfts.so`).

## 1. Audit the manuscript numbers (≈5 s, no network)

```bash
.venv/bin/python experiments/round-206/audit.py --out validation/evidence/audit/FINAL_RESULTS.json
.venv/bin/python validation/verify_evidence.py     # seven cohort identities + seven receipt sets
```

The audit re-derives 36 published numbers from the raw result files and locates 8 more in
committed artefacts. **It now fails closed** (R237): exit 0 only when every claim is
`MET`/`LOCATED`, exit 1 on any `MISMATCH`/`FAIL`/`NOT FOUND`, exit 2 when an input cannot be read
or parsed. `--out` keeps the committed `research/FINAL_RESULTS.json` untouched.

Expected: `{"MET": 36, "LOCATED": 8}`. This document said 34 until R237; the ledger has 44
claims because A16 added `M21B` and `M21C` (the 10.39% fixed-revision figure and the 28.50%
quotient figure) without updating this line. The raw ledger is authoritative; no result file was
edited. `experiments/round-206/tests/test_audit_failclosed.py` pins the count and the exit codes.

## 2. Regenerate the figures (≈1 s, no network)

```bash
python experiments/round-206/figures.py
```

Writes the SVGs in `research/PAPER_FIGURES/` and `research/POSTER_FIGURES/` from committed JSON.
No plotting library is used; the SVGs are emitted directly. Expected: `FIGURES_OK` plus a file
list.

## 3. Run the correctness tests (≈1 s)

```bash
CDG_FTS_EXTENSION="$PWD/artifact/build/cdgfts.so" \
PYTHONPATH=experiments/round-206:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117 \
.venv/bin/python -m pytest -q experiments/round-206/tests
```

Expected: `24 passed`. Eleven are the adversarial cases behind `FORMAL_CORRECTNESS.md`,
plus the LaTeX table-structure and poster-ledger consistency checks:
identical contents, active/inactive revisions, tiny child with a large parent, Unicode/NFC/NFD,
overlapping phrases, ranking ties, quotient multiplicity, corrupted frame, tampered receipt,
interrupted append, deterministic bytes.

## 4. Re-run the new-corpus validation (≈6–12 min, network for the clones)

The corpora are Git histories; their blobs are **not** redistributed. Clone them at the pinned
commits and point the harness at the checkout:

```bash
git clone --filter=blob:none --no-checkout https://github.com/django/django /tmp/corpora/django
git clone https://github.com/pallets/flask /tmp/corpora/flask
git -C /tmp/corpora/django rev-parse HEAD   # must be c896b3e536e55ca6cf55515b236ba11cfda072b0
git -C /tmp/corpora/flask  rev-parse HEAD   # must be 49943b5a94413a530761350f04e896f76e8d620e

python experiments/round-206/corpus.py --root /tmp/corpora/django --corpus djangodocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-206/results-djangodocs.json
python experiments/round-206/corpus.py --root /tmp/corpora/flask --corpus flaskdocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-206/results-flaskdocs.json
```

Each run prints `ARM_DONE=<arm>` four times and then a JSON line. It verifies, per arm: every
retained revision reconstructed byte-exactly against its Git/blob digest, every native ranking
comparison, every receipt replay, and byte totals from `dbstat` plus the sidecar.

Expected (exact integers, deterministic):

| corpus | manifest SHA-256 | marginal/revision total |
|---|---|---|
| djangodocs | `840b374436bfa1d5367e487395b2534db8e909c1d64a27eb845144e636fe9efe` | 6,834,858 B |
| flaskdocs | `afd3f992b3cb0e602c50d6e823b764b412931c5f09467011ce02188fd6f4e588` | 3,383,025 B |

Byte totals must match exactly; latencies will not (see `NEGATIVE_RESULTS.md` on timing
variance). The manifest digest is asserted by the harness: if the collector rule or a pinned
commit changes, the digest changes and the comparison is invalid.

## 5. Re-run the drift study (≈2–4 min)

```bash
python experiments/round-206/drift.py --root /tmp/corpora/django --corpus djangodocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-206/results-drift-djangodocs.json
python experiments/round-206/drift.py --root /tmp/corpora/flask --corpus flaskdocs \
  --extension experiments/round-152/cdgfts.so --out experiments/round-206/results-drift-flaskdocs.json --archive
```

`--archive` also builds the marginal/quotient archive and replays receipts through it (Flask
only, to keep the run short). Expected: `DRIFT_OK <corpus>`, with `oracle_mismatches: []`.

## 6. Reproduce a manuscript table end to end

The audit in step 1 is the table check. To inspect any single row:

```bash
python -c "
import json; d=json.load(open('experiments/round-160/results-gitdocs.json'))
for k,v in d['policies'].items(): print(k, v['total_archive_bytes'], v['source_payload_bytes'])
"
```

Every table in `research/PUBLICATION_EVIDENCE.md` names its source file; every numeric row in
`research/PAPER_CLAIM_LEDGER.md` is either recomputed by the audit or located by it.

## What this does **not** reproduce

* **Hosted CI.** Earlier rounds ran on GitHub Actions and their artefacts cannot be downloaded
  from this environment (no token). Those results are **previously verified** only in the sense
  that their committed JSON is audited; the CI claim is never re-derived.
* **Independent human reproduction.** Every command above is an automated rerun by the same
  tooling that produced the result. That is not independent replication, and the paper must not
  describe it as such.
* **Cold-cache or device-level IO.** Requires root-level instrumentation.
* **AP at 74,364 revisions.** Re-running the full AP cohort needs the NewsEdits download and
  roughly an hour of the original runner; it was **not** re-executed in this sprint.
* **PISA / FastPFor / full TimIR / WikECD parity.** Not executed here.
* **The poster's R194–R196 experiments.** They do not exist in the repository; see
  `research/POSTER_FIGURES/README.md`.

## Pending and unavailable, stated plainly

| item | status |
|---|---|
| AP 74,364 re-run in this environment | pending |
| cross-corpus transfer of a *fitted* rejection policy | pending, not attempted |
| non-root cold-cache measurement | unavailable |
| physical device IO counters | unavailable |
| full TimIR deployment parity | unavailable in this sprint |
| independent human reproduction | unavailable (no second person) |
| SciFact/QASPER poster measurements (R194–R196) | **absent** |

## 7. Poster evidence (R95, R98, R194–R196)

The poster rounds live on their own branches and are consolidated here. Their artefacts and status:

| round | artefact on this branch | how to check it |
|---|---|---|
| R95 | `research/rounds/round-95/report.md` | aggregates transcribed; CI run 44457395997 |
| R98 | `research/rounds/round-98/report.md` | aggregates transcribed; CI run 44458788401 |
| R194 | `research/rounds/round-194/hosted-qasper.json` | recomputed |
| R195 | `research/rounds/round-195/hosted-qasper.json` | recomputed |
| R196 | `research/rounds/round-196/hosted-19[67]-*.json` (4 files) | recomputed |

```bash
python experiments/round-206/poster_metrics.py        # 60 assertions against the committed values
python experiments/round-206/manuscript_figures.py    # 7 figures, SVG + PDF + 300 dpi PNG
python experiments/round-206/tables.py                # TABLES/paper-tables.tex, poster-tables.tex
```

The hosted jobs are reproduced by the committed workflows
`.github/workflows/cdg-r95-dual-binding.yml`, `cdg-r98-qasper-tight-budgets.yml`,
`cdg-r194-shared-evidence.yml`, `cdg-r195-bounded-layout.yml`, `cdg-r196-triple-budget.yml`, against
SHA-pinned SciFact and QASPER downloads. They are **not** re-run here: the corpora are large
downloads, the runs are CI-scale, and the results already exist as committed JSON.

**What is not recoverable:** the original Actions log archives. `GET
/repos/<owner>/<repo>/actions/runs/<id>/logs` returns `403 Must have admin rights to Repository`
without a token, so R95 and R98 cannot be re-derived from their logs. Their per-seed and per-budget
aggregates are typed from the committed reports, which printed them from the hosted job, and are
labelled **transcribed** in `POSTER_METRICS.json`. They are verified hosted aggregates, not raw
per-query results, and no claim in the poster requires more than the aggregate.

## 8. Check that the tables are well formed

`pdflatex` is not installed in this workspace, so the `.tex` files are not compiled here. They are
generated from the same JSON as the figures, and `experiments/round-206/tests/test_formal.py`
includes a structural check that every `\begin{tabular}` has a matching `\end{tabular}`, every
`\begin{table}` a matching `\end{table}`, and that line-ending `\\` counts match row counts. Compile
them in your own TeX installation before submission.

### Poster-round regression tests

The recovered branches carry their own unit tests; all pass here.

```bash
PYTHONPATH=experiments/round-95:experiments/round-98:experiments/round-194:experiments/round-195:experiments/round-196 \
python -m pytest -q experiments/round-95 experiments/round-98 experiments/round-194 experiments/round-195 experiments/round-196
# 26 passed

PYTHONPATH=experiments/adaptive:experiments/round-196 python -m pytest -q experiments/adaptive
# 3 passed (needs scikit-learn; the hosted R205 planner is still unverified)
```

The full regression this sprint ran: **63** tests over R179–R183 plus R206 (50 + 13), **26** over the
poster rounds, and **3** adaptive-planner tests — 92 passed, 0 failed.

### R238: the AP cohort and the referee archive

`research/rounds/round-238/report.md` records the run. Summary of what changed:

* **AP is executable.** `validation/acquire_ap.py` fetches the public NewsEdits AP
  release and refuses a database that does not hash to the frozen `SOURCE_SHA`.
  All four AP arms at 74,364 revisions re-executed byte-exactly (245,412,623 /
  182,743,823 / 219,925,031 / 157,256,231 B).
* **Every executable cohort re-ran** from fresh pinned checkouts: Flask, Django,
  CPython, BIPs, Git, K8s, plus the independent oracle. Byte totals and receipt
  commitments matched; the four R160 dataset digests were recomputed from the
  checkouts, not read from the result files.
* **The referee archive verifies itself**: `make -f artifact/Makefile verify-archive`
  builds it, extracts it elsewhere, compares pinned evidence by digest and runs the
  extracted copy's own `smoke`.

Unchanged: no manuscript number needed correction, the external baselines and the
container image are still not run, and independent human reproduction is still
outstanding. R238 is automated re-execution by the author's tooling.
