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

The two SQLite extensions are committed as Linux x86-64 shared objects:

```
experiments/round-152/cdgfts.so   # cdg_count / cdg_length FTS5 functions, built from cdgfts.c
experiments/round-173/cdgbp.so    # block-addressable position decoder, built from cdgbp.c
```

Rebuilding them requires the SQLite amalgamation with FTS5 and the extension headers
(`sqlite3ext.h`), which are **not** present in this image; the committed binaries are what the
numbers were produced with. If you rebuild, record the SQLite version, because the extension ABI
is version-sensitive.

## 1. Audit the manuscript numbers (≈5 s, no network)

```bash
python experiments/round-206/audit.py
```

Writes `research/FINAL_RESULTS.json`. It re-derives 36 published numbers from the raw result
files and locates 8 more in committed artefacts. A `MISMATCH`/`FAIL` line is a claim defect; the
script prints one line per problem and exits 0 either way, so read its summary line.

Expected: `{"MET": 34, "LOCATED": 8}`.

## 2. Regenerate the figures (≈1 s, no network)

```bash
python experiments/round-206/figures.py
```

Writes the SVGs in `research/PAPER_FIGURES/` and `research/POSTER_FIGURES/` from committed JSON.
No plotting library is used; the SVGs are emitted directly. Expected: `FIGURES_OK` plus a file
list.

## 3. Run the correctness tests (≈1 s)

```bash
CDG_FTS_EXTENSION="$PWD/experiments/round-152/cdgfts.so" \
PYTHONPATH=experiments/round-206:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117 \
python -m pytest -q experiments/round-206/tests
```

Expected: `13 passed`. Eleven are the adversarial cases behind `FORMAL_CORRECTNESS.md`,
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

---

## 10. Joint representation programme (R207–R209)

Branch `research/round-207-joint-representation`. Corpora are rebuilt, not committed
(`experiments/round-207/.gitignore` excludes `corpora/`); the manifests record a SHA-256 per
revision so a result stays tied to the bytes it was measured on.

```bash
# 1. corpora (deterministic salted selection; manifests written next to the sqlite file)
python experiments/round-207/histories.py --corpus ap \
  --source external/newsedits/ap.db --out experiments/round-207/corpora/ap.sqlite \
  --families 120 --max-revs 8
git clone -q --filter=blob:none --no-checkout --depth 2000 \
  https://github.com/pallets/flask /tmp/flaskclone
python experiments/round-207/histories.py --corpus git --source /tmp/flaskclone \
  --out experiments/round-207/corpora/flaskdocs.sqlite --documents 40 --max-revs 8

# 2. arms, boundary study, adaptivity, figure
python experiments/round-207/run.py      --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-207/results-ap.json
python experiments/round-207/run.py      --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out experiments/round-207/results-flaskdocs.json
python experiments/round-207/boundary.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-207/results-boundary-ap.json
python experiments/round-207/boundary.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out experiments/round-207/results-boundary-flaskdocs.json
python experiments/round-207/adaptive.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-207/results-adaptive-ap.json
python experiments/round-207/adaptive.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out experiments/round-207/results-adaptive-flaskdocs.json
python experiments/round-207/pareto.py    # research/JOINT_FIGURES/joint-pareto.{svg,pdf,png}

# 3. tests
PYTHONPATH=experiments/round-207 python -m pytest -q experiments/round-207/tests   # 12 passed
```

Expected manifests: AP `e8c8cda5…feb7` (120 documents, 685 revisions, 3,263,876 B); Flask
`5f04b1b3…d93e` (40 documents, 273 revisions, 1,471,972 B) at `pallets/flask`
`49943b5a9441`.

Expected totals (byte-for-byte deterministic; re-running reproduces them exactly):

| corpus | baseline | independent | forced | joint | selective |
|---|---:|---:|---:|---:|---:|
| AP | 2,000,299 | 1,769,269 | 1,994,827 | 1,626,930 | 1,409,442 |
| Flask | 831,549 | 557,646 | 831,549 | 806,043 | 545,610 |

Wall clock: AP arms ≈ 90 s, Flask arms ≈ 30 s, boundary ≈ 10 s, adaptive ≈ 15–25 s.

Requirements: the pinned `zstandard` and `matplotlib` from
`research/requirements-publication.txt`. Nothing in this programme needs the FTS5 extension.

---

## 11. R211 audit and corrected foundation

