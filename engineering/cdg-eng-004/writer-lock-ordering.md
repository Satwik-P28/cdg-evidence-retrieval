# CDG-ENG-004 — Writer-lock ordering

**Status:** design only, revised after independent review. No production code, no
probe, no schema change, no revision-root change, no change to what
`verify_all_receipts()` promises, and no edit to `guarantee-matrix.json`. This
branch adds this file and nothing else.

| Item | Value |
| --- | --- |
| Assignment | CDG-ENG-004, writer-lock ordering (V3 / OD-6 / F12) |
| Base commit | `000b276847fecc9d7f82fe0c10f170e776eee028` (main after the PR #168 merge) |
| Branch | `research/cdg-eng-004-writer-lock-ordering` |
| Draft PR | #171, kept draft |
| First head reviewed | `61172d2741d5b481a20a76772aadf749ae492eba` |
| First review (`61172d2`) | **CHANGES REQUIRED**: six blocking findings, ENG004-B1 to B6 |
| Second review (`499e40e`) | **CHANGES REQUIRED**: B1, B2, B3 and B6 closed; B4 and B5 partially closed; three remaining findings, R2-B1 to R2-B3. A1 and A8 remain recommended; production repair and merge clearance withheld |
| Third review (`b6b1d74`) | **CHANGES REQUIRED**: R2-B1 and R2-B2 closed; R2-B3 partially closed; two findings, R3-B1 and R3-B2. A1 and A8 remain recommended; production repair and merge clearance withheld |
| Head after this revision | the commit that adds this paragraph; the PR shows the exact SHA |
| Files | `engineering/cdg-eng-004/writer-lock-ordering.md` only |
| Executed | Nothing. No test, probe, counterexample or measurement |

Line numbers refer to the base commit. A claim is either read from that source,
read from a committed document in this repository, or marked **designed, not
executed**.

V3 stays an **inspected risk**. No executed counterexample exists. This note
does not classify it as a violation, and it does not raise any guarantee.

## 0. Response to the review findings

| Finding | Where this revision closes it |
| --- | --- |
| **B1** Fresh-root initialisation has the same race | §1.3 (both branches), §1.4, §1.7, §5 T1 and T5, §5.1 fresh-root variant |
| **B2** Expected-head comparison is insufficiently specified | §1.6 (complete persisted bytes, expected-value advancement), §3.3, §4.2, A4, T4, T15 |
| **B3** Constructor failure and lock lifecycle | §1.7 (both branches, one cleanup boundary), T14, A2 |
| **B4** Publication failure boundaries are incomplete | §1.8 (publication point, before and after `os.replace`), §3.3, T10 |
| **B5** Receipt recovery promises exceed available evidence | §3.4 (seven conditions; no "last fsync" claim), T8, A7 |
| **B6** Acceptance-test authorisation is incomplete | §5 T1-T17, A5 (now names all of them) |

The second review closed B1, B2, B3 and B6 at design level and did not reopen
them. Its three remaining findings are closed here:

| Finding | Where this revision closes it |
| --- | --- |
| **R2-B1** Incorrect interruption boundary | §1.8 (three outcome states), §2.2, §2.3, T10 |
| **R2-B2** Overgeneralized rollback | §1.8 (failure attribution table; persisted state separated from in-memory state), T10 |
| **R2-B3** JSON completeness is not record completeness | §3.4 (framing-aware R3), §2.10 (qualified verification success), T7, T8 |

The third review closed R2-B1 and R2-B2, and left R2-B3 partially closed. Its
two remaining findings are closed here:

| Finding | Where this revision closes it |
| --- | --- |
| **R3-B1** Unclassified unterminated records | §3.4 R3 (six framing categories; four unterminated) |
| **R3-B2** Open-time validation overstatement | §4.2 item 3 (the review's replacement text, verbatim) |

The two non-blocking test conditions are applied in §5: T10 now injects the
filesystem error separately at the manifest replacement and at the
vocabulary-snapshot replacement, and T8 keeps the R5-R7 assertions. T12, T13,
T15, T16 and T17 keep their acceptance; T8 stays with ENG-005.

Test conditions from the second review are applied in §5: T1 (actual lock
ownership), T2 (capture A's generation before resuming B), T3 (literal source
bytes and unchanged receipt identity), T4 (a mutation that preserves the head
generation digest), T5 (mandatory receipt), T6 (real termination and lock
ownership), T7 (the specific exception), T9 (raw and compressed stores), T10
(rewritten), T11 (validity established first), T14 (retained failed instance).

The B2 clarification is applied in §1.6: for a fresh archive the expected state
is manifest absence until the initial publication. The B3 clarification is
applied in §1.7 and T14: the failed constructor instance stays referenced
while reacquisition is attempted.

Documentation corrections applied, in the reviewer's order:

1. §1.1: the non-POSIX refusal is stated for writable opens that need `fcntl`,
   not for all runtimes.
2. §1.5: the absolute "no deadlock is possible" is replaced by a statement about
   the inspected non-blocking acquisition.
3. §3.1: the recovery list now separates what is authenticated at open from what
   is verified on use.
4. §3.2: receipt-generation mismatches are separated from archive-open
   rejections.
5. §3.3: internal consistency is separated from historical immutability and
   original revision identity (V2).
6. §4.1: the generation digest is described as checking individual generation
   summaries within the declared failure model.
7. §4.3: the damage sequence is conditional, and step 3 is named as a loud
   signal too.
8. §6.1: missing five-stage coverage is stated as a coverage limitation for this
   engine, not as a contradiction of evidence from other implementations.

Three claims from earlier heads are withdrawn: that fresh-root initialisation
is safe by ordering (§1.3), that recovery can establish "the last fsynced
append" (§3.4), and that the return of `os.replace` is the interruption
boundary (§1.8).

---

## 1. The invariant

### 1.1 There is one lock, and it is the only mutual-exclusion primitive

CDG has exactly one writer lock: a POSIX `flock` on `<root>/LOCK`, taken
exclusive and non-blocking (`cdg/engine.py:752-767`; `fcntl.flock(...,
LOCK_EX | LOCK_NB)` at `:763`). There is no per-file lock, no lease, no epoch
counter, no owner identity and no lock on the receipt log. A second writer is
refused with `StorageError` ("another writer already holds this engine root",
`:766`).

The `LOCK` file has no content. The code opens it `"a+b"` and never writes it
(`:753`). The exclusion lives in the open file description, so the kernel
releases it when the descriptor closes, including on process death
(`:2012-2032` closes it; `:325-327` closes it when existing-root construction
fails).

A runtime without `fcntl` is refused when a **writable** open needs the lock
(`_acquire_writer_lock`, `cdg/engine.py:757-762`). Read-only opens never take the
lock (`:311-312`), so that refusal is a property of writable opens, not of the
runtime as a whole.

The existence of `LOCK` on disk proves nothing about who is writing.

### 1.2 INV-W1, stated exactly

> **INV-W1.** For one archive root, a process that opens a writable engine must
> acquire the exclusive `flock` on `<root>/LOCK` **before** it decides whether the
> archive exists or must be initialised, **before** it reads committed state,
> **before** it constructs any adapter that can truncate or append, **before** it
> appends to `<root>/receipts.log`, and **before** it replaces
> `<root>/manifest.json`. It holds that lock until it closes. It reads committed
> state once, after the lock is held, and every publication it makes is a function
> of the state it read under that lock plus its own changes made under that lock.

Five corollaries fix the parts that are easy to get wrong:

- **C0 — initialisation decision.** The decision "the manifest is absent, so
  initialise a new archive" is made under the lock, and the absence is
  rechecked under the lock. An initialising writer must not create a manifest
  over an archive another writer published.
- **C1 — state selection.** The new generation id, the next sequence number and
  the document set come from the manifest observed under the lock. A new
  generation must never reuse a `gid` that is already published.
- **C2 — no stale replacement.** A writer must not replace the manifest with a
  generation list that omits the manifest it had to observe. It either re-reads
  it under the lock and adopts it, or it refuses.
- **C3 — payload before publication.** Blobs, frames and the vocabulary snapshot
  are installed before the manifest is replaced. The manifest replacement is the
  single publication point.
- **C4 — receipt after publication.** A receipt may be appended only after the
  generation it names is in the replaced manifest.

### 1.3 The current code violates INV-W1 in both constructor branches

The constructor chooses a branch before it takes the lock, and the two branches
fail differently.

**Existing-root branch** (`cdg/engine.py:305-328`):

```text
305  manifest_path = self.root / MANIFEST
306  if manifest_path.exists():        <- decision, no lock held
307      self._load()                  <- committed state read, no lock held
311      if self.write:
312          self._acquire_writer_lock()
313      try:                          <- cleanup boundary starts here
314          self._receipt_log = ReceiptLog(...)
320          self._open_source_store(writable=self.write, ...)
323          self._check_source_references()
324      except Exception:             <- lock released on failure
```

**Fresh-root branch** (`cdg/engine.py:329-366`):

```text
329  else:                             <- same decision as line 306
330      if not self.write:
331          raise StorageError(...)
332      self.root.mkdir(parents=True, exist_ok=True)
333      self._acquire_writer_lock()
334      ...
365      self._write_vocab()
366      self._write_manifest()        <- publishes generation 0, no recheck
```

The existence check at `:306` is the branch selector for **both** paths. In the
fresh-root path it runs before the lock at `:333`, and nothing rechecks
existence before `_write_manifest()` at `:366`. So a writer that observed "no
manifest" can hold a stale branch decision, take the lock after another writer
has finished initialising, and then publish a generation-zero manifest over
that writer's archive. This is the reviewer's B1 and it is separate from the
existing-root stale-state case. Moving `_load()` alone does not repair it.

The earlier draft said the fresh-root branch was "correct: it takes the lock
before it creates the manifest". That was wrong. The lock is taken before the
manifest is **written**, but the decision that leads to writing it was taken
before the lock. The claim is withdrawn.

| Step | Required order | Current code | Holds? |
| --- | --- | --- | --- |
| 0 | Take `LOCK` (writable) | existing root: `:312`, after the decision; fresh root: `:333`, after the decision | **No** |
| 1 | Decide existing vs. initialise, under the lock | decision at `:306`, before the lock | **No** |
| 2 | Read and validate manifest | `_load()` at `:307`, before the lock | **No** |
| 3 | Open writable source store (may truncate) | after the lock, `cdg/engine.py:313-323` (existing) / `:364` (fresh) | Yes |
| 4 | Install payloads | during `add_revision`; `put` appends and fsyncs (`cdg/source_store.py:153-164`) | Yes |
| 5 | Install vocabulary snapshot | `cdg/engine.py:940`, before the manifest write at `:970` | Yes |
| 6 | Replace manifest atomically | `cdg/engine.py:970` → `:714-716` → `:127-142` (`os.replace` at `:134`) | Yes |
| 7 | Append receipt | `cdg/engine.py:1722-1723` → `cdg/receipts.py:175-189`, after the generation exists | Yes |

### 1.4 What each lock protects

| Protected object | Written at | Why the lock is needed |
| --- | --- | --- |
| The decision "this archive exists / is new" | `cdg/engine.py:306` | A stale decision creates a second archive over a published one (B1) |
| `manifest.json` | `cdg/engine.py:714-716`, `os.replace` at `:134` | Only one writer may publish a generation; otherwise two writers race the same head |
| `sources.pack` tail | appends `cdg/source_store.py:153-164`; truncation `:117-124`, `:127-132` | A writable open truncates an interrupted tail; a loser must not truncate the winner's in-flight record (`tests/integrated/test_persistence.py:145`) |
| `source_frames.pack` / frame index | `cdg/compressed_store.py:147-197`, `:297-302` | Same tail rule for the compressed store |
| `receipts.log` | `cdg/receipts.py:175-189` | Two appenders would fork the `prev` chain and duplicate the head |
| `manifest.json.tmp` and other temporaries | `cdg/engine.py:127-142` | Two writers would collide on the same temporary name |
| The in-memory state that the next manifest is built from | `cdg/engine.py:661-698` | A stale copy silently rewrites history (§1.5) |

### 1.5 Why any other order fails

| Wrong order | Result |
| --- | --- |
| Load, then lock (existing root) | Writer B loads generation *n*. A commits *n+1* and closes. B takes the lock with *n* in memory and publishes its own generation at `gid = n+1` (`:941`), replacing A's committed generation (`:970`). A's revisions and A's receipt target disappear from the published state. A lost committed generation, not a torn file. |
| Decide existence, then lock (fresh root) | B sees no manifest at `:306`, pauses, A initialises and closes, B takes the lock at `:333` and writes a generation-zero manifest at `:366` over A's archive. Separate mechanism, same class of loss (B1). |
| Open the writable source store before the lock | The writable open truncates an interrupted tail (`cdg/source_store.py:117-124`). A losing writer would truncate the winner's in-progress append. `test_losing_writer_cannot_mutate_the_winner_source_tail` (`tests/integrated/test_persistence.py:145`) checks the current order. |
| Append a receipt before the manifest replaces | The receipt body binds `generation_digest` (`cdg/engine.py:1708`). A receipt for a generation that never publishes could never verify; the log would carry a record no committed state explains. |
| Write the manifest before the payloads | A committed revision would name a source digest that is not on disk; `_check_source_references` (`cdg/engine.py:560`) would then reject the archive on the next open. |
| Take a second lock after `LOCK` in a different order on two code paths | No second lock exists today, so the inspected non-blocking acquisition does not introduce a blocking lock-order cycle. A future second lock would need one fixed order on every path; that requirement is not a claim that a deadlock exists now. |

`LOCK_NB` turns contention into `StorageError` (`cdg/engine.py:763-766`), so the
current competition failure mode is a refused open, not a hang. A writer that
re-acquires the lock on a second descriptor in the same process gets the same
`StorageError`. The risk in this file is mis-ordered state selection, not a
hang.

### 1.6 What the expected-state comparison must compare (B2)

The first draft proposed comparing the head generation digest. That is not
enough. `_generation_digest` (`cdg/engine.py:644-659`) covers five fields:
`gid`, sorted `active`, `max_seq`, `vocab_sha256` and `vocab_count`. It covers
no revision record, no document `reference`, no record order and no earlier
generation's content. That is precisely V2 / OD-1
(`guarantee-matrix.json:38-46`). Two manifests can share a head generation
digest and differ in revision records, so digest equality cannot establish that
the writer is extending the manifest it read.

**Required comparison.** Compare the complete persisted manifest bytes, or a
runtime digest of those bytes. No schema change is needed, and this is not a
revision-root commitment: nothing new is stored.

- At open, while holding the lock, the writer reads `manifest.json` once. The
  bytes it read are its expected state; a runtime digest of those bytes is the
  expected value.
- Immediately before `os.replace`, the writer re-reads `manifest.json` and
  compares bytes (or the digest). On disagreement it refuses and leaves the file
  byte-identical. This catches a changed revision record that leaves the head
  generation digest unchanged.
- **Expected value advancement.** After a successful publication the expected
  value becomes the digest of the bytes just written. Without advancement, a
  writer's second legitimate commit would compare against its first read and
  reject itself. Two consecutive commits by one writer must succeed (T15).
- For a fresh archive the expected state is **manifest absence** until the
  initial publication. The comparison is then "the manifest is still absent",
  not "the bytes equal X". After the initial replacement, the expected value
  becomes the bytes just written. This is the review's B2 clarification.
- A failed commit whose replacement did not occur leaves the expected value
  unchanged. A commit whose replacement is established must advance it to the
  published bytes before any retry (§1.8).

This is a defensive runtime comparison under the single-writer locking model. It
is not a security guarantee against an uncooperative writer. A writer that
rewrites the manifest and recomputes every commitment is still class C2 and is
still out of scope (`fault-model.md` §1).

### 1.7 Exception-safe lock ownership in both branches (B3)

The existing-root branch releases the lock only for failures inside `try` at
`:313-328`. `_load()` sits at `:307`, outside that boundary. The fresh-root
branch (`:329-366`) has no cleanup boundary at all: a failure in `ReceiptLog`
(`:352`), the source store (`:364`), `_write_vocab()` (`:365`) or
`_write_manifest()` (`:366`) leaves `_lock_handle` open until garbage
collection.

Required structure for both branches:

1. For a writable open, acquire `LOCK` first, and enter one exception-cleanup
   boundary that closes `_lock_handle` on every failure path.
2. Under the lock, decide existing versus initialise, and recheck manifest
   existence at that point.
3. Under the lock, run `_load()` (existing) or build generation zero (fresh),
   both **inside** the same boundary.
4. Under the lock, construct `ReceiptLog`, open the source store, and run
   `_check_source_references()`.
5. Under the lock, for the fresh branch, publish the vocabulary snapshot and the
   generation-zero manifest.
6. Release the lock only through `close()` or through the single failure path.

Read-only opens keep their current behaviour: no lock, no cleanup obligation.

The regression for this is T14: force a constructor failure in each of those
five places, then open a valid writer on the same root **while keeping a
reference to the failed instance**. A leaked `flock` on the failed engine's
descriptor makes the second open fail, so the test is decisive. Without that
reference, garbage collection could close the descriptor and hide the missing
explicit cleanup (review clarification on B3).

### 1.8 The replacement boundary and failure attribution (B4, R2-B1, R2-B2)

`_atomic_write` writes a temporary, fsyncs it, calls `os.replace`
(`cdg/engine.py:134`), then fsyncs the directory (`:139-142`). The authoritative
event is **the replacement itself**, not the return of the call to the process.

**Outcome states.**

| State | Manifest on disk | What it means |
| --- | --- | --- |
| Before the replacement occurs | *n* | The old manifest is authoritative |
| During the replacement, outcome unknown | *n* or *n+1* | A process killed while the replacement is in flight may leave either. Atomic replacement prevents a mixed manifest; it does not make the call's return the boundary |
| After the replacement is established | *n+1* | The new manifest is authoritative |

For a **live** process the attribution is narrower. An exception raised by
`os.replace` means the call returned an error, so the replacement did not
occur. An exception after `os.replace` returned, such as the directory `fsync`
at `:140`, means the replacement is established. A **process death** during the
call is the outcome-unknown case, and recovery simply reads whichever manifest
is present.

**Failure attribution.** The first draft grouped payload, vocabulary and
manifest failures together and said all of them invoke the rollback handler.
The code does not support that. The handler (`:966-981`) covers only
`_bind_legacy_source_mappings()` and `_write_manifest()` (`:969-970`).

| Failure | Where | Persisted manifest | Handler ran? | Writer state after the exception |
| --- | --- | --- | --- | --- |
| Payload install | `add_revision`, `:858-870` (`_sources.put` at `:868`) | Unchanged; the record is registered only at `:889-894` | No | No pending record was added. Orphan blobs remain, unreferenced |
| Vocabulary publication | `commit_generation`, `:939-940`, before `try` at `:966` | Unchanged | No | Generation list unchanged; pending revisions kept; `_vocab_dirty` still set |
| Temporary write or fsync of the temporary | `_atomic_write`, `:129-133`, inside the handler | Unchanged | Yes | Rolled back to *n*; pending kept (`:978`) |
| `os.replace` returns an error | `:134` | Unchanged, because the call failed | Yes | Rolled back to *n*; retry only after the consistency check |
| Directory `fsync` raises | `:139-142` | **n+1**, established | Yes | Rolled back to *n*, which now disagrees with the file |
| Process death during `os.replace` | `:134` | *n* or *n+1*, unknown | Not applicable | No live state; recovery reads the file |

**Required rule.** Persisted-state guarantees and in-memory exception handling
are separate obligations. A retry is permitted only when the writer has
established that its in-memory state is consistent with the persisted head.
"The manifest has not advanced" is not sufficient: in the payload and
vocabulary cases the handler never ran, and in the post-replacement case it ran
wrongly. Before any retry the writer must either re-read the manifest under the
lock and reconcile, or refuse and close.

A writer that rolls back in memory while the manifest has advanced will reuse
`gid = n+1` on its next commit (`:941`), which is the same gid collision as
§1.5. So this boundary is not cosmetic.

This section makes no power-loss claim, and it does not introduce a five-stage
fault model. It states what a live process must do, and what recovery must
assume, around its own replacement.

### 1.9 The exact meaning of "last committed"

Today "the last committed generation" means **the last manifest to reach
`os.replace`**. It does not mean "the last commit made by the writer that held
the lock". The manifest is replaced atomically (`:127-142`) and only after the
payloads, so a reader always sees one intact manifest. But nothing in the stored
format binds the manifest to the writer that held `LOCK` at replacement time:
there is no writer epoch, no expected-head field and no owner field.

A writer that loaded before another writer committed can satisfy every check in
`_load` (`:370-524`) and still publish over a newer head. That is the gap this
note isolates. Closing it needs no schema change: the runtime comparison in
§1.6 turns a silent loss into a loud refusal.

Internal manifest consistency does not establish historical immutability or
original revision identity. V2 (`guarantee-matrix.json:38-46`) limits that claim
explicitly, and this note does not widen it.

---

## 2. Failure modes and the state the system must recover to

Each row states what the code does now, with a citation, and the state a
recovery rule must produce. "Required" means a rule this note proposes; none is
implemented.

| # | Failure | Current behaviour | State the system must recover to |
| --- | --- | --- | --- |
| 2.1 | Crash after payload install, before the manifest replace | Manifest stays at *n*. Installed blobs and snapshots are content-addressed and unreferenced (`cdg/engine.py:940-970`). | Generation *n* is the served state. Pending revisions are absent and must be re-added. Orphan blobs are ignored, never served (`_require_committed_source`, `cdg/engine.py:1869-1873`). Receipts unchanged. |
| 2.2 | Process killed during the replacement (`os.replace` in flight) | Outcome unknown: `manifest.json` is *n* or *n+1*. A temporary may remain and is ignored on open (`tests/integrated/test_persistence.py:128`). | *n* or *n+1*, whichever is present, taken as authoritative after a full open-time revalidation (§3.2). Never a mixed manifest. |
| 2.3 | Exception after the replacement is established (directory `fsync` at `cdg/engine.py:140`) | The manifest is *n+1*, but `commit_generation` rolls the in-memory state back to *n* (`:966-981`). | *n+1* is published. The live writer must adopt it or refuse and close (§1.8). It must not commit again from rolled-back state. |
| 2.4 | Process kill (`SIGKILL`) at any point | Same files as 2.1/2.2/2.3. The kernel releases the `flock` when the descriptor closes; no lock state is stored in the file (`cdg/engine.py:752-767`). | Same as 2.1-2.3, plus: the next writer acquires the lock without manual cleanup. No test covers this today (T6). |
| 2.5 | Partial write to `sources.pack` | A trailing record that no committed revision references is ignored on read and truncated by the next writable open (`cdg/source_store.py:117-124`, `:127-132`); compressed equivalent in `cdg/compressed_store.py:147-197`, `:297-302`. | The committed prefix is preserved. A referenced record is never forgiven: its absence or digest mismatch is `CorruptionError` (`cdg/engine.py:560`). Truncation must happen only while holding `LOCK` (§1.3 step 3). |
| 2.6 | Two writers at once, both reaching the lock | The second fails fast with `StorageError` and mutates nothing (`tests/integrated/test_persistence.py:145` and `:166`). | Writer A continues unchanged. B must reopen after A closes. |
| 2.7 | Two writers serialised by a stale load (existing root) | **Designed, not executed.** B publishes at `gid = n+1` from stale memory (`cdg/engine.py:941`, `:970`), replacing A's generation. See §5.1. | A's committed generation, its revision records and its receipts survive. B either adopts the newer head and publishes *n+2*, or refuses. No `gid` is reused. |
| 2.8 | Two writers serialised on the fresh-root decision | **Designed, not executed.** B saw no manifest at `:306`, takes the lock at `:333` after A finished, and writes generation zero at `:366`. See §5.1 variant. | The first published archive survives. B adopts it or refuses. No second generation-zero manifest is written. |
| 2.9 | Interrupted receipt append | A partial last line makes `ReceiptLog._load` raise (`cdg/receipts.py:150-153`). `ReceiptLog` is constructed for read-only and writable engines alike (`cdg/engine.py:314`), so the archive cannot be opened at all. | Every complete record present on disk is preserved; invalid complete records are rejected; only the incomplete suffix is handled, under a separately authorised policy (§3.4). |
| 2.10 | Crash after the manifest replace, before the receipt append | The generation is visible; no receipt exists for it. | Generation *n+1* is served. The log is shorter by one record. `verify_all_receipts()` (`cdg/engine.py:1860-1865`) passes **only if every retained receipt already verifies**. The missing receipt does not itself introduce a failure; a pre-existing unverifiable receipt, such as the V1 legacy case, still fails. Receipt issuance is not part of the commit. |

---

## 3. Receipt-log recovery and generation-state consistency

### 3.1 What recovery reads

Recovery reads the manifest as the only authority, then what the manifest
commits. It does not read every payload at open.

1. `manifest.json`, parsed and schema-checked (`cdg/engine.py:370-386`).
2. The vocabulary snapshot named by its digest; the filename is the digest
   (`:434-440`).
3. Every generation record: dense `gid`, recomputed digest, vocabulary prefix
   digest and count (`:442-460`).
4. Every revision record, its `seq`/`generation` ordering, each document's
   reference, and the active-map reconstruction (`:462-524`).
5. Source presence and frame-mapping bindings for committed revisions
   (`_check_source_references`, `:560`). This checks that each committed source
   is present and that its mapping digest matches. It does not authenticate
   every positional frame or shared-index blob at open.
6. Positional and shared payloads are decoded and digest-checked when they are
   used, not at open (`_frame`/`_shared`; `decode_frame` with an expected digest,
   `cdg/postings.py:203`).
7. The receipt log: every line, its id and its `prev` link
   (`cdg/receipts.py:150-169`).
8. The packs: committed prefix plus possibly an unreferenced tail
   (`cdg/source_store.py:70-125`).

### 3.2 What it must reject, and at which stage

**Rejected at archive open:**

| Condition | Rejected by |
| --- | --- |
| Manifest is not JSON, not an object, wrong schema/format/tokenizer | `CorruptionError` / `SchemaError`, `cdg/engine.py:370-386` |
| Generation digest does not recompute | `cdg/engine.py:449-452` |
| Generation ids not dense, or vocabulary counts decrease | `cdg/engine.py:442-460` |
| Vocabulary prefix digest disagrees with a generation | `cdg/engine.py:458-460` |
| Active map is not the last revision per document up to `max_seq` | `cdg/engine.py:500-523` |
| A committed source is missing, or its mapping digest is not bound | `cdg/engine.py:560` |
| Receipt log ends with a partial record | `cdg/receipts.py:151-153` |
| Receipt chain broken, duplicate id, empty line | `cdg/receipts.py:155-169` |

**Rejected during receipt verification, not at open:**

| Condition | Rejected by |
| --- | --- |
| Receipt names a generation whose digest changed | `StaleEvidenceError`, `cdg/engine.py:1750-1751` |
| Receipt's vocabulary digest disagrees with its generation | `cdg/engine.py:1754` |
| Receipt names a revision outside its pinned scope, or omits one | `cdg/engine.py:1797-1836` |

The second table requires a caller to verify a receipt, or to call
`verify_all_receipts()` (`cdg/engine.py:1860-1865`). An archive can open with a
receipt that will fail later.

### 3.3 How it proves the recovered state is the last committed one

The proof has three parts, and only the first two hold today.

1. **Atomic publication.** The manifest is the only publication point and is
   replaced with `_atomic_write`: write temporary, `fsync`, `os.replace`,
   `fsync` the directory (`cdg/engine.py:127-142`). A reader sees a complete
   manifest, never a mixture, and sees the new one only after the payloads it
   names were installed (`:940-970`).
2. **Recomputation on open.** Every generation digest, vocabulary prefix, record
   order and active map is recomputed from the loaded bytes and compared
   (`:442-524`). So the served head is exactly the head the file describes, and
   every earlier generation is its committed prefix.
3. **Writer attribution - missing.** Nothing proves the manifest on disk was
   written by the process that held `LOCK` when it was replaced. There is no
   committed head to compare against and no writer epoch. Therefore "last
   committed" is established *relative to the file that is present*, not
   *relative to the commit that last held the lock*.

Internal consistency is not historical immutability, and it is not original
revision identity. A consistent manifest can describe a consistent state that
omits an earlier committed generation, and V2 already records that revision
records are not committed at all.

The declared weak points are §2.7, §2.8 and §2.3. The minimal closure is
runtime, not format: the complete-manifest comparison of §1.6, taken under the
lock, plus the post-replacement rule of §1.8. A receipt issued for a replaced
generation fails `verify_receipt` (`cdg/engine.py:1750-1751`), and a source named
only by the lost generation is refused by `_require_committed_source`
(`cdg/engine.py:1869-1873`). Neither reports the loss by itself; both require a
caller to ask.

### 3.4 Receipt-log recovery, stated as an obligation (B5)

The first draft required the recovered log to equal "the last fsynced append".
The format cannot support that. A complete line can be on disk without a
completed `fsync`, and nothing in the receipt records whether the append
finished. The requirement is withdrawn.

The recovery contract has seven conditions. None is implemented. Condition R3
is framing-aware: the log is newline-delimited, and JSON validity does not
decide whether deletion is permissible. The implementation belongs to ENG-005
(A7).

- **R1** Every **newline-terminated** record present on disk survives
  byte-for-byte, with the same `receipt_id`, body and `prev` link. The log is
  newline-delimited; `_load` rejects a nonempty log without a terminating
  newline before it parses any JSON (`cdg/receipts.py:150-153`).
- **R2** A newline-terminated record that fails JSON parsing or structure
  validation is preserved and rejected. It is a complete framed record. It is
  never rewritten, reordered or deleted. `validate_structure`
  (`cdg/receipts.py:83-137`) decides this.
- **R3** Deletion eligibility is decided by framing, not by JSON validity. The
  log has two framing groups, newline-terminated records and unterminated
  bytes. No unterminated class may be deleted under ENG-004:

  | Framing | Case | Current behaviour | Recovery permission |
  | --- | --- | --- | --- |
  | Terminated | Valid receipt JSON | Accepted (`cdg/receipts.py:150-169`) | Preserve |
  | Terminated | Invalid JSON or invalid receipt structure | Rejected (`:155-169`) | Preserve and reject; **never delete** |
  | Unterminated | Valid receipt JSON | Rejected (`:151-153`) | Preserve and reject pending an explicit policy. It may be a complete record whose terminator was lost |
  | Unterminated | Complete JSON with invalid receipt structure | Rejected (`:151-153`) | Preserve and reject. It is neither a valid receipt nor necessarily truncated JSON |
  | Unterminated | Malformed bytes of uncertain origin | Rejected (`:151-153`) | Preserve and reject. Malformed bytes are not by themselves evidence of an interrupted append |
  | Unterminated | Suffix meeting separately approved interrupted-append criteria | Rejected (`:151-153`) | Potentially eligible for removal, under the ENG-005 criteria only |

  The interrupted-append criteria are **not** defined in ENG-004; that belongs
  to ENG-005. Deletion under the last row requires those criteria in writing.
  An empty newline-terminated line is a complete framed record that fails
  validation, so it is preserved and rejected, not deleted. Reject-only remains
  the default in the meantime.
- **R4** Recovery makes **no claim** that the retained log equals the last
  synchronised append. The append path (`cdg/receipts.py:175-189`) writes, flushes
  and fsyncs, but the record carries no completion marker, so recovery cannot
  distinguish a complete-but-unsynced line from a synchronised one.
- **R5** Retained receipts must still pass semantic verification against their
  generation. A pre-existing unverifiable receipt stays a failure; the V1 legacy
  case is the recorded example (`engineering/cdg-eng-002/README.md` §5.1).
  Recovery does not repair semantic failures.
- **R6** Recovery does not change what `verify_all_receipts()` promises
  (`cdg/engine.py:1860-1865`). A log with an unresolvable receipt still fails.
- **R7** Recovery must not delete a complete record to make verification pass.

Whether a partial tail is truncated or merely refused is an owner decision
(A7). It changes availability, not the integrity claim.

---

## 4. Cross-component commitment coverage

### 4.1 What commits what

| Component | What commits it | Where | If it is missing |
| --- | --- | --- | --- |
| Generation identity | digest over `gid`, sorted `active`, `max_seq`, `vocab_sha256`, `vocab_count` | `cdg/engine.py:644-659`, recomputed at `:449` | No per-generation summary check. It does **not** independently prevent a complete generation-list rewrite; it checks each generation summary within the declared failure model |
| Vocabulary prefix | per-generation digest plus snapshot filename = digest | `cdg/engine.py:458-460`, `:738-748` | Receipts could carry the wrong vocabulary (V1, repaired for new issuance) |
| Revision records, document reference, record order | **not committed** | `_record_json` `cdg/engine.py:700-712`; `_generation_digest` `:644-659` covers none of these fields | V2 / OD-1: a `C1` edit to a record's source digest is accepted at open and served by an ordinary query |
| Source payload | content address, recomputed on every read | `cdg/source_store.py:170-182` | Wrong bytes could be served as evidence |
| Positional frame, shared index | digest in the record and in the receipt entry; checked on use | `cdg/engine.py:1699-1701`; `cdg/compressed_store.py:305-325`; `cdg/postings.py:203` | Spans and counts could disagree with their payload |
| Receipt log | per-receipt id = digest of body; `prev` chain | `cdg/receipts.py:150-169` | Edits, reordering and intermediate removal would be undetected |
| Receipt-log tail | **no commitment** | no head in the generation record | Complete-suffix deletion is undetected (OD-3) |
| **Manifest replacement vs. writer** | **no commitment** | `commit_generation` `cdg/engine.py:934-991` re-reads nothing | A stale writer silently replaces a committed generation (§2.7) |
| **Initialisation decision vs. writer** | **no commitment** | `cdg/engine.py:306` decides before the lock | A stale writer creates a second archive (§2.8) |

### 4.2 Which components must share *this* commitment

For ENG-004 the commitment that must be shared is a runtime equality, not a
stored record:

1. **Persisted manifest bytes ↔ writer.** The writer may extend only the
   manifest whose complete bytes (or runtime digest) it read under the lock.
   Equality before `os.replace` is the check (§1.6). The head generation digest
   is not sufficient, because it covers five fields only.
2. **Manifest ↔ generations already receipted.** A receipt names
   `generation_digest` (`cdg/engine.py:1708`) and is verified against the loaded
   generation (`:1750`). That binding makes a replaced generation fail at
   verification time. It does not prevent the replacement and does not report
   it.
3. **Manifest ↔ payloads and vocabulary.** Committed at `:442-460` and `:560`.
   Archive opening checks the vocabulary and generation bindings, committed
   source presence, and applicable source-mapping bindings. Positional and
   shared-index payloads are authenticated on their respective access paths.
   Successful opening does not establish that every referenced payload has been
   authenticated.

Two commitments are outside this assignment: revision-record coverage (V2 /
OD-1, assigned to ENG-003) and a receipt-log head (OD-3, not assigned). Neither
is changed here. Neither substitutes for item 1, because revision coverage
cannot detect a writer that publishes a *consistent* manifest for the wrong
state.

### 4.3 What breaks if the writer link is missing

In the designed interleaving, **if it reproduces**, the following is predicted.
These are predictions for that construction, not properties of every stale
publication.

1. `current_generation` keeps its value (*n+1*) but its `digest` differs from
   the one the previous writer published.
2. The lost generation's revisions are absent from `find_matches` and
   `count_phrase`.
3. Their source digests fail `_require_committed_source`, so `source_bytes`
   raises `CorruptionError` (`cdg/engine.py:1869-1873`). This is a loud signal.
4. Receipts issued for the lost generation fail `verify_receipt`
   (`cdg/engine.py:1750-1751`), so `verify_all_receipts()` fails
   (`cdg/engine.py:1860-1865`). This is also a loud signal.

Two loud signals exist, at steps 3 and 4, and both need a caller to query or
verify. Nothing reports the loss at open.

---

## 5. Acceptance tests

Status values: **existing** (runs on `main`), **provable now** (follows from the
cited code without running anything), **needs implementation** (cannot pass
until the ordering or recovery rule exists).

| # | Test name | Intent, one line | Status |
| --- | --- | --- | --- |
| T1 | `test_manifest_selection_and_state_load_happen_under_the_lock` | The existence decision, the initialise decision and `_load` all occur while the writer actually holds the OS lock. Instrument lock ownership, not function-call order. | needs implementation; central invariant; **must be in A5** |
| T2 | `test_stale_writer_cannot_replace_a_committed_generation` | The existing-root interleaving leaves A's generation published and makes B refuse or extend it. Deterministic synchronisation, bounded waits, and A's published generation captured after A commits and before B resumes. | needs implementation; **fails on current code if the gap is real** |
| T3 | `test_stale_writer_attempt_preserves_the_prior_generation` | After a stale attempt, A's historical queries, its literal source bytes compared with the original input, and its unchanged receipt identity survive a reopen. | needs implementation |
| T4 | `test_commit_refuses_when_the_persisted_manifest_changed_under_it` | A commit refuses when the complete manifest bytes changed under it, using a mutation that **preserves the head generation digest**; the modified file is preserved byte-for-byte; a later writer can commit. | needs implementation |
| T5 | `test_fresh_root_initialisation_race_cannot_publish_generation_zero` | The B1 interleaving must end with A's archive intact; B adopts it or refuses; no second generation-zero manifest. A's receipt is mandatory in this fixture. | needs implementation; **current-code expectation corrected** |
| T6 | `test_killed_writer_releases_the_lock` | A child is confirmed to hold the lock before termination and is confirmed dead after it; the parent reacquires, and the persisted state equals the last published manifest. | needs implementation |
| T7 | `test_partial_receipt_tail_blocks_both_open_modes` | Read-only and writable opens both raise the specific receipt exception, and the relevant archive bytes are unchanged. | provable now (`cdg/receipts.py:151-153`, `cdg/engine.py:314`); test absent |
| T8 | `test_receipt_tail_recovery_contract` | Framing-aware recovery: newline-terminated records survive, invalid complete records are preserved and rejected, no unterminated class is deletable without the ENG-005 criteria, and the R5-R7 assertions are kept: semantic failures stay failures, the retained chain is unchanged, and no record is dropped. | **weak; blocked on the §3.4 contract; ENG-005 only** |
| T9 | `test_tail_recovery_requires_the_lock_for_raw_and_compressed_stores` | Both losing-writer non-mutation and authorised tail recovery are exercised for `sources.pack`, `source_frames.pack` and the frame index. | partially existing (`tests/integrated/test_persistence.py:145`, `:199`); compressed cases need implementation |
| T10 | `test_replacement_failure_attribution` | Six cases: payload failure in `add_revision`; vocabulary failure before the handler; temporary-write failure inside it; `os.replace` returning an error; directory `fsync` raising after establishment; and a filesystem error injected **separately** at the manifest replacement and at the vocabulary-snapshot replacement, since both use `_atomic_write` (`:714-716` and `:738-748`). Assert persisted state and writer-state consistency separately, and forbid retry from inconsistent state. | needs implementation; the current tests cover only the manifest stage (`tests/integrated/test_persistence.py:111`, `:128`) |
| T11 | `test_receipt_for_a_replaced_generation_is_rejected` | Establish that the receipt verified before the change, then require rejection after its generation binding differs. | provable now (`cdg/engine.py:1750-1751`); test absent |
| T12 | `test_reopen_matches_an_independently_captured_expected_state` | Reopen is compared with manifest bytes and generation digests captured before the attempt, not with the surviving manifest alone. | needs implementation |
| T13 | `test_verify_all_receipts_contract_is_unchanged` | Invalid receipts are still rejected, valid historical receipts still verify, and no record is dropped. | needs implementation as a guard |
| T14 | `test_constructor_failure_releases_the_lock` | A forced failure in `_load`, `ReceiptLog`, the source store, `_write_vocab` or `_write_manifest` releases the lock, and a later writer acquires it while the failed instance stays referenced. | needs implementation (B3) |
| T15 | `test_two_consecutive_commits_by_one_writer_are_accepted` | The expected value advances after publication, so a writer's second commit is not rejected by its first read. | needs implementation (B2) |
| T16 | `test_previously_published_generation_prefix_is_unchanged` | Every earlier generation record and digest stays byte-identical after a normal commit and after a refused stale attempt. | needs implementation |
| T17 | `test_paused_writer_harness_does_not_hang_after_the_repair` | The harness fails loudly when its synchronisation point becomes unreachable; a timeout is a harness failure, not evidence that the repair works. | needs implementation with T2 |

### 5.1 The concurrency counterexamples, in full

These are designs, not results. They are not executed and no probe file is
added.

**Variant A — existing root (T2).**

Setup. One root. Commit generation 1 with `doc/a1 = b"alpha beta"` and issue
receipt `R1`. Capture the manifest bytes and every generation digest
independently, not from the surviving manifest.

```text
A = Engine(root, write=True)          # loads generation 1, holds LOCK
B = PausedWriter(root, write=True)    # pauses after Engine._load(), before
                                      # _acquire_writer_lock, then waits
```

`PausedWriter` overrides only `_load` (test-only subclass), so the pause lands
between `cdg/engine.py:307` and `:312`.

Interleaving:

1. B loads generation 1 and signals. B's state is stale: two generations in
   `_generations`, generation 1's `_next_seq`, `a1` only in `_records`.
2. A adds `doc/a2 = b"gamma"`, commits generation 2, issues receipt `R2`, then
   `A.close()` releases `LOCK` (`cdg/engine.py:2012-2032`).
3. Signal B. B takes the free lock and finishes construction: `ReceiptLog` reads
   the log as it is on disk (`:314`), the source store opens writable,
   `_check_source_references` passes for B's stale records (`:560`).
4. B adds `doc/b1 = b"stale"` and commits. `gid = len(self._generations)` is `2`
   (`:941`), which is A's `gid`. B replaces the manifest (`:970`).

Predicted observation on current code, if the gap is real: generation 2's
`digest` and `created_ns` differ from A's; `doc/a2` is absent after reopen;
`source_bytes(a2.source_sha256)` raises `CorruptionError`;
`verify_receipt(R2)` raises `StaleEvidenceError`; `R1` still verifies.

**Variant B — fresh root (T5, finding B1).**

Setup. An empty directory. Capture that `manifest.json` is absent.

```text
B = PausedWriter(root, write=True)    # pauses after it observes "no manifest",
                                      # before _acquire_writer_lock
A = Engine(root, write=True)          # initialises, publishes generation 1,
                                      # adds doc/a1, commits, closes
```

Interleaving: B observes absence, pauses; A initialises and closes; B takes the
lock at `:333`, builds generation zero (`:334-350`), and writes the manifest at
`:366` over A's archive.

Predicted observation on current code, if the gap is real: generation zero is
present with a fresh `created_ns`; A's generation 1 and `doc/a1` are absent;
A's receipt (if issued) fails verification; the manifest A published is
replaced. This is a **separate** mechanism from Variant A and the repair in A2
must cover both.

**Independent variants.** Repeat both with two OS processes and a pipe for the
signals, so the outcome does not depend on one interpreter's `flock` semantics.
Both forms must show the same outcome before the finding is recorded as a defect
rather than a design risk.

**Harness constraint after the repair (B6).** After the repair, `_load()` runs
under the lock, so the Variant A pause point becomes unreachable: B cannot load
before it locks. The regression must not wait on a signal that correct locking
prevents. It must pause at a point that still exists (before the lock attempt,
or by holding the lock from a helper process), use bounded waits, and treat a
timeout as a **harness failure**, never as evidence that the repair works.

**After the repair, the same tests must assert the opposite:** B adopts A's
archive and publishes the next generation, or refuses with a specific error, and
in both cases A's generation, revision, source bytes and receipt remain intact.

### 5.2 What is provable without implementation

Provable now, by reading the cited code:

- Both branches decide state before the lock: existence at `:306`, load at
  `:307`, lock at `:312` (existing) or `:333` (fresh).
- The fresh-root branch publishes generation zero at `:366` without rechecking
  existence.
- The new `gid` comes from memory, not from the file (`:941`).
- The commit reads no manifest before it replaces one (`:934-991`).
- The manifest is rewritten in full from in-memory records (`:661-698`,
  `:714-716`).
- A partial receipt tail blocks every open, read-only included
  (`cdg/receipts.py:151-153`, `cdg/engine.py:314`).
- A receipt binds its generation digest and fails after a replacement
  (`cdg/engine.py:1708`, `:1750-1751`).
- Writable tail truncation happens only after the lock (`:313-323`, `:364`).
- The post-replacement rollback can disagree with the persisted manifest
  (`:127-142`, `:966-981`).

Not provable without implementation or an approved probe:

- That either interleaving publishes over the newer state (T2, T5).
- That a complete-manifest refusal leaves a usable archive (T4).
- That lock release on kill is reliable for this archive (T6).
- That any receipt-tail recovery rule preserves every identifier (T8).
- That the expected value can advance without rejecting a legitimate second
  commit (T15).

---

## 6. Preservation of historical guarantee classifications

Nothing in this note changes these, and an implementation of ENG-004 must not
change them either. Preserving the matrix file is not enough on its own: the
accompanying design must not introduce stronger unsupported claims.

**Must not change, and is not changed here:**

- `engineering/cdg-eng-001/guarantee-matrix.json`: all eight E1-E8
  classifications (E5 `VIOLATED`, the other seven `PARTIAL`), the V1-V4
  records, and `format_identities`.
- E5 stays `VIOLATED` for V1. The ENG-002 repair of new issuance is not a
  reclassification (`engineering/cdg-eng-002/README.md` §6).
- V3 stays an **inspected risk** with no executed counterexample
  (`guarantee-matrix.json:47-55`), and E6 stays `PARTIAL` (`:184-201`). The
  reviewer deferred any reclassification (A6).
- `fault-model.md`: F1-F13 numbering and wording, including F12's sentence that
  no deterministic interleaving was established (`:49`); classes C0/C1/C2; trust
  assumptions T1-T5; exclusions 1-11.
- `algorithmic-gap-audit.md`: OD-1 to OD-8 numbering and class letters, and the
  statement that no category D finding exists.
- `proposed-assignments.md`: ENG-004 remains "inspection, then repair if
  reproduced"; this note does not mark it done.
- `engineering/cdg-eng-001/decision.md`, `protocol.json`, `review-response.md`,
  `independent-audit-findings.md`, and every retained evidence file.
- What `verify_all_receipts()` promises (`cdg/engine.py:1860-1865`): a log with
  any unverifiable receipt still fails. No recovery rule may convert a failure
  into a pass.
- Manifest `SCHEMA` (`cdg/engine.py:114`), the receipt body schema
  (`cdg/receipts.py:26`), receipt id construction (`digest_object(body)`,
  `cdg/receipts.py:70-76`, `:137`), and the source/frame store format.
- The single-writer scope statement (`README.md:87`,
  `docs/consolidation/engineering-capabilities.md:7`). ENG-004 keeps T2 and
  enforces serialised state selection. It does **not** introduce a general
  multi-writer guarantee.
- No revision root, no revision-record commitment, no new generation field, no
  stored expected-head field. The §1.6 comparison is runtime only. Those
  commitments are ENG-003.

### 6.1 Existing statements that the code contradicts

Recorded, not rewritten. No file in this list is edited by this change.

1. **`docs/consolidation/engineering-capabilities.md:17` (row 5).** The row says
   that after an injected fault at any of five writer stages "the store is either
   fully at generation *n* or fully at *n+1*, with no partial visibility", and
   attributes the evidence to `experiments/round-119`, `round-129`, `round-130`
   and `round-31`. For `cdg/engine.py`, no five-stage injection exists: the
   engine's tests inject the manifest stage and a raised publication error
   (`tests/integrated/test_persistence.py:111`, `:128`), which is OD-2
   (`algorithmic-gap-audit.md` §3). The row's "Where" column does not name
   `cdg/engine.py`. The gap is a **coverage limitation for this engine**; it is
   not by itself a contradiction of evidence recorded for other
   implementations. This note does not claim five-stage coverage and does not
   edit the row.
2. **`cdg/engine.py:35` and `README.md:87`.** "A second writer fails fast" is
   true while the first writer holds the lock (`:763-766`). It does not follow
   that a second writer cannot publish stale state after the first closes
   (§2.7, §2.8). The sentence is accurate about contention and silent about
   state selection.
3. **`engineering/cdg-eng-001/fault-model.md:49` (F12).** "No deterministic
   interleaving establishes incorrect published state, and none was attempted."
   That was the position at `main` `90edf14`. This note supplies two
   interleaving designs (§5.1) but has not executed either, so F12's status is
   unchanged. F12 must not be rewritten from a design note.
4. **`engineering/cdg-eng-001/fault-model.md:50` (F13) and
   `guarantee-matrix.json` V4.** They say a partial receipt tail makes "the log
   unverifiable". The code makes the **archive unopenable**: `ReceiptLog` is
   constructed in `Engine.__init__` for read-only and writable engines alike
   (`cdg/engine.py:314`), and a partial last line raises
   (`cdg/receipts.py:151-153`). The blast radius is wider than the recorded
   wording. This note records the difference and leaves the repair to ENG-005.

---

## 7. Authorisation requested

Re-issued after the review. The reviewer's decision is shown for each line.
Only A1 and A8 are recommended; every other action is deferred; A10 is refused
at this head. None has been done.

| # | Action | Reviewer decision |
| --- | --- | --- |
| A1 | Bounded **test-only** probe that characterises the stale-writer case, including the fresh-root variant, with deterministic synchronisation and no production changes. | **APPROVE — recommended** |
| A2 | Correct both constructor branches and specify exception-safe lock ownership (§1.7) before any ordering repair. | DEFER |
| A3 | Require state selection **and** the initialisation decision under the lock, and never reuse a published `gid`. | DEFER |
| A4 | Specify the complete expected-manifest comparison, expected-state advancement, and post-replacement failure handling (§1.6, §1.8). | DEFER |
| A5 | Expand the regression plan to cover every blocking finding: T1-T7, T9-T17, with T8 as ENG-005. | DEFER |
| A6 | Review V3 and the E6 wording only after independently reviewed evidence exists. No matrix edit now. | DEFER |
| A7 | ENG-005 needs its own recovery contract and approval. Reject-only behaviour is preserved meanwhile. | DEFER |
| A8 | Bounded process-termination and lock-release characterisation under the existing failure model (T6). | **APPROVE — recommended** |
| A9 | Preserve historical capability documentation and record its implementation-specific coverage limits (§6.1). | DEFER |
| A10 | Merge this note. | **REFUSED at this head** |

Both recommendations stand after the second review, which withheld production
repair and merge clearance. No implementation clearance is requested at this
head. A2, A3, A4 and A5 are the design conditions that must be accepted before
an implementation scope is proposed. A1 and A8 produce the evidence that A6
needs.

---

## 8. What this note does not establish

- It does not establish that either interleaving publishes over newer state.
  Both are designed (§5.1) and unexecuted.
- It does not claim that fresh-root initialisation is currently safe. The first
  head claimed that, and the claim is withdrawn (§1.3, B1).
- It does not claim that recovery can establish the last synchronised append.
  That claim is withdrawn (§3.4, B5).
- It does not claim that head-generation-digest equality is a sufficient
  expected-state comparison. Complete manifest bytes are required (§1.6, B2).
- It does not claim that the return of `os.replace` is the interruption
  boundary, or that a crash before its return leaves generation *n*. The
  three-state boundary replaces that claim (§1.8, R2-B1).
- It does not claim that a payload or vocabulary failure invokes the commit
  rollback handler. Persisted state and in-memory state are separate
  obligations (§1.8, R2-B2).
- It does not claim that JSON validity decides whether a receipt-log record may
  be deleted. Framing decides that (§3.4, R2-B3).
- It does not classify V3 as a violation. V3 stays an inspected risk.
- It does not propose a schema, a revision root, a stored expected-head field or
  a new generation field.
- It does not change any guarantee classification, any fault-model entry, or the
  promise of `verify_all_receipts()`.
- It does not cover power loss, torn sectors, cross-host writers, or a `C2`
  writer that rewrites every commitment.
- It does not repair the receipt tail. It states the recovery obligation and
  leaves the choice to the owner (A7).
