"""Offline bounded-chain checkpoint oracle and persisted archive comparison.

Prior art: Bhattacherjee et al., Principles of Dataset Versioning (VLDB 2015).
Restricted adjacent-predecessor path, not novel general version-graph optimizer.
"""
import argparse,hashlib,itertools,json,random,sqlite3,statistics,subprocess,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"round-114"))
from revision_bench import load,setup,recover,delta_encode,C,sha

def optimize(s,d,n,k,amp):
    """Minimum payload bytes over feasible contiguous checkpoint segments.
    Each segment starts with snapshot j, then adjacent deltas to i.
    For all prefix queries require sum raw lengths <= amp * target length.
    O(N*K) time and O(N) state, using forward extension.
    """
    N=len(n);best=[None]*(N+1);prev=[-1]*(N+1);best[0]=0
    for j in range(N):
        if best[j] is None:continue
        payload=s[j];decoded=n[j]
        for i in range(j,min(N,j+k+1)):
            if i>j:payload+=d[i];decoded+=n[i]
            if decoded>amp*n[i]:break
            v=best[j]+payload
            if best[i+1] is None or v<best[i+1]:
                best[i+1]=v;prev[i+1]=j
    result=[0]*N;i=N
    while i:
        j=prev[i]
        if j<0:raise AssertionError("no feasible partition")
        for z in range(j+1,i):result[z]=z-j
        i=j
    return result,best[N]

def greedy(s,d,n,k,amp):
    depth=0;decoded=0;out=[]
    for i,z in enumerate(n):
        if i and depth<k and decoded+z<=amp*z and d[i]<s[i]:
            depth+=1;decoded+=z
        else:depth=0;decoded=z
        out.append(depth)
    return out

def objective(p,s,d,n,k,amp):
    cost=decoded=depth=0
    for i,z in enumerate(p):
        if z==0:decoded=n[i];depth=0;cost+=s[i]
        else:
            if i==0 or z!=depth+1 or z>k:return None
            depth=z;decoded+=n[i];cost+=d[i]
        if decoded>amp*n[i]:return None
    return cost

