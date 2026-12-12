# Design: receipt-log tail recovery (D3 / V4 / E5, E6)

**Status:** proposal only. Not authorised, not implemented. No ENG number is
assigned, because ENG-003…ENG-007 require separate authorisation.
**Subject:** `cdg/receipts.py::ReceiptLog` and one `Engine.__init__` argument.
**Recorded gap:** V4 in `engineering/cdg-eng-001/guarantee-matrix.json` ("partial
receipt-log tail after an interruption"), `fault-model.md` §3 exclusion 10.
**Measured behaviour:** D3 in `docs/audits/cdg-eng-002-reconciliation/report.md`.
Confirmed availability failure, high, within the scope recorded there. It is an
**excluded limitation, not a violated integrity guarantee**: the historical contract
declares no recovery behaviour for an interrupted receipt append.

---

## 1. The exact failure it prevents

`ReceiptLog.append` writes one canonical JSON line and fsyncs it
(`cdg/receipts.py:175`). An interruption there — a killed process, a power cut, a
full disk in the middle of the write — can leave a trailing fragment with no final
newline. On the next open, `ReceiptLog._load` raises:

```
cdg/receipts.py:150   def _load(self)
cdg/receipts.py:153       raise ReceiptVerificationError("receipt log ends with a partial record")
```

`Engine.__init__` builds the `ReceiptLog` inside the open path, so this exception
escapes the constructor. Measured
(`docs/audits/cdg-eng-002-reconciliation/repro/probe_p4_partial_receipt_tail.py`),
with one valid receipt on disk and 27 bytes of fragment appended:

```
open write=False: RAISED ReceiptVerificationError: receipt log ends with a partial record
open write=True:  RAISED ReceiptVerificationError: receipt log ends with a partial record
log bytes unchanged (no repair path ran): True
complete records still on disk: 1
```

Consequences, within the measured scope:

- every committed generation becomes unreadable through the API, though its
  manifest, frames and sources are intact;
- no writer can open, so no commit and no repair can be made through the API;
- the complete receipt records are on disk and unreadable;
- the failure is silent about scope: the error names no byte count, no record number
  and no way forward.

Out of scope here, as in D3: whether an **already-open** reader fails (not
attempted), whether a real power loss produces this state (no `fsync`-level
injection), and any claim that a promised recovery policy was violated. The
stronger measured statement is the availability one: the archive stops opening, and
`SourceStore` already implements the recovery policy the receipt log lacks — ignore
a trailing partial record on a read-only open, truncate it on a writable open
(`cdg/source_store.py:70`, tests `tests/integrated/test_persistence.py:199` and
`:216`) — for the same interruption model.

## 2. The required change and where

Three edits, no new module, no new dependency.

### 2.1 The semantics that must be fixed before any code

The first draft of this design had two defects that this section corrects:

- it truncated before validating the retained prefix, so a corrupted prefix could
  lose bytes before the corruption was reported;
- it recorded a nonzero "torn tail" count after a successful repair, which left the
  log permanently unable to satisfy its own verification contract.

The corrected policy has **three separate quantities and one ordering rule**.

**Ordering rule.** The retained prefix is parsed, chain-checked and validated
**first**. Nothing is written until that has completed without raising. If any
complete record in the prefix is invalid — a bad body, a broken `prev`, a duplicate
id, a non-JSON line — the open fails and **the file is not modified**, in every
mode.

**Three quantities.**

| Quantity | Meaning | Verification |
| --- | --- | --- |
| `torn_tail_bytes` | **Outstanding**: a trailing fragment that could not be validated as a record, still on disk | `verify_chain()` refuses while this is nonzero |
| `undelimited_tail_bytes` | **Outstanding**: a trailing record that *does* validate as a complete receipt but lacks its final newline | `verify_chain()` refuses while this is nonzero |
| `recovered_tail_bytes`, `reterminated_records` | **History**: what a completed repair did | No effect on verification; carried for reporting |

**The ambiguity that must be stated.** "The file does not end with a newline" does
not prove "the last bytes were never part of a valid receipt". A complete, valid
receipt can lose only its delimiter. That case is **not disposable**:

- if the suffix parses as a complete receipt, with `digest_object(body) ==
  receipt_id` and `prev` equal to the last complete id, it is a **valid record missing
  a delimiter**. Read-only: keep it out of memory, count `undelimited_tail_bytes`,
  refuse verification, change nothing on disk. Writable with repair: append exactly
  one `\n`, then load it and verify normally; nothing is removed, and
  `reterminated_records` records what happened;
- only when the suffix fails every structural check is it an **incomplete record**.
  Read-only: count `torn_tail_bytes`, refuse verification, change nothing. Writable
  with repair, after the prefix validated: truncate exactly those bytes and record
  `recovered_tail_bytes`.

This design therefore never claims that the bytes it removes were never part of a
valid receipt. It says: they do not validate as one now, and the recoverable variant
of that ambiguity is kept, not deleted.

### 2.2 `cdg/receipts.py::ReceiptLog`

```python
class ReceiptLog:
    def __init__(self, path: Path, *, writable: bool = False, repair: bool = False):
        self.path = Path(path)
        self._receipts: list[dict[str, Any]] = []
        self._by_id: dict[str, dict[str, Any]] = {}
        self.torn_tail_bytes = 0          # outstanding, unresolved
        self.undelimited_tail_bytes = 0   # outstanding, unresolved
        self.recovered_tail_bytes = 0     # history, completed repair
        self.reterminated_records = 0     # history, completed repair
        if self.path.exists():
            self._load()

    def _load(self) -> None:
        raw = self.path.read_bytes()
        body, suffix = raw, b""
        if raw and not raw.endswith(b"\n"):
            keep = raw.rfind(b"\n") + 1
            body, suffix = raw[:keep], raw[keep:]

        # 1. Validate the whole retained prefix BEFORE any write.
        self._parse_and_chain(body)                 # raises; file untouched

        if not suffix:
            return
        # 2. Classify the suffix. A complete valid record is never deleted.
        record = self._parse_complete_receipt(suffix, self.last_id)
        if record is not None:
            if self.writable and self.repair:
                self._append_delimiter()            # add b"\n"; removes nothing
                self.reterminated_records = 1
                self._parse_and_chain(self.path.read_bytes())
            else:
                self.undelimited_tail_bytes = len(suffix)
            return
        # 3. An incomplete fragment.
        if self.writable and self.repair:
            self._truncate(len(body))               # only now, only this case
            self.recovered_tail_bytes = len(suffix)
        else:
            self.torn_tail_bytes = len(suffix)
```

Read-only opens take `writable=False, repair=False`, so they never write. A writable
open without `repair` raises the current error, now naming the byte count and the
state; the file is unchanged.

`verify_chain()` gains one guard, on **outstanding** state only:

```python
    def verify_chain(self) -> int:
        if self.torn_tail_bytes or self.undelimited_tail_bytes:
            raise ReceiptVerificationError(
                "receipt log tail is unresolved: "
                f"fragment={self.torn_tail_bytes}B, undelimited_record={self.undelimited_tail_bytes}B"
            )
        ...   # unchanged
```

After a successful repair both outstanding counts are zero, so **the repair can
satisfy its own contract**: `verify_chain()` returns the full count, including a
re-terminated record. `recovered_tail_bytes` and `reterminated_records` are history
and are reported, not enforced.

### 2.3 `cdg/engine.py::Engine.__init__`

One new keyword argument, passed to both `ReceiptLog(...)` sites:

```python
def __init__(self, root, *, ..., repair_receipt_tail: bool = False):
    ...
    self._receipt_log = ReceiptLog(
        self.root / RECEIPTS, writable=self.write, repair=repair_receipt_tail
    )
```

### 2.4 Docstrings

The `ReceiptLog` docstring and the `Errors` section of the engine module docstring
must state: a torn tail is a recoverable interruption; a read-only open tolerates it
and refuses verification; an undelimited complete record is preserved by restoring
its delimiter; `repair_receipt_tail=True` on a writable open removes only a fragment
that failed validation, and only after the retained prefix validated.

### 2.5 Why this shape

- **Smaller** (ignore the tail silently in both modes) would hide a real interruption
  and let a writer append on top of a fragment. Rejected: it converts an availability
  defect into an integrity defect.
- **Smaller still** (raise everywhere, as today) is the current behaviour and the
  defect.
- **Larger** (a committed receipt head, an independent expected tail) is D2 / OD-3.
  It needs a publication contract for receipts issued between commits, so it is a
  separate decision and is not bundled here. It is also the only thing that would
  establish receipt-log completeness; see §3.

Estimated size: about 40 lines in `cdg/receipts.py`, 2 in `cdg/engine.py`, plus the
docstrings and about 150 lines of tests. One new constructor keyword.

## 3. Migration and compatibility impact

None on disk, with one intended behaviour change.

- The log format does not change: one canonical JSON object per line, one final
  newline per record. No new field, no version marker, no sidecar file.
- A repair removes a byte suffix that failed every structural check, and only after
  the retained prefix was validated. The prefix is byte-identical, so every existing
  receipt id, `prev` link and chain position is unchanged. A complete valid record
  that lost only its delimiter is kept and re-terminated, so no valid receipt is ever
  deleted.
- Default behaviour on a writable open is unchanged (**fail closed**, now with a
  byte count and a stated remedy). Only a caller that passes
  `repair_receipt_tail=True`, or a read-only open, behaves differently.
- One behaviour change is intended and must be documented: a read-only open of an
  archive with an unresolved tail now succeeds, and `verify_chain()` /
  `verify_all_receipts()` raise. Everything that does not go through the receipt log
  keeps working.
- No archive written before this change needs a migration step. Archives that are
  already unopenable become openable and repairable.
- **What this does not do:** restoring a tail makes the log *available and
  internally consistent again*. It does **not** establish that the log is complete,
  because the removed fragment is not recoverable and a deleted complete suffix is
  still undetectable. D2 stays unresolved here; only an independent expected head
  closes it.

## 4. Regression tests that must exist

**Before the change** (on the current tree):

1. `test_characterisation_partial_tail_makes_the_archive_unopenable` — append a
   fragment, then assert `Engine(root, write=False)` raises
   `ReceiptVerificationError`, and the same for `write=True`. This passes at
   `000b276`; it pins the defect and is inverted by the change.
2. Unchanged, must keep passing: `tests/integrated/test_receipts.py:111`
   `test_tampered_log_is_rejected_on_reopen` — a *complete* record edited in place is
   still rejected. The repair must never become a way to launder a tampered record.
3. Unchanged, must keep passing: `tests/integrated/test_persistence.py:199` and
   `:216` — the equivalent policy for the source store, which this design mirrors.

**After the change:**

4. Read-only open with a fragment: succeeds; `_receipt_log.torn_tail_bytes` equals
   the fragment length; `verify_chain()` raises naming that count;
   `verify_all_receipts()` raises; an ordinary query and `read_evidence` for an
   existing valid receipt both still work; the file is byte-identical.
5. Writable open with a fragment and the default: raises `ReceiptVerificationError`
   and leaves the file byte-identical (fail closed, no silent write).
6. Writable open with `repair_receipt_tail=True`: file shrinks by exactly the fragment
   length; the retained prefix is byte-identical to the pre-fragment bytes;
   `torn_tail_bytes == 0`; `recovered_tail_bytes` equals the removed length;
   `verify_chain()` returns the original count; a new receipt appends, verifies and
   extends the chain from the previous last id. This is the test that fails under the
   first draft's semantics, where the repair left a nonzero torn-tail count.
7. **Corrupted complete record followed by a partial suffix** — the case the first
   draft's test 7 missed. Build three valid receipts, corrupt the **second** record's
   body in place, then append a partial fragment. Then assert, for a read-only open
   and for a writable open with `repair_receipt_tail=True`: the open raises
   `ReceiptVerificationError`, the file is byte-identical to its pre-open state, and
   the fragment is **still present**. Repeat with the corrupt record in the last
   complete position, to cover "invalid complete record, then fragment". The prefix
   must be validated before any truncation, and a full on-disk record must never be
   removed.
8. **Undelimited complete record** — build two valid receipts, delete only the final
   `\n`. Read-only: opens, `undelimited_tail_bytes` equals the record length,
   `torn_tail_bytes == 0`, `verify_chain()` raises, the file is unchanged. Writable
   with repair: the file grows by exactly one byte, the record bytes are unchanged,
   `reterminated_records == 1`, `recovered_tail_bytes == 0`, and `verify_chain()`
   returns 2. This is the "not disposable" case: nothing is removed.
9. Crash injection: patch the log's file handle so that `append` writes a strict
   prefix of the line and then raises; assert the receipt id was not returned, reopen
   read-only (opens, verification refused), reopen writable with repair (succeeds),
   and assert the next receipt's `prev` is the last complete id.
10. Idempotence: repairing twice removes nothing the second time, reports
    `torn_tail_bytes == 0` and leaves `recovered_tail_bytes` at its first value.

## 5. Guarantee-matrix entries it converts

| Entry | From | To |
| --- | --- | --- |
| E5, limitation "a partial trailing record is a different case … it is an availability limitation (V4)" | archive unopenable, no recovery semantics declared, untested | torn tail tolerated on read, refused by verification, validated-before-repair, repairable on write, and an undelimited valid record preserved, pinned by tests 4–10. E5 stays **PARTIAL** and keeps its historical **VIOLATED** for V1: D2 (complete-suffix deletion) and D4 (V1-affected legacy receipts) are untouched, and this design does not establish receipt-log completeness. |
| E6, limitation "only manifest, shared-blob and source-tail stages are injected" (OD-2) | receipt append outside the interruption model | the receipt append gets the same interruption/recovery treatment as the source tail; E6 stays **PARTIAL** because power loss is still not modelled and OD-2's other stages remain. |
| E7 | unaffected | unaffected; detection of a complete-but-edited record is still a hard error (test 2). |

## 6. Why it needs no schema or revision-root change

The receipt format, the receipt body schema, the receipt id construction and the
manifest are untouched: the design reads a byte suffix, validates it against the
existing structure rules, and either restores one delimiter or truncates a suffix
that failed validation. It does not add, remove or reinterpret any field.
`Engine._generation_digest` is not involved. No generation digest changes, no receipt
re-issues, and no archive needs to be rewritten. A receipt-log version marker or an
independent expected tail would be a new committed object — that is D2/OD-3, and it
is why it is not proposed here.
