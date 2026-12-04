"""Sentence identity and acquisition headroom; exposed development only."""
import argparse
import hashlib
import json
import pathlib
import struct
import time
import urllib.request
import zlib
import hecg_phase1 as p

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def identity(title, sentences):
    return p.sha(p.pack([b"hecg-sentence-v1", bytes.fromhex(p.DIGEST),
                         title.encode("utf-8"), *sentences]))

def unpack(raw):
    pos = 0
    parts = []
    while pos < len(raw):
        require(len(raw)-pos >= 8, "short length")
        n = struct.unpack_from(">Q", raw, pos)[0]
        pos += 8
        require(n <= len(raw)-pos, "short frame")
        parts.append(raw[pos:pos+n])
        pos += n
    return tuple(parts)

def materialize(records, limit):
    docs, queries = {}, []
    rejected = 0
    for r in sorted(records, key=lambda x:p.sha(str(x["_id"]).encode())):
        ctx = {}
        for title, sentences in r["context"]:
            if title in ctx:
                rejected += 1
                break
            ss = tuple(s.encode("utf-8") for s in sentences)
            ctx[title] = (identity(title, ss), ss)
        else:
            gold = set()
            for title, j in r["supporting_facts"]:
                if title not in ctx or type(j) is not int or not 0 <= j < len(ctx[title][1]):
                    break
                gold.add((ctx[title][0], j))
            else:
                if not gold:
                    continue
                for title, (i, ss) in ctx.items():
                    docs[i] = (title, ss)
                queries.append((r["_id"], r["question"], gold))
                if len(queries) == limit:
                    break
    require(len(queries)==limit, "insufficient valid queries")
    return docs, queries, rejected

class Store:
    def __init__(self, docs):
        self.generation = p.sha(p.pack([bytes.fromhex(i) for i in sorted(docs)]))
        self.meta = {}
        self.blocks = {}
        self.frames = {}
        for i, (title, ss) in docs.items():
            raw = p.pack(ss)
            self.blocks[i] = zlib.compress(raw, 6)
            self.meta[i] = (title, p.sha(raw), len(raw), [(p.sha(s),len(s)) for s in ss])
            for j,s in enumerate(ss):
                self.frames[i,j] = zlib.compress(s, 6)

    @staticmethod
    def receipt_digest(gen,i,j,h):
        return p.sha(p.pack([b"hecg-receipt-v2",bytes.fromhex(gen),bytes.fromhex(i),
                             struct.pack(">Q",j),bytes.fromhex(h)]))

    def receipt(self, key):
        i,j = key
        h=self.meta[i][3][j][0]
        return self.generation,i,j,h,self.receipt_digest(self.generation,i,j,h)

    def read(self, receipt, shared):
        gen,i,j,digest,tag = receipt
        require(gen == self.generation, "generation mismatch")
        require(i in self.meta and type(j) is int and 0<=j<len(self.meta[i][3]), "unknown sentence")
        title, doc_digest, n, spans = self.meta[i]
        h,size = spans[j]
        require(digest==h, "sentence digest mismatch")
        require(tag==self.receipt_digest(gen,i,j,h),"ordinal receipt mismatch")
        if shared:
            ss = unpack(p.restore(self.blocks[i], b"", doc_digest, n))
            require(identity(title, ss)==i and len(ss)==len(spans), "document identity")
            out = ss[j]
            require(len(out)==size and p.sha(out)==h, "sentence reconstruction")
            return out
        return p.restore(self.frames[i,j], b"", h, size)

    def cost(self, keys, shared):
        # Framed logical transfer: generation and selected receipt per request,
        # plus each distinct frame with its ID, raw size and digest exactly once.
        keys=set(keys)
        if not keys:return 0
        receipts=p.pack([p.encoded(self.receipt(k)) for k in sorted(keys)])
        if shared:
            frames=[p.pack([bytes.fromhex(i),p.encoded(self.meta[i][2]),
                            bytes.fromhex(self.meta[i][1]),self.blocks[i]])
                    for i in sorted({i for i,j in keys})]
        else:
            frames=[p.pack([bytes.fromhex(i),struct.pack(">Q",j),
                            p.encoded(self.meta[i][3][j][1]),
                            bytes.fromhex(self.meta[i][3][j][0]),self.frames[i,j]])
                    for i,j in sorted(keys)]
        return len(p.pack([bytes.fromhex(self.generation),receipts,p.pack(frames)]))

    def bytes(self, shared):
        common = p.pack([self.generation.encode(), p.encoded(self.meta)])
        keys = sorted(self.blocks if shared else self.frames)
        data = p.pack([(self.blocks if shared else self.frames)[k] for k in keys])
        return len(p.pack([common,p.encoded(keys),data]))

def lexical(query, title, raw):
    q=set(p.tokens(query))
    terms=set(p.tokens(raw.decode()))
    return len(q & terms) + .25*len(q & set(p.tokens(title)))

