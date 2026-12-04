"""Frozen generative reader diagnostic, not a held-out evaluation."""
import argparse
import collections
import hashlib
import json
import pathlib
import platform
import random
import re
import resource
import string
import time
import urllib.request
import hecg_phase1 as p
import hecg_phase3 as s3
import hecg_phase4 as s4

MODEL="Qwen/Qwen2.5-0.5B-Instruct"
REV="c89bee90d9f811437d9735454613c35b4a3c4dc8"
ARMS=("none","full","lexical768","dp_shared768","gold_oracle")

def normalize(x):
    x="".join(c for c in x.lower() if c not in string.punctuation)
    return " ".join(re.sub(r"\b(a|an|the)\b"," ",x).split())

def metrics(pred,ref):
    a,b=normalize(pred),normalize(ref)
    em=int(a==b)
    if (a in ("yes","no","noanswer") or b in ("yes","no","noanswer")) and a!=b:
        return em,0.
    x,y=a.split(),b.split()
    if not x or not y:
        return em,float(x==y)
    common=sum((collections.Counter(x)&collections.Counter(y)).values())
    return em,2*common/(len(x)+len(y))

def smoke():
    assert metrics("The United States.","United States")== (1,1.)
    assert metrics("yes","no")==(0,0.)
    assert metrics("New York City","New York")== (0,.8)
    print("Reader scoring smoke passed")

