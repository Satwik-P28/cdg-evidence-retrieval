"""Co-access ordering ablation; exact phase13 archive and optimizer."""
import collections, json, pathlib, tempfile, time
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase12 as s12
import hecg_phase13 as s13
from hecg_phase10 import questions

def require(ok,msg):
    if not ok:raise ValueError(msg)
def materialize(docs,size):
    raw=[];byhash={};prov={}
    for k,(r,b) in sorted(docs.items()):
        ids=[]
        for x in s12.split(b,size):
            h=p.sha(x)
            if h not in byhash:byhash[h]=len(raw);raw.append(x)
            require(raw[byhash[h]]==x,"collision");ids.append(byhash[h])
        prov[k]=[r,p.sha(b),len(b),ids]
    return raw,prov
def blocks_for(prov,req,prefix):
    return {i for k in req for i in (prov[k][3][:1] if prefix else prov[k][3])}
def masks(prov,reqs,prefix,n):
    out=[0]*n
    for j,req in enumerate(reqs):
        for i in blocks_for(prov,req,prefix):out[i]|=1<<j
    return out
def reorder(raw,prov,order):
    require(len(order)==len(raw) and set(order)==set(range(len(raw))),"permutation")
    inverse={old:new for new,old in enumerate(order)}
    return [raw[i] for i in order],{k:[r,h,n,[inverse[i] for i in ids]] for k,(r,h,n,ids) in prov.items()}
def measure(docs,lock,raw,prov,nodes,cut,reqs,prefix,path):
    size=s13.pack_archive(path,lock,prov,cut,nodes)
    a=s13.reopen(path,len(raw));require(a[0]==p.encoded(lock) and a[1]==prov,"metadata")
    for k,(_,b) in docs.items():require(s13.access(a,[k],False)[0][k]==b,"full readback")
    result=dict(store_bytes=size,outer_nodes=len(cut),modes=dict(collections.Counter(m for _,m in cut)),source_checks=len(docs))
    for part,queries in (("fit",reqs[:64]),("transfer",reqs[64:])):
        total=work=checks=0;start=time.perf_counter()
        for keys in queries:
            got,c,w=s13.access(a,keys,prefix);total+=c;work+=w
            for k in keys:require(got[k]==(docs[k][1][:128] if prefix else docs[k][1]),"query exact");checks+=1
        result[part]=dict(bytes=total,decoded_work=work,seconds=time.perf_counter()-start,checks=checks)
    return result
def main():
    s13.smoke()
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"lock")
        docs=s8.load(paths[s8.FILES[0]]);reqs=s12.requests(docs,questions(paths[s8.FILES[1]]));require(len(reqs)==128,"requests")
        raw,prov=materialize(docs,128);whole,wp=materialize(docs,0);n=len(raw);digests=[p.sha(b) for b in raw]
        wn=s13.candidates(whole);wc=s13.fixed(len(whole),wn,(1,"leaf"))
        summary={};coverage={}
        for prefix in (False,True):
            kind="prefix" if prefix else "full"
            summary[kind+"_whole"]=measure(docs,lock,whole,wp,wn,wc,reqs,prefix,root/"archive.bin")
            mask=masks(prov,reqs[:64],prefix,n)
            test=[blocks_for(prov,req,prefix) for req in reqs[64:]]
            coverage[kind]=dict(seen_blocks=sum(bool(x) for x in mask),total_blocks=n,
                transfer_block_occurrences=sum(map(len,test)),transfer_seen_occurrences=sum(sum(bool(mask[i]) for i in q) for q in test))
            orders={
                "original":list(range(n)),
                "hash":sorted(range(n),key=lambda i:digests[i]),
                "content":sorted(range(n),key=lambda i:(raw[i],digests[i])),
                "coaccess":sorted(range(n),key=lambda i:(mask[i],raw[i],digests[i])),
            }
            for order,perm in orders.items():
                start=time.perf_counter();r,pr=reorder(raw,prov,perm);nodes=s13.candidates(r)
                hits=s13.hit_counts([blocks_for(pr,req,prefix) for req in reqs[:64]],n)
                arms={"fixed8":s13.fixed(n,nodes,(8,"raw")),"adaptive64":[item for v in s13.roots(n) for item in s13.solve(v,nodes,hits,64)[2]]}
                build=time.perf_counter()-start
                for arm,cut in arms.items():
                    key=kind+"_"+order+"_"+arm
                    summary[key]=measure(docs,lock,r,pr,nodes,cut,reqs,prefix,root/"archive.bin")
                    summary[key]["candidate_build_seconds"]=build
                    print("Completed",key,flush=True)
                del nodes,arms,r,pr
        result=dict(scope="exposed same-corpus fit/transfer; fixed natural full and constructed prefix requests; logical bytes",lock=lock,source_chunks=len(docs),blocks=n,coverage=coverage,summary=summary)
    out=pathlib.Path("evidence/hecg14/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
