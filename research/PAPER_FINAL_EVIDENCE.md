# Paper: final evidence package

**Status: manuscript-ready.** Every number below is produced by a committed artefact and
re-derived by a script in this repository; nothing is projected, averaged across configurations, or
carried over from prose. Figures are in `PAPER_FIGURES/` (SVG, PDF, 300 dpi PNG, 3.35 in single
column / 6.9 in double column), tables in `TABLES/paper-tables.tex`.

The register in `PUBLICATION_EVIDENCE.md` lists all fifteen corrections this sprint made, including
the ones that weaken the paper. Read §8 first if you are deciding what to claim.

---

## 1. What is measured, and what is not

The object is a **transactional revision archive** that must answer exact lexical queries against
any historical snapshot *and* reconstruct the exact source bytes of any retained revision, under
byte budgets it enforces itself.

Measured: complete finalized archive bytes (SQLite file plus source sidecar, after `VACUUM` with the
WAL checkpointed), exact byte reconstruction, native-FTS5 ranking parity, logical decoded-byte
amplification, activated compressed-frame amplification, receipt replay, and historical evidence
drift on real commit ancestry.

Not measured: answer correctness, hallucination rate, semantic relevance, physical device IO, cold
cache behaviour, wall-clock superiority, or human relevance judgements. Recall figures count whether
an expert-annotated evidence document or paragraph was retrieved — never whether an answer was right.

---

## 2. The complete archive is index-dominated (R159, R160, R206)

| corpus | snapshot / revision | marginal / quotient | saved | source |
|---|---:|---:|---:|---|
| AP full (74,364 revisions) | 245,412,623 | 157,256,231 | **35.92%** | R159 |
| CPython | 8,601,555 | 4,975,688 | 42.15% | R160 |
| BIPs | 7,033,959 | 4,611,175 | 34.44% | R160 |
| Git sources | 8,440,385 | 5,242,971 | 37.88% | R160 |
| Kubernetes docs | 2,912,939 | 2,094,000 | 28.11% | R160 |
| **Django docs (new)** | 11,779,776 | 6,834,858 | **41.98%** | R206 |
| **Flask docs (new)** | 5,070,188 | 3,383,025 | **33.28%** | R206 |

Feature-matched quotient effect on the full AP corpus: 13.95%; combined reduction 35.92%. Small-cohort
AP: 34,087,402 → 21,829,535 (35.96%), quotient effect 14.14%.

**The mechanism, and the paper's central claim.** On Django the marginal payload is 1,018,506 B,
while the positional FTS index is 5,361,664 B and metadata 421,888 B. Halving the source payload
moves the complete archive by 41.98%, not by 50%; the residual is retrieval structure. On Flask the
FTS index is 2,199,552 B against an 818,897 B payload. Any claim that a better codec halves such an
archive is false by inspection, and this is why the paper's headline is index dominance rather than
compression ratio.

Verification across these arms: 337,492 exact source checks on AP nested cohorts, 7,180 on the four
Git histories, 621 + 609 per arm on the new corpora; 2,048 + 5,120 + 320 × 4 ranking comparisons;
zero observed score error anywhere.

---

## 3. Native Git packs: smaller, but with a much worse worst case (R206)

On the frozen R132 **source** schema (no positional index, no quotient), which is the only schema in
which both sides are the same object:

| arm | Django B | Flask B | max decode Django | max decode Flask |
|---|---:|---:|---:|---:|
| CDG bounded anchor | 7,344,128 | 3,776,512 | **2.1076×** | **2.3223×** |
| git pack depth 1 | 6,624,082 | 3,184,306 | 2.8127× | 4.9020× |
| git pack depth 8 | 6,380,199 | 2,758,620 | 11.3548× | 10.8220× |
| git pack depth 50 | 6,375,930 | 2,750,129 | 25.5357× | 23.2800× |

