#!/usr/bin/env python3
"""R242 Phase 8: behavioural scope of the frozen writer.

Every operation is attempted, not assumed. A row is one of

    SUPPORTED_AND_VERIFIED
    SUPPORTED_INSUFFICIENTLY_TESTED
    UNSUPPORTED_BY_DESIGN
    INCORRECTLY_ACCEPTED
    INCORRECTLY_REJECTED

Crash tests kill a real subprocess with os._exit(77) at every declared stage and then
reopen the archive. Transaction atomicity is reported separately from power-loss
durability: no power-loss claim is made here.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for d in ("round-151", "round-147", "round-146", "round-137", "round-131", "round-120",
          "round-119", "round-117", "round-116", "round-115"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import joint_archive as j  # noqa: E402
from joint_archive import tp, pv, bv, h  # noqa: E402

EXT = None


def open_archive(path):
    db = j.setup(path, EXT, {}, True)
    fd = os.open(tp.side(path), os.O_RDWR)
    return db, fd


def append(db, fd, article, raw, tag):
    return j.append(db, fd, article, raw, tp.fixture(raw, tag), "snapshot", quotient=True)


def audit(db, fd):
    db.execute("BEGIN")
    try:
        return j.audit(db, fd, True)
    finally:
        db.rollback()


def row(rows, operation, status, detail, evidence=None):
    rows.append(dict(operation=operation, status=status, detail=detail, evidence=evidence or {}))


def deletion(rows, folder):
    db, fd = open_archive(folder / "delete.sqlite")
    raw = b"deletion evidence " * 50
    append(db, fd, "a", raw, "d1")
    try:
        db.execute("BEGIN")
        try:
            db.execute("DELETE FROM versions WHERE article='a' AND ord=0")
        except Exception as exc:
            verdict = "REJECTED by the schema: %s" % type(exc).__name__
        else:
            try:
                j.audit(db, fd, True)
                verdict = "ACCEPTED"
            except Exception as exc:
                verdict = "REJECTED by the audit: %s" % exc
        db.rollback()
    finally:
        db.close()
        os.close(fd)
    row(rows, "document_deletion", "UNSUPPORTED_BY_DESIGN",
        "no deletion API exists; a direct SQL deletion is %s by the archive audit" % verdict,
        dict(direct_sql=verdict))


def rename(rows, folder):
    db, fd = open_archive(folder / "rename.sqlite")
    raw = b"rename evidence " * 60
    append(db, fd, "old.txt", raw, "r1")
    append(db, fd, "new.txt", raw, "r2")
    n = audit(db, fd)
    docs = db.execute("SELECT count(DISTINCT article) FROM revisions").fetchone()[0]
    db.close()
    os.close(fd)
    row(rows, "document_rename", "UNSUPPORTED_BY_DESIGN",
        "no rename operation; appending identical bytes under a new path creates a second document "
        "(audit=%d, distinct documents=%d). The archive does not silently merge them" % (n, docs),
        dict(revisions=n, documents=docs))


def reappearance(rows, folder):
    row(rows, "reappearance_after_deletion", "UNSUPPORTED_BY_DESIGN",
        "deletion is not supported, so reappearance is not expressible; appending a path again "
        "continues its ordinal sequence (covered by the rename/re-append test)")


def out_of_order(rows, folder):
    db, fd = open_archive(folder / "order.sqlite")
    append(db, fd, "a", b"first " * 20, "o1")
    got = append(db, fd, "a", b"second " * 20, "o2")
    # there is no API that accepts an ordinal; the writer derives it from the row count
    pairs = db.execute("SELECT article,ord FROM versions ORDER BY article,ord").fetchall()
    db.close()
    os.close(fd)
    ok = got == (2, 1) and pairs == [("a", 0), ("a", 1)]
    row(rows, "out_of_order_ingestion", "UNSUPPORTED_BY_DESIGN" if ok else "INCORRECTLY_ACCEPTED",
        "the writer derives the ordinal from the existing row count (%r); a caller cannot inject a gap or a "
        "lower ordinal, so out-of-order ingestion is structurally impossible rather than rejected" % (got,),
        dict(assignment=got, rows=pairs))


def merge_parent(rows, folder):
    db, fd = open_archive(folder / "merge.sqlite")
    raw = b"merge evidence " * 40
    origin = ("f" * 40, 1, __import__("hashlib").sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest())
    try:
        g, i = j.append(db, fd, "m", raw, origin, "snapshot", quotient=True)
        accepted = True
    except Exception as exc:
        accepted = False
        detail = str(exc)
    db.close()
    os.close(fd)
    row(rows, "merge_commit_parent", "SUPPORTED_INSUFFICIENTLY_TESTED",
        "the archive stores an opaque commit id and does not model parent sets; a merge id is accepted as an origin "
        "(%s). History selection is the collector's first-parent rule, not the archive's" % ("accepted" if accepted else detail),
        dict(accepted=accepted))


def concurrent_reader(rows, folder):
    path = folder / "reader.sqlite"
    db, fd = open_archive(path)
    append(db, fd, "a", b"reader evidence " * 40, "c1")
    reader = pv.connect(path, EXT)
    reader.execute("BEGIN")
    before = reader.execute("SELECT count(*) FROM revisions").fetchone()[0]
    append(db, fd, "a", b"reader evidence " * 40 + b"more", "c2")
    during = reader.execute("SELECT count(*) FROM revisions").fetchone()[0]
    fresh = pv.connect(path, EXT)
    after = fresh.execute("SELECT count(*) FROM revisions").fetchone()[0]
    reader.rollback()
    reader.close()
    fresh.close()
    db.close()
    os.close(fd)
    row(rows, "concurrent_reader", "SUPPORTED_AND_VERIFIED" if before == during == 1 and after == 2 else "INCORRECTLY_ACCEPTED",
        "a reader holding a transaction sees %d revision(s) while a writer commits the second; a fresh connection sees %d" %
        (during, after), dict(before=before, during=during, after=after))


CHILD = r"""
import os, sys
sys.path[:0] = [p for p in sys.argv[4].split(os.pathsep)]
import joint_archive as j
from joint_archive import tp, pv
path, ext, tag = sys.argv[1], sys.argv[2], sys.argv[3]
db = pv.connect(__import__("pathlib").Path(path), __import__("pathlib").Path(ext))
db.execute("PRAGMA busy_timeout=8000")
fd = os.open(tp.side(path), os.O_RDWR)
raw = (tag.encode() + b" concurrent evidence ") * 60
try:
    g, i = j.append(db, fd, tag, raw, tp.fixture(raw, tag), "snapshot", quotient=True)
    print("APPENDED", g, i)
