# CDG-ENG-001 — Evidence audit

Stage 0 audit of the implementation and of the evidence that already exists for
each guarantee in `integrity-contract.md`. Every line below was read in the
pinned tree; every result was observed in this stage.

Tested code: `cdg/` at commit `90edf144b9af7b9520c526653d242e2874b9ec7e`,
tree `22a09875a6af8d1736862274156822ca5978b9f0` (remote `main`).

## 1. Implementation references

| File | Element | Behaviour that matters here |
| --- | --- | --- |
| `cdg/engine.py` | `Engine._generation_digest` | Digest covers `gid`, sorted `active`, `max_seq`, `vocab_sha256`, `vocab_count`. It does **not** cover `documents` (the per-revision records). |
| `cdg/engine.py` | `Engine._load` | Recomputes every generation digest; checks dense ordering, vocabulary prefix digests, active-map consistency against `max_seq`, and reference revision = first live revision. Validates revision records structurally and requires every live revision's source to exist in the source store. |
| `cdg/engine.py` | `Engine.commit_generation` | Publishes the manifest last; on failure deletes the new generation record, restores `current_generation` and re-queues pending revisions. |
| `cdg/engine.py` | `_atomic_write` | `manifest.json.tmp` → `fsync` → `os.replace` → directory `fsync`. |
| `cdg/engine.py` | `GenerationView` | Copies `active` and pins `gid`/`digest`/`max_seq`; every query is re-scoped to that `gid`. |
| `cdg/engine.py` | `Engine.find_matches` | Spans come from the frame's stored token spans (`_span_tuples`), or from the shared index plus source tokenisation for compact revisions. No comparison with the source bytes is made for full-frame revisions. |
| `cdg/engine.py` | `Engine._local_token_spans` | Compact revisions only: re-tokenises the source and checks the shared local positions against the vocabulary. |
| `cdg/engine.py` | `Engine._issue_receipt` | Binds `generation`, `generation_digest`, `vocab_sha256`, scope, phrase tokens, and per-entry `count`, span digest, source digest, frame digest. |
| `cdg/engine.py` | `Engine.verify_receipt` | Re-derives the expected result set from the pinned scope, checks generation and vocabulary identity, re-tokenises the phrase, compares count, span digest, source digest, frame digest, requires the source to reconstruct, and requires exact set equality (no omissions, duplicates or out-of-scope revisions). |
| `cdg/engine.py` | `Engine.read_evidence` | Verifies the receipt, then returns digest-verified source bytes for each named revision. |
| `cdg/engine.py` | `Engine._check_source_references` | Every committed live revision's source must be present; a recorded frame-mapping digest must match. |
| `cdg/source_store.py` | `SourceStore._load`, `.get`, `.get_span` | Torn trailing append tolerated only when unreferenced; a referenced payload that fails its digest is a `CorruptionError`; `get_span` reads through `get`, so it verifies the whole blob. |
| `cdg/compressed_store.py` | `FrameSourceStore._load_pack`, `._load_index`, `.get_span` | Compressed payload digest before decompression, raw digest after; mapping record digest; only covering frames are read. |
| `cdg/receipts.py` | `validate_structure`, `ReceiptLog` | Exact field sets, hex digests, monotone `prev` chain, canonical JSON, `total_count` = sum of entries, receipt id = SHA-256 of body. |
| `cdg/oracle.py` | `tokenize_reference`, `count_occurrences`, `spans` | Second tokenizer plus brute force; shares no index code with the engine. |

## 2. Existing tests inspected

`tests/integrated/` (177 cases) covers engine contract, persistence and
interruption, receipts, compact and shared revisions, compressed store, codecs,
tokenizer, oracle differential and native FTS5 parity. `tests/` adds the strict
evidence-bundle checks (26 cases) and the reproduction runner's own tests (61
cases). `experiments/round-31` and `experiments/round-32` hold the historical
implementations whose receipts and crash stages are cited by
`docs/consolidation/engineering-capabilities.md`.

Dependency check of the historical evidence: capability row 5 (transactional
recovery, five injected writer stages) is implemented in
`experiments/round-119`, `round-129`, `round-130` and `round-31`, **not** in
`cdg/engine.py`. Row 3a (byte-span receipts with generation equality) also
refers to the round-31/32 lineage. Both were therefore **not** reused as
evidence for the current package; the audit re-derived the coverage from the
tests that import `cdg`.

## 3. Coverage decision for the selected invariant

