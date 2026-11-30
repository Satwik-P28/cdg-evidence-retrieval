# Manuscript: recommended sentence changes

Scope: **only** statements that newly executed evidence in R237 supports. Nothing
here adds a benchmark number, a novelty claim, a baseline win, or a timing
conclusion. Where R237 executed nothing, the manuscript text is left alone and
listed in §4.

Manuscript inspected: `research/paper/manuscript-v0.34.md` (606 lines). It is a
Markdown manuscript, not a LaTeX source; this round therefore **cannot verify the
"10 pages, official ACMSE template" formatting claim** — there is no `.tex` body to
measure, only generated table fragments in `research/TABLES/`.

## 1. Replacement: R206 validation paragraph gains the re-execution fact

**Current** (§4.38, third paragraph):

> The numbers below were produced in one environment (Python 3.12.3, SQLite 3.45.1, Git 2.43.0) and
> are in `experiments/round-206/`; `research/FINAL_RESULTS.json` re-derives every published figure
> from the committed JSON.

**Proposed**:

> The numbers below were produced in one environment (Python 3.12.3, SQLite 3.45.1, Git 2.43.0) and
> are in `experiments/round-206/`; `research/FINAL_RESULTS.json` re-derives every published figure
> from the committed JSON. An independent artifact run (R237) re-cloned both histories at the same
> pins and re-executed all four arms and all five pack arms: the dataset manifests, query plans,
> complete-archive bytes, source-payload bytes and receipt commitment digests were reproduced
> byte-exactly, from a source-built FTS5 extension.

**Evidence**: `validation/evidence/reproduction_matrix.json` rows `R237-C1-flask`,
`R237-C1-django` (verdict `EXACT_MATCH`, 4/4 arms + 5/5 packs, `dataset_match: true`);
`validation/cohort_manifest.json`; runs under `validation/evidence/runs/`.
**Why it is safe**: only restates executed facts; no number changes.

## 2. Addition: the independent native oracle result

**Current** (§4.38, drift paragraph, final sentence):

> A second, independently rebuilt native index reproduced all 192 and 144 `(cutoff, query)` rankings
> exactly (zero mismatches), and 36 receipts replayed through the marginal/quotient archive recovered
> 165 of 165 hit sources byte-exactly.

**Proposed**:

> A second, independently rebuilt native index reproduced all 192 and 144 `(cutoff, query)` rankings
> exactly (zero mismatches); an additional oracle written only as SQL over native FTS5 snapshots,
> importing none of the system's scorer, reproduced 160 further rankings per corpus across four
> cutoffs with zero score error and zero document-frequency disagreement, and recovered 165 of 165
> hit sources byte-exactly through 36 receipts replayed through the marginal/quotient archive.

**Evidence**: `validation/evidence/runs/R237-C1-oracle-flask/result.json` and
`…-django…` — 160 queries each, 979 and 974 ranked hits, `rank_mismatches: 0`,
`score_errors: 0`, 224 document-frequency checks with 0 errors, negative control
8/8 detected (`validation/native_oracle.py`). The 165/165 and 36-receipt figures are
the pre-existing R206 drift result, not re-measured here.

## 3. Replacement: the limitation sentence about independent reproduction

**Current** (§5):

> Independent human reproduction remains outstanding; the R206 reruns are automated re-executions on
> new data, not independent replication.

**Proposed**:

> Independent human reproduction remains outstanding; the R206 reruns are automated re-executions on
> new data, not independent replication, and R237 repeats that boundary: it ships a source-built
> artifact and a reviewer handoff, but no unaffiliated person has yet executed it.

**Evidence**: `validation/INDEPENDENT_REVIEW.md` (status PENDING); no reviewer
signature exists. Do not strengthen this sentence without one.

## 4. Statements deliberately left unchanged

| statement | why unchanged |
|---|---|
| 74,364-revision AP numbers (abstract, §4.12, §4.25, §4.27, §4.36) | Not re-executed. Input identity `e12f3c39…` and the two-arm receipt set are verified as committed artifacts only. |
| R140 TimIR/MonetDB/Lucene result and the quoted image digest | No JVM/MonetDB/upstream checkout here; nothing re-derived. |
| R135 WikECD percentages | WikECD package unavailable; the manuscript's own "not a tuned frontier" hedge stays. |
| "# remains 2-3x the compressed payload", "Git is 9.80%/15.68% smaller" | Re-executed byte-exactly, so unchanged; §1 above only adds that it was reproduced. |
| Any latency/IO claim | Five fresh builds exist (Gate 3) but arm order was fixed and no p99 sample exists; no sentence should be upgraded to a speed claim. |
| "See the [reviewer audit](acmse-reviewer-audit.md)" | The file exists; no change needed. |
| AI-assistance disclosure | Already explicit in `research/AI_RESEARCH_DISCLOSURE.md`; R237 does not weaken it. |

## 5. One factual note the authors should fix outside the sentence list

`research/REPRODUCE.md` claimed the SQLite extensions were committed binaries and
that the audit had 34 recomputed claims. Both were wrong (no `*.so` is tracked;
the ledger has 36 + 8 = 44). The file is corrected in this branch; if any earlier
manuscript version repeats those two statements, correct them the same way.
