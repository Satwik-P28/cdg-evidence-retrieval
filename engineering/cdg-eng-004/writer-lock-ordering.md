# CDG-ENG-004 — Writer-lock ordering

**Status:** design only. No production code, no probe, no schema change, no
revision-root change, no change to what `verify_all_receipts()` promises, and no
edit to `guarantee-matrix.json`. This branch adds this file and nothing else.

| Item | Value |
| --- | --- |
| Assignment | CDG-ENG-004, writer-lock ordering (V3 / OD-6 / F12) |
| Base commit | `000b276847fecc9d7f82fe0c10f170e776eee028` (main after the PR #168 merge) |
| Branch | `research/cdg-eng-004-writer-lock-ordering` |
| Files added | `engineering/cdg-eng-004/writer-lock-ordering.md` |
| Source read | `main` at the base commit above |
| Executed | Nothing. No test, probe, benchmark or measurement was run for this note |

Line numbers refer to the base commit. Every claim below is either (a) read from
that source, (b) read from a committed document in this repository, or (c)
marked **designed, not executed**.

This note does not replace `engineering/cdg-eng-001/`. It elaborates V3 in
`guarantee-matrix.json:47-55`, OD-6 in `algorithmic-gap-audit.md` §4.5, and F12
in `fault-model.md:49`. Those files are unchanged, including where this note
disagrees with them (§6.1).

---

## 1. The invariant

### 1.1 There is one lock, and it is the only mutual-exclusion primitive

CDG has exactly one writer lock: a POSIX `flock` on `<root>/LOCK`, taken
exclusive and non-blocking (`cdg/engine.py:752-767`; `fcntl.flock(...,
LOCK_EX | LOCK_NB)` at `:763`). A non-POSIX runtime is refused outright
(`:759-762`). There is no per-file lock, no lease, no epoch counter, no owner
identity and no lock on the receipt log. A second writer is refused with
`StorageError` ("another writer already holds this engine root", `:766`).

The `LOCK` file has no content. The code opens it `"a+b"` and never writes it
(`:753`). The exclusion lives in the open file description, so the kernel
releases it when the descriptor closes, including on process death
(`:2012-2032` closes it; `:325-327` closes it when construction fails). The
existence of `LOCK` on disk therefore proves nothing about who is writing.

### 1.2 INV-W1, stated exactly

> **INV-W1.** For one archive root, a process that opens a writable engine must
> acquire the exclusive `flock` on `<root>/LOCK` **before** it reads committed
> state, **before** it constructs any adapter that can truncate or append,
> **before** it appends to `<root>/receipts.log`, and **before** it replaces
> `<root>/manifest.json`. It holds that lock until it closes. It reads committed
> state once, after the lock is held, and every publication it makes is a
> function of the state it read under that lock plus its own changes made under
> that lock.

Four corollaries fix the parts that are easy to get wrong:

- **C1 — state selection.** The new generation id, the next sequence number and
  the document set must come from the manifest observed under the lock. A new
  generation must never reuse a `gid` that is already published.
- **C2 — no stale replacement.** A writer must not replace the manifest with a
  generation list that omits the manifest head it had to observe. It either
  re-reads the head under the lock and adopts it, or it refuses.
- **C3 — payload before publication.** Blobs, frames and the vocabulary snapshot
  are installed before the manifest is replaced. The manifest replacement is the
  single publication point.
- **C4 — receipt after publication.** A receipt may be appended only after the
  generation it names is in the replaced manifest.

### 1.3 What the current code does

The engine currently satisfies C3 and C4, and it violates INV-W1, C1 and C2.

| Step | Required order | Current code | Holds? |
| --- | --- | --- | --- |
| 1 | Take `LOCK` | lock is taken inside `__init__` at `cdg/engine.py:312`, after the load | **No** |
| 2 | Read and validate manifest | `self._load()` at `cdg/engine.py:307`, before the lock | **No** |
| 3 | Open writable source store (may truncate) | after the lock, `cdg/engine.py:311-323` | Yes |
| 4 | Install payloads | during `add_revision`; `put` appends and fsyncs (`cdg/source_store.py:153-164`) | Yes |
| 5 | Install vocabulary snapshot | `cdg/engine.py:940`, before the manifest write at `:970` | Yes |
| 6 | Replace manifest atomically | `cdg/engine.py:970` → `_write_manifest` `:714-716` → `_atomic_write` `:126-140` (`os.replace` at `:134`) | Yes |
| 7 | Append receipt | `cdg/engine.py:1722-1723` → `cdg/receipts.py:175-189`, after the generation exists | Yes |

The fresh-root branch is correct: it takes the lock (`:333`) before it creates
the manifest (`:365-366`). Only the existing-root branch reads before locking.

The generation id is computed from in-memory state, not from the file:

```python
gid = len(self._generations)          # cdg/engine.py:941
```

`_write_manifest` then writes that list, the documents derived from
`self._records`, and `self._current_generation` (`cdg/engine.py:661-698`,
`:714-716`). `commit_generation` reads no file before it replaces the manifest:
between `:934` and `:991` there is no `_load`, no manifest read, and no
comparison against the on-disk head. So there is no compare-and-swap at
publication time.

### 1.4 What each lock protects

| Protected object | Written at | Why the lock is needed |
| --- | --- | --- |
| `manifest.json` | `cdg/engine.py:714-716`, `os.replace` at `:134` | Only one writer may publish a generation; otherwise two writers race the same head |
| `sources.pack` tail | appends `cdg/source_store.py:153-164`; truncation `:117-124`, `:127-132` | A writable open truncates an interrupted tail; a loser must not truncate the winner's in-flight record (`tests/integrated/test_persistence.py:145`) |
| `source_frames.pack` / frame index | `cdg/compressed_store.py:147-196`, `:297-302` | Same tail rule for the compressed store |
| `receipts.log` | `cdg/receipts.py:175-189` | Two appenders would fork the `prev` chain and duplicate the head |
| `manifest.json.tmp` and other temporaries | `cdg/engine.py:126-140` | Two writers would collide on the same temporary name |
| The in-memory state that the next manifest is built from | `cdg/engine.py:661-698` | A stale copy silently rewrites history (§1.5) |

### 1.5 Why any other order fails

| Wrong order | Result |
| --- | --- |
| Load, then lock (current) | Writer B loads generation *n*. A commits *n+1* and closes. B takes the lock with *n* in memory and publishes its own generation at `gid = n+1` (`:941`), replacing A's committed generation in the manifest (`:970`). A's revisions and A's receipt target disappear from the published state. This is the stale-replacement case, and it is a *lost committed generation*, not a torn file. |
| Open the writable source store before the lock | The writable open truncates an interrupted tail (`cdg/source_store.py:117-124`). A losing writer would truncate the winner's in-progress append. The current order avoids this and `test_losing_writer_cannot_mutate_the_winner_source_tail` (`tests/integrated/test_persistence.py:145`) checks it. |
| Append a receipt before the manifest replaces | The receipt body binds `generation_digest` (`cdg/engine.py:1708`). A receipt for a generation that never publishes could never verify, and the log would carry a record that no committed state explains. |
| Write the manifest before the payloads | A committed revision would name a source digest that is not on disk; `_check_source_references` (`cdg/engine.py:560`) would then reject the archive on the next open. |
| Take a second lock after `LOCK` in a different order between two code paths | Today there is only one lock, so no lock-order cycle exists and no deadlock is possible. A future second lock must be taken after `LOCK` on every path; otherwise the first path to invert the order deadlocks. |

Note on deadlock: `LOCK_NB` turns contention into an error (`cdg/engine.py:763-766`),
so the current failure mode is a refused open, not a hang. A writer that
re-acquires the lock on a second descriptor in the same process gets the same
`StorageError`, not a deadlock. The risk in this file is mis-ordered state
selection, not a hang.

### 1.6 The exact meaning of "last committed"

Today "the last committed generation" means **the last manifest to reach
`os.replace`**. It does not mean "the last commit made by the writer that held
the lock". The manifest is replaced atomically (`cdg/engine.py:128-140`) and only
after the payloads, so a reader always sees one intact manifest. But nothing in
the format binds the manifest to the writer that held `LOCK` at replacement
time: there is no writer epoch, no expected-head digest, and no owner field. A writer that loaded before another writer committed can satisfy every check in
`_load` (`:370-524`) and still publish over a newer head.

That gap is the subject of this note. Closing it does **not** need a schema
change: a runtime comparison of the head observed under the lock against the
head on disk immediately before `os.replace` is enough to turn a silent loss
into a loud refusal (C2). Adding a committed writer identity would be a format
decision for a different assignment.

---

## 2. Failure modes and the state the system must recover to

Each row states what the code does now, with a citation, and the state that a
recovery rule must produce. "Required" means a rule this note proposes; it is
not implemented.

| # | Failure | Current behaviour | State the system must recover to |
| --- | --- | --- | --- |
| 2.1 | Crash after payload install, before the manifest replace | Manifest stays at *n*. Installed blobs and snapshots are content-addressed and unreferenced (`cdg/engine.py:940-970`). | Generation *n* is the served state. Pending revisions are absent and must be re-added. Orphan blobs are ignored, never served (`_require_committed_source`, `cdg/engine.py:1869-1873`). Receipts are unchanged. |
| 2.2 | Crash during the manifest replace | `manifest.json.tmp` may remain; `manifest.json` is *n* or *n+1* (`os.replace`, `cdg/engine.py:134`). The temporary is ignored on open (`tests/integrated/test_persistence.py:128`). | Exactly one of *n* or *n+1*. Never a manifest that mixes generation lists. |
| 2.3 | Process kill (`SIGKILL`) at any point | Same files as 2.1/2.2. The kernel releases the `flock` when the descriptor closes; no lock state is stored in the file (`cdg/engine.py:752-767`). | Same as 2.1/2.2, plus: the next writer acquires the lock without manual cleanup. No test covers this today. |
| 2.4 | Partial write to `sources.pack` | A trailing record that no committed revision references is ignored on read and truncated by the next writable open (`cdg/source_store.py:117-124`, `:127-132`); compressed equivalent in `cdg/compressed_store.py:147-197`, `:297-302`. | The committed prefix is preserved. A referenced record is never forgiven: its absence or digest mismatch is `CorruptionError` (`cdg/engine.py:560`). Truncation must happen only while holding `LOCK`, which holds today only because the writable adapter is opened after the lock (`cdg/engine.py:311-323`). |
| 2.5 | Two writers at once, both reaching the lock | The second fails fast with `StorageError` and mutates nothing (`tests/integrated/test_persistence.py:145` and `:166`). | Writer A continues unchanged. B must reopen after A closes. |
| 2.6 | Two writers serialised by a stale load (B loads *n*, A commits *n+1* and closes, B then locks) | **Designed, not executed.** B publishes at `gid = n+1` from stale memory (`cdg/engine.py:941`, `:970`), replacing A's generation. See §5 T2. | A's committed generation, its revision records and its receipts survive. B either adopts the newer head and publishes *n+2*, or refuses with a specific error. No `gid` is ever reused. |
| 2.7 | Interrupted receipt append | A partial last line makes `ReceiptLog._load` raise (`cdg/receipts.py:150-153`). Because `ReceiptLog` is constructed for read-only and writable engines alike (`cdg/engine.py:314`), the **archive cannot be opened at all**, not merely the log verified. | Every complete record is preserved byte-for-byte. The partial tail is either refused (reject-only) or truncated to the last newline by an explicit, authorised path. The recovered log equals the last fsynced append (`cdg/receipts.py:186-189`). `verify_all_receipts()` passes over that prefix. |
| 2.8 | Crash after the manifest replace, before the receipt append | The generation is visible; no receipt exists for it. | Generation *n+1* is served. The log is shorter by one record. `verify_all_receipts()` (`cdg/engine.py:1860-1865`) passes; no record claims the missing receipt. Receipt issuance is not part of the commit. |

---

## 3. Receipt-log recovery and generation-state consistency

### 3.1 What recovery reads

Recovery reads the manifest as the only authority, then everything the manifest
commits:

1. `manifest.json`, parsed and schema-checked (`cdg/engine.py:370-386`).
2. The vocabulary snapshot named by its digest; the filename is the digest
   (`:434-440`).
3. Every generation record: dense `gid`, recomputed digest, vocabulary prefix
   digest and count (`:442-460`).
4. Every revision record, its `seq`/`generation` ordering, and each document's
   reference (`:462-524`).
5. Committed source presence and frame-mapping digests (`:560`).
6. The receipt log: every line, its id, its `prev` link (`cdg/receipts.py:150-169`).
7. The packs: committed prefix plus possibly an unreferenced tail
   (`cdg/source_store.py:70-125`).

### 3.2 What it must reject

| Condition | Rejected by |
| --- | --- |
| Manifest is not JSON, not an object, wrong schema/format/tokenizer | `CorruptionError` / `SchemaError`, `cdg/engine.py:370-386` |
| Generation digest does not recompute | `cdg/engine.py:449-452` |
| Generation ids not dense, or vocabulary counts decrease | `cdg/engine.py:442-460` |
| Vocabulary prefix digest disagrees with a generation | `cdg/engine.py:458-460` |
| Active map is not the last revision per document up to `max_seq` | `cdg/engine.py:500-523` |
| A committed source or its mapping is missing | `cdg/engine.py:560` |
| Receipt log ends with a partial record | `cdg/receipts.py:151-153` |
| Receipt chain broken, duplicate id, empty line | `cdg/receipts.py:155-169` |
| Receipt names a generation whose digest changed | `StaleEvidenceError`, `cdg/engine.py:1750-1751` |
| Receipt's vocabulary digest disagrees with its generation | `cdg/engine.py:1754` |

### 3.3 How it proves the recovered state is the last committed one

The proof has three parts, and only the first two hold today.

1. **Atomic publication.** The manifest is the only publication point and is
   replaced with `_atomic_write`: write temporary, `fsync`, `os.replace`,
   `fsync` the directory (`cdg/engine.py:126-140`). A reader therefore sees a
   complete manifest, never a mixture, and sees the new one only after the
   payloads it names were installed (`:940-970`).
2. **Recomputation on open.** Every generation digest, vocabulary prefix, record
   order and active map is recomputed from the loaded bytes and compared
   (`:442-524`). So the served head is exactly the head the file describes, and
   every earlier generation is its committed prefix.
3. **Writer attribution — missing.** Nothing proves the manifest currently on
   disk was written by the process that held `LOCK` when it was replaced. There
   is no committed head to compare against and no writer epoch. Therefore
   "last committed" is established *relative to the file that is present*, not
   *relative to the commit that last held the lock*.

The declared weak point is exactly §2.6: a writer with stale in-memory state can
replace a newer manifest, and every check in `_load` will then pass on the
replacement, because it is a well-formed archive. Detection afterwards exists
but is indirect: a receipt issued for the replaced generation fails
`verify_receipt` at `cdg/engine.py:1750-1751`, and a source named only by the
lost generation is refused by `_require_committed_source`
(`cdg/engine.py:1869-1873`). Nothing reports the loss itself.

The minimal closure is runtime, not format: capture the head generation digest
when the manifest is read under the lock, and re-read and compare the on-disk
head immediately before `os.replace`; on disagreement, refuse the commit and
leave the file untouched. That is C2.

### 3.4 Receipt-log recovery, stated as an obligation

Recovery must satisfy five conditions. None is implemented.

- **R1** Every complete receipt record survives byte-for-byte, with the same
  `receipt_id` and the same `prev` link.
- **R2** A partial trailing line is never interpreted as a record. It is either
  refused (the current behaviour) or removed by an explicit path.
- **R3** A complete but structurally invalid line is refused, never truncated.
  `validate_structure` (`cdg/receipts.py:83-135`) is what decides this.
- **R4** The retained prefix must verify: `verify_chain` (`:200-208`) and
  `verify_all_receipts` (`cdg/engine.py:1860-1865`) pass over it, and every
  retained receipt still verifies against the manifest of its generation.
- **R5** Recovery must not change what `verify_all_receipts()` promises. A log
  with an unresolvable receipt still fails. This note does not weaken it.

Whether the partial tail is truncated or merely refused is an owner decision
(§7 A7). It changes availability, not the integrity claim.

---

## 4. Cross-component commitment coverage

### 4.1 What must share a commitment

| Component | What commits it | Where | If it is missing |
| --- | --- | --- | --- |
| Generation identity | digest over `gid`, sorted `active`, `max_seq`, `vocab_sha256`, `vocab_count` | `cdg/engine.py:644-659`, recomputed at `:466` | A generation list could be rewritten silently; history has no identity |
| Vocabulary prefix | per-generation digest plus snapshot filename = digest | `cdg/engine.py:458-460`, `:738-748` | Receipts could carry the wrong vocabulary (V1, repaired for new issuance) |
| Revision records, document reference, record order | **not committed** | `_record_json` `cdg/engine.py:700-712`; `_generation_digest` `:644-659` covers none of these fields | V2 / OD-1: a `C1` edit to a record's source digest is accepted at open and served by an ordinary query |
| Source payload | content address, recomputed on every read | `cdg/source_store.py:170-182` | Wrong bytes could be served as evidence |
| Positional frame, shared index | digest in the record and in the receipt entry | `cdg/engine.py:1699-1701`; `cdg/compressed_store.py:305-325` | Spans and counts could disagree with their payload |
| Receipt log | per-receipt id = digest of body; `prev` chain | `cdg/receipts.py:150-169` | Edits, reordering and intermediate removal would be undetected |
| Receipt-log tail | **no commitment** | no head in the generation record | Complete-suffix deletion is undetected (OD-3) |
| **Manifest replacement vs. writer** | **no commitment** | `commit_generation` `cdg/engine.py:934-991` re-reads nothing | A stale writer silently replaces a committed generation (§2.6) |

### 4.2 Which components must share *this* commitment

For ENG-004 the commitment that must be shared is a runtime triple, not a stored
record:

1. **Manifest head ↔ writer.** The head the writer reads under the lock is the
   head it is allowed to extend. Equality before `os.replace` is the check.
2. **Manifest head ↔ generations already receipted.** A receipt names
   `generation_digest` (`cdg/engine.py:1708`) and is verified against the loaded
   generation (`:1750`). That binding already makes a replaced generation fail
   loudly at verification time. It does not prevent the replacement, and it does
   not report it.
3. **Manifest head ↔ payloads and vocabulary.** Already committed
   (`:442-460`, `:560`). A manifest that names a payload it did not install is
   rejected at open.

Two commitments are outside this assignment and are named only to show the
boundary: revision-record coverage (V2 / OD-1, assigned to ENG-003) and a
receipt-log head (OD-3, not assigned). Neither is changed here, and neither is a
substitute for item 1: revision coverage cannot detect a writer that publishes a
*consistent* manifest for the wrong state.

### 4.3 What breaks if the writer link is missing

A stale writer can publish a well-formed manifest that omits a committed
generation. Every open-time check passes, because the manifest is internally
consistent. The observable damage, in order of discovery:

1. `current_generation` is unchanged in value (*n+1*) but its `digest` differs
   from the one the previous writer published.
2. The lost generation's revisions are absent from `find_matches` and
   `count_phrase`.
3. Their source digests fail `_require_committed_source`, so `source_bytes`
   raises `CorruptionError` (`cdg/engine.py:1869-1873`).
4. Receipts issued for the lost generation fail `verify_receipt`
   (`cdg/engine.py:1750-1751`), so `verify_all_receipts()` fails
   (`cdg/engine.py:1860-1865`).

Step 4 is the only loud signal, and it needs the caller to verify a receipt that
happens to target the lost generation.

---

## 5. Acceptance tests

Column 3 is the honest status: **existing** means the test already runs on
`main`; **provable now** means the behaviour follows from the cited code without
running anything; **needs implementation** means a test cannot pass until the
ordering or recovery rule is implemented.

| # | Test name | Intent, one line | Status |
| --- | --- | --- | --- |
| T1 | `test_writer_state_is_read_after_the_lock` | A writable open must not read committed state before it holds the lock. | needs implementation |
| T2 | `test_stale_writer_cannot_replace_a_committed_generation` | The §5.1 interleaving must leave A's generation published, and B must refuse or extend it. | needs implementation; **would fail on current code if the gap is real** |
| T3 | `test_stale_writer_attempt_preserves_the_prior_revision_and_receipt` | After any stale-writer attempt, A's revision is still queryable and A's receipt still verifies. | needs implementation |
| T4 | `test_commit_refuses_when_the_manifest_head_changed_under_it` | The compare-and-swap before `os.replace` raises and leaves the file byte-identical. | needs implementation |
| T5 | `test_two_begin_writers_adopt_or_refuse` | With no manifest present, the loser of the initialisation race never creates a second generation-zero manifest. | needs implementation (current code is safe by order, `cdg/engine.py:331-366`, but untested) |
| T6 | `test_killed_writer_releases_the_lock` | A `SIGKILL`ed writer leaves no held lock; the next writer acquires and sees exactly the last completed manifest. | needs implementation |
| T7 | `test_partial_receipt_tail_blocks_every_open` | A partial last line makes read-only and writable opens fail; the bytes are not modified. | provable now (`cdg/receipts.py:151-153`, `cdg/engine.py:314`); test not present |
| T8 | `test_receipt_tail_recovery_preserves_every_complete_record` | Under an approved rule, recovery keeps every complete record and identifier and only then passes `verify_all_receipts()`. | needs implementation (ENG-005) |
| T9 | `test_source_tail_truncation_requires_the_lock` | A losing writer cannot truncate the winner's tail; the winner truncates only under the lock. | partially existing (`tests/integrated/test_persistence.py:145`, `:199`) |
| T10 | `test_torn_manifest_never_mixes_generations` | A fault injected at the manifest stage leaves generation *n* or *n+1*, never a hybrid. | partially existing (`tests/integrated/test_persistence.py:111`, `:128`); five-stage injection absent (OD-2) |
| T11 | `test_receipt_for_a_replaced_generation_is_rejected` | A receipt whose generation digest changed fails loudly instead of being rebound. | provable now (`cdg/engine.py:1750-1751`); test not present |
| T12 | `test_reopen_serves_exactly_the_last_manifest_replace` | Reopening yields the head the file describes and no extra or missing generation. | provable now (`cdg/engine.py:370-524`); test not present |
| T13 | `test_verify_all_receipts_contract_is_unchanged` | A log with an unverifiable record still fails after any ordering or recovery change. | needs implementation as a regression guard |

### 5.1 The concurrency counterexample, in full

This is a design, not a result. It is not executed in this change and no probe
file is added.

**Setup.** One root. Commit generation 1 with `doc/a1 = b"alpha beta"` and issue
receipt `R1` for it. Then construct two writers in this order:

```text
A = Engine(root, write=True)          # A loads generation 1, then holds LOCK
B = PausedWriter(root, write=True)    # subclass: after Engine._load() returns,
                                      # signal "loaded", then wait for "resume"
                                      # before __init__ reaches _acquire_writer_lock
```

`PausedWriter` overrides only `_load` (test-only subclass; no production change),
so the pause lands exactly between `cdg/engine.py:307` and `:312`.

**Interleaving.**

1. B loads generation 1 and signals. B now holds stale state: `_generations`
   has two entries, `_next_seq` is generation 1's, `_records` has `a1` only.
2. A adds `doc/a2 = b"gamma"`, commits generation 2, issues receipt `R2` for
   generation 2, then `A.close()` releases `LOCK` (`cdg/engine.py:2012-2032`).
3. Signal B to resume. B acquires `LOCK` (it is now free) and continues
   construction: `ReceiptLog` loads the log as it is on disk
   (`cdg/engine.py:314`), the source store opens writable, `_check_source_references`
   passes for B's stale records (`:560`).
4. B adds `doc/b1 = b"stale"` and calls `commit_generation()`. `gid =
   len(self._generations)` is `2` (`:941`), which is A's `gid`. B builds the
   record from stale `active`/`max_seq` (`:944-962`) and replaces the manifest
   (`:970`).

**Expected observation on current code, if the gap is real.**

- The manifest's generation 2 record has a different `digest` from the one A
  published, and its `created_ns` differs.
- `doc/a2` is absent from `find_matches` and `count_phrase` after reopen.
- `source_bytes(a2.source_sha256)` raises `CorruptionError`.
- `verify_receipt(R2)` raises `StaleEvidenceError` (generation digest mismatch,
  `cdg/engine.py:1750-1751`), so `verify_all_receipts()` fails.
- `R1` still verifies, because generation 1 is untouched.

**Independent variant.** Repeat with two OS processes and a pipe for the two
signals, so the result does not depend on one interpreter's `flock` semantics.
Both variants must show the same outcome before the finding is recorded as a
defect rather than a design risk.

**After the repair, the same test must assert the opposite:** B either adopts
generation 2 and publishes generation 3, or raises a specific refusal, and in
both cases A's generation 2, `a2` and `R2` remain intact.

**What cannot be claimed yet.** The interleaving has not been run, so the
current code is still recorded as an inspected risk (V3), not as a violation.
The test is the probe that would decide it, and it needs authorisation (§7 A1).

### 5.2 What is provable without implementation

Provable now, by reading the cited code:

- The load happens before the lock (`cdg/engine.py:307`, `:312`).
- The new `gid` comes from memory, not from the file (`:941`).
- The commit reads no manifest before it replaces one (`:934-991`).
- The manifest is rewritten in full from in-memory records (`:661-698`, `:714-716`).
- A partial receipt tail blocks every open, read-only included
  (`cdg/receipts.py:151-153`, `cdg/engine.py:314`).
- A receipt binds its generation digest and fails after a replacement
  (`cdg/engine.py:1708`, `:1750-1751`).
- Writable tail truncation happens only after the lock (`:311-323`).

Not provable without implementation or an approved probe:

- That the interleaving actually publishes over the newer head (T2/T3).
- That a compare-and-swap refusal leaves a usable archive (T4).
- That lock release on kill is reliable for this archive (T6).
- That any receipt-tail recovery rule preserves every identifier (T8).

---

## 6. Preservation of historical guarantee classifications

Nothing in this note changes these, and an implementation of ENG-004 must not
change them either.

**Must not change, and is not changed here:**

- `engineering/cdg-eng-001/guarantee-matrix.json`: all eight E1–E8
  classifications (E5 `VIOLATED`, the other seven `PARTIAL`), the V1–V4 records,
  and `format_identities`.
- E5 stays `VIOLATED` for V1. The ENG-002 repair of new issuance is not a
  reclassification (`engineering/cdg-eng-002/README.md` §6).
- E6 stays `PARTIAL`, and V3 stays "inspected risk" until a reviewer records the
  probe result (`guarantee-matrix.json:47-55`, `:184-201`).
- `fault-model.md`: F1–F13 numbering and wording, including F12's sentence that
  no deterministic interleaving was established (`:49`); classes C0/C1/C2; trust
  assumptions T1–T5; exclusions 1–11.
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
  `docs/consolidation/engineering-capabilities.md:7`) does not become a
  multi-writer guarantee. ENG-004 keeps T2 and makes it enforced, not widened.
