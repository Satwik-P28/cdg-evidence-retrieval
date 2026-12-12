"""P5: generation `created_ns` and `label` are outside the generation digest.

Usage: python3 probe_p5_uncommitted_generation_fields.py <repo-root>
"""
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

root = pathlib.Path(tempfile.mkdtemp(prefix="p5-")) / "engine"
e = Engine(root, write=True)
e.add_revision("doc", "r1", b"alpha beta alpha")
e.commit_generation(label="original")
before = (e._generations[1]["created_ns"], e._generations[1]["label"],
          e._generations[1]["digest"])
print("generation 1 before: created_ns=%d label=%r digest=%s" % before)
rid = e.count_phrase("alpha", Scope.active(), receipt=True).receipt_id
e.close()

path = root / "manifest.json"
manifest = json.loads(path.read_text())
manifest["generations"][1]["created_ns"] = 1
manifest["generations"][1]["label"] = "rewritten"
path.write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False) + "\n")

r = Engine(root, write=False)
after = (r._generations[1]["created_ns"], r._generations[1]["label"],
         r._generations[1]["digest"])
print("generation 1 after : created_ns=%d label=%r digest=%s" % after)
print("open raised nothing; digest unchanged:", before[2] == after[2])
print("GenerationView.created_ns reports the edited value:",
      r.open_generation(1).created_ns == 1)
print("a receipt issued before the edit still verifies:",
      r.verify_receipt(rid)["verified"])
r.close()
