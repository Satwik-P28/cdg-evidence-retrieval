"""P2a: build an archive with the PRE-REPAIR release that contains a
historical-generation receipt written by that release.

Usage: python3 probe_p2a_make_legacy_archive.py <pre-repair-repo-root> <engine-root>
"""
import sys

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

root = sys.argv[2]
e = Engine(root, write=True)
e.add_revision("doc", "r1", b"alpha beta alpha")
e.commit_generation()
e.add_revision("doc", "r2", b"zulu yak alpha")
e.commit_generation()
res = e.count_phrase("alpha", Scope.active(1), receipt=True)
print("ROOT", root)
print("RECEIPT", res.receipt_id)
e.close()
