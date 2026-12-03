#!/usr/bin/env python3
"""Verify a committed selector ledger against its sidecar without running candidates."""
import argparse
import json
from pathlib import Path
import sqlite3
import tempfile

TABLES = ("runs", "candidates", "observations", "evaluation_attempts")

def verify(database, summary):
    expected = json.loads(summary.read_text())
    if set(expected) != set(TABLES) or any(type(v) is not int or v < 0 for v in expected.values()):
        raise ValueError("invalid ledger summary schema")
    with sqlite3.connect(database.resolve().as_uri()+"?mode=ro", uri=True) as db:
        actual = {k: db.execute("SELECT COUNT(*) FROM "+k).fetchone()[0] for k in TABLES}
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("ledger integrity failure")
        if db.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("ledger referential integrity failure")
        if actual != expected:
            raise ValueError(f"committed counts differ: {actual} != {expected}")
        if actual["runs"] < 1 or actual["evaluation_attempts"] < 1:
            raise ValueError("empty checkpoint")
        for run, meta in db.execute("SELECT id, metadata FROM runs"):
            n = db.execute("SELECT COUNT(*) FROM evaluation_attempts WHERE run_id=?", (run,)).fetchone()[0]
            if n != json.loads(meta)["ledger_rows"] or n < 1:
                raise ValueError(f"attempt accounting mismatch: {run}")
    return actual

def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        dbpath=Path(tmp)/"history.sqlite"
        report=Path(tmp)/"history-summary.json"
        with sqlite3.connect(dbpath) as db:
            db.executescript("""
            CREATE TABLE runs (id TEXT PRIMARY KEY, metadata TEXT);
            CREATE TABLE candidates (hash TEXT PRIMARY KEY);
            CREATE TABLE observations (run_id TEXT REFERENCES runs(id), hash TEXT REFERENCES candidates(hash));
            CREATE TABLE evaluation_attempts (run_id TEXT REFERENCES runs(id), sequence INTEGER, hash TEXT REFERENCES candidates(hash), PRIMARY KEY(run_id,sequence));
            INSERT INTO runs VALUES ('r1','{"ledger_rows":1}');
            INSERT INTO candidates VALUES ('c1');
            INSERT INTO observations VALUES ('r1','c1');
            INSERT INTO evaluation_attempts VALUES ('r1',1,'c1');
            """)
        report.write_text(json.dumps(dict.fromkeys(TABLES,1)))
        assert verify(dbpath,report)==dict.fromkeys(TABLES,1)
        # Simulate interruption after an uncommitted write: rollback retains prior state.
        try:
            with sqlite3.connect(dbpath) as db:
                db.execute("INSERT INTO runs VALUES ('r2','{\"ledger_rows\":1}')")
                raise RuntimeError("injected interruption")
        except RuntimeError: pass
        assert verify(dbpath,report)==dict.fromkeys(TABLES,1)
        report.write_text(json.dumps({**dict.fromkeys(TABLES,1),"runs":2}))
        try: verify(dbpath,report)
        except ValueError: pass
        else: raise AssertionError("stale report accepted")
        report.write_text(json.dumps(dict.fromkeys(TABLES,1)))
        with sqlite3.connect(dbpath) as db:
            db.execute("UPDATE runs SET metadata=?",(json.dumps({"ledger_rows":2}),))
        try: verify(dbpath,report)
        except ValueError: pass
        else: raise AssertionError("invalid attempt accounting accepted")
    print("rollback, stale-sidecar and accounting controls passed")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("database",type=Path,nargs="?")
    p.add_argument("summary",type=Path,nargs="?")
    p.add_argument("--self-test",action="store_true")
    a=p.parse_args()
    if a.self_test:
        self_test()
    else:
        if not a.database or not a.summary: p.error("database and summary required")
        print(json.dumps(verify(a.database,a.summary),sort_keys=True))
if __name__=="__main__": main()
