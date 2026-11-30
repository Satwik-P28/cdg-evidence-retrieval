# HYBRID_REPRESENTATION_REPORT.md — R242

Raw evidence: `raw/hybrid-cpython.json`, `raw/hybrid-bips.json`,
`raw/hybrid-flaskdocs.json`. Code: `experiments/round-242/hybrid.py`. Table:
`tables/hybrid.csv`.

## 1. Question

L14 asked whether a representation that keeps shared content-defined chunks *and*
bounded local deltas can close the gap between individually addressable CDC (larger
than CDG) and whole-store compression (smaller but not pointwise readable). The hybrid
is an exploratory composition, not part of the manuscript's evaluated policy.

Five admission conditions were fixed before the run: exact reconstruction, a
one-hop-only delta chain, both frozen pointwise budgets checked at append time, all
dependencies available at append time, and admission only if the result is smaller
than both parents.

## 2. Design

For one-hop transitions within a document, the writer compares three options: keep the
new revision's chunks in individual frames, replace them with a dictionary-compressed
delta against the previous revision, or leave the previous revision's frame untouched.
A delta is taken only when all of the following hold:

* `10000·(|old|+|new|) ≤ 25000·|new|` (250% activation bound);
* `10000·(|payload|+|full_old|) ≤ 15000·|full|` (150% delta bound);
* `|payload| + 5 < 4·n_chunks + 4 + freed`, where `freed` is the uncompressed size of
  chunks whose last reference the delta removes.

Chunks that become unreferenced are freed before the image is materialized, so their
bytes are not charged. Every cell is then reconstructed from the serialized image.

The grouped-16 configuration is excluded: the hybrid is defined only for independently
addressable frames, and grouping would destroy the one-frame-per-chunk accounting that
makes the delta decision meaningful. The excluded cell is recorded in the generator's
history, not silently dropped.

## 3. Result

| corpus | cell | plain CDC B | hybrid B | change | CDG B | deltas | admitted |
|---|---|---:|---:|---:|---:|---:|---|
| cpython | gear-1024 | 1,601,381 | 1,457,431 | −9.0% | 779,812 | 146/355 | no |
| cpython | gear-4096 | 2,255,102 | 1,719,217 | −23.8% | 779,812 | 133/355 | no |
| cpython | fixed-4096 | 3,994,605 | 2,734,687 | −31.5% | 779,812 | 155/355 | no |
| bips | gear-1024 | 1,526,729 | 1,321,581 | −13.4% | 607,847 | 160/395 | no |
| bips | gear-4096 | 1,987,609 | 1,460,746 | −26.5% | 607,847 | 155/395 | no |
| bips | fixed-4096 | 3,485,555 | 2,274,417 | −34.7% | 607,847 | 171/395 | no |
| flaskdocs | gear-1024 | 1,345,246 | 1,035,104 | −23.1% | 879,533 | 249/609 | no |
| flaskdocs | gear-4096 | 1,844,738 | 1,179,941 | −36.0% | 879,533 | 255/609 | no |
| flaskdocs | fixed-4096 | 2,476,102 | 1,548,004 | −37.5% | 879,533 | 284/609 | no |

Every hybrid cell reconstructs all revisions exactly (`exact: true`). Deltas are taken
for 37–47% of revisions. The hybrid closes 9–38% of the CDC representation, but in
every cell the CDG source arm is still smaller (by 1.3–3.5×). All nine cells therefore
fail the "smaller than both parents" admission rule (`beats_both_parents: false`); the
recorded reason is "CDG is smaller". The hybrid is **not adopted** and no claim uses it.

## 4. What this negative result means

* Chunk-level dedup and bounded local deltas overlap: once chunks are independently
  addressable, the remaining redundancy is exactly what the bounded-anchor policy
  already exploits at a 2.0–2.3× decode bound.
* The hybrid's worst decode is 2.02–2.47× (logical amplification 1.38–1.47×), close to
  CDG's 2.04–2.32× and slightly worse on flaskdocs; a delta read materializes a parent
  plus a delta, as in Git. The generator did not record an activation ratio for the
  hybrid (the field is 0), so no activation claim is made for it. It therefore buys a
  smaller representation only relative to plain CDC, and not relative to CDG.
* The result is worth keeping because it is the strongest attempt in this round to beat
  CDG with a different composition, and it failed on size against a source-only arm.

## 5. Limits

* One-hop deltas only; deeper chains were not tried in the hybrid because the frozen
  policy bound was one hop.
* The decision uses zstd raw-content dictionaries over whole revisions, not a
  byte-level delta; another delta encoder may admit more transitions.
* Three corpora, same documentation family as the CDC table.
* The hybrid is measured as a storage representation; it has no index, ledger or
  receipt path of its own and is not a candidate for the submission.
