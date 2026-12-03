# cdg — exact temporal retrieval (experimental)

Standard-library-only engine for exact phrase counts and source-byte spans over versioned
documents. Active-set and all-history scopes are separate, generations are immutable, and every
match can be turned into a hash-chained receipt that is verified against the stored source bytes.

This is research code, not a production database. See
`research/campaigns/freebuff-cdg-001/results.md` for the measured limits: exact counts and spans,
but slower than a native FTS5 or gap-cursor baseline on the tested corpus.

## Install / run

From the repository root, without installing:

```bash
PYTHONPATH=. python3 -m cdg --help
PYTHONPATH=. python3 -m cdg demo --root /tmp/cdg-demo
```

Or install the package into a virtual environment:

```bash
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/cdg --help
```

## Commands

```bash
python -m cdg build   --root DIR [--fixture fixtures/demo.jsonl] [--shared-index]
python -m cdg query   --root DIR --phrase "cursor gap" --scope active|all|range \
                      [--generation N] [--start N --end N] [--strategy positional|shared] [--receipt]
python -m cdg matches --root DIR --phrase "..." --scope active
python -m cdg verify  --root DIR [--receipt FILE | --chain]
python -m cdg stats   --root DIR
python -m cdg demo    --root DIR
```

`build` imports a JSONL fixture of `{"document_id", "revision_id", "source"}` records, where
`source` is the document text as a JSON string, and commits one generation. `query` prints exact counts per matching revision; `matches` prints
`(document, revision, token_start, byte_start, byte_end)` rows; `verify` checks a receipt's source
digest and chain link.

## Guarantees and limits

- Exact overlapping phrase occurrences; tokenizer version `cdg-word-v1` (NFKC + casefold,
  alphanumeric runs) with byte spans into the original UTF-8 source.
- Single writer per engine directory (`fcntl.flock`); readers pin a generation and never observe a
  partially written one.
- `shared_index=True` stores shared-reference corrections **in addition to** full frames; it is not
  a compression mode, and counts on that store can use `strategy="shared"`. `find_matches` reads
  the persisted frames, so it returns the same byte spans in either mode.
- No ranked retrieval, no BM25, no distributed operation.