- No revision root, no revision-record commitment, no new generation field. Those
  are ENG-003.

### 6.1 Existing statements that the code contradicts

Recorded, not rewritten. No file in this list is edited by this change.

1. **`docs/consolidation/engineering-capabilities.md:17` (row 5).** The row says
   that after an injected fault at any of five writer stages "the store is either
   fully at generation *n* or fully at *n+1*, with no partial visibility", and
   attributes the evidence to `experiments/round-119`, `round-129`, `round-130`
   and `round-31`. For `cdg/engine.py` no five-stage injection exists: the
   engine's own tests inject the manifest stage and a raised publication error
   (`tests/integrated/test_persistence.py:111`, `:128`), which is OD-2
   (`algorithmic-gap-audit.md` §3). The row's "Where" column does not name
   `cdg/engine.py`, so the sentence is not literally about it — but the table is
   read as a statement about CDG. This note does not claim five-stage coverage
   for the engine and does not edit the row.
2. **`cdg/engine.py:35` and `README.md:87`.** "A second writer fails fast" is
   true while the first writer holds the lock (`:763-766`). It does not follow
   that a second writer cannot publish stale state after the first closes
   (§2.6). The sentence is accurate about contention and is silent about state
   selection; the docstring is not wrong, but it is read as forbidding more than
   it does.
