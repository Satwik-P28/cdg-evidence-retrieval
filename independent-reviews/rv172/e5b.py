"""V1: issue a receipt for a HISTORICAL generation after the vocabulary grows, then verify it."""
import tempfile
from pathlib import Path

from cdg import Engine, Scope

base = Path(tempfile.mkdtemp(prefix="e5b-"))
root = base / "engine"

engine = Engine(root, write=True)
engine.add_revision("alpha", "a1", b"red green blue green")
engine.commit_generation()
engine.close()

writer = Engine(root, write=True)
writer.add_revision("beta", "b1", b"zulu zulu")
print("new token introduced, commit ->", writer.commit_generation())
result = writer.count_phrase("green", Scope.active(generation=1), receipt=True)
receipt_id = result.receipt_id
print("issued for generation", result.generation, "receipt", receipt_id[:12])
writer.close()

reader = Engine(root, write=False)
try:
    report = reader.verify_receipt(receipt_id)
    print("verify_receipt:", report)
except Exception as exc:  # noqa: BLE001
    print("verify_receipt FAILED:", type(exc).__name__, exc)
try:
    print("verify_all_receipts:", reader.verify_all_receipts())
except Exception as exc:  # noqa: BLE001
    print("verify_all_receipts FAILED:", type(exc).__name__, exc)
reader.close()
