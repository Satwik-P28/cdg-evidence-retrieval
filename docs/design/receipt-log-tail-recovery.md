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

The first three drafts of this design had six defects that this section corrects, all
found by review:

- round 1: it truncated before validating the retained prefix, so a corrupted prefix
  could lose bytes before the corruption was reported;
- round 1: it recorded a nonzero "torn tail" count after a successful repair, which
  left the log unable to satisfy its own verification contract;
- round 2: it treated every suffix that failed validation as a disposable fragment, so
  a complete but invalid record could be deleted only because its newline was
  missing;
- round 2: the default writable behaviour was stated in prose but absent from the
  code path, and the flags it tested were never initialised;
- round 2: re-termination left the parsed state undefined and could replay records
  into already populated containers;
- round 3: an object-only parser would have sent a complete non-object JSON value
  (`[]`, `"invalid"`, `null`, `123`) to the truncation category, because "not an
  object" was treated as "not JSON".

The corrected policy has **three tail categories, three quantities and one ordering
rule**.

**Ordering rule.** The retained prefix is parsed, chain-checked and structurally
validated **first**. Nothing is written until that has completed without raising. If
any complete record in the prefix is invalid — a bad body, a broken `prev`, a
duplicate id, a non-JSON line — the open fails and **the file is not modified**, in
every mode. Structural and chain validation are distinct from semantic receipt
verification: this design checks structure, ids and chain position, and it does not
re-run `verify_receipt` over the log.

**Three tail categories.** A trailing suffix with no final newline falls into exactly
one of these. There is no catch-all fourth case, and "invalid" is never treated as
"disposable".

| # | Category | Test | Policy |
| --- | --- | --- | --- |
| 1 | **Structurally valid complete receipt**, valid chain position, unique identity | parses as a JSON object; passes `validate_structure`; `receipt_id == digest_object(body)`; `prev` equals the last complete id; the id is not already present | **Preserve, never delete.** Read-only: count `undelimited_tail_bytes`, refuse verification, change nothing. Writable with repair: restore the one missing delimiter. |
| 2 | **Complete but invalid** | parses as a **complete JSON value** (object, array, string, number or `null`), but is not a valid receipt: not an object, wrong fields, `receipt_id != digest_object(body)`, `prev` wrong, or the identity already present | **Reject without mutation**, in every mode, including with repair enabled. A complete invalid record or non-receipt is a corruption finding, not an interruption. Removing it would launder a tampered or damaged record. |
| 3 | **Incomplete fragment** | does **not** parse as a complete JSON value — it is cut off before the value closes, for example `{"body":` or a truncated object | **Eligible for explicit truncation**, only after the prefix validated, only when the caller asked. Read-only: count `torn_tail_bytes`, refuse verification, change nothing. |

**Parse failure is not structure failure.** The category decision is made in two
steps, in this order: (1) does the suffix parse as a complete JSON value at all; (2)
if it does, does it validate as a receipt. Only a failure at step (1) is category 3.
A success at step (1) followed by a failure at step (2) is always category 2, so
`[]`, `"invalid"`, `null` and `123` are rejected, never truncated. An object-only
parser would conflate the two steps and break the policy.

**Check order inside step (2).** Structure, then the id digest, then identity
uniqueness, then the predecessor link. Uniqueness comes before the predecessor check
on purpose: a byte-for-byte copy of an earlier record passes the digest check by
construction, and its `prev` points to the record before the original rather than to
the current tail. The uniqueness check is the one that catches it, and the rejection
message must name duplicate identity.

**What category 3 does not prove.** An unparseable suffix is *consistent with* an
interrupted append. It is not proof of one: other damage produces the same bytes.
The design says "incomplete fragment", never "proven interrupted append", and it
states that the removed bytes could not be interpreted as a record at the time of
repair. It does not claim to know what they represented before the damage.

**The ambiguity that must be stated.** "The file does not end with a newline" does
not prove "the last bytes were never part of a valid receipt". A complete valid
receipt can lose only its delimiter; that is category 1, and it is preserved.
Category 2 exists for the opposite reason: a record that fails validation must not be
made to disappear because its delimiter is missing.

