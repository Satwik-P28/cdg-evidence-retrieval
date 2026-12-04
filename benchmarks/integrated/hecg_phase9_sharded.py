"""VersionQA frozen small-reader comparison; no gold evidence claim."""
import argparse, collections, hashlib, json, pathlib, random, re, resource, sqlite3, tempfile, time, zlib
import hecg_phase1 as p
import hecg_phase5 as s5
import hecg_phase8 as s8

MODEL="Qwen/Qwen2.5-1.5B-Instruct"
REV="fb163acb387a011a0cd205b259aa1b253299a05d"
ARMS=("none","flat","version")
def require(ok,msg):
    if not ok:raise ValueError(msg)
def versions(text):
    return set(re.findall(r"(?<![\w.])v?(\d+\.\d+(?:\.\d+)*(?:[a-z]+\d*)?)(?!\w|\.\d)",text.lower()))
def rerank(q,ids,docs):
    wanted=versions(q)
    if not wanted:return list(ids)
    remain=set(wanted);out=[];pool=list(ids)
    while pool:
        best=min(range(len(pool)),key=lambda j:(-len(versions(docs[pool[j]][0]["version_raw"])&remain),
            -len(versions(docs[pool[j]][0]["version_raw"])&wanted),j))
        k=pool.pop(best);out.append(k)
        remain-=versions(docs[k][0]["version_raw"])
    return out
def smoke():
    assert versions("Compare v1.2.3 and 2.0rc1.")=={"1.2.3","2.0rc1"}
    docs={str(i):({"version_raw":v},b"") for i,v in enumerate(("3.0","1.2","1.2","2.0"))}
    assert rerank("1.2 versus 2.0",list(docs),docs)==["1","3","2","0"]
    assert rerank("no version",list(docs),docs)==list(docs)
    print("Version reranking controls passed")
def qa(path):
    import pyarrow.parquet as pq
    table=pq.read_table(path);cols={k.lower():k for k in table.column_names}
    require(set(("type","question","answer"))<=set(cols),"QA schema")
    grouped=collections.defaultdict(list)
    for r in table.to_pylist():
        q,a,t=(r[cols[k]] for k in ("question","answer","type"))
        require(all(isinstance(x,str) and x.strip() for x in (q,a,t)),"QA record")
        grouped[" ".join(q.casefold().split())].append((q,a,t))
    chosen=sorted(grouped,key=lambda q:p.sha(q.encode()))[:24]
    return [(p.sha(q.encode()),*grouped[q][0]) for q in chosen],dict(raw_rows=table.num_rows,unique=len(grouped),
        duplicates=table.num_rows-len(grouped),conflicting=sum(len({a for _,a,_ in r})>1 for r in grouped.values()))