Git is 9.80% / 15.68% smaller at depth 1 and 13.18% / 27.18% at depth 50. **The paper must say this
plainly**; no storage superiority is claimed. What the bounded policy provides is a *contract*: a
request is admitted only if its logical decoded bytes are ≤ **2.5×** and its activated
compressed-frame bytes ≤ **1.5×** the requesting source. The measured maxima above (2.11×, 2.32×)
are observations inside that contract, not the contract itself, and must never be presented as a
mathematical guarantee of 2.33×.

Scope guard: these percentages describe source archives on the R132 schema. They are **not**
transferable to the integrated archive totals of §2 and must not be quoted against them.

---

## 4. Historical evidence drift is real, and its denominators matter (R206)

Real first-parent ancestry; queries are lexical probes selected deterministically from the first
cutoff's own vocabulary — **source-derived synthetic probes, not observed user queries and not
relevance labels**. Span rule: frozen R138 (first non-empty line containing the exact casefolded
phrase under word boundaries).

| corpus | cutoff | cited occurrences | extractable spans | spans absent | docs out of top-10 | queries reordered |
|---|---:|---:|---:|---:|---:|---:|
| Django | 159 | 507 | 504 | 37 (7.34%) | 19 (3.7%) | 48/64 |
| Django | 379 | 507 | 504 | 14 (2.78%) | 16 (3.2%) | 48/64 |
| Django | 488 | 513 | 510 | 7 (1.37%) | 9 (1.8%) | 27/64 |
| Flask | 38 | 328 | 325 | **213 (65.54%)** | **131 (39.9%)** | 45/48 |
| Flask | 199 | 325 | 320 | 175 (54.69%) | 107 (32.9%) | 43/48 |
| Flask | 426 | 325 | 319 | 101 (31.66%) | 71 (21.8%) | 41/48 |

Two denominators, never interchanged: 328 Flask citations contain 325 spans in which a matching
line can be located at all; 213 of *those* are gone. Separately, 396 of 507 Django cited revisions
changed bytes while only 37 lost the line — **changed bytes are not missing evidence**.

Controls: a second, independently rebuilt native index reproduced all **192** Django and **144**
Flask `(cutoff, query)` rankings with **zero mismatches**; 36 receipts replayed through the
marginal/quotient archive recovered **165 of 165** hit sources byte-exactly, and all 159 hits with an
extractable span contained it (the other 6 have no single matching line under the frozen rule and are
counted, not hidden).

Reading: drift tracks edit pressure, not corpus size. Flask's docs were rewritten wholesale; Django's
mostly grow by adding files. Both lose cited lines, and Flask loses the *document* from the top ten
in up to 39.9% of historical citations.

---

## 5. Correctness: what is proved and what is assumed

`FORMAL_CORRECTNESS.md` states six propositions with their proofs and the adversarial tests that
exercise them (`experiments/round-206/tests/test_formal.py`, **13 passed**).

| # | proposition | status |
|---|---|---|
| P1 | Exact reconstruction given a lossless codec | proved |
| P2 | Logical decoded-byte bound (admission inequality, 2.5×) | proved |
| P3 | Compressed-frame activation bound (1.5×) | proved |
| P4 | Ranking equivalence under the query contract | proved for statistics, verified for scores |
| P5 | Active multiplicity in quotient indexing | proved |
| P6 | Receipt integrity under replay | proved for tamper detection only |
| P7 | Atomic visibility | proved for the tested failure model |

Assumptions that carry the integrity claims and are **not** discharged by measurement: SHA-256 as
source identity; receipts as digest *commitments* that authenticate only against an externally
retained head (R144), not signatures; cooperating writers with generation ordering, with process
death tested and power loss not.

Finite tests confirm the propositions on concrete cases. They are not a proof of the propositions,
and the paper must not present them as one.

---

## 6. Negative results the paper keeps

1. **Content-quotient indexing costs bytes on documentation histories**: +0.96% (Django), +2.30%
   (Flask); it also increases size on Git, BIPs and Kubernetes in R160 and gains only on CPython
   (≈literal revisions). R150's CLARK result is +1.51%. The storage case for quotient indexing is
   highly redundant news-like revisions, not documentation.
