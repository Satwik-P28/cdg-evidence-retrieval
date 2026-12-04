"""Adaptive tree cut over exact microblocks; fixed candidate hierarchy."""
import collections, itertools, json, pathlib, struct, tempfile, time
import hecg_phase1 as p
import hecg_phase8 as s8
import hecg_phase12 as s12
from hecg_phase10 import questions

def require(ok,msg):
    if not ok:raise ValueError(msg)
def candidates(raws):
    counts=collections.Counter()
    leaf=[s12.frame(b,True,counts,"leaf") for b in raws]
    raw=[s12.frame(b,False,counts,"raw") for b in raws]
    nodes={}
    for start in range(len(raws)):
        nodes[start,start+1]={"leaf":leaf[start]}
    for size in (8,32):
        for start in range(0,len(raws),size):
            stop=min(len(raws),start+size)
            if stop-start==1:continue
            r=s12.frame(p.pack(raw[start:stop]),True,counts,"raw_group")
            d=s12.frame(p.pack(leaf[start:stop]),True,counts,"double")
            modes={"raw":r,"double":d}
            if size==32 and stop-start>8:
                gs=[s12.frame(p.pack(leaf[i:min(i+8,stop)]),True,counts,"group") for i in range(start,stop,8)]
                modes["triple"]=s12.frame(p.pack(gs),True,counts,"super")
            nodes[start,stop]=dict(nodes.get((start,stop),{}),**modes)
    return nodes
def children(v):
    a,b=v
    if b-a<=1:return []
    step=8 if b-a>8 else 1
    return [(i,min(i+step,b)) for i in range(a,b,step)]
def roots(n):return [(i,min(i+32,n)) for i in range(0,n,32)]
def wire(v,mode,nodes):
    return bytes([{"leaf":0,"raw":1,"double":2,"triple":3}[mode]])+nodes[v][mode]
def weight(v,mode,nodes):return 24+len(wire(v,mode,nodes))
def solve(v,nodes,hits,H):
    options=[]
    for m in sorted(nodes[v]):
        w=weight(v,m,nodes);options.append(((64+H*hits.get(v,0))*w,w,[(v,m)]))
    cs=children(v)
    if cs:
        children_solutions=[solve(c,nodes,hits,H) for c in cs]
        options.append((sum(x[0] for x in children_solutions),sum(x[1] for x in children_solutions),[item for x in children_solutions for item in x[2]]))
    return min(options)
def fixed(n,nodes,kind):
    size,mode=kind
    out=[]
    for i in range(0,n,size):
        v=(i,min(i+size,n))
        m="leaf" if v[1]-v[0]==1 else mode
        if m not in nodes[v]:m="double"
        out.append((v,m))
    return out
