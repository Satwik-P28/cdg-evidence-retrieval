# R223 — frozen validation manifests and what may be called unseen

R216's evaluation corpus turned out not to be document-disjoint from the development corpus
(2 shared documents, 14 shared revision hashes, Jaccard 0.0054). Deterministic selection by
entry id did not establish disjointness. R223 rebuilds the manifest by content.

## The manifest

`experiments/round-219/frozen_manifest.py` writes `experiments/round-219/frozen/r219-manifest.json`:

| quantity | value |
|---|---:|
| AP documents | 120 |
| holdout documents | 20 |
| development vs holdout document set Jaccard | 0.0 |
| R216 cohort vs 39-version cohort, content Jaccard | 0.0018 |
| entry-id overlap between R216 cohort and the 39-version cohort | 0 |

Selection is by SHA-256 of the normalised document content, in sorted order, so the split is
reproducible from the corpus alone and cannot be influenced by query or result data. The
holdout is 20 of 120 documents, disjoint at the document level and at the content level.

## What this licenses

* **Seen.** All AP and Flask numbers in R219–R222 are development-set numbers. They may be
  compared to each other.
* **Unseen, with limits.** The 20-document holdout may be used for a held-out check of a
  *fixed* configuration. Nothing in this round was tuned on the holdout, but nothing was
  tuned on it *and then* evaluated on it either: the acceptance numbers are development
  numbers.
* **Excluded.** The R216 cohort stays excluded from every unseen-validation claim. Its
  content Jaccard of 0.0018 with the 39-version cohort comes from shared boilerplate
  sentences, not from shared documents, but the brief's standard is document disjointness and
  R216 was selected by entry id.
* **Unavailable.** CPython documentation, Django documentation and Bitcoin BIPs are not in
  the workspace. No long-history claim rests on them, and the R222 cohorts are labelled
  synthetic or narrow accordingly.

## Verdict

The manifest is frozen and its provenance is stored. No promotion claim is made on unseen
data in this round; the value of the round is that a future claim now has a defensible
split to be made against, and that R216's evaluation set is formally retired.
