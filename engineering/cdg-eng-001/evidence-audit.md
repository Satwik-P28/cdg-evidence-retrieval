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

Round 2 note: no execution was added. The runs below are the original
submission's runs, unchanged. The independent audits' findings are recorded in
`independent-audit-findings.md` and are not part of this execution record.

Reviewed correction (round 1, finding B3): this section used to quote `8.8 s`
for run 2, which no retained artifact supports, and it referenced
`evidence/reproduce-run.log` while that file was absent from the commit. Both are
fixed: the figure of record is the one in the artifact, and the log is now
committed (force-added past the repository's `*.log` ignore rule). The log is
byte-identical to the file the entry point wrote during the run (`/tmp/repro.log`,
SHA-256 `78822b1c6c6f0b1042317c73c8f8eba413d1146ba51c48fe21741dbcbf9452fd`).

| # | Command | Result | File |
| --- | --- | --- | --- |
| 1 | `python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v` | 3 tests, OK, exit 0, `Ran 3 tests in 0.036s` | `evidence/test-run.txt` — the base-commit run; at this head the same file runs in `evidence/test-run-rep-001.txt` |
| 2 | `SQLITE3EXT_INCLUDE=… PYTHONPATH=.:tests/integrated python -m unittest discover -s tests/integrated -p 'test_*.py'` | 177 tests, OK (skipped=1), `Ran 177 tests in 7.010s` | `evidence/integrated-suite-native.txt` |
| 3 | same command without `SQLITE3EXT_INCLUDE` | 177 tests, `FAILED (failures=2, skipped=1)`, `Ran 177 tests in 7.214s` | `evidence/integrated-suite-no-native.txt` |
| 4 | `python3 -m unittest discover -s tests -p 'test_strict_evidence_integrity.py'` | 26 tests, OK (author-reported; no raw output retained; the reproduction log independently records `strict-integrity 26 collected, 26 passed` for its own invocation) | none |
| 5 | `python3 -m unittest discover -s tests -p 'test_reproduce_runner.py'` | 61 tests, OK (author-reported; no raw output retained) | none |
| 6 | `CDG_REPRO_VENV=/tmp/venv-repro SQLITE3EXT_INCLUDE=… ./scripts/reproduce.sh --json /tmp/cdg-reproduction.json` | exit 0, 9/9 required checks, 19 figures reproduced, 1 permitted omission | `evidence/reproduce-run.log`, `evidence/reproduce-report.json` |
| 7 | `PYTHONPATH=. python -m unittest engineering/cdg-eng-001/test_revision_source_binding.py engineering/cdg-eng-001/test_cross_component_evidence_binding.py -v` and `… engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py -v`, from an export of commit `5ce9de3` | 12 tests OK (`Ran 12 tests in 8.064s`), 7 tests OK (`Ran 7 tests in 6.198s`), both exit 0 | `evidence/test-run-rep-001.txt` |
| 8 | `PYTHONPATH=. python cost.py` (probe: `evidence/open-cost.py`), from the same export | open and marginal open cost in raw and framed stores, and `tracemalloc` figures for one 4.19 MB source | `evidence/open-cost.txt` |

Run 3 is reported, not hidden: without the native extension the native contract
tests fail by design and the run exits 1. Run 2 shows that the same 177 cases
pass once the documented native build step is performed.

The elapsed-time discrepancy is now settled in favour of the artifact. `8.8 s`
was an author note taken from a different invocation and was never backed by
retained output; it is withdrawn. The only retained timing is unittest's own
`7.010s` for run 2 and `7.214s` for run 3.

### 4.1 Evidence retention: complete output versus compact summary

| Artifact | Retained form | What is complete | What is missing |
| --- | --- | --- | --- |
| `evidence/test-run.txt` | complete raw output | command, cwd, interpreter, verbatim unittest output, exit 0 | produced at `main 90edf144` before the CDG-REP-001 repair, and it shows the inverted test `…_caught_by_the_receipt_only` passing. Kept for history; it is not cited as evidence at this head |
| `evidence/test-run-rep-001.txt` | complete raw output | command, cwd, tested commit and file trees, verbatim unittest output for both CDG-REP-001 suites and the ENG-002 suite, exit 0 | nothing material |
| `evidence/open-cost.txt` | complete raw output | platform, probe, method, both store modes, marginal cost, `tracemalloc` figures | nothing material. Absolute times are from a shared VM, as the log states |
| `evidence/integrated-suite-native.txt` | complete raw output | progress line, `Ran 177 tests in 7.010s`, `OK (skipped=1)`, the printed boundary-case count, exit 0 | the header records the interpreter as a relative `.venv python`; the virtual environment is not committed, and `evidence/environment.json` records its path (`engineering/.venv-eng/bin/python`) |
| `evidence/integrated-suite-no-native.txt` | compact summary | both counts, the printed boundary-case count, exit 1 | the two failing test identities and their tracebacks were not captured. Code reading identifies them as the native-baseline contract cases in `tests/integrated/test_baseline_contract.py` that raise at the fail-closed branch when the runner is absent; that is an inference from source, not retained output |
| `evidence/reproduce-run.log` | complete raw output | environment block, every check line, every figure line, summary, exit 0 | nothing material. Its own `git` line reads `90edf144… (dirty worktree)` |
| `evidence/reproduce-report.json` | compact extract | summary, environment, check statuses, figure statuses | the full report written by the script (740,568 bytes at `/tmp/cdg-reproduction.json`) is not committed; the same command regenerates it |
| runs 4 and 5 | author-reported summaries only | the counts above | no raw output at all |

No run was repeated to fill these gaps: this correction adds no execution. Where
evidence is missing, the matrix and this file say so, and the affected guarantee
(E8) is PARTIAL rather than VERIFIED.

## 4.2 Independent evidence

The two independent audits were produced outside this repository. Their findings
are attributed and reconciled in `independent-audit-findings.md`. They are **not**
part of this directory's execution record, and nothing here was rerun to support
them. Limits, restated: no Antigravity scripts or raw output were available to me,
its API counterexample was not reproduced, and the prior-art bibliography was not
verified. The reviewer states the same limits for his own assessment.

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
- **Not a clean checkout.** The reproduction report records `(dirty worktree)`:
  the run happened in the author's tree with the untracked engineering directory
  present, and no fresh-clone run is retained. E8 is PARTIAL for that reason.
- **Incomplete retention in two runs.** The 26-test and 61-test runs have
  summaries only, and the no-native suite kept its counts but not its failing
  test identities. §4.1 lists this per artifact.
- **One timing measurement, no general performance claim.** The only timing and
  memory measured in this stage is the cost of the CDG-REP-001 open-time check,
  recorded in `integrity-contract.md` §E4 and `evidence/open-cost.txt`. No other
  timing, throughput or latency was measured or compared; the unittest elapsed
  times are incidental.

## 6. Findings

- **OD-1 (E7, PARTIAL; E1 and E4 limited).** The manifest authenticates its
  generation summary and vocabulary but not its per-revision records. Under C1 —
  inconsistent metadata with no recomputed commitment — an edit that pointed a
  revision at another committed source passed every open-time check that existed
  before CDG-REP-001; an ordinary query returned spans that no longer sliced the
  bytes `source_bytes` returned, and the independent oracle agreed with the wrong
  bytes. The receipt path rejected the edit (`StaleEvidenceError`), so the receipt
  was **not** shown to verify incorrectly; the defect was that ordinary retrieval
  accepted it. This is a violation of the broader revision-binding invariant under
  C1, not an absence of manifest signing, and C1 is inside the fault model.
  Reproduced at the pinned tree by
  `test_rebinding_a_revision_source_is_caught_by_the_receipt_only`, now
  `test_rebinding_a_revision_source_is_rejected_before_any_span_is_served`.
  Classified category B in `algorithmic-gap-audit.md` (a hash over a canonical
  record list, applied incompletely); not repaired in this stage.

> **Annotation, 2026-12-14, on top of `5ce9de3`.** The behavioural statements in
> the bullet above are round-2 text about the pinned tree and no longer match the
> shipped code. At this head the source-only rebinding is refused: the first read
> of the revision raises `CorruptionError` (token count first, then token texts and
> byte spans) before a span is served, and `verify_receipt` raises
> `CorruptionError` as well — from the recomputed count, before it compares the
> recorded source digest — not `StaleEvidenceError`. The read-time check compares
> the record's own fields, so two edits are still accepted and are recorded as
> limits, with tests in
> `test_revision_source_binding.py::AcceptedRebindCase`: pointing the record at
> another revision's existing source, frame and token count serves that revision's
> span, and a source equal after NFKC and casefold serves the new bytes. No
> commitment covers the records (V2), so OD-1 is recorded, not repaired. Evidence
> at this head: `evidence/test-run-rep-001.txt`.
- **E6 (PARTIAL).** The crash-injection evidence cited for the current engine
  covers the manifest stage, the shared-blob stage and source tails. The
  five-stage claim in `docs/consolidation/engineering-capabilities.md` refers to
  the round-119/129/130 implementations. A five-stage injection suite for
  `cdg/engine.py` does not exist.
- **OD-3 (E5 limit).** The receipt log has no independent expected tail: an
  edited body, a broken link, a reordering and an intermediate removal are
  detected, a deleted contiguous suffix is not. A head committed per generation
  would still leave receipts issued between commits uncovered.
- **E8 (PARTIAL).** The documented entry point passed in the working tree; the
  clean-checkout form is not demonstrated and two runs have no retained output.
- **V1 (E5, VIOLATED).** Receipt issuance binds the engine's current vocabulary
  digest instead of the selected generation's. Confirmed by source inspection:
  `_issue_receipt` writes `self._vocab_sha256`, while `verify_receipt` requires
  the generation record's `vocab_sha256`. The API counterexample comes from the
  independent audit and was not executed here. The committed receipt tests do not
  cover it, because each issues at the then-current generation. The earlier
  round-1 sentence "no other defect was found in E1–E5 under C0" was wrong and is
  withdrawn.

> **Annotation, 2026-12-13, on top of `8e7cafa`.** This corrects the status, not the
> record: the `VIOLATED` status in the V1 finding above stands as the round-2
> classification and is superseded, not rewritten. The cause is the ENG-002
> repair, merged at `000b276`; `guarantee-matrix.json` was reclassified at
> `8e7cafa`. E5 is VERIFIED by the ENG-002 repair. Quoted from
> `guarantee-matrix.json` (`violations[V1].effect`): *"Repaired. Before the fix a
> receipt could be issued successfully and then fail to verify, attacking the
> central precondition of historical replay. E5 is now VERIFIED; the repaired case
> is covered by engineering/cdg-eng-002."* The revision-binding check
> (`violations[V2].mechanism`) *"compares the token texts and byte spans of each
> read revision with what the declared tokenizer produces for those bytes, raising
> CorruptionError before a span is served."*

- **V3, V4, OD-8.** Load-before-lock ordering (inspected risk), partial receipt
  tail (availability), and inconsistent malformed-metadata rejection (behaviour
  consistency). All are recorded in the matrix and the gap audit; none is
  repaired.
