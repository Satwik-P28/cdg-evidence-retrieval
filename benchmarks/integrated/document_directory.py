"""Conservative document-level token directory for immutable CDG archives.

A token in a compact revision is either in its reference frame or its local
token array. Union over all committed live historical revisions per document
therefore cannot exclude a real match. This intentionally permits false
positives across revisions, deleted terms and disjoint phrase positions.
The scope is still applied by the engine. Experimental, no receipt issuance.
"""
import argparse,hashlib,json,random,statistics,struct,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
from full_history_matched import load,norm_count,norm_matches
from exact_copied_locate import build
from cdg import Engine,Scope,tokenizer

class Directory:
    def __init__(self,docs,postings):
        self.docs=tuple(docs)
        self.bits={d:1<<i for i,d in enumerate(docs)}
        self.postings=postings
        self.all=(1<<len(docs))-1
    @classmethod
    def build(cls,e):
        if e.write:raise ValueError("directory requires immutable read-only engine")
        records=e._select(Scope.all_history(),e.current_generation)
        docs=sorted({r["document_id"] for r in records})
        obj=cls(docs,{})
        seen_ref=set()
        def add(tokens,bit):
            for t in tokens:obj.postings[t]=obj.postings.get(t,0)|bit
        for r in records:
            doc=r["document_id"];bit=obj.bits[doc]
            if r["frame_sha256"] is not None:
                add(e._frame(r).positions,bit)
            else:
                if doc not in seen_ref:
                    ref=e._records[(doc,e._documents[doc]["reference"])]
                    add(e._frame(ref).positions,bit);seen_ref.add(doc)
                add(set(e._shared(r).local_token_ids),bit)
        return obj
    def mask(self,ids):
        b=self.all
        for t in set(ids):
            b&=self.postings.get(t,0)
            if not b:break
        return b
    def serialized(self):
        # Explicit bounded binary representation, no executable serialization.
        width=(len(self.docs)+7)//8
        out=bytearray(struct.pack("<8sIII",b"CDGDIR1\0",len(self.docs),len(self.postings),width))
        for d in self.docs:
            b=d.encode("utf8");out.extend(struct.pack("<I",len(b)));out.extend(b)
        for t,b in sorted(self.postings.items()):
            out.extend(struct.pack("<I",t));out.extend(b.to_bytes(width,"little"))
        return bytes(out)
    @classmethod
    def deserialize(cls,b):
        magic,n,nt,w=struct.unpack_from("<8sIII",b)
        if magic!=b"CDGDIR1\0" or not 0<n<=1000000 or nt>10000000 or w!=(n+7)//8:raise ValueError("header")
        pos=20;docs=[]
        for _ in range(n):
            k,=struct.unpack_from("<I",b,pos);pos+=4
            if not 0<k<=4096 or pos+k>len(b):raise ValueError("doc length")
            docs.append(b[pos:pos+k].decode("utf8"));pos+=k
        if docs!=sorted(set(docs)) or len(b)-pos!=nt*(4+w):raise ValueError("shape")
        posts={};last=-1
        for _ in range(nt):
            t,=struct.unpack_from("<I",b,pos);pos+=4
            v=int.from_bytes(b[pos:pos+w],"little");pos+=w
            if t<=last or v<=0 or v>>n:raise ValueError("posting")
            last=t;posts[t]=v
        return cls(docs,posts)
    def memory_estimate(self):
        # CPython shallow object sizes; shared integer/string references counted conservatively.
        return sys.getsizeof(self.docs)+sys.getsizeof(self.bits)+sys.getsizeof(self.postings)+sum(
            sys.getsizeof(k)+sys.getsizeof(v) for k,v in self.bits.items())+sum(
            sys.getsizeof(k)+sys.getsizeof(v) for k,v in self.postings.items())
