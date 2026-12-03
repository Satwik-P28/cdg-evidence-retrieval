#!/usr/bin/env python3
"""Evidence byte audit and E4 scoped fault campaign.

Expected archive digest and execution SHA MUST come from a separately trusted
source, not from the bundle or a candidate-authored receipt. This does not
authenticate GitHub identities/attestations, mathematical meaning, holdout
access, or actual job execution. Never extract archive paths.
"""
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile
import research_receipt_gate as gate

HEX=re.compile(r"[0-9a-f]{64}")
SHA=re.compile(r"[0-9a-f]{40}")
MAX_BYTES=64*1024*1024
MAX_ENTRIES=512

def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)

def audit(blob,expected_digest,expected_execution):
    need(isinstance(blob,bytes) and len(blob)<=MAX_BYTES,"archive size")
    need(isinstance(expected_digest,str) and HEX.fullmatch(expected_digest),"bad expected digest")
    need(isinstance(expected_execution,str) and SHA.fullmatch(expected_execution),"bad expected revision")
    need(sha(blob)==expected_digest,"outer digest mismatch")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        items=z.infolist();names=[x.filename for x in items]
        need(0<len(items)<=MAX_ENTRIES and len(set(names))==len(names),"duplicate/excess entries")
        need(sum(x.file_size for x in items)<=MAX_BYTES,"uncompressed size")
        for x in items:
            p=PurePosixPath(x.filename)
            need(not p.is_absolute() and len(p.parts)==1 and p.name==x.filename
                 and p.name not in (".","..") and "\\" not in x.filename and ":" not in x.filename
                 and not x.is_dir() and not stat.S_ISLNK(x.external_attr>>16),"unsafe member")
        need("SHA256SUMS" in names and "execution.txt" in names,"missing required member")
        manifest={}
        for line in z.read("SHA256SUMS").decode("ascii").splitlines():
            parts=line.split("  ",1)
            need(len(parts)==2 and HEX.fullmatch(parts[0]),"malformed manifest")
            h,n=parts
            need(n not in manifest and n!="SHA256SUMS","duplicate/self manifest entry")
            manifest[n]=h
        need(set(manifest)==set(names)-{"SHA256SUMS"},"manifest coverage")
        for n,h in manifest.items():
            need(sha(z.read(n))==h,"inner digest mismatch")
        need(z.read("execution.txt")==expected_execution.encode()+b"\n","execution revision mismatch")
        return {"archive_sha256":expected_digest,"execution_sha":expected_execution,"members":len(manifest),
                "scope":"byte integrity against supplied external digest and execution revision"}

def fixture():
    t=gate.Controls();t.setUp();t.complete()
    t.add("PROMOTED","manager",claim="bounded result",limitations="finite",prior_art="comparison",
          novelty_disposition="unresolved",external_replication=False)
    return t.d

def archive(entries,manifest=None):
    if manifest is None:
        manifest="".join(sha(b)+"  "+n+"\n" for n,b in entries).encode()
    dest=io.BytesIO()
    with zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_STORED) as z:
        for n,b in entries:z.writestr(n,b)
        z.writestr("SHA256SUMS",manifest)
    return dest.getvalue()

