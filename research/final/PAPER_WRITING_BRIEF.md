# PAPER_WRITING_BRIEF — ACMSE paper (publication/acmse-2027 stays frozen)

Do not add unvalidated claims from this sprint. This brief says what the existing paper can
say, with the numbers it already owns, and what it must not say.

## Central thesis (unchanged)

A versioned document archive can answer exact historical lexical queries with byte-exact
evidence receipts while keeping source reconstruction bounded, at a storage cost materially
below storing each revision independently.

## Headline numbers the paper may use

* Complete-archive reduction from bounded causal source compression: 25–27% (R148/R151).
* Exact reconstruction with a bounded dependency chain; receipts verify byte equality
  (R144/R153).
* Git packfile comparison: R134 (do not restate as a win without its scope).
* Real Git history validation: R160.
* Historical evidence drift: R206.

Numbers this sprint produced belong to the *poster/negative* record, not the paper: the
projection's −20.1%/−23.9% and its 2.49× P95 penalty are not source-compression results.

## Strongest figures (existing)

1. Complete archive bytes, matched schema, per corpus (R148/R149).
2. Bounded reconstruction: dependency depth vs decoded bytes (R151).
3. Receipt verification: byte equality checks and failure modes (R153).
4. Git packfile vs CDG archive storage, same corpora (R134).

## Related work to cite (from R225)

He, Yan, Suel 2009 (versioned full-text indexing); He, Zeng, Suel 2010 (improved version
deltas); He, Suel 2011 (temporal range queries); He, Suel 2012 (positional indexes for
versioned collections); Navarro et al. 2016 (universal repetitive indexes); Ottaviano &
Venturini 2014 (partitioned Elias-Fano). These establish that delta/version-aware indexing is
prior art; the paper's contribution is the *contract + receipt* layer, not compression.

## Method section

State the ordinal cutoff model (`min(c, last_seq)`, not wall clock), the tokenizer
(`ascii_word_v1`), BM25 parameters (k1=1.2, b=0.75), top-10, tie-break on ascending
(doc, seq), and that oracle comparison happens outside the timed region.

## Limitations to state explicitly

* Corpora: AP (120 docs / 685 revisions) and Flask (40 / 273); no 50+ revision real corpus.
* The AP holdout is content-disjoint but was included in every measured snapshot; do not
  call it untouched.
* Equal-memory comparisons must use corrected charges; do not cite R219's arm rows for
  arms A/B/C/J as memory-bounded.
* No external compressed-index implementation was executed.

## What not to write

No claim that temporal positional sharing improves retrieval; no claim of ranking parity with
FTS5; no claim of unseen-corpus generalisation; no codec claim.
