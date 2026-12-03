# Prior art

No novelty claim is made in this campaign. The contribution, if any, is an independently testable
integration and a fully accounted comparison, not a new temporal index or codec.

## Temporal and versioned retrieval

- Torsten Suel's publication list (<https://research.engineering.nyu.edu/~suel/papers/papers.htm>)
  collects the versioned/temporal retrieval literature: reference/version delta indexes, partial
  index reuse across versions, and query evaluation over versioned postings. This campaign did not
  fetch that page in this session, so no specific paper, algorithm or number is attributed to it;
  the general reference/delta family is well established and the shared-reference alignment with
  explicit corrections is an instance of it, not a new family.
- Mainz open-science record
  <https://openscience.ub.uni-mainz.de/items/47d63035-e20a-43af-a4a9-f4bc938d7d3c>
  (temporal/versioned indexing). Not fetched in this session; no claim depends on it.

## Compressed retrieval and query processing

- PISA (<https://github.com/pisa-engine/pisa>, <https://pisa.readthedocs.io/en/latest/>):
  block-compressed positional and non-positional indexes, block-max/skiplist query processing.
  PISA's phrase support and its block layout are the relevant comparison boundary; this campaign
  does not implement block-max WAND and does not claim PISA parity. No PISA build was attempted, so
  no PISA number appears in the results.
- Variable-length gap encoding of sorted positions is textbook (Witten, Moffat and Bell; Zobel and
  Moffat's inverted-file surveys). The `cdg/postings.py` varint codec is a straightforward LEB128
  variant, not a contribution.

## Native full-text baselines

- SQLite FTS5 (<https://www.sqlite.org/fts5.html>). The docs specify that `xInstCount` sets the
  total number of occurrences of all query phrases in the current row, and that `highlight()`
  returns text with markup. Counting through `highlight()` is therefore not an occurrence oracle
  for overlapping phrases; the native baseline uses `xInstCount` via a custom auxiliary function.
  `detail=none` tables make `xInstCount` unavailable for phrase queries, so the baseline uses the
  default detail level.

## Versioned storage

- Git pack format (<https://git-scm.com/docs/pack-format>): `ofs-delta`/`ref-delta` objects store a
  delta against a base object, with the base encoded as either an object name or a negative pack
  offset. Retrieval requires delta-chain reconstruction, which is why the `git_pack` arm is measured
  with full reconstruction per query rather than treated as a positional index.
- Zstandard (<https://github.com/facebook/zstd>): entropy-coded compression with optional
  dictionaries and long-range matching. The `zstd_archive` arm compresses each document's whole
  history as one archive plus a manifest; it has no positional index and is measured with
  decompression plus tokenization per query.

## Experimental methodology

- Tomas Kalibera and Richard E. Jones, "Rigorous benchmarking in reasonable time", ISMM 2013,
  DOI <https://doi.org/10.1145/2464157.2464160>: effect-size confidence intervals, repetition at the
  level where variance arises, and the warning that repeated inner-loop observations are not
  independent machines. This campaign follows the paired-block and bootstrap-interval parts and
  labels its three runner screens as one host, not three machines.

## Retrieval evaluation and grounding

- BEIR (<https://github.com/beir-cellar/beir>) and "Grounding..." ACL 2024
  (<https://aclanthology.org/2024.acl-long.585/>): heterogeneous retrieval evaluation and
  retrieval-for-grounding evaluation. This campaign does not evaluate ranked retrieval or answer
  quality; these sources are cited only to mark the boundary of the claims (exact counts and
  evidence spans, not BM25 or answer correctness).

## What was not verified

- No PISA, Lucene, or other external IR engine was built or benchmarked here.
- The Suel/Mainz pages were used for orientation only; no specific algorithm or number is attributed
  to them beyond the general reference/delta family.
- The ACL 2024 paper was not read in full; no claim depends on it.
