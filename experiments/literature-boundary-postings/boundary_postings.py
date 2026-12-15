"""Exact boundary-restricted anchor enumeration, development experiment.

Inspired by sorted-set seeking (Demaine et al., SODA 2000) and temporal
partitioning (He and Suel, SIGIR 2011); not a reproduction or novelty claim.
Regions are disjoint, ordered (reference start, reference end, revision start).
For anchor offset k and phrase length m, copied anchors that can produce
non-fully-copied starts are in [a,a+k) or [b-m+k+1,b), clipped to [a,b).
Merge overlapping ranges (short regions). The local and copied anchor
classes are disjoint. Exact verification of each full window is mandatory.
"""
import argparse
from bisect import bisect_left
from difflib import SequenceMatcher
import json
import random
import statistics
from time import perf_counter_ns
from pathlib import Path


def boundary_anchors(regions, postings, offset, m, n):
    """Yield only valid starts anchored in copied regions but crossing a boundary."""
    if not 0 <= offset < m or m > n:
        return ()
    result = []
    for a, b, v in regions:
        lo = max(a, a + offset - v)
        hi = min(b, a + offset + n - m - v + 1)
        if lo >= hi:
            continue
        # Interior anchor interval [a+offset, b-m+offset+1).
        left_end = min(hi, a + offset)
        right_start = max(lo, b - m + offset + 1, left_end)
        for l, h in ((lo, left_end), (right_start, hi)):
            if l < h:
                i, j = bisect_left(postings, l), bisect_left(postings, h)
                result.extend(v + postings[t] - a - offset for t in range(i, j))
    return tuple(result)


def scan_anchors(regions, postings, offset, m, n):
    """Posting-major control: visit every reference anchor in order."""
    result = []
    i = 0
    for p in postings:
        while i < len(regions) and regions[i][1] <= p:
            i += 1
        if i == len(regions):
            break
        a, b, v = regions[i]
        if p < a:
            continue
        s = v + p - a - offset
        if 0 <= s <= n-m and not (v <= s and s+m <= v+b-a):
            result.append(s)
    return tuple(result)


def oracle_starts(tokens, phrase):
    m = len(phrase)
    return tuple(i for i in range(len(tokens)-m+1) if tokens[i:i+m] == phrase)


def align(ref, rev):
    return tuple((x.a, x.a+x.size, x.b)
                 for x in SequenceMatcher(a=ref,b=rev,autojunk=False).get_matching_blocks()
                 if x.size)


def check(ref, rev, phrase, regions, k):
    m, n = len(phrase), len(rev)
    postings = tuple(i for i, t in enumerate(ref) if t == phrase[k])
    expected_candidates = scan_anchors(regions, postings, k, m, n)
    candidates = boundary_anchors(regions, postings, k, m, n)
    # Independent brute-force candidate predicate in revision coordinates.
    brute = tuple(s for s in range(n-m+1)
                  if rev[s+k] == phrase[k]
                  and any(v <= s+k < v+b-a and not (v <= s and s+m <= v+b-a)
                          for a,b,v in regions))
    if candidates != expected_candidates or candidates != brute:
        raise AssertionError(("candidate mismatch", ref, rev, phrase, regions, k, candidates, brute))
    ref_matches = oracle_starts(ref, phrase)
    copied = {v+p-a for a,b,v in regions for p in ref_matches if a <= p and p+m <= b}
    local = {s for s in range(n-m+1) if rev[s+k] == phrase[k]
             and not any(v <= s+k < v+b-a for a,b,v in regions)}
    verified = {s for s in set(candidates)|local if rev[s:s+m] == phrase}
    exact = tuple(sorted(copied|verified))
    if copied & verified or exact != oracle_starts(rev, phrase):
        raise AssertionError(("phrase mismatch", ref, rev, phrase, regions, k, exact))
    return len(candidates)


def run(cases, seed):
    rng = random.Random(seed)
    checks = 0
    for i in range(cases):
        ref = tuple(rng.randrange(1+i%7) for _ in range(rng.randrange(0,60)))
        rev = list(ref)
        for _ in range(rng.randrange(0,9)):
            at = rng.randrange(len(rev)+1)
            rev[at:at+rng.randrange(0,5)] = [rng.randrange(8) for _ in range(rng.randrange(0,5))]
        rev = tuple(rev)
        m = rng.randrange(1,12)
        start = rng.randrange(max(1,len(rev)-m+1))
        phrase = rev[start:start+m] if len(rev)>=m and i%2 else tuple(rng.randrange(8) for _ in range(m))
        regions = align(ref,rev)
        # Every possible offset is checked, including repeated tokens and short runs.
        for k in range(len(phrase)):
            check(ref,rev,phrase,regions,k)
            checks += 1
    # Explicit adjacent runs, repeated-token regions, and shifted boundaries.
    for ref,rev,regions in [
        ((1,)*12,(1,)*12,((0,3,0),(3,5,3),(5,12,5))),
        ((1,)*12,(2,)+(1,)*12,((0,2,1),(2,12,3))),
        ((1,)*12,(1,)*5,((1,2,0),(4,5,1),(7,10,2))),
    ]:
        for m in range(1,16):
            for k in range(m):
                check(ref,rev,(1,)*m,regions,k)
                checks += 1
    # Development microbenchmark: candidate enumeration only, not full query.
    # Fixed synthetic grids; include many short regions as an adverse control.
    results = []
    for size in (1000,10000,100000):
        for width in (8,128,2048):
            regions = tuple((a,min(a+width,size),a) for a in range(0,size,width+1))
            for stride in (1,31):
                postings = tuple(range(0,size,stride))
                args = (regions,postings,2,5,size)
                expected = scan_anchors(*args)
                if boundary_anchors(*args) != expected:
                    raise AssertionError("benchmark mismatch")
                blocks = []
                for _ in range(7):
                    funcs = [("scan",scan_anchors),("boundary",boundary_anchors)]
                    rng.shuffle(funcs)
                    block = {}
                    for name,fn in funcs:
                        t = perf_counter_ns()
                        got = fn(*args)
                        block[name] = perf_counter_ns()-t
                        if got != expected:
                            raise AssertionError("timed mismatch")
                    blocks.append(block)
                results.append(dict(size=size,width=width,stride=stride,candidates=len(expected),
                                    blocks_ns=blocks,median_paired_ratio=statistics.median(
                                        b["scan"]/max(1,b["boundary"]) for b in blocks)))
    return dict(protocol="boundary-postings-v1",seed=seed,random_cases=cases,
                oracle_checks=checks,mismatches=0,results=results,
                limits=["synthetic development only","candidate enumeration only",
                        "no full-engine latency/storage claim","no independent confirmation"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--cases",type=int,default=5000)
    p.add_argument("--seed",type=int,default=20261203)
    p.add_argument("--out",type=Path,required=True)
    a = p.parse_args()
    if not 1 <= a.cases <= 20000:
        p.error("cases must be 1..20000")
    result = run(a.cases,a.seed)
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
    print("oracle checks:",result["oracle_checks"],"mismatches:",result["mismatches"])
