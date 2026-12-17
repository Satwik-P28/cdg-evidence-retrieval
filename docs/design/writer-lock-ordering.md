# Design: writer-lock ordering and locked state selection (V3 / E6)

**Status:** proposal only. Not authorised, not implemented. No ENG number is
assigned, because ENG-003…ENG-007 require separate authorisation.
**Subject:** `cdg/engine.py::Engine.__init__`, the writable open path.
**Recorded risk:** V3 in `engineering/cdg-eng-001/guarantee-matrix.json`,
"load-before-writer-lock ordering", plus `fault-model.md` §3 exclusion 11 and trust
assumption T2.
**Measured state:** an **unresolved inspected risk**, not a demonstrated defect.
See §1.1. This design claims no concurrency defect beyond that risk.

---

## 1. The exact failure it prevents

A writable `Engine` reads and parses the manifest before it takes the writer lock:

```
cdg/engine.py:370   def _load(self)            # reads manifest.json, builds in-memory state
cdg/engine.py:752   def _acquire_writer_lock() # POSIX flock, LOCK_EX | LOCK_NB
```

The open path at `000b276` is:

```python
manifest_path = self.root / MANIFEST
if manifest_path.exists():
    self._load()                 # <-- state is now fixed
    if self.write:
        self._acquire_writer_lock()
    ...
else:
    if not self.write:
        raise StorageError(f"no CDG engine at {self.root}")
    self.root.mkdir(parents=True, exist_ok=True)
    self._acquire_writer_lock()
    ...                          # initialise a new archive
```

Two writers on one root can both observe the same committed state before either is
excluded. Only the *second* one is excluded, and only after it has already loaded. A
writer that has loaded state S and then commits would publish a generation computed
from S, overwriting what was committed in the interval: a lost update, and a silent
one, because the manifest is content-addressed and each generation digest is
internally consistent.

### 1.1 What is and is not established

**Established (source-level inspection).**

- The lock is non-blocking (`LOCK_EX | LOCK_NB`) and is taken after `_load()`.
- The non-blocking lock prevents two writers from **holding** the lock at the same
  time. It does **not** prevent writer B from taking the lock **after** writer A has
  published and released it, while B holds state that B loaded **before** A
  published. That is the stale-state interleaving.
- `manifest.json` is published with `os.replace`, so a reader or a stale loader
  never sees a half-written manifest. Atomic replacement prevents a **partial** read;
  it does not establish **freshness** of a manifest that was already loaded.
- The branch condition `if manifest_path.exists():` is itself evaluated **before**
  the lock, so the *shape* of the work (load an existing archive, or initialise a
  new one) is also chosen before any exclusion. A concurrent initialiser can change
  that condition in the interval.

**Not established, and not claimed here.**

- No wrong published outcome has been produced by any probe, and none is claimed.
- Probe `repro/probe_p7_writer_lock.py` does not exercise the stale-state
  interleaving. It starts both writers against an immutable archive, so neither can
  commit while the other loads.
- P7's preservation assertions are **weaker than they look**: it checks that the
  manifest text still contains `"r1"`, which is not byte-identical preservation, and
  it does not compare the source tail at all. The stronger assertions are in the
  committed test `tests/integrated/test_persistence.py:145`
  `test_losing_writer_cannot_mutate_the_winner_source_tail`, which appends a partial
  tail and compares `pack.read_bytes()` before and after, and in `:166`
  `test_second_process_writer_is_rejected`. Those two tests cover lock exclusion;
  neither covers state freshness.

So the earlier drafts' sentences "this failure is not reachable at `000b276`" and
"the ordering is wrong but harmless in this version" are **withdrawn**. Neither
follows from P7. The correct statement is: V3 is an unresolved inspected risk. Two
concrete mechanisms make it worth closing — stale loaded state, and a branch
decision taken outside the lock — and both are cheap to close by construction.

This item is first because it is small, it fixes a state-selection window rather than
only a statement order, and a regression test can pin it. It is a hardening item, not
a repair of a demonstrated failure.

## 2. The required change and where

One function, `Engine.__init__`. The requirement is stronger than "move the lock
above `_load()`": **archive initialisation and state selection must both happen under
the writer lock.** The branch decision, the load and the new-archive creation all
move inside the locked region.

### 2.1 Required shape

```python
def __init__(self, root, *, write=False, ...):
    ...
    self.root = Path(root)
    manifest_path = self.root / MANIFEST

    if not self.write:
        # Read-only: no lock, unchanged. A read-only open must not create LOCK.
        if not manifest_path.exists():
            raise StorageError(f"no CDG engine at {self.root}")
        self._load()
        self._receipt_log = ReceiptLog(self.root / RECEIPTS)
        ...
        return

    # Writable: create the root, take the lock, and only then decide what to do.
    self.root.mkdir(parents=True, exist_ok=True)
    self._acquire_writer_lock()          # must happen before ANY state is selected
    try:
        if manifest_path.exists():
            # A competing initialiser may have published while we waited.
            # Adopt that state; never overwrite it.
            self._load()
        else:
            self._initialise_new_archive(...)   # extracted from the old else-branch
        self._receipt_log = ReceiptLog(self.root / RECEIPTS)
        referenced_sources = {...}
        self._open_source_store(writable=self.write, referenced_sources=...)
        self._check_source_references()
    except Exception:
        if self._lock_handle is not None:
            self._lock_handle.close()
            self._lock_handle = None
        raise
```