```bash
# audit: boundary classification, decoder independence, phrase collisions,
#        accounting, admission contracts, robustness  (writes audit-<corpus>.json)
python experiments/round-211/audit.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-211/audit-ap.json
python experiments/round-211/audit.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out experiments/round-211/audit-flaskdocs.json

# corrected six-arm run (writes results-<corpus>.json)
python experiments/round-211/run2.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-211/results-ap.json
python experiments/round-211/run2.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out experiments/round-211/results-flaskdocs.json

# tests (17): boundary classes, decoder with a trap sequence, fresh-process decode,
#        forced digest collision, degenerate/unicode/truncated input, accounting
PYTHONPATH=experiments/round-211:experiments/round-207 \
  python -m pytest -q experiments/round-211/tests
```

Expected totals (complete archive: payload + vocabulary + phrase dictionary):

| corpus | baseline | independent | forced | joint | selective | retokenize |
|---|---:|---:|---:|---:|---:|---:|
| AP | 2,057,925 | 1,827,584 | 2,052,317 | 1,668,236 | 1,466,529 | 1,124,411 |
| Flask | 853,890 | 572,409 | 853,289 | 760,539 | 555,865 | 325,207 |

Boundary audit (strict token-interior): AP 936/9,222 = 10.15%; Flask 331/3,862 = 8.57%.
Wall clock: audit 5 s per corpus, arms 40 s (AP) / 13 s (Flask), tests 1 s.

## 12. R212–R216: accounting repairs, persistent archive, mechanisms, frontier

Corpora are the gitignored R207 subsets and the local AP NewsEdits database.

```bash
# R212 regression tests (10): each defect is demonstrated on R211, then fixed
PYTHONPATH=experiments/round-212 python -m pytest -q experiments/round-212/tests

# R213: freeze query sets, build the independent oracle, then build/measure 10 arms
python experiments/round-213/queries.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-213/frozen/queries-ap.json
python experiments/round-213/oracle.py --corpus experiments/round-207/corpora/ap.sqlite \
  --queries experiments/round-213/frozen/queries-ap.json \
  --out experiments/round-213/frozen/oracle-ap.json
python experiments/round-213/run.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir experiments/round-213/out-ap \
  --queries experiments/round-213/frozen/queries-ap.json \
  --oracle experiments/round-213/frozen/oracle-ap.json

# R213 tests (10): reconstruction, oracle parity for all arms, fresh-process reopen,
# corruption/truncation, FTS5 token equivalence, no vocabulary in source-only arms
PYTHONPATH=experiments/round-213:experiments/round-212 \
  python -m pytest -q experiments/round-213/tests

# R214: mechanisms and composition
python experiments/round-214/evaluate.py --corpus experiments/round-207/corpora/ap.sqlite \
  --source experiments/round-213/out-ap/arm-A.sqlite \
  --queries experiments/round-213/frozen/queries-ap.json \
  --oracle experiments/round-213/frozen/oracle-ap.json \
  --out-dir experiments/round-214/out-ap

# R215: budget sweep, combinations, Pareto frontiers
python experiments/round-215/frontier.py --corpus experiments/round-207/corpora/ap.sqlite \
  --source experiments/round-213/out-ap/arm-A.sqlite \
  --queries experiments/round-213/frozen/queries-ap.json \
  --oracle experiments/round-213/frozen/oracle-ap.json \
  --r213 experiments/round-213/out-ap/results-ap.json \
  --r214 experiments/round-214/out-ap/results-ap.json \
  --index-dir experiments/round-214/out-ap \
  --out experiments/round-215/out-ap/results-ap.json

# R216: generalization on larger AP NewsEdits (250 entries, 1,367 revisions)
python experiments/round-216/generalize.py --db external/newsedits/ap.db \
  --out-dir experiments/round-216/out-newsedits --entries 250 --instances 16
```

Replace `ap` with `flaskdocs` for the second corpus. Wall clock: R213 5.6 s shared
encoding + 0–7 s per arm and 2 min for all ten arms on AP; R214 17 s; R215 15 s;
R216 about 3 min. Database files are build outputs and are not committed.

## 13. R217–R218: physical budgets, large workload, temporal postings

