# R224 — final audit and research graph

Recomputation over the committed JSON (`experiments/round-224/audit.py`, output
`out-ap/audit.json`). No number below is copied from an earlier report.

## What the R219 headline actually says

Source archive `arm-A.sqlite` = 1,122,304 B; complete archive = source + index.

| arm | index B | complete B | vs source | source of number |
|---|---:|---:|---:|---|
| pos_compact (R214) | 1,560,576 | 2,682,880 | +39.09% | cache-summary |
| pos-E8 | 1,056,768 | 2,179,072 | −5.84% | positions-ap |
| pos-I | 1,114,112 | 2,236,416 | −0.73% | positions-ap |
| pos-J8 | 1,773,568 | 2,895,872 | +58.03% | positions-ap |
| pos-A | 1,839,104 | 2,961,408 | +63.87% | positions-ap |
| tf_compact | 962,560 | 2,084,864 | −14.23% | cache-summary |

Recomputed: E8 vs pos_compact complete = **−18.78%** (report: −18.8%, correct);
E8 vs pos_compact index = **−32.28%** (report: −32.3%, correct); E8 vs arm A complete =
**−26.42%** (correct). The `+?` placeholder for tf_compact in the R219 table is −14.23%.

Two corrections to the R219 prose:

1. **"1.13× better on P95 than the best source control at an equal 4 MiB budget" is
   false.** At 4 MiB the source control is 101,787 µs P95 against pos_compact's 3,851 µs
   (**26.4×**). The 1.13× figure is pos_compact@4 MiB (3,851) against source_lru at
   *unlimited* memory (4,351): a different budget. At unlimited memory the source scan does
   win by 1.13×, which is the interesting result and was stated with the wrong budget.
2. **Arm E's storage number includes a TF header that the control does not carry.** Every
   R219 positional arm was built with `tf_header=True` (280,160 B of `tfvec`); the R214
   compact control has no such table. The −18.8% complete-archive comparison is therefore
   conservative, not inflated, and the header is not part of any win claimed here.

## Harness facts that change how earlier numbers must be read

* **A1 candidate/verified double count.** `bench.py:measure()` appends
  `st["candidates"] + st["candidates"]` and the same for `verified`. Every
  `candidates_median`/`verified_median` in `cache-summary.json` is 2× the per-query value.
  No conclusion in R219–R223 depends on those columns; the columns are wrong.
* **A2 flat charge for whole-term blobs.** `PosIndex._postings` charges an entire term's
  position blob as `charge_postings(rows=0)` = 64 B and the chain arms as
  `charge_positions(positions=0)` = 96 B. A 4 MiB budget therefore admits 65,536 arm-A
  entries against 13,180 terms: arms A/B/C/J are effectively uncapped at 4 MiB. Their
  bounded-memory numbers are not memory-bounded and must not be compared with charged arms.
* **A3 the control was charged for a bug.** `CompactArm.lookup` rebuilds
  `set(other_positions)` inside the loop over candidate positions. With that loop fixed
  (this round, `bench_proj.FastCompactArm`) the control's 4 MiB P95 falls from 3,851 to
  **1,833 µs**. R219's T3 comparison used the slower baseline, so its margin was pessimistic.
* **A4 what arm E actually does.** `PosIndex.term_vector` decodes the whole document
  checkpoint vector per (term, doc, revision) and then K−1 alignment and exception blobs.
  E8's 4 MiB decompress share (120,674 of 131,288 µs) is a per-document chain walk —
  120 active documents × 2 blobs per replayed revision — not a single expensive decode.
* **A5 what `max_replay` means.** It is `seq − checkpoint` in *revisions*. It bounds depth,
  not bytes: each replayed revision of arm E decodes a document-wide vector.
* **Stage accounting** closes: max |total − Σstages| over the 30 arm/budget rows is
  6,793 µs on `temporal-events@0` (6.3% of its total); for the positional arms the residual
  is under 1%. The stage table is not hiding an uncharged query phase.

## Holdout status (corrected)

`frozen/r219-manifest.json` claims a 20-document AP holdout. Recomputed:

* identical revision SHA-256 between dev (docs 0–99) and holdout (100–119): **0**
* identical token sequences: **0**
* token 5-gram Jaccard: **0.0065** (so "content disjoint" is exact-content disjoint, not
  near-duplicate freedom)

But the frozen workload's active snapshot is "every document at `min(c, last_seq)`", so
**696 of 696 instances contain at least one holdout document in their active set**. The
holdout was inside every AP measurement of R217–R223. It is a document-disjoint split; it
is not untouched validation, and this round does not claim it as such.

## Research graph

`FINAL_RESEARCH_GRAPH.md` records the mechanism graph. The structural conclusion:

* **Storage** is won by sharing the *document-level* edit transformation (R219-E: one
  alignment instead of per-occurrence shifts), because a shift changes every downstream
  position of every term.
* **Access** is lost by the same decision, because a document-level anchor makes a term
  query pay for the whole document.
* Every mechanism that fixed access (per-term chains J, blocked I, adaptive H) paid the
  storage back. R226 tests the one combination that had not been tried: keep the shared
  alignment, make the *read* term-specific.
