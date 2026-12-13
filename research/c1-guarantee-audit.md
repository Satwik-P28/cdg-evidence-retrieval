# C1 guarantee audit

**Question.** For each guarantee the CDG documentation states, does the code hold it — in
concurrency, writer-lock ordering, crash recovery and archive integrity?

**Pinned tree.** `main` at `000b276847fecc9d7f82fe0c10f170e776eee028`, tree
`8e8de76ce719916686c67ee85247b665357ff80b`. Branch `research/c1-guarantee-audit`. Every code
reference and every test below is at this commit. No product code changed. No closed finding
reopened; CDG-FB-003 stays at `68470bfda9a8ce08adf08a4b113c5aeb44c9a20a` and every earlier
negative result stays as recorded.

**Quoted documents (SHA-256).**
`docs/consolidation/engineering-capabilities.md` `942de107…` ·
`engineering/cdg-eng-001/integrity-contract.md` `95472b01…` ·
`engineering/cdg-eng-001/fault-model.md` `39e82b71…` ·
`cdg/engine.py` `dd64ff00…` ·
`experiments/round-119/atomic_receipts.py` `503465c1…` ·
`experiments/round-32/incremental_store.py` `a2623305…`.

## Matrix

| # | Guarantee (verbatim) | Enforcing code | Verdict | Evidence |
| --- | --- | --- | --- | --- |
| 1 | **E1.** "For every committed `g` and every reader open on the same archive: `select(scope, g)` is a function of the archive bytes at the moment `g` was published and does not change when later generations commit." (`integrity-contract.md` §2) | `_generation_digest` `cdg/engine.py:644-661`; `_load` `:370-558`; `_select` `:1282` | **Does not hold as stated** | C1 below (C1 metadata edit); C2 below (two writers). Both change what `select(active, 1)` returns after generation 1 was published. |
| 2 | **E2.** "For every committed live revision `r`, `source_bytes(r.source_sha256) = b` with `SHA-256(b) = r.source_sha256`. No transcoding, normalisation or truncation is permitted. A reconstruction that fails its digest must raise, never return." (`integrity-contract.md` §2) | `source_bytes` `cdg/engine.py:1870`; `SourceStore.get` `cdg/source_store.py:170`; `FrameSourceStore.get` `cdg/compressed_store.py:397` | **Holds as stated** | Digest is recomputed on every read. 17 compressed-store tests and 12 persistence tests pass. The document's PARTIAL label rests on revision binding, which is row 1, not this text. |
| 3 | **E3.** "A read of span `[start, end)` verifies the compressed digest of every frame it touches and the raw digest of every decompressed frame, and touches only frames that cover the span." (`integrity-contract.md` §2) | `FrameSourceStore.get_span` `cdg/compressed_store.py:407-440`; `_read_frame` `:380-395` | **Holds as stated** | `test_fixed_frames_read_only_the_covering_frames`: at most 2 frames, at most 1024 B decompressed and under half the source read, for a 10-byte span of a 40,960-byte source. 17 tests pass. `whole` mode is exempt by the guarantee's own text. |
| 4 | **E4.** "For every revision and phrase, the engine's count equals the definition in §1, and the returned spans are exactly the byte ranges of the matched token runs, where tokenisation is the declared `cdg-word-v1` tokenizer." (`integrity-contract.md` §2) | `find_matches` `cdg/engine.py:1595`; `_count_revision`; `cdg/oracle.py` | **Does not hold as stated** | C1 below: after the rebinding, `find_matches` returns spans `(4, 9)` and `(15, 20)` while `source_bytes` returns `b"blue red"`; neither span slices to `"green"`. The oracle agrees with the wrong bytes. |
| 5 | **E5.** "After any number of later commits, `verify_receipt(R)` for a receipt issued at `g` must: 1. find generation `g` and check `generation_digest` and `vocab_sha256` against the generation record and the vocabulary prefix; 2. re-tokenise the phrase and require the recorded tokens; 3. recompute the result set from the pinned scope — not from the receipt's own entries — so that omissions, duplicates and out-of-scope revisions are refused; 4. require `count`, `byte_spans_sha256`, `source_sha256` and `frame_sha256` of every entry to agree with the recomputation and the revision record; 5. reconstruct each entry's source bytes and verify their digest." (`integrity-contract.md` §2) | `_issue_receipt` `cdg/engine.py:1666-1730` (vocabulary at `:1717`); `verify_receipt` `:1741-1858` | **Holds as stated at `000b276`** | ENG-002 repair is merged at `000b276`: issuance now writes the selected generation's vocabulary digest. 9 ENG-002 tests and 24 receipt tests pass. The contract's VIOLATED label predates the repair and is not updated there. Log-suffix deletion (OD-3) is outside E5's numbered text. |
| 6 | **E6.** "A commit either publishes generation `g+1` in full or leaves generation `g` authoritative. Readers see only committed generations. An interrupted append leaves an unreferenced tail, never a partially visible generation." (`integrity-contract.md` §2) | `commit_generation` `cdg/engine.py:934-1000`; `_write_manifest` `:714`; `_atomic_write` `:127` | **Holds as stated** | 12 persistence tests pass: crash after vocabulary, crash before manifest, shared-blob crash, failed-publish retry, partial temp file. Power loss is not modelled; the five-stage injection is not in `cdg/engine.py` (OD-2). |
| 7 | **E7.** "Corruption of a referenced source payload, of a frame, of the compressed frame map, of a vocabulary snapshot, or of a manifest field that the manifest itself authenticates must raise `CorruptionError` / `SchemaError` and must not be served as evidence." (`integrity-contract.md` §2) | `_load` `cdg/engine.py:370-558`; `_check_source_references` `:560`; `_read_vocab` `:727`; `_read_frame` `cdg/compressed_store.py:380` | **Holds as stated for the enumerated fields** | 12 persistence and 17 compressed-store tests pass. The V2 rebinding is not an enumerated field: the manifest does not authenticate revision records. That gap is row 1. |
| 8 | **E8.** "The committed evidence in this directory must be reproducible from the pinned commit with the documented commands, in a clean worktree, with no uncommitted state and no data acquisition." (`integrity-contract.md` §2) | `scripts/reproduce.sh` | **Cannot be established from this code alone** | No clean-checkout run at `000b276` is retained. The retained run is `90edf144… (dirty worktree)` (`engineering/cdg-eng-001/README.md` §4.4). Missing evidence below. |
| 9 | **3a.** "Validation requires equality between the receipt's generation and the reader's manifest generation, together with source-digest equality and a byte-range bounds check (`read()` raises `stale receipt` on a generation or digest mismatch)." (`engineering-capabilities.md` row 3a) | `experiments/round-32/incremental_store.py:155-157`; `experiments/round-31/snapshot_store.py:177-188` | **Holds as stated** | 9 round-32 tests pass, including `test_old_reader_pinned_and_reject_receipt`. |
| 10 | **3b.** "Replay does not require the archive to still sit at the receipt's cutoff: `issue()` accepts any cutoff in `1..n`, and `replay()` re-issues the stored cutoff, so an older cutoff is replayable against a newer archive whenever the retained state for that cutoff exists and the commitments and reconstruction checks validate." (`engineering-capabilities.md` row 3b) | `experiments/round-119/atomic_receipts.py:103-137` | **Holds as stated** | Executed: issue at cutoff 2, append to generation 3, replay at cutoff 2 against generation 3 and after reopen — both return the stored body. |
| 11 | **5.** "after an injected fault at any of five writer stages (`source`, `index`, `ledger`, `meta`, `commit`) the store is either fully at generation *n* or fully at *n+1*, with no partial visibility; receipts replay after reopen." (`engineering-capabilities.md` row 5) | `experiments/round-119/atomic_receipts.py:17` (`STAGES`), `:41-42` (`die`), `:150-171` (`crash_audit`) | **Holds as stated for the five-stage atomicity** | Executed `crash_audit`: all five stages returned. Each stage checked generation, ledger, head, index and `PRAGMA integrity_check`. Receipt replay after reopen is row 10 for R119; R129/R151 were not run. |
| 12 | **Concurrency.** "One writer process per root (POSIX `flock`); a second writer fails fast." (`cdg/engine.py` module docstring) | `_acquire_writer_lock` `cdg/engine.py:752-767`; calls at `:312` and `:333` | **Holds as stated for exclusion** | 12 persistence tests pass, including `test_single_writer_lock` and `test_second_process_writer_is_rejected`. This sentence does not cover stale-state serialization; see row 13. |
| 13 | **Writer-lock ordering.** "The lock is acquired after the load, so both writers can base their work on the same state; no deterministic interleaving establishes incorrect published state, and none was attempted." (`fault-model.md` F12) | `Engine.__init__`: `_load()` at `cdg/engine.py:311`, `_acquire_writer_lock()` at `:312` (existing root) and `:333` (fresh root) | **Does not hold as stated** | C2 below: a deterministic interleaving loses a committed generation. The docs exclude this interleaving (T2, exclusion 11), so it is a scope gap, not an unknown. |