Four requirements, each testable:

1. **State selection under the lock.** `manifest_path.exists()` is evaluated only
   after `_acquire_writer_lock()` returns. The write/read branch is chosen under
   exclusion, not before it.
2. **Initialisation under the lock.** `_initialise_new_archive` (the old `else`
   branch: generation 0, vocabulary snapshot, source store, manifest) runs under the
   lock, so two initialisers cannot both create generation 0.
3. **Existing published state is preserved when a competing initialiser wins.**
   Because the existence check is re-evaluated after the lock, a writer that loses
   the initialisation race takes the *existing-manifest* branch and adopts the
   published archive. It must not write generation 0 over it.
4. **The lock is released on every failure path.** The `try`/`except` must cover
   `_load()`, `_initialise_new_archive`, `ReceiptLog`, `_open_source_store` and
   `_check_source_references`. Today `_load()` runs before the lock exists, so a
   failed load leaves no lock held; after the change it does, and a missing release
   would wedge the root permanently.

### 2.2 Consequences that must be stated, not hidden

- **A failed writable open can leave an empty root with a `LOCK` file.** Previously
  the root was created only on the new-archive branch. `LOCK` carries no state and is
  already created on every writable open, so an extra empty directory plus an empty
  lock file is harmless, but the module docstring must say so.
- **Read-only opens are unchanged** and still take no lock and create no `LOCK`.
  `Engine(root, write=False)` on a missing root still raises `StorageError`.
- **Fail-fast order changes.** A writer that starts while another holds the lock now
  reports `StorageError` even when the manifest is corrupt, because the lock is
  refused first. That is the intended order and must be stated in the
  `Concurrency` section of the module docstring.
- **A writer whose load fails now releases the lock** instead of never holding it. No
  caller can observe a difference except by succeeding where it used to fail.
- **No new file, flag, error type or persisted byte.** `_acquire_writer_lock` and its
  `flock` semantics are unchanged.

Estimated size: about 12 changed lines in `cdg/engine.py` (plus a small extraction of
the new-archive branch into a helper), about 110 lines of tests. No new module.

## 3. Migration and compatibility impact

None.

- No file format, manifest key, schema value, generation digest or receipt field
  changes. `LOCK` and its `flock` semantics are unchanged.
- Archives written before the change open after it and the reverse holds: the lock is
  not part of the persisted state, and a `LOCK` file left behind by a failed open is
  ignored by every path that reads.
- Read-only behaviour is byte-for-byte unchanged.

## 4. Regression tests that must exist

**Before the change** (these run on the current tree; the first is inverted after the
change, per the convention already used in
`engineering/cdg-eng-001/test_cross_component_evidence_binding.py:185`):

1. `test_characterisation_lock_is_taken_after_the_manifest_is_read` — hold the lock
   from a child process, corrupt `manifest.json`, start a second writable `Engine`,
   and assert that the raised exception is `CorruptionError` (the manifest was read
   first). It passes at `000b276` and is the machine-checked statement that the
   ordering is wrong.
2. Unchanged, must keep passing: `tests/integrated/test_persistence.py:145`
   `test_losing_writer_cannot_mutate_the_winner_source_tail` and `:166`
   `test_second_process_writer_is_rejected` — including the byte comparison of
   `sources.pack`, which is the assertion P7 lacks.

**After the change:**

3. `test_lock_is_taken_before_the_manifest_is_read` — the same set-up as (1); assert
   `StorageError`, not `CorruptionError`. This is the inverse of (1) and is the
   acceptance condition for the ordering.
4. `test_lock_is_released_when_the_load_fails` — corrupt the manifest, open writable,
   expect `CorruptionError`; then repair the manifest and open writable again,
   expecting success. Without the widened `except`, the second open fails with
   "another writer already holds this engine root".
5. `test_lock_is_released_when_initialisation_fails` — force a failure inside the
   new-archive branch (for example an unusable `source_mode`, or a patched
   `_write_manifest` that raises), expect the error, then open writable again on the
   same root and expect success. This is the release path that does not exist today
   and that the wider `try` introduces.