def hit_counts(req,n):
    h=collections.Counter()
    for blocks in req:
        touched={(i,i+1) for i in blocks}
        for size in (8,32):
            touched.update((a,min(a+size,n)) for a in {i//size*size for i in blocks})
        h.update(touched)
    return h
def pack_archive(path,lock,prov,cut,nodes):
    directory=[];payload=[];offset=0
    for (a,b),mode in cut:
        f=wire((a,b),mode,nodes)
        directory.append(struct.pack(">IIQQ",a,b-a,offset,len(f)));payload.append(f);offset+=len(f)
    archive=p.pack([p.encoded(lock),p.pack([p.encoded([k,*v]) for k,v in sorted(prov.items())]),b"".join(directory),b"".join(payload)])
    path.write_bytes(archive);return len(archive)
def reopen(path,n):
    lock,meta,ds,payload=s12.unpack(path.read_bytes())
    prov={}
    for r in s12.unpack(meta):
        k,*v=json.loads(r);require(k not in prov,"duplicate provenance");prov[k]=v
    require(len(ds)%24==0,"directory")
    nodes=[];mapping=[None]*n;position=offset=0
    for j in range(0,len(ds),24):
        a,count,o,size=struct.unpack(">IIQQ",ds[j:j+24]);require(a==position and o==offset and count>0 and a+count<=n and size>1 and o+size<=len(payload),"directory coverage")
        f=payload[o:o+size];nodes.append((a,count,f))
        for k in range(a,a+count):mapping[k]=len(nodes)-1
        position+=count;offset+=size
    require(position==n and offset==len(payload),"complete coverage")
    return lock,prov,nodes,mapping
def access(archive,keys,prefix):
    lock,prov,nodes,mapping=archive
    keys=list(dict.fromkeys(keys));cache={};blocks={};work=0;out={}
    def get(i):
        nonlocal work
        j=mapping[i];a,count,f=nodes[j];mode=f[0]
        if j not in cache:
            outer=s12.restore(f[1:]);work+=len(outer)
            cache[j]=outer if mode==0 else s12.unpack(outer)
        if i in blocks:return blocks[i]
        if mode==0:raw=cache[j]
        else:
            inner=cache[j]
            if mode==3:
                g=(i-a)//8;key=(j,g)
                if key not in cache:
                    buf=s12.restore(inner[g]);work+=len(buf);cache[key]=s12.unpack(buf)
                inner=cache[key];k=(i-a)%8
            else:k=i-a
            raw=s12.restore(inner[k]);work+=len(raw)
        blocks[i]=raw;return raw
    for k in keys:
        r,h,n,ids=prov[k];target=min(n,128) if prefix else n;got=bytearray()
        for i in ids:
            got+=get(i)
            if prefix and len(got)>=target:break
        if not prefix:require(len(got)==n and p.sha(got)==h,"source identity")
        out[k]=bytes(got[:target])
    used=[j for j in cache if isinstance(j,int)]
    cost=32+len(lock)+sum(8+len(p.encoded([k,*prov[k]])) for k in keys)+sum(24+len(nodes[j][2]) for j in used) if keys else 0
    return out,cost,work
def exhaustive(v,nodes,h,H):
    out=[[(v,m)] for m in nodes[v]]
    cs=children(v)
    if cs:
        for parts in itertools.product(*(exhaustive(c,nodes,h,H) for c in cs)):out.append([item for part in parts for item in part])
    return out
def smoke():
    require(hit_counts([{32},{32,31}],33)[32,33]==2,"partial tail double counting")
    raws=[bytes([i])*128 for i in range(8)];nodes=candidates(raws);v=(0,8)
    for H in (1,16,64):
        h=hit_counts([{0,1},{2,4,6}],len(raws))
        cuts=exhaustive(v,nodes,h,H)
        oracle=min(sum((64+H*h.get(x,0))*weight(x,m,nodes) for x,m in cut) for cut in cuts)
        require(solve(v,nodes,h,H)[0]==oracle,"DP optimum")
def main():
    smoke()
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        root=pathlib.Path(tmp);paths,lock=s8.acquire(root,expected["revision"]);require(lock==expected,"source lock")
        docs=s8.load(paths[s8.FILES[0]]);reqs=s12.requests(docs,questions(paths[s8.FILES[1]]));require(len(reqs)==128,"requests")
        raw=[];byhash={};prov={}
        for k,(r,b) in sorted(docs.items()):
            ids=[]
            for x in s12.split(b,128):
                h=p.sha(x)
                if h not in byhash:byhash[h]=len(raw);raw.append(x)
                require(raw[byhash[h]]==x,"collision");ids.append(byhash[h])
            prov[k]=[r,p.sha(b),len(b),ids]
        started=time.perf_counter();nodes=candidates(raw);build_s=time.perf_counter()-started;n=len(raw)
        report={};rows=[]
        for prefix in (False,True):
            kind="prefix" if prefix else "full"
            fit=[{i for k in req for i in (prov[k][3][:1] if prefix else prov[k][3])} for req in reqs[:64]]
            hits=hit_counts(fit,n)
            arms={f"fixed_{size}_{m}":fixed(n,nodes,(size,m)) for size,m in ((1,"leaf"),(8,"raw"),(8,"double"),(32,"raw"),(32,"double"),(32,"triple"))}
            for H in (1,16,64):
                arms[f"adaptive_{H}"]=[item for v in roots(n) for item in solve(v,nodes,hits,H)[2]]
            for arm,cut in arms.items():
                path=root/"archive.bin";size=pack_archive(path,lock,prov,cut,nodes);a=reopen(path,n)
                require(a[0]==p.encoded(lock) and a[1]==prov,"archive metadata")
                checks=0
                if arm.startswith("adaptive") or arm in ("fixed_1_leaf","fixed_32_triple"):
                    for k,(_,b) in docs.items():require(access(a,[k],False)[0][k]==b,"full readback");checks+=1
                record=dict(store_bytes=size,outer_nodes=len(cut),modes=dict(collections.Counter(m for _,m in cut)),source_checks=checks)
                for part,queries in (("fit",reqs[:64]),("transfer",reqs[64:])):
                    total=work=0;start=time.perf_counter()
                    for keys in queries:
                        got,c,w=access(a,keys,prefix);total+=c;work+=w
                        for k in keys:require(got[k]==(docs[k][1][:128] if prefix else docs[k][1]),"query exact")
                    record[part]=dict(bytes=total,decoded_work=work,seconds=time.perf_counter()-start)
                report[f"{kind}_{arm}"]=record
                print("Completed",kind,arm,flush=True)
        result=dict(scope="fixed candidate tree; exposed same-corpus transfer, natural full and constructed prefix; logical bytes",lock=lock,blocks=n,source_chunks=len(docs),candidate_build_seconds=build_s,summary=report)
    out=pathlib.Path("evidence/hecg13/results.json");out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(p.encoded(result)+b"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