def verify_optimizer():
    rng=random.Random(20261204);cases=0
    for N in range(1,10):
        for _ in range(80):
            s=[rng.randrange(1,200) for _ in range(N)];d=[0]+[rng.randrange(1,200) for _ in range(N-1)]
            n=[rng.randrange(1,200) for _ in range(N)];k=rng.randrange(1,5);amp=rng.randrange(1,6)
            possible=[]
            for flags in itertools.product((0,1),repeat=N-1):
                p=[0]
                for flag in flags:p.append(p[-1]+1 if flag else 0)
                v=objective(p,s,d,n,k,amp)
                if v is not None:possible.append(v)
            p,cost=optimize(s,d,n,k,amp)
            if objective(p,s,d,n,k,amp)!=min(possible) or cost!=min(possible):raise AssertionError("DP optimality")
            cases+=1
    return cases

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],timeout=60)
def rust_history(root):
    pin="c976903459e37407cfa6964530ea3469957b3549"
    if git(root,"rev-parse","HEAD").decode().strip()!=pin:raise ValueError("source pin")
    all_commits=git(root,"rev-list","--first-parent","--max-count=256","HEAD").decode().splitlines()
    if len(all_commits)<64:raise ValueError("history too shallow")
    commits=list(reversed(all_commits[::8]))
    trees=[]
    for c in commits:
        entries={}
        for item in git(root,"ls-tree","-r","-z",c,"src").split(bytes([0])):
            if not item:continue
            meta,name=item.split(b"\t",1);mode,kind,oid=meta.split()
            if kind==b"blob" and name.endswith(b".md") and mode==b"100644":entries[name.decode()]=oid.decode()
        trees.append(entries)
    common=set.intersection(*(set(t) for t in trees))
    paths=sorted(common,key=lambda p:hashlib.sha256(p.encode()).digest())[:80]
    manifest=hashlib.sha256();articles=[];total=0;records=[]
    for p in paths:
        versions=[];prior=None
        for c,tree in zip(commits,trees):
            oid=tree[p]
            if oid==prior:continue
            raw=git(root,"cat-file","blob",oid)
            if len(raw)>300000:raise ValueError("file cap")
            if hashlib.sha1(f"blob {len(raw)}".encode()+bytes([0])+raw).hexdigest()!=oid:raise ValueError("git blob")
            prior=oid;versions.append(raw);total+=len(raw)
            rec={"path":p,"commit":c,"blob":oid,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
            records.append(rec);manifest.update(json.dumps(rec,sort_keys=True).encode()+b"\n")
            if total>50000000:raise ValueError("corpus cap")
        if len(versions)>1:articles.append((p,versions))
    if not articles:raise ValueError("no changing paths")
    return articles,manifest.hexdigest(),{"source_commit":pin,"sampled_commits":commits,"selected_paths":len(paths),
        "common_paths":len(common),"acquired_bytes_including_unchanged_paths":total,"source_manifest":records,
        "limitations":["sampled first-parent snapshots, unchanged blobs collapsed; missing-path histories excluded"]}

def benchmark(articles,work):
    # Freeze caps before looking at outcomes. All arms store full SQLite metadata.
    specs={"snapshot":(0,1),"greedy4":(4,4),"optimal4":(4,4),"greedy8":(8,8),"optimal8":(8,8)}
    dbs={a:setup(work/(a+".sqlite")) for a in specs};reports={a:{"payload_bytes":0,"build_ns":0,"planning_ns":0} for a in specs}
    refs=[];encoding_ns=0;raw_bytes=0
    for title,vs in articles:
        if any(not x for x in vs):raise ValueError("empty revision")
        t=perf_counter_ns();snap=[C.compress(x) for x in vs];deltas=[b""]+[delta_encode(b,a) for a,b in zip(vs,vs[1:])]
        encoding_ns+=perf_counter_ns()-t
        s=list(map(len,snap));d=list(map(len,deltas));n=list(map(len,vs))
        raw_bytes+=sum(n)
        for arm,(k,amp) in specs.items():
            t=perf_counter_ns()
            if arm=="snapshot":p=[0]*len(vs)
            elif arm.startswith("greedy"):p=greedy(s,d,n,k,amp)
            else:p,_=optimize(s,d,n,k,amp)
            reports[arm]["planning_ns"]+=perf_counter_ns()-t
            cost=objective(p,s,d,n,k,amp)
            if cost is None:raise AssertionError("infeasible plan")
            reports[arm]["payload_bytes"]+=cost
            t=perf_counter_ns()
            with dbs[arm]:
                for i,z in enumerate(p):
                    dbs[arm].execute("INSERT INTO versions VALUES(?,?,?,?,?,?,?)",
                        (title,i,n[i],sha(vs[i]),int(z>0),z,deltas[i] if z else snap[i]))
            reports[arm]["build_ns"]+=perf_counter_ns()-t
        refs.extend((title,i,raw) for i,raw in enumerate(vs))
    for arm,db in dbs.items():
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)");db.execute("PRAGMA journal_mode=DELETE");db.execute("VACUUM")
        if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":raise AssertionError("sqlite")
        reports[arm]["durable_bytes"]=(work/(arm+".sqlite")).stat().st_size
        db.close()
    for a in ("4","8"):
        if reports["optimal"+a]["payload_bytes"]>reports["greedy"+a]["payload_bytes"]:raise AssertionError("optimizer worse")
    blocks=[];rng=random.Random(20261204);checks=0
    for _ in range(5):
        order=list(specs);rng.shuffle(order);q=list(refs);rng.shuffle(q);block={}
        for arm in order:
            t=perf_counter_ns();db=sqlite3.connect(f"file:{work/(arm+'.sqlite')}?mode=ro",uri=True)
            elapsed_open=perf_counter_ns()-t;times=[];decoded=activated=0
            for title,i,want in q:
                t=perf_counter_ns();actual,a,b=recover(db,title,i);times.append(perf_counter_ns()-t)
                if actual!=want or b>specs[arm][1]*len(want):raise AssertionError("reconstruction or amplification")
                decoded+=b;activated+=a;checks+=1
            db.close()
            block[arm]={"lookup_ns":sum(times),"p50_ns":statistics.median(times),
                "p95_ns":sorted(times)[int(.95*(len(times)-1))],"reopen_ns":elapsed_open,
                "decoded_bytes":decoded,"activated_bytes":activated}
        blocks.append(block)
    return {"articles":len(articles),"revisions":len(refs),"raw_bytes":raw_bytes,"shared_trial_encoding_ns":encoding_ns,
        "arms":reports,"blocks":blocks,"oracle_checks":checks,"mismatches":0,
        "limits":["offline optimization uses whole sampled chain; not online append",
        "payload optimality only, not SQLite page-size optimality",
        "all arms share trial encoding; snapshot baseline would not need delta trials",
        "uniform warm full-revision retrieval, not indexed phrase search or RAG"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",choices=["wiki","rust"],required=True)
    p.add_argument("--root",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    tests=verify_optimizer()
    if a.source=="wiki":
        articles,digest=load(a.root);extra={"source_commit":"06b32f753c4ac6fd154ffa8b5a9af2cd11b777c0","source":"natwar-modani/versions","limitations":["processed ordered histories; no actual timestamps"]}
    else:articles,digest,extra=rust_history(a.root)
    with tempfile.TemporaryDirectory() as d:result=benchmark(articles,Path(d))
    result.update(source=a.source,source_manifest_sha256=digest,source_details=extra,exhaustive_dp_cases=tests)
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="source_details"},sort_keys=True))