## Counterexamples

### C1 — revision-record rebinding (breaks E1 and E4)

1. `Engine(root, write=True)`; add `alpha/a1 = b"red green blue green"` and
   `beta/b1 = b"green green"`; `commit_generation()` returns 1; issue a receipt for `"green"` at
   `Scope.active()`.
2. Commit generation 2 with `alpha/a2 = b"blue red"` and a deletion of `beta/b1`. Close.
3. In `manifest.json`, set `documents.alpha.revisions[a1].source_sha256` to
   `SHA-256(b"blue red")`. Leave every generation digest unchanged.
4. Reopen read-only. No error.
5. `find_matches("green", Scope.active(generation=1))` returns `alpha/a1` spans `(4, 9)` and
   `(15, 20)`. `source_bytes(match.source_sha256)` returns `b"blue red"`. Neither span slices to
   `"green"`.
6. `verify_receipt(receipt_id)` raises `StaleEvidenceError`.

Where: `_generation_digest` (`cdg/engine.py:644-661`) covers only `gid`, `active`, `max_seq`,
`vocab_sha256`, `vocab_count`. `_load` (`:370-558`) accepts the edited record. `find_matches`
(`:1595`) serves the record's spans. `verify_receipt` (`:1741`) is the only path that rejects it.

Reproduced by
`engineering/cdg-eng-001/test_cross_component_evidence_binding.py::test_rebinding_a_revision_source_is_caught_by_the_receipt_only`;
3 tests pass.

