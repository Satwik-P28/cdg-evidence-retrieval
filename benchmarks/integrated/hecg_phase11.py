"""Contentless FTS5 comparison with exact score and rank parity."""
import json, pathlib, sqlite3, tempfile, time, statistics
import hecg_phase1 as p
import hecg_phase8 as s8
from hecg_phase10 import questions

def require(ok,msg):
    if not ok:raise ValueError(msg)

def build(docs,root,contentless):
    tag="contentless" if contentless else "full"
    path=root/(tag+".sqlite");db=sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=DELETE")
    ids=sorted(docs);start=time.perf_counter()
    if contentless:
        db.execute("CREATE VIRTUAL TABLE ft USING fts5(metadata,body,content='',columnsize=1,detail=full)")
        db.executemany("INSERT INTO ft(rowid,metadata,body) VALUES(?,?,?)",[(i+1,*docs[k]) for i,k in enumerate(ids)])
        m=root/"ids.json";m.write_bytes(p.encoded(ids))
    else:
        db.execute("CREATE VIRTUAL TABLE ft USING fts5(id UNINDEXED,metadata,body,columnsize=1,detail=full)")
        db.executemany("INSERT INTO ft(rowid,id,metadata,body) VALUES(?,?,?,?)",[(i+1,k,*docs[k]) for i,k in enumerate(ids)])
    db.commit();db.close()
    elapsed=time.perf_counter()-start
    mapped=json.loads(m.read_bytes()) if contentless else None
    if contentless:require(mapped==ids and len(set(mapped))==len(ids),"mapping mismatch")
    require(not any((root/(path.name+s)).exists() for s in ("-wal","-shm","-journal")),"unexpected sidecar")
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    return db,mapped,dict(index_bytes=path.stat().st_size,map_bytes=m.stat().st_size if contentless else 0,build_seconds=elapsed)

def query(db,ids,q,k):
    terms=sorted(set(p.tokens(q)))
    if not terms:return []
    expr=" OR ".join('"'+t.replace('"','""')+'"' for t in terms)
    if ids is None:
        return db.execute("SELECT id,bm25(ft) FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),id LIMIT ?",(expr,k)).fetchall()
    result=db.execute("SELECT rowid,bm25(ft) FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),rowid LIMIT ?",(expr,k)).fetchall()
    return [(ids[i-1],score) for i,score in result]

def compare(docs,qs,root):
    full,_,a=build(docs,root,False)
    small,ids,b=build(docs,root,True)
    checks=0;times={"full":[],"contentless":[]};rows=[]
    for i,q in enumerate(qs):
        for k in (10,64):
            for rep in range(3):
                outputs={}
                for mode in (("full","contentless") if (i+rep)%2==0 else ("contentless","full")):
                    start=time.perf_counter_ns()
                    outputs[mode]=query(full,None,q,k) if mode=="full" else query(small,ids,q,k)
                    elapsed=time.perf_counter_ns()-start
                    times[mode].append(elapsed)
                    rows.append(dict(query=i,k=k,rep=rep,arm=mode,ns=elapsed,returned=len(outputs[mode])))
                require(outputs["full"]==outputs["contentless"],f"rank or score mismatch: query {i}, k={k}")
                checks+=1
    full.close();small.close()
    for mode,m in (("full",a),("contentless",b)):
        m["total_index_bytes"]=m["index_bytes"]+m["map_bytes"]
        m["median_query_ns"]=statistics.median(times[mode])
    return dict(checks=checks,full=a,contentless=b,rows=rows)

def main():
    with tempfile.TemporaryDirectory() as t:
        fixture={"a":("v1","same same café"),"b":("v1","same same café"),"c":("v2","different α"),"d":("","")}
        smoke=compare(fixture,["same same","café","α","unseen",""],pathlib.Path(t))
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as t:
        root=pathlib.Path(t);paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"source lock")
        source=s8.load(paths[s8.FILES[0]])
        docs={k:(" ".join(str(r[x]) for x in ("document","category","version_raw")),raw.decode("utf8")) for k,(r,raw) in source.items()}
        result=compare(docs,questions(paths[s8.FILES[1]]),root)
    result.update(scope="development only; warm in-process FTS5 timing; exact rank and score parity; no QA quality or device I/O",lock=lock,smoke_checks=smoke["checks"],documents=len(docs),sqlite_version=sqlite3.sqlite_version)
    result["historical_store_plus_index"]={name:{arm:size+result[arm]["total_index_bytes"] for arm in ("full","contentless")} for name,size in (("independent",17448150),("global",14847295),("reference",16560807))}
    out=pathlib.Path("evidence/hecg11/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))
if __name__=="__main__":main()
