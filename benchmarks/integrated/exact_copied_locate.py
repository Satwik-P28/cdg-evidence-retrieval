"""Paired full persisted CDG count/locate: legacy scan vs adaptive seeks.

Use pinned public development pilots; force the original scan on the same
compact archive to isolate dispatch. All byte spans and counts compared with
independent source-token oracle and positional engine before timing.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import subprocess
import types
from time import perf_counter_ns
from urllib.request import urlopen

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from cdg import Engine,Scope,tokenizer
from cdg.temporal import SharedIndex
from corpus import _revision,_queries,_active_keys,Corpus,describe

REF="5713e0b588190c04b63ddb492450da39d101bff8"
PILOTS={
    "rust":("rust-book-development-pilot.json","85e1644147da57800889e9045f6b9a7a6cf8eb60"),
    "go":("go-docs-development-pilot.json","7103a3e60961fedf194c3d15d6fdfa4518121f22"),
    "cpython":("cpython-docs-development-pilot.json","9930c35287f384199059cf5182c50bb240d8522a"),
}
def git_hash(raw):
    return hashlib.sha1(f"blob {len(raw)}".encode()+bytes([0])+raw).hexdigest()
def load(name):
    file,expected=PILOTS[name]
    url=f"https://raw.githubusercontent.com/Satwik-P28/cdg-evidence-retrieval/{REF}/research/data/{file}"
    with urlopen(url,timeout=60) as response:
        raw=response.read(2000001)
    if len(raw)>2000000 or git_hash(raw)!=expected:raise ValueError("pilot digest")
    data=json.loads(raw);revs=[];manifest=[]
    if data["errors"]:raise ValueError("incomplete pilot")
    for row in data["records"]:
        source=base64.b64decode(row["content_base64"],validate=True)
        if len(source)!=row["bytes"] or git_hash(source)!=row["git_blob_sha1"]:raise ValueError("source digest")
        revs.append(_revision(row["path"],row["commit"],source))
        manifest.append({"path":row["path"],"commit":row["commit"],"sha256":hashlib.sha256(source).hexdigest()})
    active=_active_keys(revs)
    return Corpus(name,tuple(revs),active,_queries(revs,active,20261204),{"source":url,"manifest":manifest})
def build(root,corpus,compact):
    t=perf_counter_ns()
    with_engine=Engine(root,write=True,source_mode="cdc",source_frame_size=4096,
                       shared_index=compact,compact_shared=compact,query_cache=False)
    for r in corpus.revisions:with_engine.add_revision(r.document_id,r.revision_id,r.source)
    with_engine.commit_generation()
    with_engine.close()
    elapsed=perf_counter_ns()-t
    t=perf_counter_ns();engine=Engine(root,write=False,query_cache=False)
    return engine,elapsed,perf_counter_ns()-t
def answer(e,q,scope):
    count=e.count_phrase(q,scope)
    matches=e.find_matches(q,scope)
    return count.total_count,tuple(sorted((m.document_id,m.revision_id,m.source_sha256,m.count,m.byte_spans) for m in matches))
def expected(c,q,active):
    phrase=tokenizer.tokenize_phrase(q)
    rows=[]
    for r in c.revisions:
        if active and r.key not in c.active:continue
        spans=[(t.start,t.end) for t in tokenizer.tokenize(r.source)]
        found=tuple((spans[i][0],spans[i+len(phrase)-1][1]) for i in range(len(r.tokens)-len(phrase)+1)
                    if r.tokens[i:i+len(phrase)]==phrase)
        if found:rows.append((r.document_id,r.revision_id,r.digest,len(found),found))
    return sum(x[3] for x in rows),tuple(sorted(rows))
def run(c):
    baseline="15a604f3fb2c0a20ead447cc7d65a9b295ab99cf"
    legacy=types.ModuleType("cdg._legacy_temporal")
    sys.modules[legacy.__name__]=legacy
    # Exact repository-owned baseline from the repaired parent, never external data.
    source=subprocess.check_output(["git","show",baseline+":cdg/temporal.py"],cwd=HERE.parents[1])
    exec(compile(source,"legacy_temporal.py","exec"),legacy.__dict__)
    original_count=SharedIndex.count_anchor
    original_locate=SharedIndex.match_starts
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        pos,pbuild,preopen=build(root/"pos",c,False)
        compact,cbuild,creopen=build(root/"compact",c,True)
        engines={"positional":pos,"legacy":compact,"candidate":compact}
        scope_queries=[(q,Scope.active(),True) for q in c.queries]+[(q,Scope.all_history(),False) for q in c.queries]
        oracle=[expected(c,q,active) for q,_,active in scope_queries]
        def baseline_locate(self, *args, revision_token_ids=None):
            return legacy.SharedIndex.match_starts(self, *args)
        def select(arm):
            SharedIndex.count_anchor=legacy.SharedIndex.count_anchor if arm=="legacy" else original_count
            SharedIndex.match_starts=baseline_locate if arm=="legacy" else original_locate
            return engines[arm]
        try:
            for arm in engines:
                e=select(arm)
                if [answer(e,q,scope) for q,scope,_ in scope_queries]!=oracle:
                    raise AssertionError("oracle mismatch "+arm)
            rng=random.Random(20261204);blocks=[]
            for _ in range(7):
                order=list(engines);rng.shuffle(order);row={}
                for arm in order:
                    e=select(arm)
                    t=perf_counter_ns()
                    counts=[e.count_phrase(q,scope).total_count for q,scope,_ in scope_queries]
                    cn=perf_counter_ns()-t
                    t=perf_counter_ns()
                    matches=[tuple(sorted((m.document_id,m.revision_id,m.source_sha256,m.count,m.byte_spans)
                                 for m in e.find_matches(q,scope))) for q,scope,_ in scope_queries]
                    mn=perf_counter_ns()-t
                    if list(zip(counts,matches))!=oracle:raise AssertionError("timed oracle mismatch")
                    row[arm]={"count_ns":cn,"locate_ns":mn}
                blocks.append(row)
            storage={"positional":pos.storage_stats().durable_bytes,"compact":compact.storage_stats().durable_bytes}
            return {"corpus":describe(c),"oracle_checks":3*len(oracle),"mismatches":0,"blocks":blocks,
                "durable_bytes":storage,"build_ns":{"positional":pbuild,"compact":cbuild},
                "reopen_ns":{"positional":preopen,"compact":creopen},
                "baseline_commit":baseline,"limits":["exposed development pilots","same compact engine for legacy/candidate, caches warm; baseline ignores available token array",
                          "no FTS5 comparison or independent confirmation"]}
        finally:
            SharedIndex.count_anchor=original_count;SharedIndex.match_starts=original_locate;pos.close();compact.close()
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--family",choices=PILOTS,required=True)
    p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    report=run(load(a.family))
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
