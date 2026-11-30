# R240 adversarial validation

Raw evidence: `raw/adversarial.json`. Code: `experiments/round-240/adversarial.py`.
Each control mutates a real artefact or result and then calls the **actual** production
verification path; a control that does not make that path fail is a finding, not a
silent pass.

## 1. Verdict

`FAIL_WITH_DEFECTS`: 31 controls, **29 detected as failures by the production path**,
**1 genuine defect**, **1 informational finding**. The defect is real and is not fixed
by this round, because the frozen publication code is not modified after the fact
(`PROTOCOL.md` §12).

## 2. The defect

| control | what it does | what happens |
|---|---|---|
| `nan_score` | replaces one hit's score with `NaN` in the recorded result | `experiments/round-117/rank_replay.py::verify` **accepts** it |

Cause: the frozen comparator tests `abs(a - b) > 1e-11`. A `NaN` on either side makes
that comparison `False`, so the "difference" test passes and the record is accepted. A
`NaN` score is silently treated as agreement.

Blast radius: any recorded evidence whose scores were corrupted to `NaN` would pass
replay. Nothing in the committed evidence contains `NaN` (checked: every recorded score
parses as a finite float), so no published number is affected — but the verifier cannot
be relied on to catch such corruption in future.

Mitigation executed, not substituted: `adversarial.py` defines `strict_verify`, which
rejects non-finite values before comparing, and the control `nan_score_hardened` fails as
it should. The recommendation for the paper is to land that predicate in the verifier
and re-run the evidence audit; R240 does not edit the frozen module.

## 3. The informational finding

| control | finding |
|---|---|
| `duplicate_content_multiplicity` | two paths with byte-identical content are counted as two documents in document frequency and both appear in ranking. This is *correct* for an FTS index over two documents, but it means an archive cannot be validated by content digest alone: identical bytes at two paths are two distinct evidence items. Recorded as INFO, not as a failure. |

## 4. The 29 detected controls

Ranking and scores: `missing_ranked_hit`, `extra_ranked_hit`, `reordered_ties`,
`incorrect_score_sign`, `perturbed_scores`, `infinity_score`, `nan_score_hardened`,
`duplicate_hit`.

Receipts and provenance: `receipt_score_tamper`, `receipt_body_digest_tamper`,
`receipt_cutoff_tamper`, `receipt_source_tamper`, `receipt_recomputed_commitment`,
`origin_row_tamper`, `input_manifest_tamper`, `missing_archive_row`.

Evidence pipeline: `evidence_manifest_digest`, `evidence_query_plan_digest`,
`reproduction_arm_missing`, `reproduction_altered_total`,
`reproduction_missing_metadata`, `missing_result_file`, `stale_run_id_overwrite`.

Comparators themselves (the comparator is shown to fail, not assumed to work):
`comparator_missing_hit`, `comparator_extra_hit`, `comparator_nan_score`,
`comparator_df_mismatch`, `comparator_sign_flip`, `comparator_tie_order`.

## 5. Source-level hard cases exercised

The fixture carries the protocol's hard cases as documents: `empty.txt`, `one.txt`,
`revert.txt`, `repeat.txt`, `dup.txt`/`dup2.txt` (identical content at two paths),
`unicode_nfc.txt`/`unicode_nfd.txt`, `repetitive.txt`, `random.txt`, `large.txt`
(a size swing against its parent) and `phrases.txt` (overlapping query phrases), with
cutoffs 7/15/23/31 and 13 queries. Both the production run and the reference ingest them.
Reconstruction evidence is split and must be read that way: `production-fixture.json`
records the SHA-256 of every source the production archive returned, and P11 compares
those digests against the fixture on both sides. `adversarial.json` does **not** carry a
per-case reconstruction table; the per-case statement is not made here.

Unsupported operations are reported as unsupported, not as failures: deletion of a path
from the archive, renaming, non-first-parent merge parents, and cutoffs that are not a
generation index. A "delete-then-re-add" case is not in the fixture and is not claimed.

## 6. Determinism

The control set is generated from a fixed seed (240) and every mutation is applied to a
copy taken inside the run; the script draws nothing from wall clock or OS entropy. The
R240 record is a single execution: the reproducibility statement is about the script's
construction, not about a second run performed in this round.

## 7. What this does not cover

* It does not test concurrent writers or crash-consistency; the archive has no such
  protocol to test.
* It does not test malformed SQLite pages or bit-level corruption; those are not
  reachable through the API the paper claims.
* It exercises `rank_replay.verify` through its recorded-evidence interface, not through
  a fuzzing harness over its parser.
* It found one defect in one predicate. That is evidence of a gap, not a measure of the
  verifier's overall robustness, and it would be wrong to report a "29/31 detection
  rate" as a security property.
