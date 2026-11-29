> **Superseded.** This note records the position before the round was run. The
> round was subsequently executed; see `report.md` and `claim-ledger.md` in this
> directory. The deferral reasons below are kept for the record and are answered
> by the measured results.

# R219–R223: what the R217/R218 evidence justifies, and what is deferred

The brief says to advance later rounds only when the previous results justify them. R217 and
R218 are complete and measured. This note records, for each later round, whether it was
started, what evidence would justify it, and what is known so far — rather than presenting
unfinished work as finished.

## R219 temporal positional compression — **not run**, and why

R217/R218 locate the remaining cost precisely: every structure without positions has a
P95 near 41 ms on AP, and the tail is phrase verification, not lookup. The current
positional control is already strong:

| control | complete bytes (AP) | median | P95 |
|---|---:|---:|---:|
| pos_compact | 2,682,880 | 2,188 µs | 12,463 µs |
| tf+pos | 3,645,440 | 909 µs | 11,191 µs |
| full positional (R213 E) | 19,927,040 | 3,303 µs | 13,090 µs |

So a temporal positional encoding must beat **2.68 MB at ~12.5 ms P95** to matter. R218
shows the mechanism that would make it possible: runs and event logs cut tf storage by
20–56% on identical data, and position lists are at least as redundant across revisions
(a localized insertion shifts every downstream position in a way that is exactly a
monotone offset). That is a concrete, falsifiable next experiment, with an obvious
failure mode already known from R211: equal token frequency does not imply equal token
positions, and a shift representation must be decoded back to exact absolute positions
before any phrase count is produced.

Deferred because it needs its own adversarial suite (insertions before every occurrence,
overlapping matches, reversions, empty revisions, collisions) and because this round's
budget is better spent making R217/R218 correct than starting a fourth encoding family.

## R220 minimum sufficient exact phrase evaluation — **partially measured**

* R214 already falsified fragment head/tail summaries as an exact verifier (33.7% of
  candidate fragments decided, 3 refuted).
* R217 adds the decisive measurement: `tf+pos` (exact positions for phrase queries) is
  909 µs median and 11.2 ms P95, while `tf_compact` alone has a 53 ms P95. The gap *is*
  the phrase-verification cost.
* Not yet measured: selected bigram postings, anchor-relative adjacency deltas, and
  per-term selective positions chosen by marginal cost. Those are the natural R220 arms.

## R221 resource-bounded selection — **controller built and swept, optimizer incomplete**

`experiments/round-217/budget.py` implements the physical controller the brief asks for:
bisection on the admission parameter, measurement of the finalized file, infeasibility
when the cap is below the measured floor, and an integrated-vs-separate comparison. It was
swept at 5/10/20/40/60/100% on both corpora. The greedy per-term policy is implemented
only for rare-term presence. Greedy marginal-latency-per-byte, local swaps, exact
optimization on small instances, and workload-trained selection are **not** implemented;
none is claimed.

## R222 external codecs and block execution — **not run**

All postings here are varint payloads inside zstd blocks, decoded in Python. No native
PISA/FastPFor/Stream-VByte control was built or run in this environment, so no claim is
made that any Python codec beats a native implementation. The measurements do support one
design conclusion without a native control: a codec that compresses more but forces
decoding every historical posting is unsuitable, because the temporal event arm already
pays a 41 ms P95 from replay alone (see the R218 report). Block pruning and skip
directories are future work.

## R223 frozen evaluation and promotion — **not run**

The R216 evaluation corpus turned out **not to be document-disjoint** from the development
corpus: 2 shared documents, 14 shared revision hashes (Jaccard 0.0054). Deterministic
selection by entry id did not establish disjointness, exactly as the brief warned. Before
any promotion claim on unseen data, the validation set must be re-selected by content
hash and re-frozen. The other requested corpora (CPython, Django, BIPs) are still absent
from this workspace.

## What is promoted from this round

Only what is measured:

1. temporal run-length and change-event encoding of tf postings (R218, both corpora,
   exact parity);
2. the physical budget controller and its ledger (R217);
3. the corrections: R215's nominal +5% was +24.8%, and R216's evaluation set overlaps the
   development set.

Everything else in R219–R223 is open and labelled as such.
