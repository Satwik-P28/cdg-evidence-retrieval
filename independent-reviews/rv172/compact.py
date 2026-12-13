"""Can a compact (frame-less) revision be rebound past the new check?"""
import hashlib
import json
import tempfile
from pathlib import Path

from cdg import Engine, Scope

R1 = b"red green blue green"
R2 = b"blue red green green"  # same token count, different spans


def sha(data):
    return hashlib.sha256(data).hexdigest()


base = Path(tempfile.mkdtemp(prefix="cmp-"))
root = base / "engine"
engine = Engine(root, write=True, shared_index=True, compact_shared=True)
engine.add_revision("alpha", "r1", R1)
engine.add_revision("alpha", "r2", R2)
engine.commit_generation()
engine.close()

manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
for record in manifest["documents"]["alpha"]["revisions"]:
    print("record", record["revision_id"], "frame:", record["frame_sha256"], "n_tokens:", record["n_tokens"])

for record in manifest["documents"]["alpha"]["revisions"]:
    if record["revision_id"] == "r2":
        record["source_sha256"] = sha(R1)
(root / "manifest.json").write_text(
    json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
)

try:
    reader = Engine(root, write=False)
except Exception as exc:  # noqa: BLE001
    print("OPEN FAILED:", type(exc).__name__, exc)
    raise SystemExit(0)
print("OPEN OK: compact revision rebound to a different-layout source")
print("r2 source equals R1:", reader.source_bytes(sha(R1)) == R1)
for phrase in ("red", "blue"):
    for match in reader.find_matches(phrase, Scope.active(generation=1)):
        source = reader.source_bytes(match.source_sha256)
        print(
            phrase,
            match.revision_id,
            tuple(match.byte_spans),
            [source[s:e] for s, e in match.byte_spans],
        )
reader.close()
