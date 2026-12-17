"""P8: document reference integrity.

(a) A pure edit of `documents[<id>].reference` is rejected at open.
(b) A reorder of the revision array that keeps the active map consistent, plus
    a matching reference edit, is accepted. Measure whether it changes any
    reported result on a compact shared store.

Usage: python3 probe_p8_document_reference.py <repo-root>
"""
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

# ---------------------------------------------------------------- part (a)
root = pathlib.Path(tempfile.mkdtemp(prefix="p8a-")) / "engine"
e = Engine(root, write=True)
e.add_revision("alpha", "a1", b"one two three")
e.add_revision("alpha", "a2", b"one two three four")
e.add_revision("alpha", "a3", b"one two three four five")
e.commit_generation()
e.close()
path = root / "manifest.json"
manifest = json.loads(path.read_text())
manifest["documents"]["alpha"]["reference"] = "a2"
path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False) + "\n")
try:
    Engine(root, write=False)
    print("(a) pure reference edit: ADMITTED")
except Exception as exc:
    print("(a) pure reference edit: RAISED %s: %s" % (type(exc).__name__, exc))

# ---------------------------------------------------------------- part (b)
root = pathlib.Path(tempfile.mkdtemp(prefix="p8b-")) / "engine"
e = Engine(root, write=True, shared_index=True, compact_shared=True,
           compact_threshold=0.0)
e.add_revision("alpha", "a1", b"one two three four five six seven eight")
e.commit_generation()
e.add_revision("alpha", "a2", b"one two three four five six seven eight nine")
e.add_revision("alpha", "a3", b"one two three nine six seven eight nine")
e.commit_generation()
for gen in (1, 2):
    for strategy in ("positional", "shared"):
        print("(b) gen", gen, strategy,
              e.count_phrase("three", Scope.active(gen), strategy=strategy).total_count)
before = [(m.revision_id, m.count, m.byte_spans)
          for m in e.find_matches("three", Scope.active(2))]
print("(b) spans before:", before)
e.close()

path = root / "manifest.json"
manifest = json.loads(path.read_text())
revs = manifest["documents"]["alpha"]["revisions"]
print("(b) stored order:", [r["revision_id"] for r in revs],
      "reference:", manifest["documents"]["alpha"]["reference"])
order = {"a2": 0, "a1": 1, "a3": 2}
manifest["documents"]["alpha"]["revisions"] = sorted(
    revs, key=lambda r: order[r["revision_id"]])
manifest["documents"]["alpha"]["reference"] = "a2"
path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False) + "\n")
r = Engine(root, write=False)
print("(b) reorder + reference edit: ADMITTED; reference now",
      r.reference_revision("alpha"))
for gen in (1, 2):
    for strategy in ("positional", "shared"):
        try:
            print("(b) after gen", gen, strategy,
                  r.count_phrase("three", Scope.active(gen),
                                 strategy=strategy).total_count)
        except Exception as exc:
            print("(b) after gen", gen, strategy, "RAISED %s: %s"
                  % (type(exc).__name__, exc))
try:
    after = [(m.revision_id, m.count, m.byte_spans)
             for m in r.find_matches("three", Scope.active(2))]
    print("(b) spans after :", after)
    print("(b) reported results unchanged:", before == after)
except Exception as exc:
    print("(b) find_matches RAISED %s: %s" % (type(exc).__name__, exc))
r.close()
