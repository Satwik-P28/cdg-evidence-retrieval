"""Catalog large public datasets without mirroring their raw text.
Pin source revisions and per-file LFS digests. Public sources only.
Historical datasets containing non-article pages remain catalog-only.
"""
import hashlib,json,re
from pathlib import Path
from huggingface_hub import HfApi
SOURCES=(
 ("wikimedia/structured-wikipedia","cc-by-sa-4.0","static article snapshots",True),
 ("Ti-Ma/wikipedia_2020","cc-by-sa-3.0","historical year-end snapshots; namespace filtering required",False),
 ("Ti-Ma/wikipedia_2021","cc-by-sa-3.0","historical year-end snapshots; namespace filtering required",False),
)
TARGET=50_000_000_000
def canonical(x):return json.dumps(x,sort_keys=True,separators=(",",":")).encode()
def run():
    api=HfApi();sources=[];files=[]
    for repo,license,role,approved in SOURCES:
        info=api.dataset_info(repo,files_metadata=True,token=False)
        if info.private or info.gated or not re.fullmatch("[0-9a-f]{40}",info.sha):raise ValueError("source identity")
        card=info.card_data
        if not card or card.license!=license:raise ValueError("source license changed "+repo)
        entries=[]
        for f in info.siblings:
            if not f.rfilename.endswith((".parquet",) if approved else (".arrow",".parquet")):continue
            lfs=f.lfs
            if not lfs or not re.fullmatch("[0-9a-f]{64}",lfs.sha256) or f.size!=lfs.size or not 0<f.size<=(1_000_000_000 if approved else 5_000_000_000):
                raise ValueError("unsupported shard metadata "+repo)
            e={"repo":repo,"revision":info.sha,"path":f.rfilename,"bytes":f.size,"sha256":lfs.sha256,"license":license,"processing_approved":approved}
            entries.append(e)
        if not entries:raise ValueError("no supported data files "+repo)
        entries.sort(key=lambda e:e["path"])
        sources.append({"repo":repo,"revision":info.sha,"license":license,"role":role,"files":len(entries),"bytes":sum(e["bytes"] for e in entries),"processing_approved":approved})
        files.extend(entries)
    # Target represents bytes of pinned public files, not private bytes or downloaded bytes.
    available=sum(e["bytes"] for e in files)
    approved=sum(e["bytes"] for e in files if e["processing_approved"])
    if available<TARGET:raise ValueError("catalog below requested target")
    result={"schema":"cdg-bulk-public-source-catalog-v1","target_bytes":TARGET,
            "catalogued_bytes":available,"approved_static_bytes":approved,"sources":sources,"files":files,
            "policy":"Public source references only; no raw mirroring. Historical snapshots require namespace, attribution and join validation before processing. Static source is not temporal history. No claim of downloaded or trained bytes."}
    Path("evidence").mkdir(exist_ok=True)
    b=canonical(result)+b"\n";Path("evidence/catalog.json").write_bytes(b)
    print(json.dumps({k:v for k,v in result.items() if k!="files"}|{"catalog_sha256":hashlib.sha256(b).hexdigest()},sort_keys=True))
if __name__=="__main__":run()
