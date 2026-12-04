# cdg — exact temporal retrieval (experimental)

Standard-library engine for exact phrase counts and source-byte spans over versioned documents.
Active-set and all-history scopes are separate, generations are immutable, and every match can be
turned into a hash-chained receipt that is verified against the stored source bytes.

This is research code, not a production database.  CDG-FB-003 adds a frozen
repository-split cohort, isolated per-arm measurement, lossless packed span
codecs, adaptive representation policies, and safe migration of legacy
compressed mappings.  See `research/campaigns/freebuff-cdg-003/results.md` for
the measured trade-offs; the engine does not claim superiority where the paired
measurements, including independent confirmation, do not support it.

## Install / run

```bash
PYTHONPATH=. python3 -m cdg --help
PYTHONPATH=. python3 -m cdg demo --root /tmp/cdg-demo
```

Compressed source modes require the optional `zstandard` package.  Without it, opening a compressed
store raises `MissingDependency`; raw mode has no optional dependency.

```bash
python3 -m pip install zstandard==0.25.0
```

## Commands

```bash
python -m cdg build   --root DIR [--fixture FILE] \
                      [--shared-index] [--compact-shared] [--compact-threshold F] \
                      [--source-mode raw|whole|fixed|cdc] [--source-frame-size N]
python -m cdg query   --root DIR --phrase "cursor gap" --scope active|all-history|range \
                      [--generation N] [--start N --end N] [--strategy positional|shared] [--receipt]
python -m cdg matches --root DIR --phrase "..." --scope active
python -m cdg verify  --root DIR [--receipt ID | --all]
python -m cdg stats   --root DIR
python -m cdg migrate --root DIR
python -m cdg demo    --root DIR
```

`build` imports JSONL `{"document_id", "revision_id", "source"}` records and commits one
generation.  `matches` prints exact source-byte spans.  `verify` checks a receipt's chain link,
pinned generation, counts, spans and source digests.

## Storage modes

- `raw`: the original append-only content-addressed source pack.
- `whole`: one independently compressed Zstandard frame per source.  A span read decompresses the
  whole source.
- `fixed`: independently compressed fixed-size frames (`--source-frame-size`, default 4096).
- `cdc`: gear-hash content-defined frames with a target size, so shifted revisions share unchanged
  frames across revisions.  Cross-revision deduplication is by frame digest.

Every frame carries a compressed-payload digest and a raw-byte digest.  `source_bytes()` verifies
the whole-source digest; `source_span()` verifies only the frames it touches and does not claim
whole-source authentication from a partial read.  Index records are checksummed, the manifest
persists a per-source mapping digest, a swapped mapping is rejected on open, and committed missing
frames are rejected.  Source reads also require the digest to belong to a committed revision.

## Shared-reference modes

- `shared_index=True` keeps every full positional frame **and** adds alignment/local-correction
  indexes.  It is additive, not a compression mode.
- `shared_index=True, compact_shared=True` removes full frames for non-reference revisions.  Counts
  and matches are computed from the reference frame, alignment, local postings and the verified
  revision source; source spans are reconstructed from the revision's own bytes (token equality
  does not imply byte equality).
- `compact_threshold=F` (requires compact shared) keeps a full frame when a non-reference revision
  has fewer than 32 tokens or a local-token fraction above `F`; otherwise it stores compact.  The
  rule is deterministic, persisted in the manifest, and exact in either branch.
- `representation_policy` may be `analytic`, `ridge`, `gbdt` or `lagrangian` with a persisted
  `representation_model` and optional `representation_shadow_price`.  Models only choose a
  representation; they never alter exact retrieval.  Selection must be fitted on development data
  and chosen on validation, never confirmation.
- `query_cache=True` enables a bounded LRU count cache; `reference_cache` (default on) bounds
  reference-occurrence reuse.  `cache_stats()` and `reference_cache_stats()` report entries, bytes,
  hits, misses and evictions.
- `strategy="shared"` is exact and verified against the positional strategy and the oracle.  The
  compact representation is slower than positional retrieval but much smaller.

## Guarantees and limits

- Exact overlapping phrase occurrences with tokenizer `cdg-word-v1` (NFKC + casefold, alphanumeric
  runs) and byte spans into the original UTF-8 source.
- Single writer per engine directory (`fcntl.flock`); non-POSIX writable environments are refused
  rather than allowed to race.  Readers pin a generation.
- Vocabulary snapshots are immutable and content-addressed; a killed commit cannot make the last
  committed generation reference a newer vocabulary.
- Interrupted trailing source/index records are ignored by readers and truncated by the next writer;
  committed missing sources are fatal corruption.
- Existing compressed stores that predate `source_map_sha256` remain readable; `cdg migrate`
  binds every committed mapping atomically, is idempotent, and refuses to publish pending
  revisions as a side effect.  A failed replacement leaves the old manifest authoritative.
- No ranked retrieval, no BM25, no distributed operation, no claim of power-loss durability beyond
  the documented fsync/replace ordering.
