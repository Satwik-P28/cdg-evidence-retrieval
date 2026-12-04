# Prior art and relationship to CDG-FB-002

No novelty claim is made.  These are the established mechanisms this campaign uses or compares
against; the contribution is an exact, independently checked integration and its measured negative
and positive results on the exposed development corpora.

- **Zstandard frame and seekable formats.**  Zstandard frame compression and its seekable-format
  proposal define independently decompressible frames with checksums and seek tables:
  <https://github.com/facebook/zstd/blob/dev/doc/zstd_compression_format.md>,
  <https://github.com/facebook/zstd/blob/dev/contrib/seekable_format/zstd_seekable_compression_format.md>,
  RFC 8878 <https://www.rfc-editor.org/rfc/rfc8878.html>.  CDG's frame pack is a simpler
  content-addressed variant: raw and compressed SHA-256 per frame, a checksummed source mapping,
  and no claim of a general seekable zstd stream.
- **SQLite FTS5 auxiliary functions.**  `xInstCount`/`xInst` expose exact phrase-instance offsets;
  `highlight()` merges overlapping instances and is never used as an occurrence oracle:
  <https://www.sqlite.org/fts5.html#custom_tokenizers> and the FTS5 extension API documentation.
  The campaign compiles a small extension exposing counts and offsets and compares it on
  pre-tokenized text.
- **R300 gap cursor.**  The campaign reuses its own prior R300 implementation
  (`benchmarks/integrated/gap_cursor.py`): per-token, per-version gap-encoded positions.  This is a
  compact positional baseline, not an external published system.
- **Temporal/versioned retrieval.**  Versioned inverted indexes, reference/delta indexing and
  copy-and-patch storage are long-standing database and version-control techniques.  The compact
  shared mode is an exact variant: maximal equal token runs plus local postings and boundary-aware
  anchor candidates.
- **Content-defined chunking.**  Gear-hash rolling chunking is the standard content-defined
  chunking family used by backup and deduplication systems.  CDG uses a deterministic gear table
  and fixed min/average/max bounds; cross-revision frame deduplication is measured, not assumed.
- **R292 representation selection.**  The earlier R292 campaign studied modeled representation
  selection.  This campaign does not repeat it; P4 is a measured Pareto analysis with no learned
  selector.
- **Paired benchmark methodology.**  Randomized paired execution, fixed warm-up, nine blocks and
  median summaries follow the usual Kalibera–Jones guidance against naive repeated-measure
  comparisons.  The measurements remain single-host, warm-cache development evidence.

Hash chains in receipts establish internal consistency of the receipt log relative to the engine's
own manifest; they are **not** an independently trusted external root.  Source authenticity rests
on SHA-256 digests checked against stored bytes, not on a public-key signature.
