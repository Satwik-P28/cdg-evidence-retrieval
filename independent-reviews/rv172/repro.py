"""Independent reproduction of CDG-REP-001 rebinding at parent and head."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from cdg import Engine, Scope

A1 = b"red green blue green"
B1 = b"green green"
A2 = b"blue red"
PHRASE = "green"


def sha(data):
    return hashlib.sha256(data).hexdigest()


base = Path(tempfile.mkdtemp(prefix="rep-"))
root = base / "engine"

engine = Engine(root, write=True)
engine.add_revision("alpha", "a1", A1)
engine.add_revision("beta", "b1", B1)
print("commit 1 ->", engine.commit_generation())
engine.close()

writer = Engine(root, write=True)
writer.add_revision("alpha", "a2", A2)
print("commit 2 ->", writer.commit_generation())
writer.close()

path = root / "manifest.json"
manifest = json.loads(path.read_text(encoding="utf-8"))
rebound = 0
for document in manifest["documents"].values():
    for record in document["revisions"]:
        if record["revision_id"] == "a1":
            record["source_sha256"] = sha(A2)
            rebound += 1
print("rebound records:", rebound)
path.write_text(
    json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
    encoding="utf-8",
)

try:
    reader = Engine(root, write=False)
except Exception as exc:  # noqa: BLE001
    print("OPEN FAILED:", type(exc).__module__ + "." + type(exc).__name__, "|", exc)
    sys.exit(0)

print("OPEN OK (no integrity error)")
matches = [
    item
    for item in reader.find_matches(PHRASE, Scope.active(generation=1))
    if item.document_id == "alpha"
]
print("alpha match:", [(m.revision_id, tuple(m.byte_spans)) for m in matches])
if matches:
    source = reader.source_bytes(matches[0].source_sha256)
    print("source equals rebound A2:", source == A2)
    print("slices:", [source[s:e] for s, e in matches[0].byte_spans])
reader.close()