def run(docs,questions,lock,counts,shard,checkpoint):
    import torch,transformers
    from huggingface_hub import HfApi,snapshot_download
    require(HfApi(token=False).model_info(MODEL,revision=REV,token=False).sha==REV,"model revision")
    torch.set_num_threads(2);torch.manual_seed(20261204)
    start=time.perf_counter()
    root=pathlib.Path(snapshot_download(MODEL,revision=REV,token=False,allow_patterns=["config.json","generation_config.json","model.safetensors","tokenizer.json","tokenizer_config.json","merges.txt","vocab.json"]))
    config=json.loads((root/"config.json").read_text())
    require(config.get("model_type")=="qwen2" and (root/"model.safetensors").is_file(),"model config")
    hashes={}
    for f in sorted(root.iterdir()):
        if f.is_file():
            with f.open("rb") as fp:hashes[f.name]=hashlib.file_digest(fp,"sha256").hexdigest()
    tok=transformers.AutoTokenizer.from_pretrained(str(root),local_files_only=True,trust_remote_code=False)
    model=transformers.AutoModelForCausalLM.from_pretrained(str(root),local_files_only=True,trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32)
    model.eval();load=time.perf_counter()-start
    def prompt(q,parts):
        msg=[{"role":"system","content":"Answer the question accurately and concisely. Use the supplied documentation when available. Distinguish versions."},{"role":"user","content":"Evidence:\n"+"\n\n".join(parts)+"\nQuestion: "+q}]
        text=tok.apply_chat_template(msg,tokenize=False,add_generation_prompt=True)
        return tok(text,return_tensors="pt",add_special_tokens=False)
    def infer(inputs):
        n=inputs["input_ids"].shape[1];require(n<=3072,"input cap")
        start=time.perf_counter()
        with torch.inference_mode():out=model.generate(**inputs,do_sample=False,max_new_tokens=48,pad_token_id=tok.eos_token_id)
        return tok.decode(out[0,n:],skip_special_tokens=True).strip(),n,len(out[0,n:]),time.perf_counter()-start
    warm=infer(prompt("What is 2+2?",[]))[3]
    start=time.perf_counter();db=sqlite3.connect(":memory:")
    db.execute("CREATE VIRTUAL TABLE ft USING fts5(id UNINDEXED, metadata, body)")
    frames={};refs={}; costs={}
    for k,(r,b) in sorted(docs.items()):
        h=p.sha(b);refs[k]=h
        if h not in frames:
            frames[h]=(zlib.compress(b,6),len(b))
            costs[h]=8+len(p.pack([bytes.fromhex(h),p.encoded(len(b)),frames[h][0]]))
        db.execute("INSERT INTO ft VALUES(?,?,?)",(k," ".join(str(r[x]) for x in ("document","category","version_raw")),b.decode()))
    db.commit();build=time.perf_counter()-start
    rng=random.Random(20261204);rows=[]
    planned=[]
    require(len(questions)==24 and 0<=shard<4,"shard contract")
    for index,(qid,q,answer,kind) in enumerate(questions):
        order=list(ARMS);rng.shuffle(order)
        if index//6==shard:planned.append((qid,q,answer,kind,order))
    for qid,q,answer,kind,arms in planned:
        start=time.perf_counter()
        terms=sorted(set(p.tokens(q)));expr=" OR ".join('"'+t.replace('"','""')+'"' for t in terms)
        ids=[r[0] for r in db.execute("SELECT id FROM ft WHERE ft MATCH ? ORDER BY bm25(ft),id LIMIT 64",(expr,))] if expr else []
        search=time.perf_counter()-start
        start=time.perf_counter();ranked=rerank(q,ids,docs);rerank_time=time.perf_counter()-start
        for arm in arms:
            start=time.perf_counter();selected=[];parts=[];inputs=prompt(q,[])
            for k in ([] if arm=="none" else ids if arm=="flat" else ranked):
                if len(selected)>=6:break
                r,expected=docs[k];h=refs[k];blob,n=frames[h];raw=p.restore(blob,b"",h,n)
                require(raw==expected,"reconstruction")
                part=r["document"]+" | version "+r["version_raw"]+" | "+r["file_path"]+"\n"+raw.decode()
                candidate=prompt(q,parts+[part])
                if candidate["input_ids"].shape[1]<=3072:
                    selected.append(k);parts.append(part);inputs=candidate
            prep=time.perf_counter()-start
            pred,n,out,seconds=infer(inputs);em,f1=s5.metrics(pred,answer)
            rows.append(dict(qid=qid,kind=kind,arm=arm,answer=pred,reference=answer,em=em,f1=f1,input_tokens=n,output_tokens=out,
                generation_seconds=seconds,selection_seconds=prep+(0 if arm=="none" else search+(rerank_time if arm=="version" else 0)),
                payload_bytes=sum(costs[h] for h in {refs[k] for k in selected}),selected=selected,
                mentioned_versions=sorted(versions(q)),selected_versions=sorted({docs[k][0]["version_raw"] for k in selected})))
        # Atomically retain complete paired observations after every question.
        partial=checkpoint.with_suffix(".tmp")
        partial.write_bytes(p.encoded(dict(shard=shard,lock=lock,model=MODEL,revision=REV,
            model_hashes=hashes,planned_qids=[q[0] for q in planned],rows=rows))+b"\n")
        partial.replace(checkpoint)
        print("Finished paired question",len(rows)//3,"of",len(planned),"in shard",shard,flush=True)
    base={r["qid"]:r for r in rows if r["arm"]=="flat"};summary={}
    for arm in ARMS:
        rr=[r for r in rows if r["arm"]==arm]
        summary[arm]=dict(n=len(rr),em=sum(r["em"] for r in rr),mean_f1=sum(r["f1"] for r in rr)/len(rr),
            arm_only_em=sum(r["em"] and not base[r["qid"]]["em"] for r in rr),flat_only_em=sum(not r["em"] and base[r["qid"]]["em"] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("input_tokens","output_tokens","generation_seconds","selection_seconds","payload_bytes")})
    return dict(scope="six-question shard of fixed 24-question diagnostic; lexical answer metrics only; no gold evidence labels",
        shard=shard,planned_qids=[q[0] for q in planned],all_qids=[q[0] for q in questions],
        lock=lock,model=MODEL,revision=REV,model_hashes=hashes,torch=torch.__version__,transformers=transformers.__version__,load_seconds=load,warm_seconds=warm,
        build_seconds=build,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,qa_counts=counts,summary=summary,rows=rows)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true");ap.add_argument("--shard",type=int,choices=range(4));args=ap.parse_args()
    smoke()
    if args.smoke:return
    require(args.shard is not None,"shard required")
    out=pathlib.Path("evidence/hecg9/results.json");out.parent.mkdir(parents=True,exist_ok=True)
    expected=json.loads((pathlib.Path(__file__).resolve().parents[2]/"research/hecg-phase8/dataset_lock.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        paths,lock=s8.acquire(tmp,expected["revision"]);require(lock==expected,"source lock")
        questions,counts=qa(paths[s8.FILES[1]])
        result=run(s8.load(paths[s8.FILES[0]]),questions,lock,counts,args.shard,out.parent/"checkpoint.json")
    out=pathlib.Path("evidence/hecg9/results.json");out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(p.encoded(result)+b"\n");print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))
if __name__=="__main__":main()
