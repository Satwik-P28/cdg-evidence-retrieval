# Design: receipt-log tail recovery (D3 / V4 / E5, E6)

**Status:** proposal only. Not authorised, not implemented. No ENG number is
assigned, because ENG-003…ENG-007 require separate authorisation.
**Subject:** `cdg/receipts.py::ReceiptLog` and one `Engine.__init__` argument.
**Recorded gap:** V4 in `engineering/cdg-eng-001/guarantee-matrix.json` ("partial receipt-log tail after an interruption").
**Measured defect:** D3 in `docs/audits/cdg-eng-002-reconciliation/report.md`. Confirmed, availability, high.

---

## 1. The exact failure it prevents

`ReceiptLog.append` writes one canonical JSON line and fsyncs it
(`cdg/receipts.py:175`). An interruption there — a killed process, a power cut, a
full disk in the middle of the write — can leave a trailing fragment with no
final newline. On the next open, `ReceiptLog._load` raises:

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

Consequences:

- every committed generation becomes unreadable, though its manifest, frames and
  sources are intact;
- no writer can open, so no commit and no repair can be made through the API;
- the complete receipt records are on disk and unreadable;
- the failure is silent about scope: the error names no byte count, no record
  number and no way forward.

This is worse than the "availability limitation" wording in ENG-001 suggests: the
log does not merely stop verifying, the archive stops opening. It is also the only
persistence path in the engine without a recovery story. `SourceStore` already
implements the policy the receipt log needs, for the same interruption model:
ignore a trailing partial record on a read-only open, truncate it on a writable
open (`cdg/source_store.py:70`, and the committed tests
`tests/integrated/test_persistence.py:199` and `:216`).

## 2. The minimal code change and where

Three small edits, no new module, no new dependency.

**(a) `cdg/receipts.py::ReceiptLog`** — accept a torn tail instead of raising, and
repair it only when the caller asked and the file is writable:

```python
class ReceiptLog:
    def __init__(self, path: Path, *, writable: bool = False, repair: bool = False):
        ...
        self.torn_tail_bytes = 0      # 0 = the log ends with a complete record

    def _load(self) -> None:
        raw = self.path.read_bytes()
        body = raw
        if raw and not raw.endswith(b"\n"):
            # An interrupted append. The fragment is not a receipt: it failed
            # every structural check the moment it was cut. Keep the committed
            # prefix, count the fragment, and never present it as a record.
            keep = raw.rfind(b"\n") + 1
            self.torn_tail_bytes = len(raw) - keep
            body = raw[:keep]
            if self.writable and self.repair:
                self._truncate(keep)    # open(self.path, "r+b").truncate + fsync
            elif self.writable:
                raise ReceiptVerificationError(
                    f"receipt log ends with a partial record ({self.torn_tail_bytes} bytes); "
                    "reopen writable with repair enabled to remove the fragment"
                )
        for number, line in enumerate(body.splitlines(), 1):
            ...                         # unchanged
```

`verify_chain()` gains one guard at the top, so a read-only open cannot
accidentally report a torn log as verified:

```python
    def verify_chain(self) -> int:
        if self.torn_tail_bytes:
            raise ReceiptVerificationError(
                f"receipt log ends with a partial record ({self.torn_tail_bytes} bytes)"
            )
        ...
```

**(b) `cdg/engine.py::Engine.__init__`** — one new keyword argument, passed to the
two `ReceiptLog(...)` construction sites:

```python
def __init__(self, root, *, ..., repair_receipt_tail: bool = False):
    ...
    self._receipt_log = ReceiptLog(
        self.root / RECEIPTS, writable=self.write, repair=repair_receipt_tail
    )
```

**(c) the class docstring and the `Errors` section of the engine module docstring**
— state that a torn tail is a recoverable interruption, that a read-only open
tolerates it and refuses verification, and that `repair_receipt_tail=True` on a
writable open removes exactly the fragment.

Why this shape and not something smaller or larger:

- **Smaller** (ignore the tail silently in both modes) would hide a real
  interruption and would let a writer append on top of a torn fragment. Rejected:
  it converts an availability defect into an integrity defect.
- **Smaller still** (raise everywhere, as today) is the current behaviour and the
  defect.
- **Larger** (a committed receipt head, an independent expected tail) is D2 / OD-3.
  It needs a publication contract for receipts issued between commits, so it is a
  separate decision and is not bundled here.