```bash
# frozen workload (696 instances per corpus) and its independent oracle
python experiments/round-217/workload.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out experiments/round-217/frozen/workload-ap.json --per-family 24
python experiments/round-213/oracle.py --corpus experiments/round-207/corpora/ap.sqlite \
  --queries experiments/round-217/frozen/workload-ap.json \
  --out experiments/round-217/frozen/oracle-workload-ap.json

# physical budget ledger (floor, integrated vs separate, 5/10/20/40/60/100% caps)
python experiments/round-217/budget.py --source experiments/round-213/out-ap/arm-A.sqlite \
  --out experiments/round-217/out-ap/budget-ap.json

# temporal arms (six encodings), then the corrected benchmark
python experiments/round-218/temporal.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir experiments/round-218/out-ap
python experiments/round-217/bench.py --corpus experiments/round-207/corpora/ap.sqlite \
  --source experiments/round-213/out-ap/arm-A.sqlite \
  --queries experiments/round-217/frozen/workload-ap.json \
  --oracle experiments/round-217/frozen/oracle-workload-ap.json \
  --temporal-dir experiments/round-218/out-ap --index-dir experiments/round-214/out-ap \
  --out experiments/round-217/out-ap/results-ap.json --passes 2 --fts \
  --selective-json experiments/round-217/out-ap/budget-ap.json

# tests
PYTHONPATH=experiments/round-217:experiments/round-214:experiments/round-213:experiments/round-212 \
  python -m pytest -q experiments/round-217/tests
PYTHONPATH=experiments/round-218:experiments/round-213:experiments/round-212 \
  python -m pytest -q experiments/round-218/tests

# disjointness receipt for the R216 evaluation corpus
python experiments/round-217/overlap.py --dev experiments/round-207/corpora/ap.sqlite \
  --ev experiments/round-216/out-newsedits/corpus-newsedits.sqlite \
  --out experiments/round-217/out-ap/overlap-newsedits.json
```

Replace `ap` with `flaskdocs` throughout. Wall clock on AP: workload 1 s, oracle 25 s,
budget 90 s (48 builds), temporal 60 s, benchmark about 8 min for 13 arms × 2 passes.

## 14. R219–R223: corrected benchmark, temporal positions, and the cap frontier

Dependencies: `zstandard` and `pytest` only. Every command below is run from the repository
root with `PYTHONPATH` covering the rounds it imports:

```bash
export R219="experiments/round-219:experiments/round-218:experiments/round-217:experiments/round-214:experiments/round-213:experiments/round-212"

# positional archive variants (A-H, E2/E4/E8, I, J2/J4/J8) + component bytes
PYTHONPATH=$R219 python experiments/round-219/build.py \
  --corpus experiments/round-207/corpora/ap.sqlite --out-dir experiments/round-219/out-ap

# correctness: 25 adversarial tests (oracle, overlaps, reversions, cache invalidation)
PYTHONPATH=$R219 python -m pytest -q experiments/round-219/tests

# one arm at one byte budget; --driver runs a whole sweep in isolated processes
PYTHONPATH=$R219 python experiments/round-219/bench.py --arm pos-J8 --cache-mib 4 --passes 1 \
  --truth-path experiments/round-219/out-ap/truth-ap.json \
  --out experiments/round-219/out-ap/pos-J8-c4.json
PYTHONPATH=$R219 python experiments/round-219/bench.py --driver \
  --arms source_cold,source_lru,tf_compact,pos_compact,temporal-events,pos-A,pos-I,pos-E8,pos-E4,pos-J8,pos-J4 \
  --budgets 0,4,inf --passes 1 --truth-path experiments/round-219/out-ap/truth-ap.json \
  --out experiments/round-219/out-ap/cache-sweep.json
PYTHONPATH=$R219 python experiments/round-219/summarize.py \
  --parts experiments/round-219/out-ap/cache-sweep-parts experiments/round-219/out-ap/cache-sweep2-parts \
  --out experiments/round-219/out-ap/cache-summary.json

# FTS5 active-snapshot control, committed append, bigrams + planner
PYTHONPATH=$R219 python experiments/round-219/fts5_active.py
PYTHONPATH=$R219 python experiments/round-219/append.py --docs 6
PYTHONPATH=$R219 python experiments/round-219/bench.py --arm accel-bigram-temporal --cache-mib 4 \
  --passes 1 --truth-path experiments/round-219/out-ap/truth-ap.json \
  --out experiments/round-219/out-ap/accel-bigram-temporal.json

# frequency header vs position lists (R220 mechanism C)
PYTHONPATH=$R219 python experiments/round-219/tf_header.py

# physical cap frontier (seven caps x six selection policies, integrated layout, reopen check)
PYTHONPATH=$R219 python experiments/round-219/frontier.py --train-instances 100 --eval-instances 100

# long-history cohorts (NewsEdits 10/25/39 + synthetic 100/250) and frozen manifest
PYTHONPATH=$R219 python experiments/round-219/longhist.py --entries 12
PYTHONPATH=$R219 python experiments/round-219/frozen_manifest.py
```