def run(c,root):
    e,build_ns,reopen_ns=build(root/"compact",c,True)
    t=perf_counter_ns();d=Directory.build(e);dir_build=perf_counter_ns()-t
    b=d.serialized();p=root/"directory.bin";p.write_bytes(b)
    digest=hashlib.sha256(b).hexdigest()
    t=perf_counter_ns();d=Directory.deserialize(p.read_bytes());dir_reopen=perf_counter_ns()-t
    if d.serialized()!=b:raise AssertionError("directory roundtrip")
    # Corpus membership oracle must hold for every token of every revision.
    coverage=0
    for r in c.revisions:
        bit=d.bits[r.document_id]
        for tok in set(r.tokens):
            token_id=e._vocab_index[tok]
            if not d.mask((token_id,))&bit:raise AssertionError("false-negative token directory")
            coverage+=1
    rng=random.Random(20261204)
    qs=sorted(c.queries);queries=sorted(rng.sample(qs,min(11,len(qs))))+["cdgabsenttoken9347"]
    queries=list(dict.fromkeys(queries))
    by_key={r.key:r for r in c.revisions}
    scopes={"active":(Scope.active(),set(c.active)),"all_history":(Scope.all_history(),set(by_key))}
    oracle={};coverage_queries=0;candidate_records=total_records=0
    for scope_name,(scope,keys) in scopes.items():
        for q in queries:
            ts=tokenizer.tokenize_phrase(q);spans={}
            for key in keys:
                r=by_key[key];matches=[]
                tks=None
                for i in range(len(r.tokens)-len(ts)+1):
                    if r.tokens[i:i+len(ts)]==ts:
                        if tks is None:tks=tokenizer.tokenize(r.source)
                        matches.append((tks[i].start,tks[i+len(ts)-1].end))
                if matches:spans[key]=tuple(matches)
            _,ids=e._phrase(q);mask=d.mask(ids)
            for key in spans:
                if not d.bits[key[0]]&mask:raise AssertionError("false-negative phrase directory")
                coverage_queries+=1
            total_records+=len(keys)
            candidate_records+=sum(bool(d.bits[k[0]]&mask) for k in keys)
            oracle[scope_name,q]=({k:len(v) for k,v in spans.items()},spans)
    # Reopen after directory construction to avoid giving the candidate warm build caches.
    e.close();e=Engine(root/"compact",write=False,query_cache=False)
    original_select=e._select
    original_spans=e._compact_spans
    arms=("scan","directory","directory_lazy_spans");blocks=[];checks=0
    def call(arm,q,scope,mode):
        if arm!="scan":
            _,ids=e._phrase(q);mask=d.mask(ids)
            e._select=lambda s,g:[r for r in original_select(s,g) if d.bits[r["document_id"]]&mask]
        if arm=="directory_lazy_spans":
            e._compact_spans=lambda r,s,starts,n:original_spans(r,s,starts,n) if starts else ()
        try:return (norm_count if mode==0 else norm_matches)(e,q,scope)
        finally:e._select=original_select;e._compact_spans=original_spans
    try:
        for _ in range(3):
            order=list(arms);rng.shuffle(order);block={}
            for arm in order:
                row={}
                for scope_name,(scope,keys) in scopes.items():
                    order_q=list(queries);rng.shuffle(order_q)
                    for mode,label in enumerate(("count","locate")):
                        times=[]
                        for q in order_q:
                            t=perf_counter_ns();got=call(arm,q,scope,mode);times.append(perf_counter_ns()-t)
                            if got!=oracle[scope_name,q][mode]:raise AssertionError("query oracle "+arm)
                            checks+=1
                        row[scope_name+"_"+label+"_ns"]=times
                block[arm]=row
            blocks.append(block)
        return {"schema":"cdg-document-directory-v1","source":c.provenance,
                "histories":len(c.active),"revisions":len(c.revisions),"source_bytes":sum(len(r.source) for r in c.revisions),
                "query_count":len(queries),"token_memberships_verified":coverage,"positive_query_memberships_verified":coverage_queries,
                "candidate_records":candidate_records,"total_records":total_records,
                "base_durable_bytes":e.storage_stats().durable_bytes,"directory_bytes":p.stat().st_size,"directory_sha256":digest,
                "directory_memory_estimate":d.memory_estimate(),"directory_build_ns":dir_build,"directory_reopen_ns":dir_reopen,
                "engine_build_ns":build_ns,"engine_reopen_ns":reopen_ns,"oracle_checks":checks,"mismatches":0,"blocks":blocks,
                "limits":["immutable read-only corpus; no updates, receipt semantics or corruption behavior claims",
                          "document union exact-recall filter, false positives allowed; scope filter still applied",
                          "binary directory prototype; source binding and production persistence not implemented",
                          "lazy spans can change detection of corruption in nonmatching source bytes; experimental only",
                          "exposed development data; warm shared engine caches, not independent replication"]}
    finally:e.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=range(4),required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as tmp:result=run(c,Path(tmp))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    summary={k:v for k,v in result.items() if k!="blocks"}
    summary["paired_median_ns"]={arm:{k:statistics.median(sum(b[arm][k]) for b in result["blocks"]) for k in result["blocks"][0][arm]} for arm in result["blocks"][0]}
    print(json.dumps(summary,sort_keys=True))
