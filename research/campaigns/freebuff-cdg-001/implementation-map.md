# Implementation map

Base: `505af23050a08c379850e0d423195b992dfabbde` (live `origin/main`, verified with
`git ls-remote`). The local `origin/main` ref was stale (`bb459f3`) and was not used.

| Source | Status | Reuse decision |
| --- | --- | --- |
| `scripts/collect_remote_histories.py`, `acquire_catalog_shard.py`, `catalog_remote_history_shards.py` | current, maintained | Kept as the acquisition path; this campaign reads real history from the local git objects instead of acquiring remote shards, so no download quota or frozen data is touched. |
| `scripts/benchmark_remote_history_counts.py`, `tune_remote_gap_cursor.py` | current | The R300 gap cursor was reimplemented from the pinned source in `benchmarks/integrated/gap_cursor.py` so the baseline has no import dependency on the research scripts. |
| `experiments/round-300/cursor_control.py` (pinned `4e2d4965`) | experimental | Reused conceptually (version keys, gap bodies, per-revision counts); rewritten to fix the historical reference-row mapping by carrying an explicit `(document_id, revision_id)` key. |
| `experiments/round-300/phrasecount.c`, `round-302/native302.py` (pinned) | experimental native extension | Vendored `phrasecount.c` and compiled it against the SQLite 3.45.1 amalgamation headers. The baseline calls `xInstCount`/`xInst`; `highlight()` is never used as a counter. |
| `experiments/round-292/engine.py` (pinned `013a618e`) | experimental, incomplete | The pinned tree has no `experiments/round-268/algebra.py`, so the endpoint algebra was implemented fresh in `cdg/kernels.py` and checked against an independent brute-force reference. No claim of equivalence to R292 is made. |
| PR #109 `scripts/benchmark_prepared_endpoint.py` | experimental | The summation interchange (prepare suffix coefficients, binary search) is reimplemented in `cdg/kernels.py::prepared_endpoint`; provenance is recorded in the module docstring. |
| `research/formal/Claims.lean` | formal notes | Encoded as runtime tests: zero-crossing presence delta and the same-local-delta counterexample are checked in `tests/integrated/test_temporal.py`. |
| `scripts/audit_evidence_bundle.py`, `research_receipt_gate.py`, PR #106/#111 | current | Not modified. The new receipt format is deliberately small and hash-chained, and does not claim compatibility with the existing bundle format. |
| R30/R31/R32 source stores | mature | Reviewed for content-addressed sources and manifests; the new `cdg/source_store.py` follows the same digest-addressed idea but is independent and minimal. |
| `research/remote-history-protocol.json` | frozen protocol | Not modified. Exposed families (`psf/requests`, `pallets/flask`, `numpy/numpy`) are treated as development data only. |
| `research/key-overhead-profile-20261203` | active sibling research | Not inspected beyond its existence; no interference. |

## Known correctness hazards carried forward

1. **Reference-row mapping** in the historical temporal control: counts were attributed to the
   wrong revision when rows were merged. The new engine keys every count by
   `(document_id, revision_id)` and stores the reference revision id in the shared index.
2. **Token encoding**: R302's control needed byte-identical tokenization between build and query.
   `cdg/tokenizer.py` is a single implementation used by build, query and oracle-adjacent tests, with
   a second independent regex tokenizer in `cdg/oracle.py` for cross-checking.
3. **`highlight()` counting**: merged highlight ranges overcount overlapping phrases
   (`a a a a a` / `a a` must be 4). The native baseline uses `xInstCount` and the test suite pins
   that example.
4. **Scope conflation**: active and all-history are separate `Scope` values, resolved at a pinned
   generation; a range scope filters committed revisions only.
5. **Additive shared storage**: `Engine(shared_index=True)` writes full frames for every revision
   *and* shared indexes, so it is not a compression mode. This is measured and reported rather than
   hidden; the compact arm exists to measure the representation without the full-frame copy.

## Missing interfaces in the historical tree

- No stable `Engine` API with generations, pinned readers, spans and receipts.
- No independent phrase oracle reusable by tests.
- No complete durable-byte accounting (sources, manifests, vocabulary, caches, sidecars).
- No typed kernel interface with reference implementations and differential tests.
- No unified CLI or demo fixture.

These are supplied by `cdg/`, `benchmarks/integrated/` and `tests/integrated/`.

## Platform requirements

- Python 3.12 (stdlib only for the engine; `zstandard` and `hypothesis` are optional test/benchmark
  extras).
- `gcc` plus `sqlite3ext.h` for the native FTS5 baseline; if either is missing the arm is marked
  blocked, not replaced.
- `git` for the real-history corpus; the corpus is read from the local repository, bounded to
  documentation files and the last 12 commits per path.