**The three quantities.** All are instance-local. Nothing about recovery is persisted.

| Quantity | Meaning | Verification |
| --- | --- | --- |
| `torn_tail_bytes` | **Outstanding**: a category 3 fragment still on disk, not yet resolved | `verify_chain()` refuses while this is nonzero |
| `undelimited_tail_bytes` | **Outstanding**: a category 1 record still missing its delimiter | `verify_chain()` refuses while this is nonzero |
| `recovered_tail_bytes`, `reterminated_records` | **History of this open only**: what the repair did while this instance was open | No effect on verification; reported, never persisted |

### 2.2 `cdg/receipts.py::ReceiptLog`

```python
class ReceiptLog:
    def __init__(self, path: Path, *, writable: bool = False, repair: bool = False):
        self.path = Path(path)
        self.writable = writable          # was missing from the first draft
        self.repair = repair              # was missing from the first draft
        self._receipts: list[dict[str, Any]] = []
        self._by_id: dict[str, dict[str, Any]] = {}
        self.torn_tail_bytes = 0          # outstanding, instance-local
        self.undelimited_tail_bytes = 0   # outstanding, instance-local
        self.recovered_tail_bytes = 0     # history of this open, instance-local
        self.reterminated_records = 0     # history of this open, instance-local
        if self.path.exists():
            self._load()
            # Default writable behaviour is fail-closed for BOTH unresolved
            # categories. Read-only opens record them and continue.
            if self.writable and not self.repair and (
                self.torn_tail_bytes or self.undelimited_tail_bytes
            ):
                raise ReceiptVerificationError(
                    "receipt log tail is unresolved "
                    f"(fragment={self.torn_tail_bytes}B, "
                    f"undelimited_record={self.undelimited_tail_bytes}B); "
                    "reopen writable with repair enabled"
                )

    def _load(self) -> None:
        raw = self.path.read_bytes()
        body, suffix = raw, b""
        if raw and not raw.endswith(b"\n"):
            keep = raw.rfind(b"\n") + 1
            body, suffix = raw[:keep], raw[keep:]

        # 1. Validate the whole retained prefix BEFORE any write. Build fresh
        #    containers and assign them only on success, so a later reload never
        #    replays records into populated state.
        receipts, by_id = self._parse_and_chain(body)      # raises; file untouched
        self._install(receipts, by_id)

        if not suffix:
            return

        # 2. Classify the suffix into exactly one of three categories.
        #    Step 1: does it parse as a COMPLETE JSON VALUE (any type)?
        parsed, candidate = self._parse_json_value(suffix)
        if not parsed:
            # No complete JSON value -> the record was cut off (category 3).
            return self._unresolved(3, len(suffix), len(body))

        #    Step 2: it is a complete JSON value; is it a valid receipt?
        #    Non-object values ([] / "invalid" / null / 123) fail here, so they
        #    are category 2 and are rejected, never truncated.
        verdict = self._validate_complete_record(candidate, receipts, by_id)
        if verdict is not None:
            # Category 2: complete but invalid. Reject, never truncate, in every
            # mode. The file is untouched.
            raise ReceiptVerificationError(
                f"receipt log ends with a complete record that does not validate: {verdict}"
            )
        # Category 1: a valid complete record whose only loss is its delimiter.
        return self._unresolved(1, len(suffix), len(body))

    def _unresolved(self, category: int, nbytes: int, prefix_bytes: int) -> None:
        # Reached only for categories 1 and 3; category 2 raised above and never
        # gets here. No mutation happens unless repair was explicitly requested.
        if category == 1:
            if self.writable and self.repair:
                self._append_delimiter()                   # add b"\n" only
                self._insert_last_record(self.path.read_bytes())
                self.reterminated_records = 1
            else:
                self.undelimited_tail_bytes = nbytes
            return
        if self.writable and self.repair:
            self._truncate(prefix_bytes)                   # only a category 3 fragment
            self.recovered_tail_bytes = nbytes
        else:
            self.torn_tail_bytes = nbytes
```

Read-only opens take `writable=False, repair=False`, so they never write. A writable
open without `repair` raises `ReceiptVerificationError` naming both outstanding byte
counts, in `__init__`, before the caller can use the log. The file is unchanged.