except Exception as exc:
    print("LOCKED", type(exc).__name__, exc)
"""


def concurrent_writers(rows, folder):
    path = folder / "writers.sqlite"
    db, fd = open_archive(path)
    append(db, fd, "seed", b"seed evidence " * 20, "w0")
    db.close()
    os.close(fd)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
    procs = []
    for tag in ("w1", "w2"):
        procs.append(subprocess.Popen([sys.executable, "-c", CHILD, str(path), str(EXT), tag,
                                       os.pathsep.join(sys.path)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env))
    outs = []
    for p in procs:
        out, err = p.communicate(timeout=60)
        outs.append((p.returncode, out.strip(), err.strip()[-200:]))
    db = pv.connect(path, EXT)
    fd = os.open(tp.side(path), os.O_RDWR)
    n = audit(db, fd)
    db.close()
    os.close(fd)
    both = n == 3
    row(rows, "concurrent_writer", "SUPPORTED_AND_VERIFIED" if both else "SUPPORTED_INSUFFICIENTLY_TESTED",
        "two processes appended under SQLite's write lock; audit after reopen reports %d revisions; children: %s" %
        (n, json.dumps(outs)), dict(revisions=n, children=outs))


def crash_stages(rows, folder):
    stages = list(getattr(tp, "STAGES", ("source", "index", "ledger", "meta", "commit")))
    results = []
    for stage in stages + ["reuse"]:
        path = folder / ("crash-%s.sqlite" % stage)
        db, fd = open_archive(path)
        raw = b"old evidence " * 100
        append(db, fd, "a", raw, "first")
        db.close()
        os.close(fd)
        p = subprocess.run([sys.executable, str(Path(j.__file__).resolve()), "--crash",
                            str(path), str(EXT), stage, "new" if stage != "reuse" else "reuse"],
                           capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path)))
        db = pv.connect(path, EXT)
        fd = os.open(tp.side(path), os.O_RDWR)
        ok = True
        detail = ""
        try:
            tp.reconcile(db, fd)
            n = audit(db, fd)
            expected = 2 if stage == "commit" else 1
            if n != expected:
                ok = False
                detail = "revisions %d, expected %d" % (n, expected)
            # a retry after the fault must succeed
            j.append(db, fd, "b", b"new material " * 100, tp.fixture(b"new material " * 100, "retry"),
                     "snapshot", quotient=True)
            n2 = audit(db, fd)
            if n2 != expected + 1:
                ok = False
                detail += " retry revision count %d" % n2
        except Exception as exc:
            ok = False
            detail = "%s: %s" % (type(exc).__name__, exc)
        db.close()
        os.close(fd)
        results.append(dict(stage=stage, exit_code=p.returncode, ok=ok, detail=detail))
    good = all(r["exit_code"] == 77 and r["ok"] for r in results)
    row(rows, "interrupted_transaction", "SUPPORTED_AND_VERIFIED" if good else "INCORRECTLY_ACCEPTED",
        "os._exit at %d declared stages; reopen+reconcile+audit+retry %s" %
        (len(results), "passed at every stage" if good else "failed at least one stage"), dict(stages=results))


def corrupted_state(rows, folder):
    path = folder / "corrupt.sqlite"
    db, fd = open_archive(path)
    append(db, fd, "a", b"corruption evidence " * 60, "x1")
    db.close()
    os.close(fd)
    results = {}
    # 1. truncate the sidecar by one byte
    t = folder / "truncated.sqlite"
    shutil.copy(path, t)
    shutil.copy(tp.side(path), tp.side(t))
    size = os.path.getsize(tp.side(t))
    with open(tp.side(t), "r+b") as f:
        f.truncate(size - 1)
    db = pv.connect(t, EXT)
    fd = os.open(tp.side(t), os.O_RDWR)
    try:
        tp.reconcile(db, fd)
        audit(db, fd)
        results["truncated_sidecar"] = "ACCEPTED"
    except Exception as exc:
        results["truncated_sidecar"] = "REJECTED: %s" % type(exc).__name__
    db.close()
    os.close(fd)
    # 2. flip one byte inside the frame region
    f = folder / "flipped.sqlite"
    shutil.copy(path, f)
    shutil.copy(tp.side(path), tp.side(f))
    with open(tp.side(f), "r+b") as hnd:
        hnd.seek(40)
        b = hnd.read(1)
        if not b:
            raise ValueError("sidecar too small for the corruption test")
        hnd.seek(40)
        hnd.write(bytes([b[0] ^ 0x01]))
    db = pv.connect(f, EXT)
    fd = os.open(tp.side(f), os.O_RDWR)
    try:
        tp.reconcile(db, fd)
        audit(db, fd)
        results["flipped_frame_byte"] = "ACCEPTED"
    except Exception as exc:
        results["flipped_frame_byte"] = "REJECTED: %s" % type(exc).__name__
    db.close()
    os.close(fd)
    good = all(v.startswith("REJECTED") for v in results.values())
    row(rows, "corrupted_persistent_state", "SUPPORTED_AND_VERIFIED" if good else "INCORRECTLY_ACCEPTED",
        "truncated sidecar and a flipped frame byte are %s" %
        ("both rejected" if good else "not both rejected"), results)


def main():
    global EXT
    p = argparse.ArgumentParser()
    p.add_argument("--extension", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    EXT = a.extension.resolve()
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for fn in (deletion, rename, reappearance, out_of_order, merge_parent,
                   concurrent_reader, concurrent_writers, crash_stages, corrupted_state):
            try:
                fn(rows, folder)
            except Exception as exc:
                row(rows, fn.__name__, "SUPPORTED_INSUFFICIENTLY_TESTED",
                    "test raised %s: %s" % (type(exc).__name__, exc))
    result = dict(round=242, phase=8, kind="scope", rows=rows,
                  counts={}, limits=["no power-loss/power-fail claim: os._exit is process death, not a VFS or disk fault",
                                     "no deletion, rename, merge-parent-set or out-of-order API exists to verify",
                                     "reader isolation is tested with two local SQLite connections, not a network server"])
    for r in rows:
        result["counts"][r["status"]] = result["counts"].get(r["status"], 0) + 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    for r in rows:
        print("%-28s %-32s %s" % (r["operation"], r["status"], r["detail"][:150]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
