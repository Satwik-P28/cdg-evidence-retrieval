# R268–R272 protocol (written at the checkpoint, post hoc)

**Status: post hoc.** Unlike R255 (frozen before measurement at `b3a40e6`), this
protocol was written after the R268–R272 runs, because the checkpoint was
executed as a correctness-and-infrastructure stage. Nothing in it is
confirmatory: R270–R272 results are development measurements on the same data
used to build the code, and no holdout was frozen. R273+ must freeze a manifest
before evaluating candidates.

## Questions

* R268: which R242 negative controls are undetected, and how must the R249/R250
  comparisons be re-stated so that equal functionality and equal codecs hold?
* R269: is the shared coordinate representation correctly specified, and are the
  stated bounds true?
* R270: do primal, differential and dual kernels produce identical exact counts
  on real revisions when queried from serialized plans?
* R271: can storage repetitiveness and computational repetitiveness be separated
  by measurement?
* R272: does a precomputed analytical selector approach the oracle?

## Frozen elements (fixed before the runs they govern)

| element | value |
|---|---|
| corpus | AP `split_sentences`, 1,000 revisions, sha256 `005cf42b…c319e1e` |
| reference policy | first revision of each article; every later revision aligned directly to it |
| alignment | `rapidfuzz` Levenshtein opcodes + CDG byte verification (R251 `build_script`) |
| phrase lengths | 1, 2, 4 |
| query pool | reference-sampled, boundary-sampled, densest token, absent token; SHA-256 ordering with seed 268; ≤ 12 per length per family |
| codec | `qcodec` zstd level 3, one flag + varint per record |
| kernels | primal signed rows, differential corrections, dual slabs with temporal differences |
| correctness oracle | independent destination scan per version (`algebra.classify`) |
| exhaustiveness | all sequences and decompositions over a 2-symbol alphabet up to length 4 |

## Measurements

* exactness: four identities per query plus `copied + halo primary = total`
* storage: serialized dual plan bytes (compressed) and body bytes
* structure: `K_row`, `K_delta`, `K_dual`, slabs, unique vectors, literal and
  halo token counts
* time: per-query kernel time, median over queries; unit is the resident kernel,
  no I/O, no decoding of source, no ranking

## Explicit non-claims

No complete-archive comparison, no ranking, no authentication, no update cost,
no cold I/O, no holdout, no generalisation beyond AP, no novelty claim, no
formal verification.

## Gates applied

| gate | result |
|---|---|
| correctness | passed on AP (0 of 20,836 checks failed) and exhaustively (0 of 9,578,297) |
| methodology | equal codecs for the R249 re-presentation; functionality classes separated for R250; dual plan declared index-only |
| performance | **not applied** — no frontier candidate produced |
| generalisation | **not applied** — one corpus |
| mathematical | passed with one correction (the boundary bound) |
| reproducibility | commands and hashes recorded; Python 3.12.3 pinned by `.venv` |
| publication | **not applied** |
