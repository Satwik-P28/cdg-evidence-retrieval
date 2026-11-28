# R210 — Not run: the promotion gate fails on two of eight criteria

R210 was specified as the real-corpus validation stage: freeze promising configurations,
then measure the complete battery (archive bytes, region split, depth, amplification,
latency, RSS, append, discrepancies) on seven established corpora plus one unused
non-documentation corpus.

It was **not run**, and this note records why, so that the omission is a decision rather
than an oversight.

## Gate evaluation

| # | gate | status | evidence |
|---|---|---|---|
| 1 | all source reconstruction checks pass | **pass** | 685/685 AP, 273/273 Flask, every arm, every revision |
| 2 | all supported phrase-frequency checks pass | **pass** | every $m=1\ldots8$, every revision, brute-force oracle, 0 mismatches |
| 3 | historical ranking parity passes | **not tested** | R207–R209 measured no retrieval; query cost is modelled, not observed |
| 4 | logical reconstruction bounds enforced | **pass** | anchors capped at 1.5×; measured maxima 2.46× and 2.41× ≤ 2.5× |
| 5 | complete physical archive savings measured | **partial** | component costs only; no SQLite container, WAL, or page slack |
| 6 | all metadata and auxiliary structures charged | **pass at component level** | 16 B/revision, 8 B/pointer, tape, windows, literals all charged |
| 7 | survives the strongest feature-matched baseline | **split** | AP −20.34% vs independent anchors; Flask −2.16% |
| 8 | generalizes beyond the development corpus | **fail** | the mechanism is −18.67% on news and −3.07% on docs |

Two gates fail outright (3 untested, 8 failed) and two are partial. The brief's rule is to
run the later stages only when the earlier results justify them; a mechanism that fails
generalisation on the second corpus it is tried on does not justify a seven-corpus
validation battery.

## What would change the decision

The failure is structural and identified (R208): documentation edits are punctuation-shaped,
so a token-aligned segmentation demotes 4.27 blocks per revision and inflates literals by
473%. Two concrete repairs would be worth testing before any validation run:

1. **Punctuation-aware cells.** Cut at *token or separator* boundaries, so a changed comma
   does not demote a whole block. Predicted effect: lower demotion rate on docs, at the cost
   of a larger opcode alphabet.
2. **Mixed segmentation per revision.** Store the byte-optimal script and derive the tape
   only where the script happens to be token-clean, falling back to a stored tape elsewhere.
   This is a per-revision decision like R209's rule and would be exact by the same argument.

Either is a small experiment on the existing harness; neither requires new corpora. If one
lifts Flask above the 5% gate against independent anchors, R210 becomes justified and the
full battery — including ranking parity, latency, RSS and append — should then be run.

## What must not be done

* Do not report R207–R209 as complete-archive savings. They are payload component costs.
* Do not run the validation battery on the current mechanism to "see": it would spend the
  budget on a configuration already known to fail generalisation.
* Do not add these results to either manuscript. The paper and poster packages are frozen
  and unchanged by this branch.
