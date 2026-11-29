# FINAL_AUDIT — what the R219–R223 numbers actually support

Recomputation: `python experiments/round-224/audit.py` → `experiments/round-224/out-ap/audit.json`.

## Verified

| claim | recomputed | verdict |
|---|---|---|
| E8 complete archive vs pos_compact complete archive | 2,179,072 vs 2,682,880 = **−18.78%** | holds |
| E8 index vs pos_compact index | 1,056,768 vs 1,560,576 = **−32.28%** | holds |
| E8 vs arm A complete | 2,179,072 vs 2,961,408 = **−26.42%** | holds |
| tf_compact premium over source | −14.23% | fills the `+?` placeholder in the R219 table |
| stage table closes to the total | max residual 6,793 µs on temporal-events@0 (6.3%); positional arms <1% | holds |
| every ARMS arm parity 0, FN 0 on AP | yes | holds |

## Corrected

1. **Budget mismatch in the R219 verdict.** "1.13× better on P95 than the best source
   control at an equal 4 MiB budget" is wrong. At 4 MiB the source control is 101,787 µs
   P95 vs pos_compact's 3,851 (26.4×). 1.13× is pos_compact@4 MiB vs source at *unlimited*
   memory (4,351 µs). The unlimited-memory source win is real; the budget label was not.
2. **The compact control was charged for a bug.** `CompactArm.lookup` rebuilt
   `set(other_positions)` inside the candidate loop. Fixed: 4 MiB P95 3,851 → **1,833 µs**.
   Every R219 statement that compares against pos_compact understates the control.
3. **R219 positional arms carry a TF header the control does not.** 280,160 B of `tfvec`
   in every E/A/I row; the R214 control has none. The −18.8% complete comparison is
   conservative; no win in this sprint uses the header.
4. **The holdout was not untouched.** AP docs 100–119 share no revision hash and no token
   sequence with dev (5-gram Jaccard 0.0065), but all **696/696** workload instances include
   holdout documents in their active snapshot. Tier 2, not tier 4.
5. **`candidates_median` and `verified_median` are doubled** by `st[k] + st[k]` in
   `bench.measure`. No conclusion uses them; the columns are wrong.

## Accounting defects that limit earlier comparisons

* `PosIndex._postings` charges a whole-term position blob 64 B (`rows=0`), `_term_chain`
  96 B (`positions=0`). At 4 MiB that admits 65,536 entries for 13,180 terms: arms A/B/C/J
  are **effectively uncapped** at 4 MiB. Their bounded-budget rows are not memory-bounded
  and are excluded from this sprint's frontier.
* `max_replay` counts revisions, not records or bytes. Arm E's bound of 7 revisions still
  decodes a document-wide vector per revision, so a replay bound is not a work bound.
* `PosIndex.term_vector` decodes the document checkpoint per (term, doc, revision); with a
  1–2 term query that is 120–240 checkpoint decodes per query on AP.

## What survives as evidence

Storage: E8 < proj-P2 < proj-P < pos_compact < J8 < A (complete archive).
Latency at 4 MiB: pos_compact_fast 1,833 µs P95 < proj-P 4,561 < proj-P2 12,064 << E8 771,241.
Nothing in the positional space dominates; the storage winner is not the latency winner, and
the gap is now attributed to a single mechanism (document-wide anchor decode).

## Files re-derived, not trusted

`positions-ap.json`, `cache-summary.json`, `tf-header.json`, `frontier.json`, `accel-*.json`,
`append.json`, `fts5-active.json`, `longhist.json`, `frozen/r219-manifest.json`, plus the AP
corpus itself for the disjointness and active-set checks.
