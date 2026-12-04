"""Merge only four complete, exact-commit QA shard receipts."""
import hashlib
import json
import pathlib
import sys

ARMS=("none","flat","version")
def require(ok,msg):
    if not ok:raise ValueError(msg)
def main():
    root=pathlib.Path(sys.argv[1]);commit=sys.argv[2]
    paths=sorted(root.rglob("results.json"))
    require(len(paths)==4,"four completed shards required")
    results=[]
    for path in paths:
        manifest=path.parent/"SHA256SUMS"
        records={}
        for line in manifest.read_text().splitlines():
            h,name=line.split("  ",1)
            require(name in {"commit.txt","PROTOCOL.md","results.json","dependencies.txt","cpu.txt","checkpoint.json"} and name not in records,"manifest entry")
            require(hashlib.sha256((path.parent/name).read_bytes()).hexdigest()==h,"digest mismatch")
            records[name]=h
        require(set(records)=={"commit.txt","PROTOCOL.md","results.json","dependencies.txt","cpu.txt","checkpoint.json"},"manifest coverage")
        require((path.parent/"commit.txt").read_text().strip()==commit,"commit mismatch")
        r=json.loads(path.read_bytes())
        checkpoint=json.loads((path.parent/"checkpoint.json").read_bytes())
        require(checkpoint["rows"]==r["rows"] and checkpoint["planned_qids"]==r["planned_qids"],"checkpoint mismatch")
        r["_manifest"]=records;r["_hardware"]=(path.parent/"cpu.txt").read_text();results.append(r)
    results.sort(key=lambda r:r["shard"])
    require([r["shard"] for r in results]==list(range(4)),"shard IDs")
    first=results[0]
    qids=first["all_qids"]
    require(len(qids)==len(set(qids))==24,"24 unique planned IDs")
    rows=[]
    for i,r in enumerate(results):
        for k in ("all_qids","lock","model","revision","model_hashes","torch","transformers","qa_counts"):
            require(r[k]==first[k],"inconsistent "+k)
        require(r["_manifest"]["PROTOCOL.md"]==first["_manifest"]["PROTOCOL.md"],"protocol mismatch")
        require(r["planned_qids"]==qids[i*6:(i+1)*6],"wrong shard IDs")
        require(len(r["rows"])==18 and {(x["qid"],x["arm"]) for x in r["rows"]}=={(q,a) for q in r["planned_qids"] for a in ARMS},"paired coverage")
        rows.extend(r["rows"])
    require(len(rows)==72,"row count")
    base={r["qid"]:r for r in rows if r["arm"]=="flat"}
    summary={}
    for arm in ARMS:
        rr=[r for r in rows if r["arm"]==arm]
        summary[arm]=dict(n=len(rr),em=sum(r["em"] for r in rr),mean_f1=sum(r["f1"] for r in rr)/len(rr),
            arm_only_em=sum(r["em"] and not base[r["qid"]]["em"] for r in rr),
            flat_only_em=sum(not r["em"] and base[r["qid"]]["em"] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("input_tokens","output_tokens","generation_seconds","selection_seconds","payload_bytes")})
    out=dict(scope="complete paired development diagnostic, summed per-query time not parallel wall time",
        commit=commit,lock=first["lock"],model=first["model"],revision=first["revision"],model_hashes=first["model_hashes"],
        qa_counts=first["qa_counts"],summary=summary,rows=rows,shards=[{k:r[k] for k in ("shard","load_seconds","warm_seconds","build_seconds","peak_rss_kib","_manifest","_hardware")} for r in results])
    dest=pathlib.Path("evidence/hecg9-aggregate");dest.mkdir(parents=True,exist_ok=True)
    (dest/"results.json").write_text(json.dumps(out,sort_keys=True,separators=(",",":"))+"\n")
    print(json.dumps({k:v for k,v in out.items() if k not in ("rows","shards","model_hashes")},sort_keys=True))
if __name__=="__main__":main()
