"""P4: an interrupted append leaves a partial trailing receipt record.
Measure what happens to the archive: open for read, open for write.

Usage: python3 probe_p4_partial_receipt_tail.py <repo-root>
"""
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

root = pathlib.Path(tempfile.mkdtemp(prefix="p4-")) / "engine"
e = Engine(root, write=True)
e.add_revision("doc", "r1", b"alpha beta alpha")
e.commit_generation()
e.count_phrase("alpha", Scope.active(), receipt=True)
e.close()

log = root / "receipts.log"
whole = log.read_bytes()
torn = whole + b'{"body":{"engine":"cdg-engin'
log.write_bytes(torn)
print("appended an interrupted last record; log bytes:", log.stat().st_size)

for write in (False, True):
    try:
        r = Engine(root, write=write)
        print("open write=%s: ok, verify_all -> %d" % (write, r.verify_all_receipts()))
        r.close()
    except Exception as exc:
        print("open write=%s: RAISED %s: %s" % (write, type(exc).__name__, exc))

print("log bytes unchanged (no repair path ran):", log.read_bytes() == torn)
print("complete records still on disk:", len(whole.splitlines()))
