# Design: writer-lock ordering (V3 / E6)

**Status:** proposal only. Not authorised, not implemented. No ENG number is
assigned, because ENG-003…ENG-007 require separate authorisation.
**Subject:** `cdg/engine.py::Engine.__init__`, the writable open path.
**Recorded defect:** V3 in `engineering/cdg-eng-001/guarantee-matrix.json`, "load-before-writer-lock ordering".
**Measured state:** a **risk**, not a demonstrated defect. See §1.

---

## 1. The exact failure it prevents

A writable `Engine` reads and parses the manifest before it takes the writer lock:

```
cdg/engine.py:370   def _load(self)            # reads manifest.json, builds in-memory state
cdg/engine.py:752   def _acquire_writer_lock() # POSIX flock, LOCK_EX | LOCK_NB
```

The open path at `000b276` is:

```python
if manifest_path.exists():
    self._load()                 # <-- state is now fixed
    if self.write:
        self._acquire_writer_lock()
    ...
```

Two writers on one root therefore both observe the same committed state before
either is excluded. Only the *second* one is excluded, and only after it has
already loaded. A writer that has loaded state S and then commits would publish a
generation computed from S, overwriting whatever was committed in the interval:
a lost update, and a silent one, because the manifest is content-addressed and
each generation digest is internally consistent.

**What is true today.** This failure is not reachable at `000b276`. Probed in
`docs/audits/cdg-eng-002-reconciliation/repro/probe_p7_writer_lock.py`:

- the second writer, in-process and cross-process, raises `StorageError`;
- the losing writer's manifest and source tail are unchanged;
- `_load()` has no writable side effect: the manifest is read, and
  `_open_source_store(writable=True)` — the first call that can truncate a tail —
  runs *after* `_acquire_writer_lock()`;
- `manifest.json` is published with `os.replace`, so a reader or a stale loader
  never sees a half-written manifest.

So the ordering is wrong but harmless in this version. It is one added side effect
(or one moved line) away from being harmful, and the correctness argument for
"only one writer at a time" should not depend on a list of things `_load() happens
not to do`. That is why this item is first: it is small, it is cheap to pin with a
test, and it closes a class of future mistake rather than a present one.

## 2. The minimal code change and where

One function, `Engine.__init__`, on the existing-manifest branch. Move the lock
acquisition above `_load()`, and release it if the load fails:

```python
manifest_path = self.root / MANIFEST
if manifest_path.exists():
    if self.write:
        self._acquire_writer_lock()      # moved: before any state is read
    try:
        self._load()
        self._receipt_log = ReceiptLog(self.root / RECEIPTS)
        referenced_sources = {...}
        self._open_source_store(writable=self.write, referenced_sources=...)
        self._check_source_references()
    except Exception:
        if self._lock_handle is not None:   # already there; now also covers _load
            self._lock_handle.close()
            self._lock_handle = None
        raise
```

Notes on the shape of the change:

- the `try`/`except` block already releases the lock; it only has to widen to
  include `_load()` and `ReceiptLog`. That is the whole correctness of the release
  path and it needs a test (§4, item 2).
- the root directory already exists on this branch, so no `mkdir` is added.
- read-only engines (`write=False`) are unchanged: they take no lock and must not.
- `_acquire_writer_lock` is unchanged; no new file, no new flag, no new error type.
- the new-root branch is unchanged: it takes the lock before it writes anything,
  which is already the correct order.

Estimated size: about 6 changed lines in `cdg/engine.py`, about 70 lines of tests.
No new module.

## 3. Migration and compatibility impact

None.

- No file format, manifest key, schema value, generation digest or receipt field
  changes. `LOCK` and its `flock` semantics are unchanged.
- Archives written before the change open after it and the reverse holds: the lock
  is not part of the persisted state.
- One behaviour changes, in the fail-fast direction: a writer that starts while
  another writer holds the lock now reports `StorageError` even when the manifest
  is corrupt, because the lock is refused first. That is the intended order and
  must be stated in the `Concurrency` section of the module docstring.
- A writer whose load fails now releases the lock instead of never holding it. No
  caller can observe a difference except by succeeding where it used to fail
  (which is the point).

## 4. Regression tests that must exist

**Before the change** (these run on the current tree; the first must fail after the
change and is then inverted, per the convention already used in
`engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`):

1. `test_characterisation_lock_is_taken_after_the_manifest_is_read` — hold the lock
   from a child process, corrupt `manifest.json`, start a second writable `Engine`,
   and assert that the raised exception is `CorruptionError` (the manifest was read
   first). This test passes at `000b276` and is the machine-checked statement that
   the ordering is wrong.
2. Existing and unchanged, must keep passing:
   `tests/integrated/test_persistence.py:145`
   `test_losing_writer_cannot_mutate_the_winner_source_tail` and `:166`
   `test_second_process_writer_is_rejected`.

**After the change:**

3. `test_lock_is_taken_before_the_manifest_is_read` — the same set-up as (1); assert
   `StorageError`, not `CorruptionError`. This is the inverse of (1) and is the
   acceptance condition.
4. `test_lock_is_released_when_the_load_fails` — corrupt the manifest, open
   writable, expect `CorruptionError`; then repair the manifest and open writable
   again, expecting success. Without the widened `except`, the second open fails
   with "another writer already holds this engine root".
5. `test_read_only_open_takes_no_lock_and_creates_none` — remove `LOCK`, open
   read-only, assert `_lock_handle is None` and that `LOCK` does not reappear; assert
   two concurrent readers both open.
6. Existing suite unchanged: `tests/integrated/test_persistence.py` (49, 72, 108,
   128, 135, 145, 166) and `tests/integrated/test_engine.py:161`
   `test_single_writer_lock`.

## 5. Guarantee-matrix entries it converts

| Entry | From | To |
| --- | --- | --- |
| E6, limitation "the writer lock is acquired after the manifest is loaded, so two writers can both load before either locks (V3). That ordering is an inspected risk without a deterministic interleaving" | risk, untested | ordering pinned by a test (3), release on failure pinned by (4). E6 stays **PARTIAL** for its other gaps: only the manifest/blob/source-tail stages are injected, the receipt append is outside the generation transaction (see `receipt-log-tail-recovery.md`), and power loss is not modelled. |
| E1, sub-invariant "generation digest identifies what was published" | unaffected | unaffected; this design commits nothing new. |

It does **not** convert V3 into a "repaired defect", because no defect was
demonstrated. The honest statement after this change is: "the ordering that V3
describes is now impossible by construction and is pinned by a test", not "V3
caused a failure that is now gone".

## 6. Why it needs no schema or revision-root change

The change reorders two statements inside one constructor. It adds no persisted
byte, no manifest key, no generation field and no receipt field, so
`Engine._generation_digest` and `cdg/receipts.py` are untouched. Nothing that has
already been published changes meaning, and no archive needs a migration step.