Wall clock on this 2-CPU runner: tests 4 s, build about 3 min for 16 variants, the cache
sweep about 25 min (E8 and E4 at zero cache dominate), frontier about 6 min, longhist about
2 min, everything else under a minute. The E8/E4 zero-cache runs are the reason the sweep is
split into two driver invocations with the same parts directory.

## 15. Final sprint (R224–R232): projection, contracts, audit

```
python3 -m venv /tmp/v && /tmp/v/bin/pip install zstandard==0.25.0 pytest==9.2.0
/tmp/v/bin/python -m pytest -q experiments/round-224/tests         # 19 passed
/tmp/v/bin/python experiments/round-224/audit.py                    # recomputed audit
/tmp/v/bin/python experiments/round-224/proj.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir experiments/round-224/out-ap/k8 --arms P,P2 --checkpoint 8 --verify
/tmp/v/bin/python experiments/round-224/bench_proj.py --driver --arms pos_compact_fast,proj-P,proj-P2 \
  --budgets 0,4 --pos-dir experiments/round-224/out-ap/k8 \
  --out experiments/round-224/out-ap/projection-bench-k8.json
/tmp/v/bin/python experiments/round-224/contracts.py \
  --index experiments/round-224/out-ap/k8/proj-P.sqlite --out experiments/round-224/out-ap/contracts-P.json
```

Full package: `research/final/FINAL_REPRODUCE.md`. Method and results:
`research/rounds/round-224` … `round-232`.

## 16. R233–R245: term-sliced checkpoints and the advancement sprint

Dependencies: `zstandard==0.25.0` and `pytest==9.2.0` only, Python 3.12. Every command runs
from the repository root. The packaged form of this section is
`research/advancement/REPRODUCTION_PACKAGE/` (`run.sh`, `verify.sh`, pinned
`requirements.txt`, clean-environment check).

```bash
# 1. build and verify the four layouts on both corpora (independent token-stream oracle)
/tmp/v/bin/python experiments/round-235/slice.py --corpus experiments/round-207/corpora/ap.sqlite \
  --out-dir experiments/round-235/out-ap --layouts PB,SL1,SL4,SL16,SL64,SC --verify PB,SL1,SL16,SC
/tmp/v/bin/python experiments/round-235/slice.py --corpus experiments/round-207/corpora/flaskdocs.sqlite \
  --out-dir experiments/round-235/out-flaskdocs --layouts PB,SL1,SL16,SC --verify all

# 2. benchmark (own driver; 'proj-P' needs R224's k8 archive linked into the pos dir)
ln -sf ../../round-224/out-ap/k8/proj-P.sqlite experiments/round-235/out-ap/proj-P.sqlite
/tmp/v/bin/python experiments/round-235/bench_slice.py --driver \
  --arms pos_compact_fast,proj-P,slice-PB,slice-SL1,slice-SL4,slice-SL16,slice-SL64 --budgets 0,4 \
  --out experiments/round-235/out-ap/bench-slices-ap.json

# 3. output-sensitivity (R236): length-controlled, then real-corpus correlation
/tmp/v/bin/python experiments/round-236/lengthscale.py
/tmp/v/bin/python experiments/round-236/outsensitive.py

# 4. tests (64: 20 R235 + 19 R224 + 25 R219)
PYTHONPATH=experiments/round-224:experiments/round-219:experiments/round-213:experiments/round-214:experiments/round-217:experiments/round-218:experiments/round-212 \
  /tmp/v/bin/python -m pytest experiments/round-235/tests experiments/round-224/tests \
  experiments/round-219/tests -q
```

Wall clock: build+verify AP 2.5 min, Flask 20 s, benchmark 16 arm/budget processes ~4 min,
R236 ~35 s, tests 2 s. Expected: `PB` = 1,019,904 B (AP) and 274,432 B (Flask), 9,028,300 and
930,657 verification cells per layout with 0 diffs, parity 0 and false negatives 0 in every
arm. Results: `research/rounds/round-235`, `round-236`; synthesis
`research/advancement/RESEARCH_ADVANCEMENT_REPORT.md`.
