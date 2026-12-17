"""P1: public-API reproduction of V1 (run against the pre-repair and repaired tree).

Usage: python3 probe_p1_prerepair_public_api.py <repo-root>

No private attribute is read. It does what a user does: commit a generation,
grow the vocabulary with a second commit, issue a receipt that targets the
FIRST generation, then verify it.
"""
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope
from cdg.errors import StaleEvidenceError

root = pathlib.Path(tempfile.mkdtemp(prefix="p1-")) / "engine"
e = Engine(root, write=True)
e.add_revision("doc", "r1", b"alpha beta alpha")
e.add_revision("notes", "n1", b"gamma delta")
print("commit ->", e.commit_generation())
e.add_revision("doc", "r2", b"zulu yak alpha")
print("commit ->", e.commit_generation())
historical = e.current_generation - 1
res = e.count_phrase("alpha", Scope.active(historical), receipt=True)
print("receipt issued:", res.receipt_id is not None, "generation:", res.generation,
      "total:", res.total_count)
try:
    print("verify_receipt ->", e.verify_receipt(res.receipt_id))
except StaleEvidenceError as exc:
    print("verify_receipt RAISED StaleEvidenceError:", exc)
try:
    print("verify_all_receipts ->", e.verify_all_receipts())
except StaleEvidenceError as exc:
    print("verify_all_receipts RAISED StaleEvidenceError:", exc)
e.close()