The mission's preferred invariant (generation identity + original source bytes +
historical receipt verification) was searched for in the existing suites before
running anything. What exists today:

- `test_receipt_chain_and_survival_across_generations`: a receipt survives a
  later commit, but no evidence bytes and no reopen.
- `test_lifecycle.py::test_reopen_update_and_scopes`: reopen and evidence read,
  but for the *current* generation only.
- `test_compressed_store.py::test_historical_generation_and_reopen`: historical
  counts after reopen, no receipt and no span/byte comparison.
- `support.span_bytes_exact` is used in exactly one place
  (`test_engine.py` line 216), on one literal source at the current generation,
  raw mode, no receipt.

No existing test combines (a) a receipt, (b) a later-generation replacement
**and** deletion, (c) a read-only reopen, (d) independent reconstruction of the
original bytes, and (e) an oracle check that each certified span slices those
bytes. CV-1 is therefore the uncovered cross-component invariant, and the new
suite is not a duplicate of an existing case.

## 4. Executed evidence

Environment: see `evidence/environment.json` (CPython 3.12.3, Linux x86_64,
SQLite 3.45.1, gcc 13.3.0, zstandard 0.25.0 in a local venv, native FTS5 extension
built from the checksum-pinned SQLite 3.45.1 amalgamation).

| # | Command | Result | File |
| --- | --- | --- | --- |
| 1 | `python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v` | 3 tests, OK, exit 0 | `evidence/test-run.txt` |
| 2 | `SQLITE3EXT_INCLUDE=… PYTHONPATH=.:tests/integrated python -m unittest discover -s tests/integrated -p 'test_*.py'` | 177 tests, OK (skipped=1), 8.8 s | `evidence/integrated-suite-native.txt` |
| 3 | same command without `SQLITE3EXT_INCLUDE` | 177 tests, 2 failures (native baseline required, documented fail-closed), 1 skip | `evidence/integrated-suite-no-native.txt` |
| 4 | `python3 -m unittest discover -s tests -p 'test_strict_evidence_integrity.py'` | 26 tests, OK | recorded in this file, run 2026-12-09 |
| 5 | `python3 -m unittest discover -s tests -p 'test_reproduce_runner.py'` | 61 tests, OK | recorded in this file, run 2026-12-09 |
| 6 | `CDG_REPRO_VENV=/tmp/venv-repro SQLITE3EXT_INCLUDE=… ./scripts/reproduce.sh --json /tmp/cdg-reproduction.json` | exit 0, 9/9 required checks, 19 figures reproduced, 1 permitted omission | `evidence/reproduce-run.log`, `evidence/reproduce-report.json` |

Run 3 is reported, not hidden: without the native extension the native contract
tests fail by design and the run exits 1. Run 2 shows that the same 177 cases
pass once the documented native build step is performed.

## 5. Evidence limits

- **Not independent.** Same author, same machine, same code. This is
  reproducible evidence, not external validation.
- **Native tier needs a build step.** `sqlite3ext.h` is absent from this image;
  the extension was compiled from the pinned amalgamation into `/tmp`, which
  leaves no artifact in the checkout.
- **One skip** remains in the integrated suite (external BIPs clone).
- **Receipts are not signatures.** No authenticity claim is made anywhere.
- **R30** is reported MISSING ARTIFACT by the reproduction entry point; five
  figures need data that is not committed. None of them is used as evidence
  here.
- **No performance claim.** No timing was measured or compared.

## 6. Findings

- **OD-1 (E7, PARTIAL).** The manifest authenticates its generation summary and
  vocabulary but not its per-revision records. A rewrite that points a revision
  at another committed source passes every open-time check; the receipt path
  rejects it (`StaleEvidenceError`), an ordinary query does not and returns spans
  that no longer slice the bytes `source_bytes` returns. Reproduced by
  `test_rebinding_a_revision_source_is_caught_by_the_receipt_only`. Classified
  category B in `algorithmic-gap-audit.md` (known hash-root mechanism applied
  incompletely); not repaired in this stage.
- **E6 (PARTIAL).** The crash-injection evidence cited for the current engine
  covers the manifest stage, the shared-blob stage and source tails. The
  five-stage claim in `docs/consolidation/engineering-capabilities.md` refers to
  the round-119/129/130 implementations. A five-stage injection suite for
  `cdg/engine.py` does not exist.
- No defect was found in E1–E5 within the declared fault model.
