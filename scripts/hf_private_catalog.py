"""Aggregate-only private HF catalog; no secret required for --smoke."""
import argparse
import json
import os
import re
from pathlib import Path

OWNER="Satwik-P28"
TARGET=OWNER+"/CDG"
SOURCES=(OWNER+"/cdg-ml-training",OWNER+"/cdg-temporal-corpus")
NAME="catalog/inventory.json"
def require(ok,msg):
    if not ok:
        raise ValueError(msg)
def private(api,repo):
    info=api.dataset_info(repo)
    require(info.private is True and info.id.casefold()==repo.casefold(),"private repository identity")
    require(bool(re.fullmatch("[0-9a-f]{40}",info.sha or "")),"immutable repository revision")
    return info
def inventory(api):
    dest=private(api,TARGET)
    entries=[]
    for repo in SOURCES:
        info=private(api,repo)
        count=total=0
        for n,f in enumerate(api.list_repo_tree(repo,repo_type="dataset",revision=info.sha,recursive=True),1):
            require(n<=100000,"inventory entry limit")
            size=getattr(f,"size",None)
            if size is None:continue
            require(type(size) is int and size>=0,"invalid file size")
            if f.path in (".gitattributes","README.md"):continue
            count+=1;total+=size
        entries.append(dict(repo=repo,revision=info.sha,files_excluding_root_readme_and_attributes=count,
                            logical_file_bytes=total))
    body=(json.dumps(dict(schema="cdg-private-catalog-v1",datasets=entries,
        scope="Logical current revision file sizes, not processed source bytes, unique backend storage or training row count."),
        sort_keys=True,indent=2)+"\n").encode()
    return dest,entries,body
def publish(api,download,operation):
    require(api.whoami()["name"].casefold()==OWNER.casefold(),"unexpected token identity")
    dest,entries,body=inventory(api)
    if api.file_exists(TARGET,NAME,repo_type="dataset",revision=dest.sha) and download(dest.sha)==body:
        return entries,False
    # Recheck immediately before write; the Hub has no atomic visibility condition.
    # Owner must keep repository private throughout publication.
    require(private(api,TARGET).sha==dest.sha,"target revision changed")
    result=api.create_commit(repo_id=TARGET,repo_type="dataset",revision="main",parent_commit=dest.sha,
        operations=[operation(path_in_repo=NAME,path_or_fileobj=body)],
        commit_message="Update aggregate CDG dataset inventory")
    require(bool(re.fullmatch("[0-9a-f]{40}",result.oid or "")),"invalid commit receipt")
    # Recheck privacy and identity before reading the new immutable revision.
    private(api,TARGET)
    require(download(result.oid)==body,"catalog readback mismatch")
    return entries,True

def smoke():
    from types import SimpleNamespace as NS
    class Fake:
        def __init__(self):
            self.public=None;self.payload=None;self.writes=0;self.corrupt=False;self.flip=False
        def whoami(self):return {"name":OWNER}
        def dataset_info(self,r):return NS(id=r,private=r!=self.public,sha="a"*40 if not self.writes or r!=TARGET else "b"*40)
        def list_repo_tree(self,r,**kw):
            require(kw["revision"]=="a"*40,"unversioned listing")
            return [NS(path="README.md",size=99),NS(path="folder"),NS(path="folder/a",size=7),NS(path="b",size=13)]
        def file_exists(self,*a,**kw):
            if self.flip:self.public=TARGET
            return self.payload is not None
        def create_commit(self,**kw):
            require(kw["parent_commit"]=="a"*40,"parent mismatch")
            self.payload=kw["operations"][0]["path_or_fileobj"];self.writes+=1
            return NS(oid="b"*40)
        def download(self,rev):return b"bad" if self.corrupt else self.payload
    a=Fake()
    rows,changed=publish(a,a.download,lambda **kw:kw)
    require(changed and all(r["logical_file_bytes"]==20 and r["files_excluding_root_readme_and_attributes"]==2 for r in rows),"aggregate mismatch")
    require(not publish(a,a.download,lambda **kw:kw)[1] and a.writes==1,"idempotence")
    for public in (TARGET,*SOURCES):
        a=Fake();a.public=public
        try:publish(a,a.download,lambda **kw:kw)
        except ValueError:pass
        else:raise AssertionError("public repo accepted")
        require(a.writes==0,"unsafe write")
    a=Fake();a.flip=True
    try:publish(a,a.download,lambda **kw:kw)
    except ValueError:pass
    else:raise AssertionError("visibility change accepted")
    require(a.writes==0,"unsafe write after visibility change")
    a=Fake();a.corrupt=True
    try:publish(a,a.download,lambda **kw:kw)
    except ValueError:pass
    else:raise AssertionError("bad readback accepted")
    print("Catalog offline controls passed: counts, idempotence, 3 privacy rejections, corrupted readback")
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--smoke",action="store_true");args=ap.parse_args()
    if args.smoke:smoke();return
    from huggingface_hub import HfApi,CommitOperationAdd,hf_hub_download
    token=os.environ.get("HF_TOKEN")
    require(bool(token),"missing HF_TOKEN")
    api=HfApi(endpoint="https://huggingface.co",token=token)
    def download(rev):
        path=hf_hub_download(repo_id=TARGET,repo_type="dataset",revision=rev,filename=NAME,token=token,force_download=True)
        return Path(path).read_bytes()
    rows,changed=publish(api,download,CommitOperationAdd)
    print("Private catalog published and verified" if changed else "Catalog unchanged and verified")
    for r in rows:print(r["repo"],r["files_excluding_root_readme_and_attributes"],r["logical_file_bytes"])
if __name__=="__main__":main()
