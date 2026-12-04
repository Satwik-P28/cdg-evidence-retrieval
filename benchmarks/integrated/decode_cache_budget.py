"""Isolated-process cache capacity ablation on the same persisted CDG archive.
Query routing and exact oracle are identical; no production or cold-I/O claim.
"""
import argparse,json,random,resource,statistics,subprocess,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
from cdg import Engine,Scope
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build,expected
from revision_direct_routing import encode,decode,bits,meet

def rss():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):return int(line.split()[1])*1024
    raise RuntimeError("RSS unavailable")

def worker(root,mult,seed):
    workload=json.loads((root/"workload.json").read_text())
    before=rss();t=perf_counter_ns()
    e=Engine(root/"archive",write=False,query_cache=False,decode_cache_multiplier=mult)
    g=e.current_generation;original=e._select
    records=original(Scope.all_history(),g)
    keys=[(r["document_id"],r["revision_id"]) for r in records]
    ords={k:i for i,k in enumerate(keys)}
    post=decode((root/"directory.zst").read_bytes(),keys,e)
    scopes={"active":Scope.active(),"all":Scope.all_history()}
    smasks={n:sum(1<<ords[(r["document_id"],r["revision_id"])] for r in original(s,g)) for n,s in scopes.items()}
    open_ns=perf_counter_ns()-t;open_rss=rss();jobs=list(workload);random.Random(seed).shuffle(jobs)
    rounds=[];checks=0
    try:
        for _ in range(2):
            times={"active_count":[],"active_locate":[],"all_count":[],"all_locate":[]}
            for q,name,mode,want in jobs:
                s=scopes[name];t=perf_counter_ns()
                _,ids=e._phrase(q);m=meet(ids,post,(1<<len(keys))-1)&smasks[name]
                e._select=lambda s2,g2:[records[i] for i in bits(m)] if g2==g and s2==s else original(s2,g2)
                try:got=(norm_count if mode=="count" else norm_matches)(e,q,s)
                finally:e._select=original
                dt=perf_counter_ns()-t
                if mode=="count":actual=[[k[0],k[1],v] for k,v in sorted(got.items())]
                else:actual=[[k[0],k[1],[list(x) for x in v]] for k,v in sorted(got.items())]
                if actual!=want:raise AssertionError("exact oracle")
                checks+=1;times[name+"_"+mode].append(dt)
            rounds.append({k:{"total_ns":sum(v),"p50_ns":statistics.median(v),"p95_ns":sorted(v)[int(.95*(len(v)-1))]} for k,v in times.items()})
        sizes={k:len(getattr(e,k)) for k in ("_frame_cache","_shared_cache","_local_span_cache","_token_array_cache","_compact_token_cache","_endpoint_prepared_cache")}
        return {"multiplier":mult,"seed":seed,"open_ns":open_ns,"initial_rss_bytes":before,"open_rss_bytes":open_rss,
                "steady_rss_bytes":rss(),"peak_rss_bytes":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024,
                "cache_entries":sizes,"rounds":rounds,"checks":checks,"mismatches":0}
    finally:e.close()

def run(c,root):
    e,build_ns,reopen_ns=build(root/"archive",c,True)
    try:
        records=e._select(Scope.all_history(),e.current_generation)
        keys=[(r["document_id"],r["revision_id"]) for r in records]
        by_key={r.key:r for r in c.revisions};post={}
        if set(keys)!=set(by_key):raise AssertionError("domain")
        for i,k in enumerate(keys):
            for token in {e._vocab_index[t] for t in by_key[k].tokens}:post[token]=post.get(token,0)|(1<<i)
        blob=encode(keys,post,e);(root/"directory.zst").write_bytes(blob)
        if decode(blob,keys,e)!=post:raise AssertionError("codec")
        durable=e.storage_stats().durable_bytes+len(blob)
        jobs=[]
        queries=random.Random(541).sample(list(c.queries),min(12,len(c.queries)))
        if "cdgabsenttoken9347" not in queries:queries.append("cdgabsenttoken9347")
        for q in queries:
            for name in ("active","all"):
                _,rows=expected(c,q,name=="active")
                jobs.append([q,name,"count",[[x[0],x[1],x[3]] for x in rows]])
                jobs.append([q,name,"locate",[[x[0],x[1],[list(y) for y in x[4]]] for x in rows]])
        (root/"workload.json").write_text(json.dumps(jobs,separators=(",",":")))
    finally:e.close()
    rng=random.Random(20261204);blocks=[]
    for rep in range(3):
        order=[1,4,16];rng.shuffle(order);block={}
        for m in order:
            result=subprocess.check_output([sys.executable,__file__,"--worker",str(root),"--multiplier",str(m),"--seed",str(20261204+rep)],timeout=240)
            block[str(m)]=json.loads(result)
        blocks.append(block)
    return {"schema":"cdg-isolated-cache-ablation-v1","source":c.provenance,"histories":len(c.active),"revisions":len(c.revisions),
            "durable_bytes":durable,"archive_build_ns":build_ns,"query_jobs":len(jobs),"blocks":blocks,
            "checks":sum(x["checks"] for b in blocks for x in b.values()),"mismatches":0,
            "limits":["same persisted archive and routing, independent fresh processes per arm, two repeated query passes",
                      "OS page cache not flushed; RSS includes engine and directory; no physical cold-I/O claim",
                      "entry caps not byte budgets; expanded capacities experimental only",
                      "no query result caching, exposed development corpus, no production promotion"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--worker",type=Path);p.add_argument("--multiplier",type=int,default=1);p.add_argument("--seed",type=int,default=20261204)
    p.add_argument("--root",type=Path);p.add_argument("--group",type=int,choices=[0,3]);p.add_argument("--out",type=Path);a=p.parse_args()
    if a.worker:print(json.dumps(worker(a.worker,a.multiplier,a.seed),sort_keys=True))
    else:
        c=load(a.root,a.group)
        with tempfile.TemporaryDirectory() as t:report=run(c,Path(t))
        a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
        print(json.dumps(report,sort_keys=True))
