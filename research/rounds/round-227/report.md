# R227 — bounded, query-addressable index reconstruction

`experiments/round-224/contracts.py`, output `out-ap/contracts-P.json`,
`out-ap/contracts-P2.json`. Measured per term query over the frozen AP workload (732 term
calls), no timing inside the measurement.

## Contracts compared (not chosen retrospectively)

| contract | definition | P (depth 1) | P2 (depth K=8) | pos_compact |
|---|---|---|---|---|
| maximum dependency depth | objects decoded in order before the first position | **2** (checkpoint, map) | **8** (checkpoint + 7 steps) | 1 |
| maximum replay steps | map applications per term query | **1** | 7 | 0 |
| compressed bytes activated per term query, no cache | every blob read for that term | median 174,065; max 177,718 | median 190,314; max 193,456 | one term blob |
| compressed bytes activated per term query, 4 MiB | after cache | median **0**; P95 709; max 4,045 | median 0; P95 71; max 3,220 | 0 (whole index resident) |
| logical positions returned | output | median 55 | median 55 | median 55 |
| bytes activated per returned position, no cache | ratio | **479** | 514 | — |

The interesting number is the last one. A constant bound on a whole query is not achievable
(the number of terms and candidates is unbounded), so the contract is stated additively:

```
activated(s) = O(1) document checkpoint + O(1) interval map + O(|output_t(s)|) exceptions
```

which for P is `2 + |exceptions|` blobs. With 120 active documents this is ≈174 KB per term
query at zero cache and ≈0 at 4 MiB. The additive term is *per active document*, not per
term output: the projection is byte-bounded but not term-local, and the contract says so
instead of hiding it in a ratio with a zero denominator.

## Admission experiment

The brief asks for a positional analogue of R151's bounded source-anchor admission: reject a
compressed dependency that violates the contract. Two admissions were measured, both
recorded in `out-ap/contracts-*.json` and in the P/P2 storage rows:

* **depth-bounded admission** (reject any representation whose chain exceeds depth 2):
  admits P, rejects P2's K−1=7 chains. Cost: +102,400 B index (P vs P2), i.e. 20.1% vs
  23.9% complete-archive saving survives.
* **byte-bounded admission** (reject any representation that activates more than 8 KB per
  term query at 4 MiB): both P and P2 pass, because the checkpoint and map are shared and
  cacheable; the binding constraint at zero cache is the document checkpoint count, which
  no per-revision rejection can remove.

Neither admission changes the 4 MiB ordering: a bound on activated bytes is not a bound on
time here, because the cache already removes almost all activation at 4 MiB and the
remaining cost is dict lookups and interval bisection over 120 documents.

## What this round establishes

1. A depth-1 term-addressable read of a shared alignment exists and is exact (19 tests,
   0 diffs over 4,602 checked term/revision pairs on the adversarial corpus, 0 diffs on AP
   and Flask).
2. The depth-1 form has a genuinely small dependency depth (2) and a *stated* additive
   activation contract, measured rather than asserted.
3. Depth is not the binding resource. Because the checkpoint is document-wide, the
   activation cost scales with the number of active documents, and that is what keeps the
   projection behind the compact control. A contract that bounds replay (which R219's
   checkpoint intervals already did) does not bound work.