6. `test_stale_state_interleaving_is_excluded` — the synchronised regression for the
   interleaving itself, not only for exception precedence. Build it in two phases and
   let the parent test **measure** the outcome instead of predicting it.

   **Phase A, the current tree (characterisation).** Pause writer A *after* it has
   loaded generation 1 and *before* it takes the lock. While A is paused, let writer
   B commit generation 2 and close. Resume A and let its commit run. Record what
   happened: (i) A published state that dropped generation 2, or (ii) A failed to
   preserve B's committed state, or (iii) A refused to commit. The assertion is that
   one of these is recorded and printed, **not** that a named exception occurs, because
   the exact outcome is not known before execution. If none occurs, the run is
   recorded as "not reproduced" and the design's claim narrows to the source-level
   argument in §1.1. This phase must not be written as "assert `StorageError`".

   **Phase B, after the change.** Before the interleaving starts, record generation
   1's commitment: its `gid`, its generation digest, and the committed revision ids
   that `Scope.active(1)` selects. A then acquires the lock, loads generation 1 and
   pauses. While A holds the lock, B's open must be refused with `StorageError` — B
   cannot both be refused and commit, and it is not asked to. B's refused attempt must
   introduce no committed state: no new generation, no manifest change and no new
   source tail. A then commits **its own** generation 2; the test records A's
   generation 2 commitment (`gid`, digest and selected revisions). A closes.
   A third writer C opens and must observe all three facts:

   - **A's generation 2**, exactly as A recorded it — this is the newly published
     state, not history;
   - **generation 1 unchanged** — same `gid`, same digest, same selected revisions,
     still readable through `Scope.active(1)`; this is the history the test exists to
     preserve, and it is captured before the interleaving starts;
   - **no generation from B** — the refused attempt left nothing behind.

   Use a hook around `_load` (a patched `Engine._load` or a test subclass) for the
   pause, and `run_child` (already used at `test_persistence.py:145`) or a separate
   process for the competing writer, since two `Engine` objects in one process also
   contend on `flock`.
7. `test_competing_initialiser_adopts_the_published_archive` — the initialisation
   race, made deterministic, with a winning state that can be told apart from a fresh
   empty one. Writer A is paused **before it acquires the lock**, on a root that does
   not exist yet. Writer B then initialises the same root, adds a distinctive revision
   (unique document id, revision id and source string), commits generation 1, and
   releases its lock. The distinctive revision is required because an empty generation
   0 has a deterministic commitment: without it, re-creating an equivalent empty
   archive could reproduce the same generation 0 digest while taking the wrong branch.
   A resumes and must **adopt** the published archive: it must not write generation 0
   over it, and it must not pass merely by being refused while B still holds its lock.
   Assert preservation of the winner's state — the manifest bytes B wrote, B's
   generation 0 and generation 1 commitments (gid and digest), and B's committed
   records — and assert that the final archive contains exactly one generation 0, that
   A added no generation of its own, and that B's distinctive revision is still
   readable through A and through a fresh open afterwards.
   A version that only rejects a competing writer while the winner holds the lock
   does not satisfy this test, because it never exercises the decision that was taken
   before the lock.
8. `test_read_only_open_takes_no_lock_and_creates_none` — remove `LOCK`, open
   read-only, assert `_lock_handle is None` and that `LOCK` does not reappear; assert
   two concurrent readers both open.
9. Existing suite unchanged: `tests/integrated/test_persistence.py` (49, 72, 108,
   128, 135, 145, 166) and `tests/integrated/test_engine.py:161`
   `test_single_writer_lock`.

## 5. Guarantee-matrix entries it converts

| Entry | From | To |
| --- | --- | --- |
| E6, limitation "the writer lock is acquired after the manifest is loaded, so two writers can both load before either locks (V3). That ordering is an inspected risk without a deterministic interleaving" | unresolved inspected risk, untested | ordering and state selection pinned by tests (3), (6), (7); release on failure pinned by (4), (5). E6 stays **PARTIAL** for its other gaps: only the manifest/blob/source-tail stages are injected (OD-2), the receipt append is outside the generation transaction (see `receipt-log-tail-recovery.md`), and power loss is not modelled. |
| E1, sub-invariant "generation digest identifies what was published" | unaffected | unaffected; this design commits nothing new. |
| T2 in `fault-model.md` ("the operator is one writer … the ordering is an inspected risk") | load-bearing assumption | still load-bearing, but the ordering half of T2 becomes enforced by construction. Exclusion 11 can then be narrowed to "a second writer that loads and commits while another holds the lock is refused", which is what the tests show. |

It does **not** convert V3 into a "repaired defect", because no defect was
demonstrated. The honest statement after this change is: "the stale-state
interleaving that V3 describes is now impossible by construction and is pinned by a
test", not "V3 caused a failure that is now gone".

## 6. Why it needs no schema or revision-root change

The change reorders and regroups statements inside one constructor. It adds no
persisted byte, no manifest key, no generation field and no receipt field, so
`Engine._generation_digest` and `cdg/receipts.py` are untouched. Nothing that has
already been published changes meaning, and no archive needs a migration step.
