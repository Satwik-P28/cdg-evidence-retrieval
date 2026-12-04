"""Single-store access-aware partition; development diagnostic, no LLM claim."""
import argparse
import hashlib
import itertools
import json
import pathlib
import time
import urllib.request
import zlib
import hecg_phase1 as p
import hecg_phase3 as s3
import hecg_phase4 as s4

HORIZONS=(16,64,256)
def require(ok,msg):
    if not ok: raise ValueError(msg)

def optimize(n,cost,cap):
    dp=[(0,())]+[None]*n
    for end in range(1,n+1):
        dp[end]=min((dp[start][0]+cost(start,end),dp[start][1]+((start,end),))
                    for start in range(max(0,end-cap),end))
    return dp[n]

def smoke():
    for n in range(1,9):
        for cap in (1,2,4,8):
            def cost(a,b):return 3+(b-a)**2+(a%3)
            candidates=[]
            for mask in range(1<<(n-1)):
                bounds=[0]+[i for i in range(1,n) if mask>>(i-1)&1]+[n]
                parts=tuple(zip(bounds,bounds[1:]))
                if all(b-a<=cap for a,b in parts):
                    candidates.append((sum(cost(a,b) for a,b in parts),parts))
            require(optimize(n,cost,cap)==min(candidates),"DP oracle mismatch")
    print("Single-store layout exhaustive controls passed")

def block(ss,a,b):
    raw=p.pack(ss[a:b])
    return p.pack([p.encoded([a,b,len(raw),p.sha(raw)]),zlib.compress(raw,6)])

def fixed(n,size):
    return tuple((a,min(n,a+size)) for a in range(0,n,size))

def run(records):
    docs,queries,rejected=s3.materialize(records,128)
    source=s3.Store(docs)
    state=p.build({i:(title,b" ".join(ss)) for i,(title,ss) in docs.items()})
    traces=[]
    for qid,q,_ in queries:
        top,_,_,_=p.rank(state,q,"zlib_flat",10)
        _,lex,tokens,bydoc=s4.features(q,top,docs)
        keys=s4.pack_greedy(sorted(lex,key=lambda k:(-lex[k],k)),tokens,768)
        d={}
        for i,j in keys:d.setdefault(i,set()).add(j)
        traces.append((qid,d))
    accesses={i:[] for i in docs}
    for _,d in traces[:64]:
        for i,js in d.items():accesses[i].append(js)
    start=time.perf_counter()
    blocks={}
    for i,(_,ss) in docs.items():
        n=len(ss)
        blocks[i]={(a,b):block(ss,a,b) for a in range(n) for b in range(a+1,min(n,a+32)+1)}
        if n:blocks[i][0,n]=block(ss,0,n)
    candidate_seconds=time.perf_counter()-start
    common=p.pack([source.generation.encode(),p.encoded(source.meta)])
    arms=[("fixed"+str(s),s) for s in (1,2,4,8,32)]+[("full",None)]+[("adaptive"+str(h),h) for h in HORIZONS]
    summary={};rows=[]
    for arm,param in arms:
        start=time.perf_counter()
        parts={}
        for i,(_,ss) in docs.items():
            n=len(ss)
            if arm.startswith("adaptive"):
                def cost(a,b):
                    size=8+len(blocks[i][a,b])
                    touches=sum(any(a<=j<b for j in js) for js in accesses[i])
                    return size*(64+param*touches)
                parts[i]=optimize(n,cost,32)[1]
            else:parts[i]=fixed(n,param or max(n,1))
        build_seconds=time.perf_counter()-start
        wire=[];checks=0
        for i,(_,ss) in sorted(docs.items()):
            payload=[]
            rebuilt=[]
            for a,b in parts[i]:
                data=blocks[i][a,b]
                header,frame=s3.unpack(data)
                x,y,n,digest=json.loads(header)
                require((x,y)==(a,b),"invalid interval")
                raw=p.restore(frame,b"",digest,n)
                restored=s3.unpack(raw)
                require(restored==ss[a:b],"block mismatch")
                rebuilt.extend(restored)
                payload.append(data)
            require(tuple(rebuilt)==ss and s3.identity(docs[i][0],tuple(rebuilt))==i,"document mismatch")
            checks+=len(ss)
            wire.append(p.pack([i.encode(),p.pack(payload)]))
        total=len(p.pack([common,p.pack(wire)]))
        sums=[0,0];counts=[0,0]
        for k,(qid,requested) in enumerate(traces):
            used=0;count=0
            for i,js in requested.items():
                for a,b in parts[i]:
                    if any(a<=j<b for j in js):
                        used+=8+len(blocks[i][a,b]);count+=1
            sums[k//64]+=used;counts[k//64]+=count
            rows.append(dict(arm=arm,qid=qid,split="fit" if k<64 else "transfer",bytes=used,blocks=count))
        summary[arm]=dict(store_bytes=total,fit_fetch_bytes=sums[0],transfer_fetch_bytes=sums[1],
            fit_blocks=counts[0],transfer_blocks=counts[1],total_blocks=sum(map(len,parts.values())),
            layout_seconds=build_seconds,roundtrip_sentences=checks)
    return dict(scope="same-corpus query transfer; logical bytes; fixed evidence; no answer quality or disk claims",
        dataset_sha256=p.DIGEST,generation=source.generation,queries=128,docs=len(docs),
        duplicate_title_rejections=rejected,candidate_compression_seconds=candidate_seconds,summary=summary,rows=rows)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true");args=ap.parse_args()
    smoke()
    if args.smoke:return
    with urllib.request.urlopen(p.URL,timeout=90) as response:raw=response.read(p.SIZE+1)
    require(len(raw)==p.SIZE and hashlib.sha256(raw).hexdigest()==p.DIGEST,"dataset identity")
    result=run(json.loads(raw))
    path=pathlib.Path("evidence/hecg6/results.json");path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))
if __name__=="__main__":main()