3. **`engineering/cdg-eng-001/fault-model.md:49` (F12).** "No deterministic
   interleaving establishes incorrect published state, and none was attempted."
   That was the position at `main` `90edf14`. This note supplies an interleaving
   design (§5.1) but has not executed it, so F12's status is unchanged. F12 must
   not be rewritten from a design note.
4. **`engineering/cdg-eng-001/fault-model.md:50` (F13) and
   `guarantee-matrix.json` V4.** They say a partial receipt tail makes "the log
   unverifiable". The code makes the **archive unopenable**: `ReceiptLog` is
   constructed in `Engine.__init__` for read-only and writable engines alike
   (`cdg/engine.py:314`), and a partial last line raises
   (`cdg/receipts.py:151-153`). The blast radius is wider than the recorded
   wording. This note records the difference and leaves the repair to ENG-005.

---

## 7. Authorisation requested

Each line is one action that needs the owner's approval. None has been done.

- **A1.** Approve a probe: one test-only file that executes the §5.1
  counterexample, once in one process and once across two processes. No
  production file changes.
- **A2.** Approve the ordering repair in `cdg/engine.py`: take `LOCK` before
  `_load()` and before any writable adapter, and keep the read-only path
  lock-free.
- **A3.** Approve the state-selection rule: derive `gid`, `_next_seq` and the
  document set from the manifest read under the lock, and never reuse a
  published `gid`.
