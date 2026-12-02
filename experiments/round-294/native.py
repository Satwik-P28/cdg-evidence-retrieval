"""R294: build and load the campaign's native components.

Two shared objects:

* ``cdgaux.so`` -- FTS5 auxiliary functions (``sqlite3_cdgaux_init``).
* ``posops.so`` -- compiled intersection kernels for the positional baseline.

Builds are deterministic (``-O2 -fPIC -shared``), the source hash is recorded,
and a missing compiler is reported as an installation failure rather than
silently falling back to a different control.
"""
from __future__ import annotations

import ctypes
import hashlib
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILD = HERE / "_build"

SOURCES = {"cdgaux": HERE / "fts5_aux.c", "posops": HERE / "posops.c"}
# sqlite3ext.h / sqlite3.h are vendored from the SQLite 3.45.1 amalgamation
# (public domain) so the extension build does not depend on a system -dev package.
INCLUDE = HERE / "include"


def build(name: str, cc: str = "gcc") -> dict:
    src = SOURCES[name]
    BUILD.mkdir(parents=True, exist_ok=True)
    out = BUILD / f"{name}.so"
    cmd = [cc, "-O2", "-fPIC", "-shared", "-I", str(INCLUDE),
           "-o", str(out), str(src)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    rec = {"name": name, "source": str(src.relative_to(HERE.parents[1])),
           "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
           "include": str(INCLUDE.relative_to(HERE.parents[1])),
           "include_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(INCLUDE.glob("*.h"))},
           "cc": cc, "cmd": cmd, "returncode": proc.returncode,
           "stderr": proc.stderr[-2000:], "ok": proc.returncode == 0 and out.exists()}
    if rec["ok"]:
        rec["so"] = str(out)
        rec["so_sha256"] = hashlib.sha256(out.read_bytes()).hexdigest()
        rec["so_bytes"] = out.stat().st_size
    return rec


def load_fts5(db, so: Path) -> None:
    db.enable_load_extension(True)
    try:
        db.load_extension(str(so))
    finally:
        db.enable_load_extension(False)


class PosOps:
    """ctypes wrapper for the compiled intersection kernels."""

    def __init__(self, so: Path):
        self.lib = ctypes.CDLL(str(so))
        ptr = ctypes.POINTER(ctypes.c_int32)
        for fn in ("cdg_count_gallop", "cdg_count_two_pointer", "cdg_count_adaptive"):
            f = getattr(self.lib, fn)
            f.restype = ctypes.c_int
            f.argtypes = [ctypes.POINTER(ptr), ctypes.POINTER(ctypes.c_int), ctypes.c_int]
        self.lib.cdg_count_naive.restype = ctypes.c_longlong
        self.lib.cdg_count_naive.argtypes = [ctypes.POINTER(ptr),
                                             ctypes.POINTER(ctypes.c_int), ctypes.c_int]

    def count(self, lists, strategy: str = "adaptive") -> int:
        k = len(lists)
        arrays = [(ctypes.c_int32 * max(1, len(l))) (*l) if l else (ctypes.c_int32 * 1)()
                  for l in lists]
        lens = (ctypes.c_int * k)(*[len(l) for l in lists])
        ptrs = (ctypes.POINTER(ctypes.c_int32) * k)(
            *[ctypes.cast(a, ctypes.POINTER(ctypes.c_int32)) for a in arrays])
        if strategy == "naive":
            return int(self.lib.cdg_count_naive(ptrs, lens, k))
        fn = {"gallop": self.lib.cdg_count_gallop,
              "two_pointer": self.lib.cdg_count_two_pointer,
              "adaptive": self.lib.cdg_count_adaptive}[strategy]
        return int(fn(ptrs, lens, k))
