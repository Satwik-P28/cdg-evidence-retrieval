# Prior-art matrix (partial, honest status)

This file records only what was actually inspected. Entries marked
**unverified** were named in the round brief but their papers/implementations
were **not** opened in this checkpoint; they must be filled in before any
novelty claim. The full historical matrix is `research/RELATED_WORK_MATRIX.md`
and `research/NOVELTY_AUDIT.md`.

| area | work | venue/date | contribution | assumptions | implementation | equivalent CDG mechanism | remaining difference | strongest objection to originality | status |
|---|---|---|---|---|---|---|---|---|---|
| versioned positional index | He & Suel, "Optimizing Positional Indexing for Scalable Information Retrieval" | SIGIR 2012, DOI 10.1145/2348283.2348319 | fragment/positional index for versioned documents | per-fragment positional lists | none public | R251 transport + R268 dual slabs | copy-interval coordinates with exact residual and halo | fragment indexes already give bounded-update exact positional search | cited via R255; **not re-inspected** |
| LZ primary/secondary counting | standard LZ-index decomposition | textbook | every pattern occurrence is primary or inside one phrase; `rank` difference counts the latter | phrase = copy | ubiquitous | Theorems 2–4 | none in the counting identity itself | Theorems 2–4 are textbook; only the joint representation is a candidate contribution | **unverified** (no paper opened this checkpoint) |
| dynamic grammar self-index | RR-index | ESA 2026, DOI 10.4230/LIPIcs.ESA.2026.6 | dynamic grammar-compressed self-index | grammar construction | not obtained | none | — | direct competitor for dynamic positional search | **unverified** |
| counting on compressed text | "Text Indexing: From Reporting to Counting" | ESA 2026 | counting complexity/results | compressed text | not obtained | dual slab counting | — | may dominate the counting contribution | **unverified** |
| hardness | "Hardness of Frequency-Related Queries on Compressed Strings" | ESA 2026 | lower bounds for frequency queries | compressed representation | not obtained | — | — | could bound what CDG can promise | **unverified** |
| random access | LZ-Begin-End | CPM 2026 | random access in LZ | LZ parse | not obtained | transport | — | direct competitor | **unverified** |
| run-length grammar counting | pattern counting on general run-length grammars | recent | counting under RLE grammars | grammar | not obtained | — | — | — | **unverified** |
| repetitive-text index | subsampled r-index | recent | space-efficient positional queries on repetitive text | BWT runs | not obtained | — | — | strong baseline gap: no r-index implemented here | **unverified** |
| relative LZ | RLZ indexes | recent | reference-based compression with random access | single reference | not obtained | transport (per-family reference) | — | RLZ already gives reference-relative random access | **unverified** |
| integer coding | Roaring, Elias-Fano, SIMD-BP128, PForDelta | surveys | compressed integer sequences | — | partially in R251 (`qcodec` varints) | plan diffs | no bitpacking/Elias-Fano yet | R273 must compare these before any storage claim | partially inspected via prior rounds |
| succinct rank/select | wavelet trees, rank/select | textbook | — | — | not used | slab bisect | — | — | **unverified** |

## What this checkpoint actually depends on

* `rapidfuzz.distance.Levenshtein.opcodes` for exact token alignment (the
  R165/R169 kernel), reused rather than reimplemented.
* `zstandard` 0.25.0 as the single codec, with the record framing of R251's
  `qcodec` so that no layout gets free framing.
* SQLite FTS5 only as an inherited baseline number.

## Consequences

No claim of novelty is made in this campaign. The one structural observation
that might survive prior art — that the coverage-vector partition, not the
interval count or source size, governs query work — is elementary and must be
checked against run-length/grammar counting literature before being stated as a
contribution.