def run(records):
    import torch
    import transformers
    from huggingface_hub import HfApi, snapshot_download
    if HfApi().model_info(MODEL,revision=REV).sha!=REV:
        raise ValueError("model revision mismatch")
    torch.set_num_threads(2)
    torch.manual_seed(20261204)
    load_start=time.perf_counter()
    snapshot=pathlib.Path(snapshot_download(MODEL,revision=REV,allow_patterns=[
        "config.json","generation_config.json","tokenizer.json","tokenizer_config.json",
        "vocab.json","merges.txt","model.safetensors"],token=False))
    config=json.loads((snapshot/"config.json").read_text())
    if config.get("model_type")!="qwen2" or config.get("architectures")!=["Qwen2ForCausalLM"]:
        raise ValueError("pinned model configuration mismatch")
    if not (snapshot/"model.safetensors").is_file():
        raise ValueError("missing pinned weights")
    model_hashes={}
    for file in sorted(snapshot.iterdir()):
        if file.is_file():
            with file.open("rb") as stream:
                model_hashes[file.name]=hashlib.file_digest(stream,"sha256").hexdigest()
    tokenizer=transformers.AutoTokenizer.from_pretrained(str(snapshot),local_files_only=True,trust_remote_code=False)
    model=transformers.AutoModelForCausalLM.from_pretrained(str(snapshot),local_files_only=True,
        trust_remote_code=False,use_safetensors=True,torch_dtype=torch.float32)
    model.eval()
    load_seconds=time.perf_counter()-load_start
    def infer(q,ctx):
        messages=[{"role":"system","content":"Answer the question with a short answer only. Use the supplied evidence if available. For yes/no questions answer yes or no."},
                  {"role":"user","content":"Evidence:\n"+ctx+"\nQuestion: "+q+"\nAnswer:"}]
        text=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        inputs=tokenizer(text,return_tensors="pt",add_special_tokens=False)
        n=inputs["input_ids"].shape[1]
        if n>4096:
            raise ValueError("input exceeds frozen cap")
        start=time.perf_counter()
        with torch.inference_mode():
            output=model.generate(**inputs,do_sample=False,max_new_tokens=24,
                pad_token_id=tokenizer.eos_token_id)
        elapsed=time.perf_counter()-start
        generated=output[0,n:]
        return tokenizer.decode(generated,skip_special_tokens=True).strip(),n,len(generated),elapsed
    warm=infer("What is two plus two?","")
    start=time.perf_counter()
    docs,queries,rejected=s3.materialize(records,128)
    store=s3.Store(docs)
    state=p.build({i:(title,b" ".join(ss)) for i,(title,ss) in docs.items()})
    answers={r["_id"]:r["answer"] for r in records}
    build_seconds=time.perf_counter()-start
    rng=random.Random(20261204)
    rows=[]
    for qid,q,gold in queries[:24]:
        start=time.perf_counter()
        topdocs,_,_,_=p.rank(state,q,"zlib_flat",10)
        vals,lexical,tokens,bydoc=s4.features(q,topdocs,docs)
        full=tuple(k for ks in bydoc.values() for k in ks)
        shared_prep=time.perf_counter()-start
        start=time.perf_counter()
        lex=sorted(full,key=lambda k:(-lexical[k],k))
        compact=s4.pack_greedy(lex,tokens,768)
        lex_sec=shared_prep+time.perf_counter()-start
        start=time.perf_counter()
        _,_,selected=s4.dp(s4.options(store,vals,tokens,bydoc,"shared"),768)
        dp_sec=shared_prep+time.perf_counter()-start
        choices={"none":((),0.),"full":(full,shared_prep),"lexical768":(compact,lex_sec),
                 "dp_shared768":(selected,dp_sec),"gold_oracle":(tuple(sorted(gold)),None)}
        order=list(ARMS)
        rng.shuffle(order)
        for arm in order:
            keys,selection=choices[arm]
            unique=set(keys)
            doc_order=topdocs+[i for i in sorted({i for i,j in unique}) if i not in topdocs]
            start=time.perf_counter()
            blocks=[]
            for i in doc_order:
                ss=[]
                for k in sorted(k for k in unique if k[0]==i):
                    raw=store.read(store.receipt(k),True)
                    if raw!=docs[i][1][k[1]]:
                        raise ValueError("source mismatch")
                    ss.append(raw.decode())
                if ss:
                    blocks.append(docs[i][0]+": "+" ".join(ss))
            ctx="\n\n".join(blocks)
            reconstruction=time.perf_counter()-start
            pred,n,out,elapsed=infer(q,ctx)
            em,f1=metrics(pred,str(answers[qid]))
            rows.append(dict(qid=qid,arm=arm,answer=pred,reference=answers[qid],em=em,f1=f1,
                complete=gold<=unique,found=len(gold&unique),gold=len(gold),input_tokens=n,
                output_tokens=out,selection_seconds=selection,reconstruction_seconds=reconstruction,
                generation_seconds=elapsed,shared_payload_bytes=store.cost(unique,True),
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,keys=keys))
        print("Finished paired query",len(rows)//len(ARMS),flush=True)
    summary={}
    base={r["qid"]:r for r in rows if r["arm"]=="full"}
    for arm in ARMS:
        rr=[r for r in rows if r["arm"]==arm]
        summary[arm]={"n":len(rr),"em":sum(r["em"] for r in rr),"mean_f1":sum(r["f1"] for r in rr)/len(rr),
            "complete":sum(r["complete"] for r in rr),"em_and_complete":sum(r["em"] and r["complete"] for r in rr),
            "arm_only_em":sum(r["em"] and not base[r["qid"]]["em"] for r in rr),
            "full_only_em":sum(not r["em"] and base[r["qid"]]["em"] for r in rr),
            **{k:sum(r[k] for r in rr) for k in ("input_tokens","output_tokens","reconstruction_seconds","generation_seconds","shared_payload_bytes")},
            "selection_seconds":None if arm=="gold_oracle" else sum(r["selection_seconds"] for r in rr)}
    return dict(scope="exposed 24-query development diagnostic; no training or inference-cost generalization",
        model=MODEL,revision=REV,model_file_sha256=model_hashes,torch=torch.__version__,transformers=transformers.__version__,
        machine=platform.machine(),processor=platform.processor(),threads=torch.get_num_threads(),
        load_seconds=load_seconds,warmup_seconds=warm[3],build_seconds=build_seconds,
        peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        generation=store.generation,dataset_sha256=p.DIGEST,summary=summary,rows=rows)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--smoke",action="store_true")
    args=ap.parse_args()
    smoke()
    if args.smoke:return
    with urllib.request.urlopen(p.URL,timeout=90) as response:
        raw=response.read(p.SIZE+1)
    if len(raw)!=p.SIZE or hashlib.sha256(raw).hexdigest()!=p.DIGEST:
        raise ValueError("dataset identity")
    result=run(json.loads(raw))
    out=pathlib.Path("evidence/hecg5/results.json")
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))

if __name__=="__main__":main()
