#!/usr/bin/env python3
"""Read-only deterministic research integration planner.

An exact-head queue, expected workflow set and bounded review slots are
explicit policy inputs. No write token, merge, dispatch, rerun, or candidate
execution. A review suggestion is NOT approval. A pinned human/AI audit
receipt is a pointer to a review record, not an authenticated scientific
claim. Metadata is refreshed on each invocation and never reused across
candidate heads.
"""
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import itertools

REPO="Satwik-P28/cdg-evidence-retrieval"
SHA=re.compile(r"[0-9a-f]{40}")
ORDER={"REPAIR":0,"RECONCILE":1,"AUDIT":2,"REVIEW":3}
def require(x,msg):
    if not x:raise ValueError(msg)
def pos(x):return type(x) is int and x>0
def exact(x):return isinstance(x,str) and SHA.fullmatch(x) is not None
def gh(path):
    return json.loads(subprocess.check_output(["gh","api","--method","GET",path],timeout=30))
def collection(data,key):
    rows=data[key]
    require(isinstance(rows,list) and data["total_count"]==len(rows),"incomplete API page; fail closed")
    return rows

def classify(spec,required,pr,runs,jobs,receipt):
    head=spec["head"]
    result={"pr":spec["pr"],"expected_head":head,"observed_head":pr.get("head",{}).get("sha")}
    def stop(state,reason,**kw):return {**result,"state":state,"reason":reason,**kw}
    if pr.get("merged") is True:return stop("DONE","already merged; never repeat")
    if pr.get("state")!="open":return stop("CLOSED","not open")
    if result["observed_head"]!=head:return stop("RECONCILE","head moved; new evidence/queue entry required")
    if (pr.get("base",{}).get("ref")!="main" or
        pr.get("base",{}).get("repo",{}).get("full_name","").lower()!=REPO.lower() or
        pr.get("head",{}).get("repo",{}).get("full_name","").lower()!=REPO.lower()):
        return stop("RECONCILE","unexpected base or head repository")
    names=set(required)|{spec["workflow"]}
    selected={}
    for name in sorted(names):
        matches=[r for r in runs if r.get("name")==name and r.get("head_sha")==head and r.get("event")=="pull_request"]
        if len({r.get("workflow_id") for r in matches})>1:
            return stop("RECONCILE","ambiguous workflow identity",workflow=name)
        if matches:
            selected[name]=max(matches,key=lambda r:(r["run_number"],r.get("run_attempt",1),r["id"]))
    missing=sorted(names-set(selected))
    failures=sorted(n for n,r in selected.items() if r["status"]=="completed" and r.get("conclusion")!="success")
    pending=sorted(n for n,r in selected.items() if r["status"]!="completed")
    result["checks"]={"expected":len(names),"observed":len(selected),"missing":missing,
                      "pending":pending,"failed":failures}
    if failures:return stop("REPAIR","completed non-successful workflow; inspect job",workflows=failures)
    target=selected.get(spec["workflow"])
    if not target or target.get("status")!="completed":return stop("WAIT","dedicated experiment not complete")
    if target.get("id")!=spec["run"]:return stop("RECONCILE","new target run; review exact evidence instead of reusing receipt")
    if not jobs or len(jobs)!=spec["jobs"]:return stop("AUDIT","target job list absent or wrong cardinality")
    for job in jobs:
        matches=[s for s in job.get("steps",[]) if s.get("name")==spec["step"]]
        if (job.get("run_id")!=target["id"] or job.get("status")!="completed" or
            job.get("conclusion")!="success" or len(matches)!=1 or
            matches[0].get("status")!="completed" or matches[0].get("conclusion")!="success"):
            return stop("AUDIT","expected dedicated experiment step not established",job=job.get("id"))
    if (not receipt or receipt.get("id")!=spec["receipt"] or
        not receipt.get("issue_url","").endswith("/repos/"+REPO+"/issues/"+str(spec["pr"])) or
        not receipt.get("body","").strip()):
        return stop("AUDIT","independent audit receipt not found for pinned run")
    result["audit_receipt"]=spec["receipt"]
    if missing or pending:return stop("WAIT","broader exact-head checks unfinished")
    if pr.get("mergeable") is not True:return stop("RECONCILE","mergeability not established")
    return stop("REVIEW","all configured workflows and expected experiment steps passed; independent integration decision required")

def allocate(rows,slots):
    require(type(slots) is int and 0<=slots<=16,"invalid review slot budget")
    candidates=[x for x in rows if x["state"] in ORDER]
    return sorted(candidates,key=lambda x:(ORDER[x["state"]],x["pr"],x["expected_head"]))[:slots]

def validate_config(c):
    require(set(c)=={"scope","required_workflows","entries"},"invalid config keys")
    required=c["required_workflows"]
    require(isinstance(required,list) and required and all(isinstance(x,str) and x for x in required) and len(set(required))==len(required),"invalid required list")
    require(isinstance(c["entries"],list) and 0<len(c["entries"])<=16,"invalid entry count")
    ids=set()
    for s in c["entries"]:
        require(set(s)=={"pr","head","workflow","run","jobs","step","receipt"},"invalid entry")
        require(all(pos(s[k]) for k in ("pr","run","jobs","receipt")) and s["jobs"]<=16 and exact(s["head"]),"invalid pinned IDs")
        require(s["pr"] not in ids and s["workflow"] not in required,"duplicate PR or dedicated workflow")
        require(all(isinstance(s[k],str) and s[k].strip() for k in ("workflow","step")),"missing expected name")
        ids.add(s["pr"])