### C2 — writer-lock ordering lost update (breaks E1 and the F12 sentence)

1. Create an empty archive (generation 0).
2. Process B opens writable. `_load()` reads generation 0. Pause before `_acquire_writer_lock()`.
3. Process A opens writable, adds `doc/r1 = b"alpha"`, commits generation 1, closes.
4. B resumes, acquires the lock, adds `doc/r2 = b"beta"`, commits generation 1.
5. Reader: `generations() == (0, 1)`; `count_phrase("alpha", Scope.active()).total_count == 0`;
   `count_phrase("beta", Scope.active()).total_count == 1`.

Where: `Engine.__init__` calls `_load()` at `cdg/engine.py:311` and `_acquire_writer_lock()` at
`:312` (existing root) or `:333` (fresh root). `commit_generation` takes
`gid = len(self._generations)` at `:941`, so B reuses generation 1 and replaces A's manifest.

Instrumentation: the only change is a delay after `_load()` returns, before the lock is taken. No
state transition is altered. Output: `A committed generation 1`, `B committed generation 1`,
`generations (0, 1)`, `alpha count 0`, `beta count 1`.

```python
# child.py: load, then wait before the lock
import sys, time
from pathlib import Path
from cdg import Engine
root, marker, go = map(Path, sys.argv[1:4])
orig = Engine._load
def slow(self):
    orig(self); marker.write_text("loaded")
    while not go.exists(): time.sleep(0.01)
Engine._load = slow
e = Engine(root, write=True); e.add_revision("doc", "r2", b"beta")
print("B", e.commit_generation(), flush=True); e.close()
```

```python
# parent.py: A commits while B is paused
import subprocess, sys, time
from pathlib import Path
from cdg import Engine, Scope
root, marker, go = Path("/tmp/a"), Path("/tmp/loaded"), Path("/tmp/go")
Engine(root, write=True).close()
p = subprocess.Popen([sys.executable, "child.py", str(root), str(marker), str(go)])
while not marker.exists(): time.sleep(0.01)
a = Engine(root, write=True); a.add_revision("doc", "r1", b"alpha")
print("A", a.commit_generation(), flush=True); a.close()
go.write_text("go"); p.wait()
r = Engine(root, write=False)
print(r.generations(), r.count_phrase("alpha", Scope.active()).total_count,
      r.count_phrase("beta", Scope.active()).total_count)
```

The docs exclude this interleaving: `fault-model.md` T2 and exclusion 11. It is a scope gap, not an
unknown.

## Tests run

| Command | Result |
| --- | --- |
| `python3 -m unittest engineering/cdg-eng-002/test_pinned_receipt_vocabulary.py engineering/cdg-eng-002/test_pinned_receipt_vocabulary_preservation.py` | 9 tests, OK |
| `PYTHONPATH=.:tests/integrated python3 -m unittest tests.integrated.test_persistence` | 12 tests, OK |
| `PYTHONPATH=.:tests/integrated python3 -m unittest tests.integrated.test_engine` | 21 tests, OK |
| `PYTHONPATH=.:tests/integrated /tmp/c1/venv/bin/python -m unittest tests.integrated.test_compressed_store` | 17 tests, OK |
| `PYTHONPATH=.:tests/integrated /tmp/c1/venv/bin/python -m unittest tests.integrated.test_receipts` | 24 tests, OK |
| `python3 -m unittest engineering/cdg-eng-001/test_cross_component_evidence_binding.py` | 3 tests, OK |
| `PYTHONPATH=.:experiments/round-32 python3 -m unittest discover -s experiments/round-32 -p 'test_*.py'` | 9 tests, OK |
| R119 `crash_audit` driver, extension built from `experiments/round-118/cdgfts.c` | `['source', 'index', 'ledger', 'meta', 'commit']` |
| R119 replay driver | cutoff 2 against generation 3: `True`; after reopen: `True` |
| C2 interleaving driver | lost update reproduced |

Environment: CPython 3.12.3, `zstandard` 0.25.0 in a temporary venv, gcc 13.3.0, SQLite
amalgamation 3.45.1 with the pinned SHA-256 verified.

## Missing evidence

E8 needs one run: a fresh clone at `000b276847fecc9d7f82fe0c10f170e776eee028`,
`SQLITE3EXT_INCLUDE` set, `./scripts/reproduce.sh`, exit 0, 9/9 required checks, log retained. The
retained run in `engineering/cdg-eng-001/README.md` §4.4 is `90edf144… (dirty worktree)`, so it does
not settle E8.

## What this does not do

No product code changed. No fix, no PR, no merge. No closed finding reopened. No speculative
algorithm search. Capability 6 (compressed-archive accounting) is an accounting claim, not a
concurrency, lock-ordering, crash or integrity guarantee, and is not audited here.