Estimated size: about 25 lines in `cdg/receipts.py`, 2 in `cdg/engine.py`, plus the
docstrings and about 120 lines of tests. One new constructor keyword.

## 3. Migration and compatibility impact

None on disk.

- The log format does not change: still one canonical JSON object per line, one
  final newline per record. No new field, no version marker, no sidecar file.
- The bytes a repair removes are, by construction, not a complete record: they are
  the suffix after the last newline. The retained prefix is byte-identical, so
  every existing receipt id, `prev` link and chain position is unchanged.
- Default behaviour on a writable open is unchanged (**fail closed**). Only a
  caller that passes `repair_receipt_tail=True`, or a read-only open, behaves
  differently.
- One behaviour change is intended and must be documented: a read-only open of an
  archive with a torn tail now succeeds, and `verify_chain()` / `verify_all_receipts()`
  raise. Everything that does not go through the receipt log keeps working.
- No archive written before this change needs a migration step. Archives that are
  already unopenable become openable without any action.

## 4. Regression tests that must exist

**Before the change** (on the current tree):

1. `test_characterisation_partial_tail_makes_the_archive_unopenable` — append a
   fragment, then assert `Engine(root, write=False)` raises
   `ReceiptVerificationError`, and the same for `write=True`. This passes at
   `000b276`; it pins the defect and is inverted by the change.
2. Unchanged, must keep passing: `tests/integrated/test_receipts.py:111`
   `test_tampered_log_is_rejected_on_reopen` — a *complete* record edited in place
   is still rejected. The repair must never become a way to launder a tampered
   record.
3. Unchanged, must keep passing: `tests/integrated/test_persistence.py:199` and
   `:216` — the equivalent policy for the source store, which this design mirrors.

**After the change:**

4. Read-only open with a fragment: succeeds; `_receipt_log.torn_tail_bytes` equals
   the fragment length; `verify_chain()` raises with that byte count;
   `verify_all_receipts()` raises; an ordinary query and `read_evidence` for an
   existing valid receipt both still work.
5. Writable open with a fragment and the default: raises `ReceiptVerificationError`
   and leaves the file byte-identical (fail closed, no silent write).
6. Writable open with `repair_receipt_tail=True`: file shrinks by exactly the
   fragment length; the retained prefix is byte-identical to the pre-fragment bytes;
   `verify_chain()` returns the original count; a new receipt appends, verifies and
   extends the chain from the previous last id.
7. Repair of a **complete** record is refused: put a fragment immediately after a
   complete record whose own bytes are intact, repair, and assert that only the
   fragment was removed and the complete record is still present and still verifies.
8. Crash injection: patch the log's file handle so that `append` writes a strict
   prefix of the line and then raises; assert the receipt id was not returned,
   reopen read-only (opens, verification refused), reopen writable with repair
   (succeeds), and assert the next receipt's `prev` is the last complete id.
9. Idempotence: repairing twice removes nothing the second time and reports
   `torn_tail_bytes == 0`.

## 5. Guarantee-matrix entries it converts

| Entry | From | To |
| --- | --- | --- |
| E5, limitation "a partial trailing record is a different case … it is an availability limitation (V4)" | archive unopenable, untested | torn tail tolerated on read, refused by verification, repairable on write, pinned by tests 4–9. E5 stays **PARTIAL**: D2 (complete-suffix deletion) and D4 (pre-repair receipts) are untouched. |
| E6, limitation "only manifest, shared-blob and source-tail stages are injected" | receipt append outside the interruption model | the receipt append gets the same interruption/recovery treatment as the source tail; E6 stays **PARTIAL** because power loss is still not modelled. |
| E7 | unaffected | unaffected; detection of a complete-but-edited record is still a hard error (test 2). |

## 6. Why it needs no schema or revision-root change

The receipt format, the receipt body schema, the receipt id construction and the
manifest are untouched: the design reads and truncates an *incomplete byte suffix*,
it does not add, remove or reinterpret any field. `Engine._generation_digest` is
not involved. No generation digest changes, no receipt re-issues, and no archive
needs to be rewritten. If a reviewer wants a receipt-log version marker or an
independent expected tail, that is D2/OD-3 and it does need a new committed object
— which is why it is not proposed here.
