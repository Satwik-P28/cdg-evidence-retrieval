"""Conditional uncertainty over lineage graphs, not inferred provenance.

Must-link edges are trusted assumptions. Optional edges describe possible
equivalences. Each possible world is the connected-component partition after
selecting an arbitrary subset of optional edges. Missing edges and incorrect
must-links can invalidate coverage. Conflicting observations in one root are
unresolved (zero contribution). No real-world probability assigned to worlds.
"""
from itertools import combinations
from cdg.hecg.epistemic import uncertainty_interval, selective_decision, fragility


def lineage_worlds(votes, must=(), optional=(), *, max_optional=16):
    if type(max_optional) is not int or not 0 <= max_optional <= 16:
        raise ValueError("invalid optional edge cap")
    if len(votes)>128 or any(type(v) is not int or v not in (-1,1) for v in votes.values()):
        raise ValueError("invalid or oversized votes")
    ids=sorted(votes)
    if any(not isinstance(k,str) or not k for k in ids):
        raise ValueError("invalid report id")
    def normalize(edges):
        result=set()
        for a,b in edges:
            if a not in votes or b not in votes or a==b:
                raise ValueError("invalid edge")
            result.add(tuple(sorted((a,b))))
        return result
    must=normalize(must)
    optional=sorted(normalize(optional)-must)
    if len(optional)>max_optional:
        raise ValueError("exact optional edge cap exceeded")
    seen=set()
    for mask in range(1<<len(optional)):
        parents={k:k for k in ids}
        def root(k):
            while parents[k]!=k:
                k=parents[k]
            return k
        def union(a,b):
            a,b=root(a),root(b)
            if a!=b:
                parents[max(a,b)]=min(a,b)
        for a,b in must:
            union(a,b)
        for i,(a,b) in enumerate(optional):
            if mask&(1<<i):
                union(a,b)
        groups={}
        for k in ids:
            groups.setdefault(root(k),[]).append(k)
        partition=tuple(sorted(tuple(v) for v in groups.values()))
        if partition in seen:
            continue
        seen.add(partition)
        root_votes={}
        for members in partition:
            signs={votes[k] for k in members}
            if len(signs)==1:
                root_votes[members[0]]=next(iter(signs))
        yield partition,root_votes


def assess(votes, must=(), optional=(), *, threshold=2, bad_roots=0,
           missing_roots=0, reliability=.75, max_optional=16):
    """Exact conditional extrema over all graph worlds and bounded vote errors.

    Fragility extrema apply to the nominal votes in each world. They do not
    include the additional sign-flip/missing-root budget. Return witness
    partitions for the probability and fragility extrema.
    """
    low=high=fmin=fmax=None
    count=0
    for partition, roots in lineage_worlds(votes,must,optional,max_optional=max_optional):
        count+=1
        interval=uncertainty_interval(roots,bad_roots=bad_roots,
                                       missing_roots=missing_roots,reliability=reliability)
        f=fragility(roots,threshold)["minimum_removals"]
        row={"partition":partition,"root_votes":roots}
        if low is None or interval["lower_margin"]<low["margin"]:
            low={**row,"margin":interval["lower_margin"],"probability":interval["lower"]}
        if high is None or interval["upper_margin"]>high["margin"]:
            high={**row,"margin":interval["upper_margin"],"probability":interval["upper"]}
        if fmin is None or f<fmin["value"]:
            fmin={**row,"value":f}
        if fmax is None or f>fmax["value"]:
            fmax={**row,"value":f}
    result={"lower":low["probability"],"upper":high["probability"],
            "lower_margin":low["margin"],"upper_margin":high["margin"],
            "min_fragility":fmin["value"],"max_fragility":fmax["value"],
            "worlds":count,"extrema":{"lower":low,"upper":high,
                                     "min_fragility":fmin,"max_fragility":fmax},
            "scope":"conditional graph-world bounds; nominal fragility; no calibration guarantee"}
    result["decision"]=selective_decision(result)
    return result
