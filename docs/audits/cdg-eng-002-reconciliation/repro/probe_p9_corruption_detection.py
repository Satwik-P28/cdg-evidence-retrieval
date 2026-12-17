"""P9: corruption-detection probes.

Every case edits persisted state and measures whether a reopen or a read
rejects it, so the report does not describe working detection as a defect.

Usage: python3 probe_p9_corruption_detection.py <repo-root>
"""
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope


def build(prefix, **kwargs):
    root = pathlib.Path(tempfile.mkdtemp(prefix=prefix)) / "engine"
    e = Engine(root, write=True, **kwargs)
    e.add_revision("doc", "r1", b"alpha beta alpha")
    e.commit_generation()
    rid = e.count_phrase("alpha", Scope.active(), receipt=True).receipt_id
    e.close()
    return root, rid


def attempt(label, action):
    try:
        action()
        print("%s: NOT REJECTED" % label)
    except Exception as exc:
        print("%s: rejected with %s: %s"
              % (label, type(exc).__name__, str(exc)[:90]))


root, _ = build("p9a-")
pack = root / "sources.pack"
raw = bytearray(pack.read_bytes())
raw[-1] ^= 0x01
pack.write_bytes(bytes(raw))
attempt("committed source byte flipped", lambda: Engine(root, write=False))

root, _ = build("p9b-")
pack = root / "sources.pack"
pack.write_bytes(pack.read_bytes()[:-3])
attempt("committed source truncated", lambda: Engine(root, write=False))

root, _ = build("p9c-")
frame = next((root / "frames").rglob("*.bin"))
frame.unlink()


def read_frame():
    e = Engine(root, write=False)
    e.count_phrase("alpha", Scope.active())


attempt("frame blob removed", read_frame)

root, _ = build("p9d-")
path = root / "manifest.json"
data = json.loads(path.read_text())
data["generations"][1]["max_seq"] = 7
path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")))
attempt("generation max_seq edited", lambda: Engine(root, write=False))

root, _ = build("p9e-")
path = root / "manifest.json"
data = json.loads(path.read_text())
data["documents"]["doc"]["revisions"][0]["seq"] = 5
path.write_text(json.dumps(data, sort_keys=True, separators=(",", ":")))
attempt("revision seq moved", lambda: Engine(root, write=False))

root, rid = build("p9f-")
log = root / "receipts.log"
log.write_text(log.read_text().replace('"total_count":2', '"total_count":3'))
attempt("receipt body edited in log", lambda: Engine(root, write=False))

root, _ = build("p9g-")
(root / "manifest.json.tmp").write_text("{")
attempt("stale manifest.tmp present", lambda: Engine(root, write=False))
