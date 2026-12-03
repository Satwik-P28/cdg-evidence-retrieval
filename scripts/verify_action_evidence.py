#!/usr/bin/env python3
"""Read-only binding of an evidence bundle to actual GitHub Actions metadata.

Do not execute candidate code or extract the archive. Require an explicitly
expected head, run, workflow, job, step and named artifact; obtain its digest
from GitHub, verify bytes and execution revision relationship. This is not
an attestation, job-specific cryptographic artifact authorship, private
holdout, or independent scientific evaluation. Trust GitHub metadata and
the evaluator's reviewed revision.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile
import io
from audit_evidence_bundle import audit,MAX_BYTES

REPO="Satwik-P28/cdg-evidence-retrieval"
SHA=re.compile(r"[0-9a-f]{40}")
DIGEST=re.compile(r"sha256:([0-9a-f]{64})")
def require(ok,m):
    if not ok:raise ValueError(m)
def pos(v):return type(v) is int and v>0
def exact_sha(v):return isinstance(v,str) and SHA.fullmatch(v) is not None

def validate_spec(s):
    require(set(s)=={"run","job","artifact","head","workflow","workflow_id","job_name","step","artifact_name"},"wrong spec fields")
    for k in ("run","job","artifact","workflow_id"):require(pos(s[k]),"invalid "+k)
    require(exact_sha(s["head"]),"invalid expected head")
    require(isinstance(s["workflow"],str) and re.fullmatch(r"\.github/workflows/[a-zA-Z0-9_-]+\.ya?ml",s["workflow"]),"invalid workflow")
    for k in ("job_name","step","artifact_name"):
        require(isinstance(s[k],str) and 0<len(s[k])<=256 and "\n" not in s[k],"invalid "+k)

def bind(s,run,job,artifact):
    validate_spec(s)
    require(run.get("id")==s["run"] and run.get("workflow_id")==s["workflow_id"],"run/workflow ID mismatch")
    require(run.get("path","").split("@",1)[0]==s["workflow"],"workflow path mismatch")
    require(run.get("head_sha")==s["head"],"run candidate mismatch")
    require(run.get("repository",{}).get("full_name","").lower()==REPO.lower(),"run repository mismatch")
    require(run.get("head_repository",{}).get("full_name","").lower()==REPO.lower(),"unexpected candidate repository")
    require(run.get("status")=="completed" and run.get("conclusion")=="success","run not successful")
    require(job.get("id")==s["job"] and job.get("run_id")==s["run"],"job/run mismatch")
    require(job.get("name")==s["job_name"] and job.get("status")=="completed" and job.get("conclusion")=="success","job identity/status mismatch")
    steps=[x for x in job.get("steps",[]) if x.get("name")==s["step"]]
    require(len(steps)==1 and steps[0].get("status")=="completed" and steps[0].get("conclusion")=="success","expected experiment step did not execute successfully")
    require(artifact.get("id")==s["artifact"] and artifact.get("name")==s["artifact_name"],"artifact identity mismatch")
    require(artifact.get("expired") is False and pos(artifact.get("size_in_bytes")) and artifact["size_in_bytes"]<=MAX_BYTES,"expired/oversized artifact")
    identity=artifact.get("workflow_run",{})
    require(identity.get("id")==s["run"] and identity.get("head_sha")==s["head"],"artifact run/head mismatch")
    require(identity.get("repository_id")==run["repository"]["id"] and identity.get("head_repository_id")==run["head_repository"]["id"],"artifact repository mismatch")
    digest=DIGEST.fullmatch(artifact.get("digest",""))
    require(digest is not None,"missing trusted artifact digest")
    return digest.group(1)

def get(endpoint):
    # Only fixed repository paths and validated IDs passed to gh, no shell.
    return json.loads(subprocess.check_output(["gh","api","--method","GET",endpoint]))

def live(s,out):
    validate_spec(s);prefix="repos/"+REPO
    run=get(f"{prefix}/actions/runs/{s['run']}")
    job=get(f"{prefix}/actions/jobs/{s['job']}")
    artifact=get(f"{prefix}/actions/artifacts/{s['artifact']}")
    expected=bind(s,run,job,artifact)
    attempt=run.get("run_attempt")
    require(pos(attempt),"missing run attempt")
    # Check actual attempt membership (not just a user-supplied old job).
    jobs=get(f"{prefix}/actions/runs/{s['run']}/attempts/{attempt}/jobs?per_page=100")
    require(any(x.get("id")==s["job"] for x in jobs.get("jobs",[])),"job not in current run attempt")
    blob=subprocess.check_output(["gh","api","--method","GET",f"{prefix}/actions/artifacts/{s['artifact']}/zip"])
    require(len(blob)<=MAX_BYTES and hashlib.sha256(blob).hexdigest()==expected,"downloaded artifact digest mismatch")
    # Inspect exact execution.txt only after the external digest check. Limit
    # decompression and reject duplicate file names before reading.
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        entries=z.infolist()
        matches=[i for i in entries if i.filename=="execution.txt"]
        require(len(matches)==1 and matches[0].file_size==41,"invalid execution marker")
        raw=z.read(matches[0])
        execution=raw.decode("ascii").strip()
    require(exact_sha(execution) and raw==execution.encode()+b"\n","invalid execution revision")
    commit=get(f"{prefix}/git/commits/{execution}")
    require(commit.get("sha")==execution,"execution commit unavailable")
    parents=[p.get("sha") for p in commit.get("parents",[])]
    if execution!=s["head"]:
        require(run.get("event")=="pull_request" and len(parents)==2 and s["head"] in parents,"execution not candidate or PR merge of candidate")
    report=audit(blob,expected,execution)
    report.update({"spec":s,"run_attempt":attempt,"execution_parents":parents,
                   "event":run["event"],"scope":"trusted GitHub metadata and exact bytes, not scientific truth or job-specific cryptographic authorship"})
    out.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    return report

def controls():
    s=dict(run=1,job=2,artifact=3,head="a"*40,workflow=".github/workflows/example.yml",
           workflow_id=4,job_name="test",step="evaluate",artifact_name="evidence")
    repo=dict(full_name=REPO,id=9)
    run=dict(id=1,workflow_id=4,path=s["workflow"],head_sha=s["head"],repository=repo,head_repository=repo,status="completed",conclusion="success")
    job=dict(id=2,run_id=1,name="test",status="completed",conclusion="success",steps=[dict(name="evaluate",status="completed",conclusion="success")])
    art=dict(id=3,name="evidence",expired=False,size_in_bytes=100,digest="sha256:"+"c"*64,
             workflow_run=dict(id=1,head_sha=s["head"],repository_id=9,head_repository_id=9))
    require(bind(s,run,job,art)=="c"*64,"positive metadata fixture failed")
    mutations=[
        (0,"head","b"*40),(0,"run",11),(0,"job",12),(0,"artifact",13),(0,"workflow_id",14),
        (1,"path",".github/workflows/other.yml"),(1,"head_sha","b"*40"),(1,"conclusion","failure"),
        (1,"status","in_progress"),(1,"head_repository",dict(full_name="other/repo",id=10)),
        (2,"run_id",11),(2,"name","other"),(2,"conclusion","skipped"),(2,"steps",[]),
        (2,"steps",[dict(name="evaluate",status="completed",conclusion="skipped")]),
        (2,"steps",[dict(name="evaluate",status="completed",conclusion="success")]*2),
        (3,"expired",True),(3,"name","other"),(3,"digest","sha256:invalid"),
        (3,"workflow_run",dict(id=2,head_sha=s["head"],repository_id=9,head_repository_id=9)),
        (3,"workflow_run",dict(id=1,head_sha="b"*40,repository_id=9,head_repository_id=9)),
        (3,"workflow_run",dict(id=1,head_sha=s["head"],repository_id=10,head_repository_id=9)),
    ]
    for i,k,v in mutations:
        args=copy.deepcopy([s,run,job,art]);args[i][k]=v
        try:bind(*args)
        except ValueError:continue
        raise AssertionError((i,k,v))
    return {"positive":1,"rejected_metadata_mutations":len(mutations)}

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--spec",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();checks=controls()
    print(json.dumps(checks,sort_keys=True))
    report=live(json.loads(a.spec.read_text()),a.out)
    print(json.dumps(report,sort_keys=True))