2. **Native Git packs are smaller** than the bounded archive on every corpus measured (§3).
3. **Source compression cannot halve an index-dominated archive** (§2).
4. **Workload-trained positional selection fails on held-out phrases** (R139/R181): the trained
   point is beaten by a query-independent complete pair index on unseen phrases. "Held-out" means
   held-out queries inside seen corpora.
5. **Rejection benefit does not require corpus tuning**, but it is measured on two English news
   corpora plus two documentation corpora; that is a boundary, not a universality claim.

---

## 7. Closest prior art

From `RELATED_WORK_MATRIX.md`, with implementation identities verified for the reference list:

* **TimIR** (Staudinger et al.) already reconstructs sparse historical rankings and verifies them by
  result-list hash. R140 reproduced its pinned scoring SQL on MonetDB/Lucene: 576/576 exact ordered
  name matches with maximum common-score discrepancy 0.000587771 / 0.000800752. That is a
  *component* reproduction, not the deployed service, and no claim is made that CDG improves TimIR's
  rank quality, size or speed.
* **WikECD** (Verma, Setia, Demartini, ACM TWEB 20(3):1–27, 2026, DOI 10.1145/3787449; PyPI
  `wikecd` 0.1.1) solves revision partition/compression with dynamic intervals. R135 measured its
  published default artefacts at 24.9–57.9% more-reducible total archive bytes than CDG, with both
  tested settings producing almost entirely literal anchors; this is **not** a tuned WikECD frontier
  and no Wikipedia-native corpus was tested.
* **Git** packfiles (depth/window) are the strongest reproducible storage baseline here and win on
  bytes.
* Berberich et al. (SIGIR 2007) and He & Suel (SIGIR 2012) preclude novelty claims for temporal
  retrieval and versioned positional index compression.
* R196's compact independent layout is the strongest *evidence-layout* baseline in the poster
  programme and beats every grouped layout (see `POSTER_FINAL_EVIDENCE.md`).

No claim of complete-system superiority over TimIR, WikECD or Git appears anywhere in this package.

---

## 8. Limitations to state in the paper

1. **No independent human reproduction.** All reruns are automated re-executions of the same code by
   the same tooling on new data. Two CI runners on different CPUs are still a re-execution.
2. **No cold-cache or device-level IO.** R159 reports process-accounted `read_bytes` and
   `write_bytes`; `POSIX_FADV_DONTNEED` does not establish a cold cache, and no root or block-device
   instrumentation was available.
3. **Corpus coverage**: English technical documentation, news revisions, four Git repositories and
   two QA corpora. No non-English, no non-text, no user queries.
4. **Query probes are source-derived** in the drift study; they measure the mechanism, not observed
   demand.
5. **AP chronology is synthetic** (R136/R159); R160 and R206 use real first-parent order, and neither
   tests whole-commit atomicity or deleted/new paths.
6. **The AP 74,364-revision scale point was audited from committed JSON**, not re-executed this
   sprint.
7. **CI artefacts other than the ones committed** were unreachable (HTTP 403 without repository admin
   rights), so no number depends on them.

---

## 9. Reproducing this package

```bash
python experiments/round-206/audit.py              # writes research/FINAL_RESULTS.json
python experiments/round-206/poster_metrics.py     # poster ledger, 60 checks
python experiments/round-206/manuscript_figures.py # SVG/PDF/PNG, two-column sizes
python experiments/round-206/tables.py             # research/TABLES/*.tex
CDG_FTS_EXTENSION="$PWD/experiments/round-152/cdgfts.so" \
PYTHONPATH=experiments/round-206:experiments/round-159:experiments/round-153:experiments/round-151:experiments/round-147:experiments/round-137:experiments/round-132:experiments/round-131:experiments/round-120:experiments/round-119:experiments/round-117 \
python -m pytest -q experiments/round-206/tests    # 13 passed
```

Corpora: Django at `c896b3e536e5`, Flask at `49943b5a9441` (both blob-filtered clones). The archive
runs are CPU-minutes each, not seconds; `REPRODUCE.md` has the exact commands and expected totals.