def campaign():
    rows=[]
    def check(group,name,fn,expect=True):
        try:fn();caught=False
        except (ValueError,KeyError,TypeError,UnicodeError,zipfile.BadZipFile):caught=True
        rows.append({"class":group,"fault":name,"rejected":caught,"expected_rejection":expect})
        if expect:need(caught,group+"/"+name+" accepted")
        else:need(not caught,group+"/"+name+" unexpected rejection")
    doc=fixture();gate.validate(doc)
    def mutation(group,name,fn):
        d=copy.deepcopy(doc);fn(d);check(group,name,lambda:gate.validate(d))
    for key in gate.PROTOCOL:
        mutation("protocol","missing_"+key,lambda d,k=key:d["protocol"].pop(k))
    for key in ("hypothesis","oracle","acceptance","budget","partition"):
        mutation("protocol","blank_"+key,lambda d,k=key:d["protocol"].update({k:" "}))
    # A valid prefix ending at REPRODUCED is legal; append_only rejects
    # deleting an already recorded promotion. Test only removed interior stages here.
    for i in range(6):
        mutation("transition","remove_stage_"+str(i),lambda d,i=i:d["events"].pop(i))
    for i in (3,4,5):
        for key in ("run_id","job_id","artifact_id","artifact_sha256","execution_sha","candidate_sha","protocol_sha256","command"):
            mutation("reference","event_"+str(i)+"_missing_"+key,
                     lambda d,i=i,k=key:d["events"][i]["evidence"].pop(k))
    for name,fn in (
        ("skipped",lambda d:d["events"][3]["evidence"].update(executed=False)),
        ("failed",lambda d:d["events"][4]["evidence"].update(result="failed")),
        ("self_verify",lambda d:d["events"][4].update(actor="algorithm")),
        ("self_reproduce",lambda d:d["events"][5].update(actor="algorithm")),
        ("self_promote",lambda d:d["events"][6].update(actor="algorithm")),
        ("zero_controls",lambda d:d["events"][4].update(negative_controls=0)),
        ("one_mismatch",lambda d:d["events"][4].update(mismatches=1)),
        ("dirty_replay",lambda d:d["events"][5].update(clean_environment=False)),
        ("external_replication",lambda d:d["events"][6].update(external_replication=True)),
        ("reuse_run",lambda d:d["events"][5]["evidence"].update(run_id=d["events"][4]["evidence"]["run_id"]))):
        mutation("independence",name,fn)
    for key in ("task","protocol"):
        d=copy.deepcopy(doc);d[key]["extra"]="rewritten"
        check("history","rewrite_"+key,lambda d=d:gate.append_only(doc,d))
    d=copy.deepcopy(doc);d["events"][0]["next_action"]="rewritten"
    check("history","rewrite_event",lambda:gate.append_only(doc,d))
    d=copy.deepcopy(doc);d["events"].pop()
    check("history","truncate",lambda:gate.append_only(doc,d))
    # Demonstrate existing structural gate's limits, NOT expected rejections.
    for key,val in (("artifact_id",999999999),("artifact_sha256","f"*64),("execution_sha","9"*40)):
        d=copy.deepcopy(doc);d["events"][3]["evidence"][key]=val
        check("known_blind_spot","syntactically_valid_false_"+key,lambda d=d:gate.validate(d),False)
    revision="c"*40;entries=[("execution.txt",revision.encode()+b"\n"),("result.json",b'{"value":1}\n')]
    good=archive(entries);audit(good,sha(good),revision)
    bad=archive([entries[0],("result.json",b"forged")])
    check("bundle","resealed_replacement",lambda:audit(bad,sha(good),revision))
    check("bundle","wrong_execution",lambda:audit(good,sha(good),"d"*40))
    variants=[
        ("missing_execution",archive(entries[1:])),
        ("unmanifested",archive(entries,sha(entries[0][1]).encode()+b"  execution.txt\n")),
        ("wrong_inner_hash",archive(entries,b"0"*64+b"  execution.txt\n"+sha(entries[1][1]).encode()+b"  result.json\n")),
        ("duplicate_manifest",archive(entries,(sha(entries[0][1])+"  execution.txt\n") .encode()*2)),
        ("traversal",archive(entries+[("../escape",b"x")])),
        ("absolute",archive(entries+[("/escape",b"x")])),
        ("backslash",archive(entries+[("a\\b",b"x")])),
        ("nested",archive(entries+[("a/b",b"x")])),
        ("invalid_manifest",archive(entries,b"not-a-manifest\n")),
    ]
    for name,b in variants:check("bundle",name,lambda b=b:audit(b,sha(b),revision))
    faults=[r for r in rows if r["expected_rejection"]]
    blind=[r for r in rows if not r["expected_rejection"]]
    return {"scope":"injected malformed receipts and byte bundles; not whole-system verifier accuracy",
            "required_faults":len(faults),"rejected":sum(r["rejected"] for r in faults),
            "known_structural_blind_spots":len(blind),"blind_spots_accepted":sum(not r["rejected"] for r in blind),
            "positive_controls":2,"rows":rows}

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--self-test",action="store_true");p.add_argument("--out",type=Path)
    p.add_argument("--archive",type=Path);p.add_argument("--expected-sha256");p.add_argument("--execution-sha")
    a=p.parse_args()
    if a.self_test:result=campaign()
    elif a.archive and a.expected_sha256 and a.execution_sha:
        need(a.archive.stat().st_size<=MAX_BYTES,"archive size")
        result=audit(a.archive.read_bytes(),a.expected_sha256,a.execution_sha)
    else:p.error("self-test or archive with trusted digest and execution SHA required")
    if a.out:a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},sort_keys=True))
