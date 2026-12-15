"""Independent six-event active snapshot regression; development only."""
import sys, sqlite3, tempfile, json, hashlib, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"round-120"))
import active_rank as ar
E=[("a","red blue red"),("b","red blue red"),("c","green green"),("a","green blue"),("c","red blue"),("b","green green")]
Q=[(("red",),"AND",'"red"'),(("red blue",),"AND",'"red blue"'),(("red","blue"),"AND",'"red" AND "blue"'),(("red","green"),"OR",'"red" OR "green"')]
def oracle(c,expr,history=False):
    active={a:g for g,(a,t) in enumerate(E[:c],1)}
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE f USING fts5(body)")
        db.executemany("INSERT INTO f(rowid,body) VALUES(?,?)",[(g,t) for g,(a,t) in enumerate(E[:c],1) if history or g==active[a]])
        return [(g,s) for g,s in db.execute("SELECT rowid,bm25(f) FROM f WHERE f MATCH ? ORDER BY 2,1",(expr,)) if g in active.values()]
def run(ext):
    checks=bad=order_bad=0
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        db=ar.setup(Path(tmp)/"fixture.sqlite",ext)
        for a,t in E: ar.append_atomic(db,a,t.encode())
        assert ar.audit(db)==6
        lengths,_=ar.load_ledger(db,6)
        for c in (3,4,5,6):
            for p,op,expr in Q:
                expected=oracle(c,expr)
                naive=oracle(c,expr,True)
                ids=lambda x:[g for g,s in x]
                mismatch=lambda x,y: ids(x)!=ids(y) or any(abs(s-t)>1e-11 for (_,s),(_,t) in zip(x,y))
                bad+=mismatch(naive,expected)
                order_bad+=ids(naive)!=ids(expected)
                for method in ("scan","prepared","interval"):
                    got=ar.rank(db,p,op,c,lengths,method,ar.prepare(db,c,lengths))[0]
                    assert all(math.isfinite(s) for _,s in got+expected)
                    assert not mismatch(got,expected),(c,expr,method,got,expected)
                    checks+=1
                rows.append(dict(cutoff=c,query=expr,expected=expected,naive=naive))
        db.close()
    assert bad==12 and order_bad==2
    assert [g for g,s in oracle(3,'"red"')]==[1,2]
    print(json.dumps(dict(checks=checks,naive_mismatches=bad,naive_order_mismatches=order_bad,dataset_sha256=hashlib.sha256(json.dumps(E,separators=(",",":")).encode()).hexdigest(),rows=rows),allow_nan=False))
if __name__=="__main__": run(Path(sys.argv[1]).resolve())