Re-termination order, which the first draft left undefined: the candidate is
validated first — structure, id digest, identity uniqueness, then `prev` — and **only
then** is the delimiter appended. Parsed state is never replayed into populated containers:
`_parse_and_chain` returns fresh `(receipts, by_id)` and `_install` assigns them, and
the re-terminated record is added by `_insert_last_record` against the already-parsed
last id. That is why a duplicate-identity check on the candidate cannot fail after the
write.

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
- A repair removes a byte suffix **only** when it is a category 3 fragment, and only
  after the retained prefix was validated. The prefix is byte-identical, so every
  existing receipt id, `prev` link and chain position is unchanged. A suffix that
  validates as a complete receipt is preserved: a category 1 record is re-terminated,
  and a category 2 record is rejected without mutation. The assurance is bounded to
  "the suffix did not validate as a record"; the design does **not** claim that no
  valid receipt was ever deleted, because the system cannot establish what removed
  bytes represented before the damage.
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

4. Read-only open with a **category 3** fragment: succeeds; `_receipt_log.torn_tail_bytes` equals
   the fragment length; `verify_chain()` raises naming that count;
   `verify_all_receipts()` raises; an ordinary query and `read_evidence` for an
   existing valid receipt both still work; the file is byte-identical.
5. Writable open with a **category 3** fragment and the default: raises `ReceiptVerificationError`
   and leaves the file byte-identical (fail closed, no silent write).
6. Writable open with a **category 3** fragment and `repair_receipt_tail=True`: file shrinks by exactly the fragment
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
8. **Category 1, undelimited complete record** — build two valid receipts, delete
   only the final `\n`. Read-only: opens, `undelimited_tail_bytes` equals the record
   length, `torn_tail_bytes == 0`, `verify_chain()` raises, the file is unchanged.
   Writable with repair: the file grows by exactly one byte, the record bytes are
   unchanged, `reterminated_records == 1`, `recovered_tail_bytes == 0`, and
   `verify_chain()` returns 2. Nothing is removed.
9. **Category 2, undelimited complete values that are not valid receipts** — each
   variant has the final `\n` removed. For every variant, assert for a read-only
   open, a default writable open and a writable open with
   `repair_receipt_tail=True`: the open raises `ReceiptVerificationError`, the file is
   byte-identical, and the trailing bytes are **still present**. A repair must not
   launder a corrupted complete record and must not delete a complete JSON value.
   - (i) the body edited so `digest_object(body) != receipt_id`;
   - (ii) `prev` changed to a wrong predecessor;
   - (iii) a byte-for-byte copy of an earlier complete record appended as the tail, so
     the digest check passes by construction; assert the rejection names a duplicate
     identity, which is what the check order in §2.1 provides;
   - (iv) complete non-object JSON values: `[]`, `"invalid"`, `null` and `123`. These
     parse as JSON, so they are category 2, not category 3.
10. Crash injection: patch the log's file handle so that `append` writes a strict
    prefix of the line and then raises; assert the receipt id was not returned, reopen
    read-only (opens, verification refused), reopen writable with repair (succeeds),
    and assert the next receipt's `prev` is the last complete id.
11. Idempotence, instance-local — repair once, close, reopen: the second open reports
    `torn_tail_bytes == 0`, `undelimited_tail_bytes == 0` and `recovered_tail_bytes
    == 0` **for that open**, and changes no byte. Recovery history is per instance and
    is not persisted; a second repair in the same process removes nothing because
    nothing unresolved remains.

## 5. Guarantee-matrix entries it converts

| Entry | From | To |
| --- | --- | --- |
| E5, limitation "a partial trailing record is a different case … it is an availability limitation (V4)" | archive unopenable, no recovery semantics declared, untested | torn tail tolerated on read, refused by verification, validated-before-repair, repairable on write, and an undelimited valid record preserved, pinned by tests 4–11. E5 stays **PARTIAL** and keeps its historical **VIOLATED** for V1: D2 (complete-suffix deletion) and D4 (V1-affected legacy receipts) are untouched, and this design does not establish receipt-log completeness. |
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
