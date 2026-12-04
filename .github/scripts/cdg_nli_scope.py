#!/usr/bin/env python3
"""Conservative CI scope gate: skip only expensive historical NLI inference
on explicitly enumerated, isolated development-file changes. Unit tests
and existing workflow/job names remain. Any ambiguity runs full inference.
"""
import argparse
import itertools
import json
import os
import re
import subprocess
from pathlib import Path

ISOLATED = frozenset({
    b"experiments/matched-chain-controls/matched_controls.py",
    b".github/workflows/matched-chain-controls.yml",
    b"scripts/fixed_confirmation_screen.py",
    b".github/workflows/fixed-confirmation-screen.yml",
})
SHA = re.compile(r"[0-9a-f]{40}")

def needs_full(event, base, head, parents, paths):
    if event != "pull_request":
        return True, "non-PR reproduction"
    if not SHA.fullmatch(base) or not SHA.fullmatch(head) or parents != [base, head]:
        return True, "unverified merge ancestry"
    if not paths:
        return True, "empty or unknown change set"
    if any(path not in ISOLATED for path in paths):
        return True, "relevant or unknown change"
    return False, "only explicitly isolated development files changed"

def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.STDOUT, timeout=30)

def classify(event, base, head):
    if event != "pull_request":
        return True, "non-PR reproduction", []
    try:
        parents = git("show", "-s", "--format=%P", "HEAD").decode("ascii").split()
        paths = [p for p in git("diff", "--no-renames", "--name-only", "-z", base, "HEAD").split(b"\0") if p]
        full, reason = needs_full(event, base, head, parents, paths)
        return full, reason, paths
    except (OSError, subprocess.SubprocessError, UnicodeError, ValueError):
        return True, "git classification failed; run full", []

def self_test():
    a, b = "a"*40, "b"*40
    paths = sorted(ISOLATED)
    cases = 0
    for n in range(len(paths)+1):
        for chosen in itertools.combinations(paths, n):
            assert needs_full("pull_request",a,b,[a,b],chosen)[0] == (not chosen)
            cases += 1
            for bad in (b"experiments/round-74/test_x.py", b"experiments/round-72/zero_shot_nli.py",
                        b"experiments/round-75/source_swap.py", b".github/scripts/cdg_nli_scope.py",
                        b".github/workflows/cdg-cross-task-nli.yml", b"README.md",
                        b"scripts/fixed_confirmation_screen.py.bak", b"unknown\xff"):
                assert needs_full("pull_request",a,b,[a,b],(*chosen,bad))[0]
                cases += 1
            for parents in ([], [b,a], [a], [a,b,a]):
                assert needs_full("pull_request",a,b,parents,chosen)[0]
                cases += 1
            for event in ("push","workflow_dispatch","schedule",""):
                assert needs_full(event,a,b,[a,b],chosen)[0]
                cases += 1
    assert needs_full("pull_request","",b,[a,b],paths)[0]
    assert needs_full("pull_request",a,"invalid",[a,b],paths)[0]
    print("scope controls:", cases+2)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true")
    args=p.parse_args()
    if args.self_test:
        self_test()
        return
    full, reason, paths=classify(os.environ.get("EVENT",""),os.environ.get("BASE",""),os.environ.get("HEAD",""))
    report={"run_full":full,"reason":reason,"paths":[os.fsdecode(x) for x in paths],
            "scope":"CI routing only; skipped inference is not a new experiment"}
    Path("ci-scope.json").write_text(json.dumps(report,ensure_ascii=True,sort_keys=True)+"\n",encoding="ascii")
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="ascii") as f:
        f.write("full="+str(full).lower()+"\n")
    print(json.dumps(report,ensure_ascii=True))
if __name__=="__main__":
    main()
