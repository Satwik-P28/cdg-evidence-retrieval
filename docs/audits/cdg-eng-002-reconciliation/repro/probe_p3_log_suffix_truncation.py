"""P3: complete-suffix deletion of valid receipt records is undetected (OD-3).

Usage: python3 probe_p3_log_suffix_truncation.py <repo-root>
"""
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

root = pathlib.Path(tempfile.mkdtemp(prefix="p3-")) / "engine"
e = Engine(root, write=True)
e.add_revision("doc", "r1", b"alpha beta alpha")
e.commit_generation()
ids = [e.count_phrase("alpha", Scope.active(), receipt=True).receipt_id for _ in range(3)]
print("issued receipts:", len(ids))
print("verify_all_receipts before ->", e.verify_all_receipts())
e.close()

log = root / "receipts.log"
lines = log.read_bytes().splitlines(keepends=True)
print("log lines:", len(lines), "bytes:", log.stat().st_size)
log.write_bytes(lines[0])
print("after deleting the last 2 complete records: bytes:", log.stat().st_size)

r = Engine(root, write=False)
print("reopen: ok, verify_all_receipts after ->", r.verify_all_receipts())
present = [x["receipt_id"] for x in r._receipt_log.all()]
print("deleted receipt ids absent from the log:", all(i not in present for i in ids[1:]))
r.close()
