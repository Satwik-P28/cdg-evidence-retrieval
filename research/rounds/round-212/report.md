# R212 — Eliminating the remaining accounting defects

Branch `research/round-211-audit` → new work on `research/round-212-searchable-archive`.
Publication branch `publication/acmse-2027` untouched.

This round inspected `experiments/round-211/core.py` and `experiments/round-211/run2.py`
directly. Every defect below was confirmed in that source before anything was rewritten.
The corrected layer is `experiments/round-212/core.py`; the evidence is
`experiments/round-212/tests/test_r212.py` (10 tests, all passing), where each test first
demonstrates the R211 behaviour and then the corrected behaviour.

## The eight confirmed defects

| # | Defect | Where it was | Evidence in the test suite |
|---|---|---|---|
| 1 | The joint arm charged `s["source"]` (the byte script) while storing and decoding `s["payload"]` (the joint record). | `run2.run`, delta branch | `test_defect1_*` shows the charged total differs from the sum of stored blobs; the corrected `Stored.charge()` sums exactly `blobs()`. |
| 2 | Every full checkpoint was charged `META + source + index`, including the retokenize arm whose contract is that it stores no index. | `run2.run`, full branch | `test_defect2_*` reconstructs `META*n_full + source + index` from the recorded choices and shows the tape is charged. |
| 3 | When the independent arm's source choice was a full frame and its index choice a delta, the full-frame branch charged and persisted the frame's tape instead of the selected index. | `run2.run`, full branch | `test_defect3_*` shows `charged_by_r211 > selected_by_arm`, and that the corrected independent store always carries its index blob. |
| 4 | The vocabulary was charged to the source-only baseline, although token bytes can answer queries without ids. | `run2.run` end | `test_defect4_*` shows `retokenize` pays `vocabulary_bytes`, while a corrected full frame has no vocabulary blob. |
| 5 | Token tapes were costed (`tape_bytes`) but never encoded, persisted or decoded. | `run2.py` | `test_defect5_*` asserts R211 core has no `encode_tape`/`decode_tape`, and that the corrected tape round-trips and rejects corruption. |
| 6 | Sums of serialized components were called complete archives. | `run2.main` | `test_defect6_*` shows a real database is larger than its component sum, and reports the overhead explicitly. |
| 7 | Phrase-dictionary growth depended on earlier arm choices, so per-revision costs were not independent. | `run2.window_cost` | `test_defect7_*` shows the same revision costs less after its phrases are already in the dictionary; the corrected choice-time charge is a fixed function of the delta. |
| 8 | The revised frame contract excluded the requested payload, so it was not the R151 contract. | `run2.delta_option` | `test_defect8_*` constructs a revision that passes the dependency-only ratio (≤1.5) and fails the total-activation ratio (>1.5). |

## The corrected invariants

1. **One write set.** A stored revision is a `Stored` whose `blobs()` mapping is both the
   charge and the write set. There is no separate `source`/`index` number.
2. **Tapes are bytes.** `encode_tape`/`decode_tape` are real, with a magic prefix and
   trailing-byte check, so a stored tape is independently decodable.
3. **The dictionary is charged once.** Choice-time cost uses `phrase_cost()`, an
   order-independent upper bound; the shared table is a single archive table.
4. **Component totals are labelled.** `Accounting.component_total()` says in its name and
   its `note` that it is not an archive size; the archive reports `os.stat` separately.
5. **Three activation ratios, kept apart.**
   - `dependency_ratio` = decompressed anchor frames / own frame.
   - `source_total_ratio` = (dependency + stored source) / own frame — enforced ≤ 1.5.
   - `activation_with_index_ratio` = (dependency + source + index metadata) / own frame —
     reported, never called R151-compatible.

   R211 enforced only the first and described it as the frame contract. R212 enforces the
   second (the R151-style total for the stored source) and reports the third.

## What this changes in the R211 claims

* "The frame contract is enforced at 1.5" was true only for the dependency-only metric.
  The total-activation metric was not computed anywhere. **Withdrawn as stated; replaced
  by the three-metric report above.**
* "The joint arm stores X bytes" was charged with the byte script, not the joint record.
  The R213 archive charges the persisted record; see `round-213/report.md`.
* "Tape elimination saves N bytes" was a cost that was never written. The archive stores
  tapes (arms F/G/I) and charges them.

## Bugs found while building the corrected layer

Two additional defects surfaced when the corrected code was first executed; both are fixed
and covered by R213 tests:

* `decode_vocab` called `read_uvarint(body)` without the index argument. It had never been
  exercised because R211 built vocabularies in memory. Fixed to `read_uvarint(body, 0)`.
* `prepare` attached a source anchor to revisions that were stored as full frames, so the
  verifier charged a dependency the decoder never touched (dependency ratios up to 72×).
  Fixed: an anchor is recorded only when the stored payload is a delta.

## Checks

```
PYTHONPATH=experiments/round-212 /tmp/v/bin/python -m pytest -q experiments/round-212/tests
# 10 passed
```
