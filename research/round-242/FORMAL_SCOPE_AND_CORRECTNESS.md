# FORMAL_SCOPE_AND_CORRECTNESS.md — R242

Raw evidence: `raw/scope.json`, `raw/defect-audit.json`. Code:
`experiments/round-242/scope.py`, `validation/r242_audit.py`, `validation/r242_verify.py`.
Table: `tables/scope.csv`.

## 1. Scope matrix

Nine operations were exercised against the writer and the archive. A status is one of
`SUPPORTED_AND_VERIFIED`, `SUPPORTED_INSUFFICIENTLY_TESTED`, `UNSUPPORTED_BY_DESIGN`,
`INCORRECTLY_ACCEPTED` or `INCORRECTLY_REJECTED`; the last two would be defects.

| operation | status | observed behaviour |
|---|---|---|
| document deletion | UNSUPPORTED_BY_DESIGN | no deletion API; a direct SQL delete is rejected by the schema with `IntegrityError` in the archive audit |
| document rename | UNSUPPORTED_BY_DESIGN | no rename operation; re-appending identical bytes under a new path creates a second document (2 documents, 2 origins), not a rename |
| reappearance after deletion | UNSUPPORTED_BY_DESIGN | not expressible; re-appending a path continues its ordinal sequence |
| out-of-order ingestion | UNSUPPORTED_BY_DESIGN | the writer derives the ordinal from the row count; a caller cannot inject a gap or lower ordinal |
| merge commit parent | SUPPORTED_INSUFFICIENTLY_TESTED | a merge id is accepted as an opaque origin; the archive does not model parent sets, and history selection is the collector's first-parent rule |
| concurrent reader | SUPPORTED_AND_VERIFIED | a reader transaction sees 1 revision while a writer commits the second; a fresh connection sees 2 |
| concurrent writer | SUPPORTED_AND_VERIFIED | two processes append under SQLite's write lock; after reopen the audit reports 3 revisions |
| interrupted transaction | SUPPORTED_AND_VERIFIED | `os._exit(77)` at each of 10 declared stages; reopen, reconcile, audit and retry pass at every stage |
| corrupted persistent state | SUPPORTED_AND_VERIFIED | a truncated sidecar and a flipped frame byte are both rejected |

Counts: 4 supported and verified, 1 supported but insufficiently tested, 4 unsupported by
design, 0 incorrectly accepted, 0 incorrectly rejected.

The concurrent-writer detail is worth recording precisely: generations were assigned by
commit order, not submission order. In the observed run the process that submitted
second received generation 2 and the process that submitted first received generation 3
(`children: [[0,"APPENDED 3 0",""],[0,"APPENDED 2 0",""]]`). Both committed and the
audit is consistent; the archive does not promise submission-order generations.

## 2. Correctness defects

`raw/defect-audit.json` audits the nine items named in the request against executed
code rather than against completion reports.

| id | verdict | evidence |
|---|---|---|
| D1 CDC accounting | DEFECT_CONFIRMED | 200 revisions over one 200,015 B frame; arm charges 1,000 B/request and reports ratio 1.000; measured decompressor output 200,000 B (200×) |
| D2 Git delta sizes | DEFECT_CONFIRMED | `verify-pack` reports 2,065 B for an object whose `cat-file` size is 28,793 B |
| D3 NaN verifier | DEFECT_CONFIRMED | frozen `rank_replay.verify` accepts a NaN score; `strict_verify` rejects it; 133 committed result files scanned, 0 non-finite scores |
| D4 prefix specification | RESOLVED_BY_SPEC | 31/31 ledger rows recompute from the published rule; R240's reference differed because of its own separator |
| D5 factorial/pack coverage | DEFECT_CONFIRMED | the 24-cell factorial row is `NOT_RUN` and no R240 arm row exists, so a missing or altered R240 factorial result cannot fail the gate |
| D6 driver arguments | DEFECT_CONFIRMED | all 8 documented drivers answer `--help`; a real `run_record.py` invocation with arguments after `--` exits 2 |
| D7 new-result verification | DEFECT_CONFIRMED | `verify_reproduction.classify()` returns `(None, None)` for an R240 factorial result |
| D8 adversarial controls | DEFECT_CONFIRMED | the R240 suite exits 0 with `detected=29, defects=1, verdict=FAIL_WITH_DEFECTS` |
| D9 extracted archive | PASS | the R238 archive receipt passes |

Seven confirmed defects, one resolved by specification, one pass. D1–D3 and D7 are fixed
or superseded by R242 code; D5, D6 and D8 are reported as gate weaknesses of the earlier
tooling and are not repaired in the frozen modules. Their repair is listed as incomplete
in `FINAL_CLAIM_LEDGER.md`.

## 3. Fail-closed verification

`validation/r242_verify.py` classifies every R242 result file and checks structural
invariants: every CDC arm reconstructs every revision and components sum to retained
bytes; every Git fixture check passes and no size mismatch is accepted; every hybrid
cell that is rejected states a reason; every scope row has a legal status; the WikECD
probe has three histories and valid digests; the generalization exact counts equal the
revision count; portability steps all exit 0 and the rebuilt extensions are identical;
the audit has nine items and none is unresolved. An unclassified result is a failure.

Current result: **19 files checked, 0 errors, PASS**. The verifier exits non-zero on any
error and is run in CI (`.github/workflows/cdg-r242.yml`); the CI run itself was not
observed in this environment, so no CI conclusion is claimed.

## 4. What is still incorrect or untested

* D6 (`run_record.py` argument handling) and D8 (a control suite that exits 0 despite
  reporting defects) remain as found. They are test-harness defects, not measurement
  defects, and no manuscript number depends on them.
* D5: the R240 factorial and pack arms are still not represented as gate rows. R242 adds
  its own rows through the verifier, but the historical gap is not retroactively fixed.
* No power-loss claim: `os._exit` is process death, not a VFS or disk fault.
* Reader isolation is two local SQLite connections, not a network server.
* No deletion, rename, merge-parent-set or out-of-order API exists to verify; those
  restrictions must appear in the manuscript, not only in this report.