def live(c,slots):
    validate_config(c)
    out=[];prefix="repos/"+REPO
    for s in c["entries"]:
        pr=gh(f"{prefix}/pulls/{s['pr']}")
        if pr.get("merged") or pr.get("state")!="open" or pr.get("head",{}).get("sha")!=s["head"]:
            out.append(classify(s,c["required_workflows"],pr,[],[],None));continue
        runs=collection(gh(f"{prefix}/actions/runs?head_sha={s['head']}&event=pull_request&per_page=100"),"workflow_runs")
        targets=[r for r in runs if r.get("id")==s["run"] and r.get("name")==s["workflow"] and r.get("head_sha")==s["head"] and r.get("status")=="completed" and r.get("conclusion")=="success"]
        jobs=[];receipt=None
        if len(targets)==1:
            attempt=targets[0].get("run_attempt")
            require(pos(attempt),"missing run attempt")
            jobs=collection(gh(f"{prefix}/actions/runs/{s['run']}/attempts/{attempt}/jobs?per_page=100"),"jobs")
            try:receipt=gh(f"{prefix}/issues/comments/{s['receipt']}")
            except subprocess.CalledProcessError:receipt=None
        out.append(classify(s,c["required_workflows"],pr,runs,jobs,receipt))
    return {"scope":"read-only explicit queue; configured checks are not authoritative branch protection; no merge or dispatch",
            "slots":slots,"entries":out,"selected":allocate(out,slots)}

def controls():
    s={"pr":1,"head":"a"*40,"workflow":"target","run":2,"jobs":1,"step":"experiment","receipt":3}
    repo={"full_name":REPO}
    p={"state":"open","merged":False,"mergeable":True,"base":{"ref":"main","repo":repo},"head":{"sha":s["head"],"repo":repo}}
    r=[dict(name=name,head_sha=s["head"],event="pull_request",workflow_id=i+5,run_number=1,run_attempt=1,id=i+1,status="completed",conclusion="success") for i,name in enumerate(["base","target"])]
    j=[dict(id=9,run_id=2,status="completed",conclusion="success",steps=[dict(name="experiment",status="completed",conclusion="success")])]
    a={"id":3,"issue_url":"https://api.github.com/repos/"+REPO+"/issues/1","body":"record"}
    assert classify(s,["base"],p,r,j,a)["state"]=="REVIEW"
    cases=[
        ("DONE",lambda p,r,j,a:p.update(merged=True)),
        ("CLOSED",lambda p,r,j,a:p.update(state="closed")),
        ("RECONCILE",lambda p,r,j,a:p["head"].update(sha="b"*40)),
        ("RECONCILE",lambda p,r,j,a:p["base"].update(ref="other")),
        ("RECONCILE",lambda p,r,j,a:p.update(mergeable=None)),
        ("WAIT",lambda p,r,j,a:r.pop(0)),
        ("WAIT",lambda p,r,j,a:r[0].update(status="in_progress",conclusion=None)),
        ("REPAIR",lambda p,r,j,a:r[0].update(conclusion="failure")),
        ("REPAIR",lambda p,r,j,a:r[1].update(conclusion="skipped")),
        ("WAIT",lambda p,r,j,a:r[1].update(head_sha="b"*40)),
        ("RECONCILE",lambda p,r,j,a:r[1].update(id=4)),
        ("AUDIT",lambda p,r,j,a:j.clear()),
        ("AUDIT",lambda p,r,j,a:j[0]["steps"][0].update(conclusion="skipped")),
        ("AUDIT",lambda p,r,j,a:j[0].update(run_id=7)),
        ("AUDIT",lambda p,r,j,a:a.update(id=99)),
        ("AUDIT",lambda p,r,j,a:a.update(issue_url="https://example.com/issues/1")),
        ("RECONCILE",lambda p,r,j,a:r.append({**r[1],"workflow_id":99})),
    ]
    for expected,change in cases:
        args=copy.deepcopy([p,r,j,a]);change(*args)
        assert classify(s,["base"],*args)["state"]==expected,expected
    rows=[dict(pr=i,expected_head="a"*40,state=st) for i,st in enumerate(["WAIT","REVIEW","AUDIT","REPAIR","DONE","RECONCILE"],1)]
    expect=[4,6]
    # Independent permutation test: input order cannot change plan.
    for perm in itertools.permutations(rows):
        assert [x["pr"] for x in allocate(list(perm),2)]==expect
    assert allocate(rows,0)==[]
    return {"state_controls":len(cases)+1,"order_permutations":720,"zero_budget_control":True}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--config",type=Path,required=True);p.add_argument("--slots",type=int,default=2);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();tests=controls();report=live(json.loads(a.config.read_text()),a.slots)
    report["controls"]=tests
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print(json.dumps(report,sort_keys=True))
