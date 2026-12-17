"""P6: revision-record rebinding (V2 / OD-1). Independent of the ENG-001 test:
it prints the query result a caller sees next to the bytes the caller gets back.

Usage: python3 probe_p6_revision_rebinding.py <repo-root>
"""
import hashlib
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope, oracle

A1, A2 = b"red green blue green", b"blue red"
root = pathlib.Path(tempfile.mkdtemp(prefix="p6-")) / "engine"
e = Engine(root, write=True)
e.add_revision("alpha", "a1", A1)
e.commit_generation()
rid = e.count_phrase("green", Scope.active(), receipt=True).receipt_id
e.add_revision("alpha", "a2", A2)
e.commit_generation()
e.close()

path = root / "manifest.json"
manifest = json.loads(path.read_text())
for record in manifest["documents"]["alpha"]["revisions"]:
    if record["revision_id"] == "a1":
        record["source_sha256"] = hashlib.sha256(A2).hexdigest()
path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False) + "\n")

r = Engine(root, write=False)
print("open accepted the edited revision record")
m = [x for x in r.find_matches("green", Scope.active(generation=1))
     if x.document_id == "alpha"][0]
src = r.source_bytes(m.source_sha256)
print("count reported:", m.count, "spans:", m.byte_spans)
print("source_bytes returns:", src)
print("span slices re-tokenize to:",
      [oracle.tokenize_reference(src[s:t]) for s, t in m.byte_spans])
try:
    r.verify_receipt(rid)
    print("receipt path accepted the edit")
except Exception as exc:
    print("receipt path RAISED %s: %s" % (type(exc).__name__, exc))
r.close()
