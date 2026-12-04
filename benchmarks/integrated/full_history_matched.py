"""Feature-matched exact retrieval across sampled ordered document histories.

Native FTS5 indexes reversible ASCII token IDs, avoiding unicode61 token
identity confounding. Charge its vocabulary, original source store and byte
span table. Both scopes select the same revision keys; generation receipts
are not claimed equivalent. No raw corpus content in results.
"""
import argparse,hashlib,json,random,statistics,sys,tempfile
from pathlib import Path
from time import perf_counter_ns
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from cdg import Engine,Scope,tokenizer
from corpus import Revision,Corpus,_active_keys
from equiv_arms import FTS5EquivArm
from exact_copied_locate import build
PIN="06b32f753c4ac6fd154ffa8b5a9af2cd11b777c0"
ARMS=("positional","compact","fts5")
def load(root,group):
    eligible=[]
    for folder in root.iterdir():
        if not folder.is_dir():continue
        fs=sorted((p for p in folder.glob("*.txt") if p.stem.isdecimal()),key=lambda p:int(p.stem))
        if len(fs)<2:continue
        doc=hashlib.sha256(folder.name.encode()).hexdigest()
        eligible.append((doc,fs))
    eligible.sort(key=lambda x:hashlib.sha256(("cdg-matched-v1:"+x[0]).encode()).digest())
    chosen=eligible[group*120:(group+1)*120]
    revs=[];manifest=[];total=0;excluded=0
    for doc,fs in chosen:
        if any(p.stat().st_size>65536 for p in fs):excluded+=1;continue
        for p in fs:
            b=p.read_bytes();b.decode("utf8",errors="strict")
            ts=tokenizer.token_texts(b);r=Revision(doc,p.stem,b,ts)
            revs.append(r);total+=len(b);manifest.append([doc,p.stem,r.digest,len(b)])
            if total>12000000:raise ValueError("bounded corpus cap")
    if not revs:raise ValueError("empty corpus")
    active=_active_keys(revs);rng=random.Random(20261204+group);queries=set()
    # Frozen per-length sample, drawn across all revisions (including non-active).
    for m in (1,2,3,4,8):
        before=len(queries)
        for _ in range(1000):
            r=rng.choice(revs)
            if len(r.tokens)<m:continue
            i=rng.randrange(len(r.tokens)-m+1);t=r.tokens[i:i+m];q=" ".join(t)
            if tokenizer.tokenize_phrase(q)==t:queries.add(q)
            if len(queries)-before>=6:break
        if len(queries)-before<6:raise ValueError("insufficient distinct queries")
    queries.add("cdgabsenttoken9347")
    prov={"source":"natwar-modani/versions","pin":PIN,"group":group,
          "eligible_histories":len(eligible),"selected_histories":len(chosen),
          "oversize_histories_excluded":excluded,"manifest_sha256":hashlib.sha256(json.dumps(manifest,separators=(",",":")).encode()).hexdigest()}
    return Corpus("wiki-ordered-"+str(group),tuple(revs),active,tuple(sorted(queries)),prov)
def norm_matches(e,q,scope):
    return {(m.document_id,m.revision_id):tuple(m.byte_spans) for m in e.find_matches(q,scope)}
def norm_count(e,q,scope):
    return {(m.document_id,m.revision_id):m.count for m in e.count_phrase(q,scope).entries}