def evaluate(records, limit):
    docs, queries, rejected = materialize(records, limit)
    store=Store(docs)
    all_keys=sorted(store.frames)
    texts={(i,j): ss[j] for i,(_,ss) in docs.items() for j in range(len(ss))}
    checks=0
    for key in all_keys:
        for shared in (False,True):
            require(store.read(store.receipt(key),shared)==texts[key],"roundtrip")
            checks+=1
    ds=p.build({i:(title,b" ".join(ss)) for i,(title,ss) in docs.items()})
    rows=[]
    oracle_feasible=oracle_subsets=0
    for qid,q,gold in queries:
        t0=time.perf_counter_ns()
        topdocs,_,_,_=p.rank(ds,q,"zlib_flat",10)
        pool=[k for k in all_keys if k[0] in topdocs]
        rank=lambda keys: sorted(keys,key=lambda k:(-lexical(q,docs[k[0]][0],texts[k]),k))[:10]
        candidates=rank(pool)
        global_top=rank(all_keys)
        for arm,keys in (("full_top10_docs",pool),("top10_sentence_in_docs",candidates),("global_top10_sentence",global_top)):
            s=set(keys)
            rows.append(dict(qid=qid,arm=arm,complete=gold<=s,found=len(gold&s),gold=len(gold),
                             count=len(s),independent_bytes=store.cost(s,False),
                             shared_bytes=store.cost(s,True),
                             regex_token_proxy=sum(len(p.tokens(texts[k].decode())) for k in s)))
        # Gold only used by offline oracle; monotonic costs make gold itself optimal.
        feasible=set(candidates)>=gold
        if feasible:
            oracle_feasible+=1
            best=[None,None]
            for mask in range(1<<len(candidates)):
                oracle_subsets+=1
                subset={k for j,k in enumerate(candidates) if mask>>j&1}
                if gold<=subset:
                    for j,shared in enumerate((False,True)):
                        cost=store.cost(subset,shared)
                        best[j]=cost if best[j] is None else min(cost,best[j])
            require(best==[store.cost(gold,False),store.cost(gold,True)],"oracle minimum")
            rows.append(dict(qid=qid,arm="offline_gold_oracle",complete=True,found=len(gold),
                             gold=len(gold),count=len(gold),independent_bytes=best[0],
                             shared_bytes=best[1],regex_token_proxy=sum(len(p.tokens(texts[k].decode())) for k in gold)))
    summary={}
    for arm in sorted({r["arm"] for r in rows}):
        subset=[r for r in rows if r["arm"]==arm]
        summary[arm]={"queries":len(subset),"complete":sum(r["complete"] for r in subset),
                      **{k:sum(r[k] for r in subset) for k in ("found","gold","count","independent_bytes","shared_bytes","regex_token_proxy")}}
    return dict(queries=limit,documents=len(docs),sentences=len(all_keys),duplicate_title_rejections=rejected,
                generation=store.generation,roundtrip_checks=checks,oracle_feasible=oracle_feasible,
                oracle_subsets=oracle_subsets,independent_store_bytes=store.bytes(False),
                shared_store_bytes=store.bytes(True),summary=summary,rows=rows,
                scope="exposed development; framed logical acquisition incl IDs and receipts; no disk, LLM or trained model")

def smoke():
    cases=[((b"ab",b"c"),(b"a",b"bc")),((b"a",b"",b"b"),(b"a",b"b")),
           (("α".encode(),"βγ".encode()),("αβ".encode(),"γ".encode()))]
    for a,b in cases:
        require(b"".join(a)==b"".join(b) and identity("T",a)!=identity("T",b),"identity alias")
        require(unpack(p.pack(a))==a and unpack(p.pack(b))==b,"framing")
    ss=(b"a",b"",b"b")
    i=identity("T",ss)
    st=Store({i:("T",ss)})
    rec=st.receipt((i,0))
    for bad in [("0"*64,*rec[1:]),(rec[0],rec[1],-1,*rec[3:]),(*rec[:3],"0"*64,rec[4])]:
        for shared in (False,True):
            try:
                st.read(bad,shared)
            except ValueError:
                pass
            else:
                raise AssertionError("bad receipt accepted")
    repeated=(b"same",b"same")
    rid=identity("Repeat",repeated)
    rs=Store({rid:("Repeat",repeated)})
    receipt=rs.receipt((rid,0))
    for shared in (False,True):
        require(rs.read(receipt,shared)==b"same" and rs.read(rs.receipt((rid,1)),shared)==b"same","genuine repeated receipt")
        try:rs.read((receipt[0],receipt[1],1,*receipt[3:]),shared)
        except ValueError:pass
        else:raise AssertionError("altered ordinal accepted")
        require(rs.cost([(rid,0),(rid,0)],shared)==rs.cost([(rid,0)],shared),"duplicate fetch cost")
    try:
        unpack(p.pack(ss)+b"x")
    except ValueError:
        pass
    else:
        raise AssertionError("trailing bytes")
    fixture=[{"_id":"a","question":"alpha beta","context":[["T",["alpha","beta",""]]],
              "supporting_facts":[["T",0],["T",1]]}]
    result=evaluate(fixture,1)
    require(result["roundtrip_checks"]==6 and result["oracle_feasible"]==1,"fixture")
    print("HECG sentence provenance smoke passed")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke",action="store_true")
    ap.add_argument("--output",default="evidence/hecg3/results.json")
    args=ap.parse_args()
    smoke()
    if args.smoke:
        return
    with urllib.request.urlopen(p.URL,timeout=90) as response:
        raw=response.read(p.SIZE+1)
    require(len(raw)==p.SIZE and hashlib.sha256(raw).hexdigest()==p.DIGEST,"dataset identity")
    result=evaluate(json.loads(raw),128)
    result["dataset_sha256"]=p.DIGEST
    path=pathlib.Path(args.output)
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))

if __name__=="__main__":
    main()
