"""Read-only audit of exact hosted evidence. No re-tuning or replacement."""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import statistics
import subprocess
import zipfile

HERE=Path(__file__).resolve().parent
REGISTER=json.loads((HERE/"artifact-register.json").read_text())
REPO="Satwik-P28/cdg-evidence-retrieval"
MAX_ZIP=16*1024*1024
MAX_MEMBER=32*1024*1024
MAX_TOTAL=64*1024*1024

def require(ok,msg):
    if not ok:raise ValueError(msg)

def sha(b):return hashlib.sha256(b).hexdigest()

def parse(raw):
    def pairs(items):
        out={}
        for k,v in items:
            require(k not in out,"duplicate JSON key")
            out[k]=v
        return out
    return json.loads(raw,object_pairs_hook=pairs)

def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True,allow_nan=False).encode("ascii")

def unpack(raw):
    require(len(raw)<=MAX_ZIP,"archive size cap")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows=z.infolist()
        require(0<len(rows)<=32,"archive member count")
        require(sum(x.file_size for x in rows)<=MAX_TOTAL,"archive expansion cap")
        out={}
        for x in rows:
            name=x.filename
            require(re.fullmatch(r"[A-Za-z0-9_.-]+",name) and name not in (".","..") and name not in out,"unexpected member path or duplicate")
            require(not x.is_dir() and (x.external_attr>>16)&0o170000 != 0o120000,"invalid archive member")
            require(x.file_size<=MAX_MEMBER,"member size cap")
            out[name]=z.read(x)
    return out

def check_manifest(members,name,required=None):
    lines=members[name].decode("ascii").splitlines()
    found=set()
    for line in lines:
        parts=line.split()
        require(len(parts)==2,"checksum line")
        digest,member=parts
        if member.startswith("./"):member=member[2:]
        require(member in members and member!=name and member not in found,"invalid checksum member")
        require(re.fullmatch("[0-9a-f]{64}",digest) and sha(members[member])==digest,"member digest mismatch")
        found.add(member)
    if required is not None:require(found==set(required),"incomplete member coverage")
    return found

def acquire(entry,destination):
    path=destination/(str(entry["artifact_id"])+".zip")
    if not path.exists():
        token=os.environ["GH_TOKEN"]
        subprocess.run(["curl","--silent","--show-error","--fail","--location","--max-time","120","--retry","2",
                        "--max-filesize",str(MAX_ZIP),"-H","Authorization: Bearer "+token,
                        "-H","Accept: application/vnd.github+json",
                        f"https://api.github.com/repos/{REPO}/actions/artifacts/{entry['artifact_id']}/zip","-o",str(path)],check=True)
    raw=path.read_bytes()
    require(sha(raw)==entry["sha256"],f"archive hash mismatch {entry['artifact_id']}")
    members=unpack(raw)
    if "SHA256SUMS" in members:
        covered=check_manifest(members,"SHA256SUMS")
        if "VERIFICATION_SHA256SUMS" in members:
            covered|=check_manifest(members,"VERIFICATION_SHA256SUMS")
        require(set(members)-covered<={"SHA256SUMS","VERIFICATION_SHA256SUMS"},"uncovered member")
    else:
        require(set(members)=={"summary.json"},"missing member manifest")
    return members

def paired(records,summary):
    expected={(c,s) for c in ("cpython","bips") for s in (130,131,132,133,134,135,136)}
    rows={}
    for r in records:
        key=r["corpus"],r["seed"]
        require(key in expected and key not in rows and not r["validation_errors"],"paired coverage")
        rows[key]=r
    require(set(rows)==expected and summary["complete"],"paired sample incomplete")
    pvalues={}
    for c in ("cpython","bips"):
        s=summary["corpora"][c]
        rr=[rows[c,k] for k in sorted(k for cc,k in expected if cc==c)]
        require(len({r["manifest_sha256"] for r in rr})==1,"inconsistent paired manifests")
        reported={x["seed"]:x for x in s["runs"]}
        require(len(reported)==7,"reported seed coverage")
        ratios=[]
        for r in rr:
            require(sha(canonical(r["manifest"]))==r["manifest_sha256"],"paired manifest hash")
            pol=r["result"]["policies"];a,b=pol["bounded_anchor"],pol["prev_budget"]
            ratio=a["source_lookup"]["median_us"]/b["source_lookup"]["median_us"]
            saving=1-a["sqlite_bytes"]/b["sqlite_bytes"]
            t=reported[r["seed"]]
            require(math.isclose(ratio,t["source_lookup_ratio"],rel_tol=1e-14) and math.isclose(saving,t["storage_reduction_vs_matched_budget"],rel_tol=1e-14),"paired effect mismatch")
            require(t["archive_bytes"]=={k:v["sqlite_bytes"] for k,v in pol.items()},"paired bytes mismatch")
            require(t["decode_amplification"]=={k:v["decode_amplification"] for k,v in pol.items()},"paired decode mismatch")
            ratios.append(ratio)
        n=len(ratios);wins=sum(x<1.1 for x in ratios)
        p=sum(math.comb(n,i) for i in range(wins,n+1))/2**n
        require(wins==s["within_10pct_margin_strict"] and p==s["sign_test_one_sided_p"],"sign test mismatch")
        require(statistics.median(ratios)==s["median_ratio_of_run_medians"] and [min(ratios),max(ratios)]==s["exact_order_statistic_interval"],"effect interval mismatch")
        pvalues[c]=p
    running=0
    for i,c in enumerate(sorted(pvalues,key=lambda c:(pvalues[c],c))):
        running=max(running,min(1,(2-i)*pvalues[c]))
        require(running==summary["corpora"][c]["holm_adjusted_p"],"Holm mismatch")
    return {"jobs":len(rows),"independent_arithmetic":True,"holm_verified":True}

