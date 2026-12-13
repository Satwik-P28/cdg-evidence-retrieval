"""Does the E5 label correction hold: historical receipt still verifies after the vocabulary grows?"""
import tempfile
from pathlib import Path

from cdg import Engine, Scope

base = Path(tempfile.mkdtemp(prefix="e5-"))
root = base / "engine"

engine = Engine(root, write=True)
engine.add_revision("alpha", "a1", b"red green blue green")
engine.commit_generation()
result = engine.count_phrase("green", Scope.active(generation=1), receipt=True)
receipt_id = result.receipt_id
print("issued at generation", result.generation, "receipt", receipt_id[:12])
engine.close()

writer = Engine(root, write=True)
writer.add_revision("beta", "b1", b"zulu zulu")
print("new token introduced, commit ->", writer.commit_generation())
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
