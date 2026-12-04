# Counterexamples and negative controls

The 100,000-comparison differential run for CDG-FB-002 found **zero mismatches**, so this directory
contains no witness JSON.  Absence of witnesses is not evidence that no bug exists; it means this
run's generators did not expose one.

Negative controls are executed and asserted by `tests/integrated/randomized.py`:

- a non-overlapping phrase counter is rejected on `a a a a a` / `a a`;
- a dropped negative endpoint coefficient produces a different count;
- copied-only shared counting without boundary/local correction is rejected.

Deliberate failure cases are preserved as regression tests rather than witness files:

- process killed after writing a new vocabulary snapshot but before publishing the manifest
  (`test_crash_after_vocab_before_manifest_leaves_old_generation_readable`);
- a second process attempting to become writer (`test_second_process_writer_is_rejected`);
- a truncated trailing source record and a truncated committed source
  (`test_persistence.py`);
- tampered compressed frame payload, tampered mapping checksum, missing referenced frame
  (`test_compressed_store.py`);
- copied compact spans incorrectly borrowed from reference offsets after a byte-shifting edit
  (`test_compact_shared.py`).