def external(records,summary):
    require(not summary["complete"] and summary["missing"]==["django"],"original incomplete outcome changed")
    rows={r["corpus"]:r for r in records}
    require(len(records)==3 and set(rows)=={"julia","curl","postgres"},"external coverage")
    for c,r in rows.items():
        require(sha(canonical(r["manifest"]))==r["manifest_sha256"],"external manifest digest")
        p=r["result"]["policies"];s=summary["families"][c]
        require(r["manifest_sha256"]==s["manifest_sha256"],"external identity")
        for arm,x in s["metrics"].items():
            require(all(p[arm][k]==v for k,v in x.items()),"external metric mismatch")
        require(1-p["bounded_anchor"]["sqlite_bytes"]/p["prev_budget"]["sqlite_bytes"]==s["reduction_vs_matched_budget"],"external matched effect")
        require(1-p["bounded_anchor"]["sqlite_bytes"]/p["snapshot"]["sqlite_bytes"]==s["reduction_vs_snapshot"],"external snapshot effect")
    require(summary["families"]["postgres"]["reduction_vs_matched_budget"]<.10,"negative result missing")
    return {"successful_families":3,"missing":["django"],"postgres_primary_gate":False,"population_inference":None}

def r129(members):
    a,b=parse(members["reference.json"]),parse(members["fresh.json"])
    c=parse(members["comparison.json"])
    require(a["manifest"]==b["manifest"] and sha(canonical(a["manifest"]))==a["manifest_sha256"]==b["manifest_sha256"],"R129 manifest")
    require(c["physical_layout_equal"] and c["semantic_and_payload_reproduction"] and c["negative_controls_rejected"]==4,"R129 reproduction gate")
    timing={"append","source_lookup","warm_rank","warm_receipt"}
    for k in a["result"]:
        if k=="policies":
            for arm,p in a["result"][k].items():
                require(set(p)==set(b["result"][k][arm]),"R129 fields")
                require(all(v==b["result"][k][arm][name] for name,v in p.items() if name not in timing),"R129 deterministic mismatch")
        else:require(a["result"][k]==b["result"][k],"R129 top-level mismatch")
    return {"corpus":a["corpus"],"exact_deterministic_replay":True,"revisions":a["result"]["revisions"]}

def main():
    p=argparse.ArgumentParser();p.add_argument("directory",type=Path);a=p.parse_args()
    a.directory.mkdir(parents=True,exist_ok=True)
    require(len(REGISTER)==24 and len({e["artifact_id"] for e in REGISTER})==24,"register coverage")
    all_members={}
    for entry in REGISTER:all_members[entry["artifact_id"]]=acquire(entry,a.directory)
    groups={}
    for entry in REGISTER:groups.setdefault(entry["run_id"],[]).append((entry,all_members[entry["artifact_id"]]))
    stat=groups[47477271157];ext=groups[47477603502]
    stat_summary=next(parse(m["summary.json"]) for e,m in stat if "summary.json" in m)
    ext_summary=next(parse(m["summary.json"]) for e,m in ext if "summary.json" in m)
    require(stat_summary==parse((HERE/"statistical-summary.json").read_bytes()),"durable stat summary mismatch")
    require(ext_summary==parse((HERE/"external-summary.json").read_bytes()),"durable external summary mismatch")
    pair=paired([parse(m["run.json"]) for e,m in stat if "run.json" in m],stat_summary)
    outside=external([parse(m["result.json"]) for e,m in ext if "result.json" in m],ext_summary)
    first=groups[47475968426][0][1];second=groups[47476361844][0][1]
    require(first["costs.json"]==second["costs.json"] and first["results.json"]==second["results.json"],"anchor byte replay")
    orig=[r129(m) for e,m in groups[47476782062]]
    report={"archives_verified":len(all_members),"original_anchor_byte_replay":True,"r129":orig,"paired":pair,"external":outside,
            "scope":"Read-only artifact reanalysis. Does not independently obtain source bytes or establish human reproduction."}
    (a.directory/"audit.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,sort_keys=True))

if __name__=="__main__":main()
