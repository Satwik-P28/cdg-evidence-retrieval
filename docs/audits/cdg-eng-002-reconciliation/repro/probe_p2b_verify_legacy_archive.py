"""P2b: open a pre-repair archive with the REPAIRED tree and verify its receipts.

Usage: python3 probe_p2b_verify_legacy_archive.py <repaired-repo-root> <engine-root> <receipt-id>
"""
import sys

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope
from cdg.errors import StaleEvidenceError

root, receipt_id = sys.argv[2], sys.argv[3]
e = Engine(root, write=False)
print("open with repaired tree: ok, generation", e.current_generation)
print("receipt still in log:",
      e._receipt_log.get(receipt_id)["receipt_id"] == receipt_id)
try:
    print("verify_receipt ->", e.verify_receipt(receipt_id))
except StaleEvidenceError as exc:
    print("verify_receipt RAISED StaleEvidenceError:", exc)
try:
    print("verify_all_receipts ->", e.verify_all_receipts())
except StaleEvidenceError as exc:
    print("verify_all_receipts RAISED StaleEvidenceError:", exc)
e.close()

w = Engine(root, write=True)
try:
    print("writable reopen verify_all_receipts ->", w.verify_all_receipts())
except StaleEvidenceError as exc:
    print("writable reopen verify_all_receipts RAISED StaleEvidenceError:", exc)
new = w.count_phrase("alpha", Scope.active(w.current_generation), receipt=True)
print("new receipt still issuable:", new.receipt_id is not None)
try:
    print("verify of the new receipt ->", w.verify_receipt(new.receipt_id)["verified"])
except StaleEvidenceError as exc:
    print("verify of the new receipt RAISED StaleEvidenceError:", exc)
w.close()