- **A4.** Approve the commit-time compare-and-swap: re-read the manifest head
  under the lock immediately before `os.replace`, and refuse when it differs from
  the state the writer loaded.
- **A5.** Approve a regression test file for A2–A4 covering T2, T3, T4, T5, T6
  and T13.
- **A6.** Approve a reviewer decision on V3 and the E6 wording *after* the repair
  is reviewed and the probe result is recorded. I do not edit
  `guarantee-matrix.json` in this change, and a draft PR cannot reclassify a
  guarantee.
- **A7.** Approve ENG-005 as a separate assignment and choose its rule for a
  partial receipt tail: refuse only, or truncate to the last newline on an
  explicit writable path. This note does not choose.
- **A8.** Approve a `SIGKILL` lock-release test (T6), if process death is in
  scope for E6. `fault-model.md` T3 already assumes the operating system
  releases the lock; this would test that assumption rather than extend it.
- **A9.** Approve either correcting
  `docs/consolidation/engineering-capabilities.md` row 5 or keeping it as
  historical and recording only the contradiction in §6.1. This change does the
  latter.
- **A10.** Approve merging this draft PR after review. Merge is not requested
  now, and nothing is pushed to `main`.

---

## 8. What this note does not establish

- It does not establish that the stale-writer interleaving publishes over a newer
  head. That is designed (§5.1) and unexecuted.
- It does not classify V3 as a violation. V3 stays an inspected risk.
- It does not propose a schema, a revision root, or a new generation field.
- It does not change any guarantee classification, any fault-model entry, or the
  promise of `verify_all_receipts()`.
- It does not cover power loss, torn sectors, cross-host writers, or a `C2`
  writer that rewrites every commitment.
- It does not repair the receipt tail. It states the recovery obligation and
  leaves the choice to the owner (A7).
