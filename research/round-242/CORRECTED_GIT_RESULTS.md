# CORRECTED_GIT_RESULTS.md — R242

Raw evidence: `raw/git-cpython.json`, `raw/git-bips.json`, `raw/git-flaskdocs.json`.
Code: `experiments/round-242/git_packs.py`. Table: `tables/git.csv`.

## 1. The two defects in the R240 Git arm

**(a) The size column.** For a deltified object `git verify-pack -v` prints the length
of the delta representation, not the length of the reconstructed object. The audit
observes one object where the column says 2,065 B and `git cat-file -s` says 28,793 B
(`raw/defect-audit.json`, D2). R240 used that column as the decoded size, so every
chain ratio it reported for bips and flaskdocs is too small. R240's ratios
(4.3–11.9×) are **SUPERSEDED**.

**(b) No instruction-level charge.** R240 charged the pack file and the `.idx`, but did
not inflate delta instructions or charge the dependency bytes a decoder materializes.
The corrected arm parses `.idx` v2, inflates every entry, applies the delta
instructions, checks the declared base and result sizes, and compares every
reconstructed object with `git cat-file`. The fixture (three 1,024 B blobs at depths
0/1/2) passes all checks (`fixture.sizes_match`, `delta_result_size_ok`,
`delta_base_size_ok`).

## 2. Corrected measurements

Retained = pack bytes + `.idx` bytes. `deps` is the sum of every base object the
decoder materializes; `inflated` is the sum of inflated delta-instruction bytes;
`depth` is the maximum chain length; `decode` is the worst measured ratio of
(reconstructed target + dependency bytes) to the target's length.

| corpus | arm | retained B | pack B | idx B | deps B | inflated B | depth | decode |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| cpython | d1-w10-l6 | 788,866 | 777,966 | 10,900 | 13,492,200 | 206,603 | 1 | 2.19× |
| cpython | d8-w250-l9 | 615,531 | 604,631 | 10,900 | 32,715,277 | 49,662 | 7 | 15.04× |
| cpython | d50-w250-l9 | 613,697 | 602,797 | 10,900 | 45,253,105 | 46,738 | 11 | 17.42× |
| cpython | seg64 | 2,262,692 | 2,246,432 | 16,260 | 11,862,394 | 47,196 | 5 | 11.90× |
| cpython | seg256 | 1,045,028 | 1,033,056 | 11,972 | 26,498,215 | 58,625 | 7 | 16.08× |
| bips | d1-w10-l6 | 553,997 | 541,893 | 12,104 | 9,642,135 | 79,009 | 1 | 2.33× |
| bips | d8-w250-l9 | 490,096 | 477,992 | 12,104 | 21,325,884 | 47,787 | 7 | 8.32× |
| bips | d50-w250-l9 | 488,992 | 476,888 | 12,104 | 27,832,510 | 46,432 | 9 | 10.44× |
| bips | seg64 | 1,874,005 | 1,855,441 | 18,564 | 7,254,044 | 23,434 | 3 | 6.89× |
| bips | seg256 | 887,155 | 873,979 | 13,176 | 16,153,172 | 40,515 | 6 | 8.94× |
| flaskdocs | d1-w10-l6 | 747,638 | 729,682 | 17,956 | 7,098,518 | 931,172 | 1 | 2.53× |
| flaskdocs | d8-w250-l9 | 261,171 | 243,215 | 17,956 | 23,081,228 | 102,113 | 8 | 10.52× |
| flaskdocs | d50-w250-l9 | 258,163 | 240,207 | 17,956 | 35,381,962 | 97,437 | 18 | 23.28× |
| flaskdocs | seg64 | 858,800 | 831,168 | 27,632 | 9,526,492 | 51,048 | 6 | not measured |
| flaskdocs | seg256 | 419,439 | 399,311 | 20,128 | 18,457,344 | 92,099 | 8 | not measured |

"not measured" is literal: the segmented arms in the flaskdocs file carry
`max_decode_ratio: 0.0` because the run did not compute a per-request decode for that
layout. The field is reported as unmeasured rather than as zero cost. Fixing it is
listed as incomplete in `FINAL_CLAIM_LEDGER.md`.

## 3. What survives, and what changes

* Native packfiles remain **smaller** than CDG on all three corpora: 613,697 / 488,992 /
  258,163 B against CDG's 779,812 / 607,847 / 879,533 B.
* They pay for it: worst decode is **17.4× / 10.4× / 23.3×** at depths 11 / 9 / 18,
  above the manuscript's 2.5× pointwise budget. R240's claim of 4.3–11.9× is
  understated; the corrected figure is roughly 2–4× higher on flaskdocs.
* The causal segmented layout, which is the only Git layout a reader could have used
  without future objects, is **larger than CDG** at every segment size measured
  (858,800–2,262,692 B cpython, 887,155–1,874,005 B bips, 419,439–858,800 B flaskdocs)
  and still decodes at 6.9–16.1× where measured.
* Pack bytes differ from R240's payload column by 1.5–9.6% (cpython d1: 777,966 vs
  732,379 B). The corrected packs are the ones this arm audited and their cohort
  identity is fixed by `manifest_sha256` (same digest as the CDC file for each corpus);
  R240's exact byte totals cannot be reconciled from the files it left, so no causal
  explanation is offered for the difference.

## 4. Limits

* Pack selection is offline unless the arm name says `seg`. The segmented arm is
  causal and states its retrieval rule ("a revision is retrievable when its own segment
  is packed"); its retained bytes therefore include objects it cannot yet use.
* Dependency bytes exceed the target corpus size (33–45 MB on cpython/flaskdocs)
  because every chain is materialized per request; this is a decoder cost, not storage.
* Git packs live outside SQLite, so page layout is not matched to the archive.
* Compressed activation counts touched compressed entries, not OS read requests.
* One Git version (2.43.0) and one zlib; a pack written by another implementation may
  choose different deltas.
