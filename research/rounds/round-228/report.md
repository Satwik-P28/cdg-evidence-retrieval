# R228 — exact phrase evaluation without unnecessary reconstruction

Status: **executed for the projection path, deferred for edit-region phrase correction.**

## Executed

Phrase counts are computed from the projected position lists by offset intersection
(`ProjIndex.count_phrase`), exactly as the compact control does, so a phrase of length m
costs m projected position lists and no source decoding. Measured on both corpora:

* AP: 696 instances, parity mismatches 0, false negatives 0 vs source truth (all families:
  unigram, rare/common/long phrase, AND, OR, absent).
* Flask: 696 instances, parity 0, false negatives 0.
* Adversarial corpus: overlapping phrases (`"a a"` over `a a a`) counted exactly by
  `verify_phrases`; boundary-crossing phrases included.

So hypothesis 3's "direct materialized positions + exact intersection" branch is measured,
and it is the reason the projection's phrase latency equals its unigram latency (no
verification stage). The conservative-rejection and edit-region branches were not built.

## Deferred, with the reason

The distinguishing idea of R228 hypothesis 1 is to compute phrase *corrections* on demand:
take anchor phrase matches, keep those whose full span survives, drop those intersecting an
edit, and search only the edit region plus an (m−1) halo. That is cheaper than projecting
every term list, and it is exactly where a shared alignment beats a per-term representation.

It was not built because the measurement in R226 removed its premise: the cost to beat is
not phrase intersection over projected lists (a few hundred µs) but the document-wide anchor
decode (≈174 KB and ≈1 ms per term at zero cache). A halo-based correction still has to
read the anchor phrase positions, which live in the same document checkpoint. Building it
would have optimized the non-dominant term.

Recorded as N47: *phrase-halo correction is not the lever while anchor decoding dominates.*