def run(c,root):
    by_key={r.key:r for r in c.revisions}
    vocab={t:"t"+format(i+1,"x") for i,t in enumerate(sorted({t for r in c.revisions for t in r.tokens}))}
    fcorpus=Corpus(c.name,tuple(Revision(r.document_id,r.revision_id,r.source,tuple(vocab[t] for t in r.tokens)) for r in c.revisions),c.active,c.queries,c.provenance)
    vb=json.dumps(vocab,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    pos,pb,pr=build(root/"pos",c,False);compact,cb,cr=build(root/"compact",c,True)
    t=perf_counter_ns();f=FTS5EquivArm(fcorpus,root,build=True)
    vp=f.root/"token-vocabulary.json";vp.write_bytes(vb);f.close();fb=perf_counter_ns()-t
    t=perf_counter_ns();f=FTS5EquivArm(fcorpus,root,build=False)
    vocab=json.loads(vp.read_bytes());fr=perf_counter_ns()-t
    engines={"positional":pos,"compact":compact}
    scopes={"active":(Scope.active(),set(c.active)),"all_history":(Scope.all_history(),set(by_key))}
    token_spans={r.key:[(t.start,t.end) for t in tokenizer.tokenize(r.source)] for r in c.revisions}
    expected={};checks=0;sample=set()
    for scope_name,(_,keys) in scopes.items():
        for q in c.queries:
            ts=tokenizer.tokenize_phrase(q);spans={}
            for key in keys:
                r=by_key[key];ps=token_spans[key];m=len(ts)
                found=tuple((ps[i][0],ps[i+m-1][1]) for i in range(len(r.tokens)-m+1) if r.tokens[i:i+m]==ts)
                if found:spans[key]=found
            expected[scope_name,q]=({k:len(v) for k,v in spans.items()},spans)
            for k,v in spans.items():
                for a,b in v:sample.add((k,a,b))
    evidence=sorted(sample,key=lambda x:hashlib.sha256(repr(x).encode()).digest())[:128]
    if not evidence:raise ValueError("no evidence spans")
    def query(arm,q,scope_name,mode):
        scope,keys=scopes[scope_name]
        if arm=="fts5":
            f.active=keys
            ts=tuple(vocab.get(t,"t0") for t in tokenizer.tokenize_phrase(q))
            return (f.count if mode=="count" else f.matches)(q,ts)
        return (norm_count if mode=="count" else norm_matches)(engines[arm],q,scope)
    def span(arm,key,a,b):
        dig=by_key[key].digest
        return f.read_span(dig,a,b) if arm=="fts5" else engines[arm].source_span(dig,a,b)
    rng=random.Random(20261204);blocks=[]
    try:
        for _ in range(5):
            order=list(ARMS);rng.shuffle(order);block={}
            for arm in order:
                times={}
                for scope_name in scopes:
                    qs=list(c.queries);rng.shuffle(qs)
                    for ix,mode in enumerate(("count","locate")):
                        durations=[]
                        for q in qs:
                            t=perf_counter_ns();actual=query(arm,q,scope_name,mode);durations.append(perf_counter_ns()-t)
                            if actual!=expected[scope_name,q][ix]:raise AssertionError("exact "+arm+" "+scope_name+" "+mode+" mismatch")
                            checks+=1
                        times[scope_name+"_"+mode+"_ns"]=durations
                dt=[]
                for key,a,b in evidence:
                    t=perf_counter_ns();got=span(arm,key,a,b);dt.append(perf_counter_ns()-t)
                    if got!=by_key[key].source[a:b]:raise AssertionError("exact evidence mismatch "+arm)
                    checks+=1
                times["evidence_ns"]=dt;block[arm]=times
            blocks.append(block)
        fs=f.storage()
        storage={k:e.storage_stats().durable_bytes for k,e in engines.items()}
        storage["fts5"]=fs["durable_bytes"]+vp.stat().st_size
        return {"schema":"cdg-full-history-matched-v1","source":c.provenance,"histories":len(c.active),
                "revisions":len(c.revisions),"source_bytes":sum(len(r.source) for r in c.revisions),
                "tokens":sum(len(r.tokens) for r in c.revisions),"queries":len(c.queries),"evidence_spans":len(evidence),
                "oracle_checks":checks,"mismatches":0,"durable_bytes":storage,
                "fts5_vocabulary_bytes":vp.stat().st_size,"build_ns":{"positional":pb,"compact":cb,"fts5":fb},
                "reopen_ns":{"positional":pr,"compact":cr,"fts5":fr},"blocks":blocks,
                "limits":["processed ordered histories, not raw edit stream; exposed development family",
                          "native FTS5 exact ASCII IDs; external arm stores mapping; same CDC4096 source store",
                          "scope membership equivalent, generation receipts not matched",
                          "warm paired queries, no claim of independent confirmation",
                          "shared input corpus and sequential build; no isolated per-arm RSS"]}
    finally:
        for e in engines.values():e.close()
        f.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--group",type=int,choices=range(4),required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    c=load(a.root,a.group)
    with tempfile.TemporaryDirectory() as d:result=run(c,Path(d))
    a.out.parent.mkdir(parents=True,exist_ok=True);a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    summary={k:v for k,v in result.items() if k!="blocks"}
    summary["paired_median_ns"]={arm:{k:statistics.median(sum(b[arm][k]) for b in result["blocks"]) for k in result["blocks"][0][arm]} for arm in ARMS}
    print(json.dumps(summary,sort_keys=True))
