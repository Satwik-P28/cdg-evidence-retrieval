"""P7: writer-lock behaviour and the load-before-lock window (V3 risk).

Usage: python3 probe_p7_writer_lock.py <repo-root>
"""
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, sys.argv[1])

from cdg import Engine, Scope

REPO = sys.argv[1]
root = pathlib.Path(tempfile.mkdtemp(prefix="p7-")) / "engine"
a = Engine(root, write=True)
a.add_revision("doc", "r1", b"alpha beta")
a.commit_generation()

try:
    b = Engine(root, write=True)
    print("second writer in-process: ADMITTED")
    b.close()
except Exception as exc:
    print("second writer in-process: RAISED %s: %s" % (type(exc).__name__, exc))

script = (
    "import sys;sys.path.insert(0,sys.argv[1]);"
    "from cdg import Engine;"
    "e=Engine(sys.argv[2],write=True);print('ADMITTED');e.close()"
)
out = subprocess.run([sys.executable, "-c", script, REPO, str(root)],
                     capture_output=True, text=True)
print("second writer cross-process: rc=%d out=%r last-err=%r"
      % (out.returncode, out.stdout.strip(), out.stderr.strip().splitlines()[-1:]))

print("manifest still names r1:", "r1" in (root / "manifest.json").read_text())
print("lock file present:", (root / "LOCK").exists())
print("first writer still works:",
      a.count_phrase("alpha", Scope.active()).total_count)
a.close()

w = Engine(root, write=True)
w.add_revision("doc", "r2", b"gamma")
r = Engine(root, write=False)
print("reader sees the pending revision:", ("doc", "r2") in r._records)
r.close()
w.commit_generation()
w.close()
