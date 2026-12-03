#!/usr/bin/env python3
"""Independent append-only selector checkpoint audit; never execute candidates."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
from verify_selector_ledger import verify, TABLES

def sealed(directory):
    directory=Path(directory)
    actual={}
    for name in ("history.sqlite","history-summary.json"):
        actual[name]=hashlib.sha256((directory/name).read_bytes()).hexdigest()
    expected={}
    for line in (directory/"ledger.sha256").read_text().splitlines():
        digest,filename=line.split(maxsplit=1)
        filename=filename.lstrip("*")
        if filename not in ("run-output/history.sqlite","run-output/history-summary.json") or Path(filename).name in expected:
            raise ValueError("unexpected manifest member")
        expected[Path(filename).name]=digest
    if actual!=expected:
        raise ValueError("checkpoint hash mismatch")
    return verify(directory/"history.sqlite",directory/"history-summary.json")

def parent_identity(previous,run_id):
    directory=Path(previous)
    if not isinstance(run_id,str) or not run_id.isascii() or not run_id.isdecimal():
        raise ValueError("invalid parent run identifier")
    return {"run_id":run_id,"sha256":{name:hashlib.sha256((directory/name).read_bytes()).hexdigest()
            for name in ("history.sqlite","history-summary.json","ledger.sha256")}}

def check_parent(previous,metadata,parent_run,current_run,new_run):
    if parent_run==current_run or new_run.split("/")[0]!=current_run:
        raise ValueError("wrong producer run identity")
    if metadata.get("parent_checkpoint")!=parent_identity(previous,parent_run):
        raise ValueError("child does not bind exact named parent bytes")

def audit(previous,current,parent_run=None,current_run=None):
    old,new=sealed(previous),sealed(current)
    if new["runs"]!=old["runs"]+1 or new["evaluation_attempts"]<=old["evaluation_attempts"]:
        raise ValueError("checkpoint did not extend by exactly one run")
    uri=(Path(current)/"history.sqlite").resolve().as_uri()+"?mode=ro"
    with sqlite3.connect(uri,uri=True) as db:
        db.execute("ATTACH DATABASE ? AS prior",((Path(previous)/"history.sqlite").resolve().as_uri()+"?mode=ro",))
        for table in TABLES:
            if db.execute("SELECT 1 FROM (SELECT * FROM prior."+table+" EXCEPT SELECT * FROM main."+table+") LIMIT 1").fetchone():
                raise ValueError("historical row lost or changed: "+table)
        added=db.execute("SELECT id,metadata FROM main.runs WHERE id NOT IN (SELECT id FROM prior.runs)").fetchall()
        if len(added)!=1:
            raise ValueError("expected exactly one new run identity")
        run,meta=added[0]
        metadata=json.loads(meta)
        attempts=metadata["ledger_rows"]
        if parent_run is not None or current_run is not None:
            if parent_run is None or current_run is None:
                raise ValueError("both production run identifiers required")
            check_parent(previous,metadata,parent_run,current_run,run)
        if new["evaluation_attempts"]-old["evaluation_attempts"]!=attempts:
            raise ValueError("new attempt count inconsistent")
    return {"ok":True,"prior":old,"current":new,"new_run":run,"new_attempts":attempts}

def self_test():
    with tempfile.TemporaryDirectory() as tmp:
        roots=[Path(tmp)/n for n in ("a","b")]
        for i,root in enumerate(roots,1):
            root.mkdir()
            with sqlite3.connect(root/"history.sqlite") as db:
                db.executescript("""
                CREATE TABLE runs(id TEXT PRIMARY KEY, metadata TEXT);
                CREATE TABLE candidates(hash TEXT PRIMARY KEY, tree TEXT);
                CREATE TABLE observations(run_id TEXT REFERENCES runs(id), hash TEXT REFERENCES candidates(hash), data TEXT);
                CREATE TABLE evaluation_attempts(run_id TEXT REFERENCES runs(id), sequence INTEGER, hash TEXT REFERENCES candidates(hash), data TEXT, PRIMARY KEY(run_id,sequence));
                INSERT INTO candidates VALUES ('c','tree');
                """)
                for j in range(i):
                    db.execute("INSERT INTO runs VALUES (?,?)",(str(j),'{"ledger_rows":1}'))
                    db.execute("INSERT INTO observations VALUES (?, 'c', 'data')",(str(j),))
                    db.execute("INSERT INTO evaluation_attempts VALUES (?,1,'c','data')",(str(j),))
            (root/"history-summary.json").write_text(json.dumps({"runs":i,"candidates":1,"observations":i,"evaluation_attempts":i}))
            def reseal(root):
                (root/"ledger.sha256").write_text("".join(hashlib.sha256((root/n).read_bytes()).hexdigest()+"  run-output/"+n+"\n" for n in ("history.sqlite","history-summary.json")))
            reseal(root)
        assert audit(*roots)["new_attempts"]==1
        identity=parent_identity(roots[0],"100")
        check_parent(roots[0],{"parent_checkpoint":identity},"100","101","101/1")
        wrong=json.loads(json.dumps(identity))
        wrong["sha256"]["history.sqlite"]="0"*64
        for metadata,previous_run,current_run,new_run in (
            ({}, "100","101","101/1"),
            ({"parent_checkpoint":wrong},"100","101","101/1"),
            ({"parent_checkpoint":identity},"99","101","101/1"),
            ({"parent_checkpoint":identity},"100","100","100/1"),
            ({"parent_checkpoint":identity},"100","101","102/1")):
            try: check_parent(roots[0],metadata,previous_run,current_run,new_run)
            except ValueError: pass
            else: raise AssertionError("invalid parent binding accepted")
        with sqlite3.connect(roots[1]/"history.sqlite") as db:
            db.execute("UPDATE candidates SET tree='changed'")
        reseal(roots[1])
        try: audit(*roots)
        except ValueError: pass
        else: raise AssertionError("resealed historical corruption accepted")
        try: audit(roots[0],roots[0])
        except ValueError: pass
        else: raise AssertionError("rollback accepted")
        (roots[1]/"history-summary.json").write_text("{}")
        try: sealed(roots[1])
        except ValueError: pass
        else: raise AssertionError("unsealed sidecar accepted")
    print("independent lineage controls passed")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true")
    p.add_argument("previous",type=Path,nargs="?")
    p.add_argument("current",type=Path,nargs="?")
    p.add_argument("--parent-run")
    p.add_argument("--current-run")
    a=p.parse_args()
    if a.self_test: self_test()
    else:
        if not a.previous or not a.current: p.error("both checkpoints required")
        if not a.parent_run or not a.current_run: p.error("production audit requires exact parent and current run IDs")
        print(json.dumps(audit(a.previous,a.current,a.parent_run,a.current_run),sort_keys=True))
