# CDG-FB-002 implementation map

## Engine and storage

| Path | Responsibility |
|---|---|
| `cdg/engine.py` | generations, scopes, positional/shared/compact dispatch, source adapters, receipts, storage accounting |
| `cdg/source_store.py` | raw append-only CAS, digest verification, trailing-record recovery, span/read counters |
| `cdg/compressed_store.py` | whole/fixed/CDC Zstandard frame pack, checksummed source mapping, bounded partial reads |
| `cdg/temporal.py` | equal-region alignment, endpoint rows, anchor candidate generation, compact shared index codec |
| `cdg/postings.py` | positional frame/vocabulary codecs and varints |
| `cdg/receipts.py` | canonical receipt structure and hash-chained log; `null` frame digest only for compact revisions |
| `cdg/oracle.py` | independent tokenizer and brute-force occurrence oracle |
| `cdg/tokenizer.py` | declared `cdg-word-v1` token identity and byte spans |
| `cdg/cli.py` | build/query/matches/verify/stats/demo, new source and compact flags |

## Tests

| Path | Coverage |
|---|---|
| `tests/integrated/test_persistence.py` | process-kill vocabulary publication, manifest temp, two-process lock, source-tail recovery, committed truncation |
| `tests/integrated/test_receipts.py` | omission, duplicate, reorder, generation/vocabulary/tokenizer/scope forgery, span and source tampering |
| `tests/integrated/test_source_store.py` | raw CAS round-trip, dedupe, tamper, tail repair |
| `tests/integrated/test_compressed_store.py` | all modes, frame grid behavior, exact spans, bounded reads, dedupe, corruption, reopen, mode mismatch |
| `tests/integrated/test_compact_shared.py` | compact counts/matches/spans vs oracle and positional, Unicode offsets, history, reopen, receipts, storage, tamper |
| `tests/integrated/test_shared_anchor.py` | anchor completeness/exactness, frequent-token adversarial case, copied/non-copied partition |
| `tests/integrated/randomized.py` | 100k differential families now including compact engines |

## Benchmarks and raw evidence

| Path | Purpose |
|---|---|
| `benchmarks/integrated/source_storage.py` | complete-store grid and read amplification (`source-storage.json`) |
| `benchmarks/integrated/equiv_arms.py` | CDG/FTS5/gap feature-equivalent arms over one compressed archive |
| `benchmarks/integrated/equiv_run.py` | nine-block paired count/match/evidence tracks (`equiv-real.json`, `equiv-bips.json`) |
| `benchmarks/integrated/shared_bench.py` | positional/additive/compact persisted engines (`shared.json`) |
| `benchmarks/integrated/phrasecount.c` | native FTS5 `phrase_count` and `phrase_offsets` via `xInst` |
| `benchmarks/integrated/gap_cursor.py` | R300 cursor plus exact start enumeration for spans |
| `benchmarks/integrated/run.py` | preserved CDG-FB-001 full-system benchmark |
| `benchmarks/integrated/protocol.json` | preserved CDG-FB-001 preregistration |

## Invariants

- A committed generation is immutable; active/all-history/range remain distinct.
- A compact revision has `frame_sha256 = null` but a source digest and shared digest; the reference
  revision always has a full frame.
- Compact spans are reconstructed from the revision's verified source bytes, never from the
  reference frame.
- A partial source span verifies touched frames only; whole-source verification requires
  `source_bytes()`.
- No compressed mode silently falls back to LZMA.
