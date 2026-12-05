"""Q-EPIC prototype: explicitly attested lineage and temporal evidence.

No inference of real-world independence, truth, cryptographic authenticity,
or natural-language entailment. Roots and binary claim observations are
supplied by an external provenance process. Missing roots are not silently
counted as independent. All times are integer availability times.
"""
from dataclasses import dataclass, asdict
from itertools import combinations
import hashlib
import json
import math


@dataclass(frozen=True)
class Report:
    report_id: str
    publisher: str
    origin: str | None
    available: int
    revision: int
    vote: int
    text: str

    def __post_init__(self):
        if self.vote not in (-1, 0, 1) or self.revision < 0:
            raise ValueError("invalid observation")


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def active_reports(reports, cutoff):
    latest = {}
    versions = set()
    for r in reports:
        if r.available > cutoff:
            continue
        key = (r.report_id, r.revision)
        if key in versions:
            raise ValueError("duplicate report revision")
        versions.add(key)
        old = latest.get(r.report_id)
        if old is None or (r.available, r.revision) > (old.available, old.revision):
            latest[r.report_id] = r
    return sorted(latest.values(), key=lambda r: r.report_id)


def grouped_votes(reports, cutoff, method="lineage"):
    groups = {}
    for r in active_reports(reports, cutoff):
        if not r.vote:
            continue
        if method == "naive":
            key = r.report_id
        elif method == "text":
            key = hashlib.sha256(r.text.encode()).hexdigest()
        elif method == "publisher":
            key = r.publisher
        elif method == "lineage":
            if r.origin is None:
                continue
            key = r.origin
        else:
            raise ValueError("unknown grouping method")
        groups.setdefault(key, set()).add(r.vote)
    # Disagreement within a claimed lineage is unresolved, not a majority vote.
    return {k: next(iter(v)) for k, v in sorted(groups.items()) if len(v) == 1}


def probability(votes, reliability=0.75):
    """Toy likelihood model: equal prior and independent root observations."""
    if not 0.5 < reliability < 1.0:
        raise ValueError("invalid assumed root reliability")
    log_odds = sum(votes.values()) * math.log(reliability/(1-reliability))
    if log_odds >= 0:
        return 1/(1+math.exp(-log_odds))
    e = math.exp(log_odds)
    return e/(1+e)


def fragility(votes, threshold=2):
    """Minimum root removals that defeat a positive integer support margin.

    Exact ONLY for additive signed unit votes, not arbitrary logic or LLM claims.
    If support is already insufficient, the empty removal set is a witness.
    """
    if threshold < 1 or any(v not in (-1, 1) for v in votes.values()):
        raise ValueError("invalid support rule")
    score = sum(votes.values())
    need = max(0, score-threshold+1)
    witness = sorted(k for k,v in votes.items() if v == 1)[:need]
    if len(witness) != need:
        raise ValueError("infeasible certificate")
    remaining = score - sum(votes[k] for k in witness)
    if remaining >= threshold:
        raise ValueError("witness did not invalidate support")
    # Each removed root can reduce margin by at most one.
    return {"minimum_removals": need, "witness": witness,
            "original_margin": score, "remaining_margin": remaining,
            "threshold": threshold, "lower_bound": need}


def receipt(reports, cutoff, threshold=2):
    active = active_reports(reports, cutoff)
    votes = grouped_votes(active, cutoff)
    body = {"schema": "qepic-toy-v1", "cutoff": cutoff,
            "active_report_hashes": [hashlib.sha256(canonical(asdict(r))).hexdigest()
                                      for r in active],
            "root_votes": votes, "fragility": fragility(votes, threshold),
            "unknown_lineage_reports": sum(r.origin is None for r in active)}
    return body, hashlib.sha256(canonical(body)).hexdigest()


def verify_receipt(reports, body, trusted_digest):
    actual, digest = receipt(reports, body["cutoff"], body["fragility"]["threshold"])
    if actual != body or digest != trusted_digest:
        raise ValueError("receipt replay mismatch")
    return actual


def run_development(seed=821205, trials=1000):
    """Synthetic truth and root-copy stress; no claims about real CTI calibration."""
    import random
    rng = random.Random(seed)
    methods = ("naive","text","publisher","lineage")
    result = {}
    for copies in (0,4,19):
        for missing, wrong in ((0.0,0.0),(0.2,0.0),(0.0,0.2)):
            totals = {m: {"brier":0.0,"log_loss":0.0,"wrong_high_confidence":0,
                          "abstentions":0,"max_clone_delta":0.0} for m in methods}
            for t in range(trials):
                truth = rng.choice((-1,1))
                roots = [Report(f"r{i}",f"p{i}",f"o{i}",0,0,
                                truth if rng.random()<0.75 else -truth,
                                f"original observation {i} case {t}") for i in range(5)]
                reports = list(roots)
                # Amplify one uniformly sampled root; copies carry no new truth.
                root = roots[rng.randrange(len(roots))]
                for j in range(copies):
                    x = rng.random()
                    origin = None if x<missing else (f"fake-{j}" if x<missing+wrong else root.origin)
                    reports.append(Report(f"c{j}",f"new-p{j}",origin,1,0,
                                          root.vote, f"paraphrase {j} of observation case {t}"))
                y = int(truth==1)
                for method in methods:
                    p = probability(grouped_votes(reports,1,method))
                    before = probability(grouped_votes(roots,1,method))
                    item = totals[method]
                    item["brier"] += (p-y)**2
                    pp = min(1-1e-15,max(1e-15,p))
                    item["log_loss"] += -math.log(pp if y else 1-pp)
                    item["wrong_high_confidence"] += int((p>=0.95 and not y) or (p<=0.05 and y))
                    item["abstentions"] += int(0.2<p<0.8)
                    item["max_clone_delta"] = max(item["max_clone_delta"],abs(p-before))
            for item in totals.values():
                for key in ("brier","log_loss","wrong_high_confidence","abstentions"):
                    item[key] /= trials
            if wrong==0 and totals["lineage"]["max_clone_delta"] != 0.0:
                raise ValueError("lineage duplication invariance violated")
            result[f"copies={copies};missing={missing};wrong={wrong}"] = totals
    return {"scope":"synthetic independent-root binary model; true provenance supplied; false-root sensitivity, not real CTI or LLM calibration",
            "seed":seed,"trials_per_condition":trials,"conditions":result}


def uncertainty_interval(votes, *, bad_roots=0, missing_roots=0, reliability=0.75):
    """Exact extrema under at most b arbitrary sign flips and u missing +/- roots.

    Bounds are on the assumed model posterior, NOT a frequentist confidence
    interval or a guarantee of calibration. The assumed independence and
    reliability of valid roots, and bounds on errors, are external assumptions.
    """
    if (type(bad_roots) is not int or type(missing_roots) is not int
            or bad_roots < 0 or missing_roots < 0
            or any(v not in (-1, 1) for v in votes.values())):
        raise ValueError("invalid uncertainty budget")
    if not 0.5 < reliability < 1.0:
        raise ValueError("invalid reliability")
    margin = sum(votes.values())
    positive = sum(v == 1 for v in votes.values())
    negative = len(votes) - positive
    lower = margin - 2*min(positive,bad_roots) - missing_roots
    upper = margin + 2*min(negative,bad_roots) + missing_roots
    def logistic_margin(m):
        odds = m*math.log(reliability/(1-reliability))
        if odds >= 0:
            return 1/(1+math.exp(-odds))
        e = math.exp(odds)
        return e/(1+e)
    return {"lower_margin":lower,"upper_margin":upper,
            "lower":logistic_margin(lower),"upper":logistic_margin(upper)}


def weighted_fragility(votes, threshold):
    """Exact minimum number of removed roots for integer weighted support.

    Each root has an independent additive signed integer contribution.
    The sorted positive contributions give the greatest achievable decrease
    for each cardinality. No claim about arbitrary nonadditive inference.
    """
    if type(threshold) is not int or threshold < 1 or any(
            type(v) is not int or v == 0 for v in votes.values()):
        raise ValueError("invalid weighted support model")
    margin = sum(votes.values())
    positive = sorted(((k,v) for k,v in votes.items() if v>0),
                      key=lambda kv: (-kv[1],kv[0]))
    witness = []
    removed = 0
    for k,v in positive:
        if margin-removed < threshold:
            break
        witness.append(k)
        removed += v
    if margin-removed >= threshold:
        raise ValueError("no invalidating deletion")
    # Greatest possible reduction at cardinality k-1 is the prefix sum.
    lower_bound_margin = margin - sum(v for _,v in positive[:max(0,len(witness)-1)])
    if witness and lower_bound_margin < threshold:
        raise ValueError("nonminimal deletion")
    return {"minimum_removals":len(witness),"witness":witness,
            "margin":margin,"remaining_margin":margin-removed,
            "best_margin_one_fewer":lower_bound_margin,"threshold":threshold}


def witness_fragility(witnesses, *, max_roots=20):
    """Exact hitting set for a monotone OR of AND evidence-root witnesses.

    A claim is supported iff at least one complete witness remains. Each
    deletion removes one root everywhere. Exponential worst case: refuse
    larger instances rather than silently outputting an approximate certificate.
    Empty witness means support survives all evidence deletions.
    """
    if type(max_roots) is not int or not 0 <= max_roots <= 20:
        raise ValueError("invalid exact search cap")
    sets = set(frozenset(w) for w in witnesses)
    if not sets:
        return {"minimum_removals":0,"witness":[],"states":1,"status":"unsupported"}
    if frozenset() in sets:
        return {"minimum_removals":None,"witness":None,"states":1,"status":"undeletable"}
    roots = sorted(set().union(*sets))
    if len(roots)>max_roots:
        raise ValueError("exact hitting-set root cap exceeded")
    # Supersets are redundant in a monotone DNF. Remove them without
    # modifying support semantics.
    sets = sorted(sets,key=lambda w:(len(w),tuple(sorted(w))))
    reduced = []
    for w in sets:
        if not any(v <= w for v in reduced):
            reduced.append(w)
    states = 0
    for k in range(len(roots)+1):
        for selected in combinations(roots,k):
            states += 1
            removed = set(selected)
            if all(w & removed for w in reduced):
                if not all(w & removed for w in sets):
                    raise ValueError("hitting certificate mismatch")
                return {"minimum_removals":k,"witness":list(selected),
                        "states":states,"status":"exact","minimal_witnesses":len(reduced)}
    raise ValueError("unreachable exact search state")


def selective_decision(interval, threshold=0.95):
    if not 0.5 < threshold < 1:
        raise ValueError("invalid decision threshold")
    if interval["lower"] >= threshold:
        return "support"
    if interval["upper"] <= 1-threshold:
        return "contradict"
    return "abstain"


def partition_uncertainty(votes, *, must_link=(), possible_link=(), cannot_link=(),
                          threshold=2, reliability=0.75, max_reports=9):
    """Exact ambiguity-set extrema for bounded, structured lineage evidence.

    Each admissible partition contains all must-links, no cannot-links,
    and each block is connected by must/possible links. Each concordant
    block contributes one signed observation; conflicting blocks contribute
    zero. The true lineage need not be in this explicitly supplied model.
    No text-similarity edge is promoted to a provenance attestation.
    Enumerates restricted-growth partitions, at most Bell(9)=21147.
    """
    if type(max_reports) is not int or not 0 <= max_reports <= 9:
        raise ValueError("invalid partition enumeration cap")
    if len(votes)>max_reports:
        raise ValueError("partition enumeration report cap exceeded")
    if type(threshold) is not int or threshold<1 or not 0.5<reliability<1:
        raise ValueError("invalid support model")
    if any(not isinstance(k,str) or not k or type(v) is not int or v not in (-1,1)
           for k,v in votes.items()):
        raise ValueError("invalid signed report")
    ids=sorted(votes)
    def pairs(values):
        result=set()
        for pair in values:
            a,b=pair
            if a==b or a not in votes or b not in votes:
                raise ValueError("invalid lineage edge")
            result.add(frozenset((a,b)))
        return result
    required=pairs(must_link)
    possible=pairs(possible_link)|required
    forbidden=pairs(cannot_link)
    if required & forbidden:
        raise ValueError("contradictory lineage constraints")
    neighbors={k:set() for k in ids}
    for edge in possible:
        a,b=edge
        neighbors[a].add(b)
        neighbors[b].add(a)
    def connected(block):
        seen={block[0]}
        queue=list(seen)
        allowed=set(block)
        for a in queue:
            new=neighbors[a]&allowed-seen
            seen.update(new)
            queue.extend(sorted(new))
        return seen==allowed
    def partitions(i,blocks):
        if i==len(ids):
            yield tuple(tuple(block) for block in blocks)
            return
        item=ids[i]
        for block in blocks:
            if any(frozenset((item,x)) in forbidden for x in block):
                continue
            block.append(item)
            yield from partitions(i+1,blocks)
            block.pop()
        yield from partitions(i+1,blocks+[[item]])
    count=0
    extrema={}
    def record(name,value,partition,choose_min):
        if name not in extrema or (value<extrema[name]["value"] if choose_min else value>extrema[name]["value"]):
            extrema[name]={"value":value,"partition":partition}
    for partition in partitions(0,[]):
        membership={item:i for i,block in enumerate(partition) for item in block}
        if any(membership[a]!=membership[b] for a,b in map(tuple,required)):
            continue
        if any(not connected(block) for block in partition):
            continue
        root_votes={}
        for i,block in enumerate(partition):
            signs={votes[item] for item in block}
            if len(signs)==1:
                root_votes[str(i)]=next(iter(signs))
        margin=sum(root_votes.values())
        deletion=fragility(root_votes,threshold)["minimum_removals"]
        record("minimum_margin",margin,partition,True)
        record("maximum_margin",margin,partition,False)
        record("minimum_fragility",deletion,partition,True)
        record("maximum_fragility",deletion,partition,False)
        count+=1
    if not count:
        raise ValueError("no admissible lineage partition")
    def p(m):
        return probability({str(i):1 if m>=0 else -1 for i in range(abs(m))},reliability)
    return {"admissible_partitions":count,"extrema":extrema,
            "lower":p(extrema["minimum_margin"]["value"]),
            "upper":p(extrema["maximum_margin"]["value"]),
            "scope":"exact over supplied connected partitions and unit-vote model only"}


class PartitionComponentCache:
    """Bounded process-local LRU of exact component results.

    Keys are full immutable structural tuples (not digest-only identifiers).
    No externally supplied cache entries or probabilistic equality checks.
    Not thread-safe; use one instance per sequential worker.
    """
    def __init__(self, capacity=1024):
        from collections import OrderedDict
        if type(capacity) is not int or not 0<=capacity<=10000:
            raise ValueError("invalid component cache capacity")
        self.capacity=capacity
        self._entries=OrderedDict()
        self.hits=0
        self.misses=0
        self.evictions=0

    def _get(self,key):
        if key not in self._entries:
            self.misses+=1
            return None
        self.hits+=1
        self._entries.move_to_end(key)
        return self._entries[key]

    def _put(self,key,value):
        if not self.capacity:
            return
        self._entries[key]=value
        self._entries.move_to_end(key)
        if len(self._entries)>self.capacity:
            self._entries.popitem(last=False)
            self.evictions+=1


def _tree_partition_extrema(comp, neighbors, signs, units):
    """Exact cut/keep DP on a conflict-free tree of contracted units.

    The open root block has sign -1, 0 (mixed), or +1. Joining two
    open blocks preserves the sign iff equal; cutting closes the child
    block and adds its sign. Store extremal backpointers, not partitions
    at each state. Each edge has two choices; all cuts induce unique
    connected partitions. Iterative traversal avoids recursion depth.
    """
    root=comp[0]
    parents={root:None}
    children={u:[] for u in comp}
    order=[root]
    for u in order:
        for v in sorted(neighbors[u]):
            if v==parents[u]:
                continue
            if v in parents:
                raise ValueError("tree DP received a cyclic component")
            parents[v]=u
            children[u].append(v)
            order.append(v)
    if len(order)!=len(comp):
        raise ValueError("tree DP received a disconnected component")
    dp={}
    trace={}
    states=0
    for u in reversed(order):
        values={signs[u]:(0,0)}
        stages=[]
        states+=1
        for v in children[u]:
            next_values={}
            choices={}
            for a,(alo,ahi) in sorted(values.items()):
                for b,(blo,bhi) in sorted(dp[v].items()):
                    for keep in (False,True):
                        sign=(a if a==b else 0) if keep else a
                        add=0 if keep else b
                        lo,hi=alo+blo+add,ahi+bhi+add
                        choice=(a,b,keep)
                        if sign not in next_values:
                            next_values[sign]=(lo,hi)
                            choices[sign]=(choice,choice)
                        else:
                            oldlo,oldhi=next_values[sign]
                            oldlc,oldhc=choices[sign]
                            next_values[sign]=(min(lo,oldlo),max(hi,oldhi))
                            choices[sign]=(choice if lo<oldlo else oldlc,
                                           choice if hi>oldhi else oldhc)
            values=next_values
            stages.append(choices)
            states+=len(values)
        dp[u]=values
        trace[u]=stages
    low_sign=min(dp[root],key=lambda s:(dp[root][s][0]+s,s))
    high_sign=max(dp[root],key=lambda s:(dp[root][s][1]+s,-s))
    low=dp[root][low_sign][0]+low_sign
    high=dp[root][high_sign][1]+high_sign
    def reconstruct(sign, which):
        # A kept child edge joins the current root block; a cut starts a
        # new block. Reconstruct in reverse child order with backpointers.
        retained={u:[] for u in comp}
        todo=[(root,sign)]
        while todo:
            u,state=todo.pop()
            for v,choices in reversed(list(zip(children[u],trace[u]))):
                old,child_sign,keep=choices[state][which]
                todo.append((v,child_sign))
                if keep:
                    retained[u].append(v);retained[v].append(u)
                state=old
            if state!=signs[u]:
                raise ValueError("tree DP backpointer mismatch")
        visited=set()
        result=[]
        margin=0
        for u in comp:
            if u in visited:
                continue
            queue=[u];visited.add(u)
            for x in queue:
                for v in retained[x]:
                    if v not in visited:
                        visited.add(v);queue.append(v)
            block_signs={signs[x] for x in queue}
            margin+=next(iter(block_signs)) if len(block_signs)==1 else 0
            result.append(tuple(sorted(r for x in queue for r in units[x])))
        if margin!=(low if which==0 else high):
            raise ValueError("tree DP attaining partition mismatch")
        return tuple(result)
    return low,high,1<<(len(comp)-1),reconstruct(low_sign,0),reconstruct(high_sign,1),states


def _unicyclic_partition_extrema(comp, neighbors, signs, units,
                                   cycle_cap=32, work_cap=500000):
    """Exact extrema for one-cycle, conflict-free contracted graphs.

    Every connected partition has a spanning forest omitting some cycle
    edge. Solve the spanning tree formed by deleting each cycle edge and
    take extrema over the union. Do not sum tree partition counts: the
    same partition may occur in multiple spanning trees. A cycle of c
    vertices has 2**c-c distinct connected partitions (zero or one cut
    denotes the same one-block partition). The other n-c edges are bridges.
    Return None if the deterministic work budget would be exceeded.
    """
    from collections import deque
    n=len(comp)
    degree={u:len(neighbors[u]) for u in comp}
    queue=deque(u for u in comp if degree[u]==1)
    while queue:
        u=queue.popleft()
        if degree[u]!=1:
            continue
        degree[u]=0
        for v in neighbors[u]:
            if degree[v]>0:
                degree[v]-=1
                if degree[v]==1:
                    queue.append(v)
    core={u for u in comp if degree[u]>0}
    if len(core)<3 or any(degree[u]!=2 for u in core):
        raise ValueError("invalid unicyclic core")
    cycle_edges=sorted((u,v) for u in core for v in neighbors[u]&core if u<v)
    if len(cycle_edges)!=len(core):
        raise ValueError("invalid unicyclic edge count")
    if len(core)>cycle_cap or n*len(core)>work_cap:
        return None
    local={u:set(neighbors[u]) for u in comp}
    low=high=None
    low_part=high_part=None
    states=0
    for a,b in cycle_edges:
        local[a].remove(b);local[b].remove(a)
        try:
            lo,hi,_,lp,hp,visited=_tree_partition_extrema(comp,local,signs,units)
        finally:
            local[a].add(b);local[b].add(a)
        states+=visited
        if low is None or lo<low:
            low,low_part=lo,lp
        if high is None or hi>high:
            high,high_part=hi,hp
    count=((1<<len(core))-len(core))<<(n-len(core))
    return low,high,count,low_part,high_part,states,len(core)


def scalable_partition_bounds(votes, *, must_link=(), possible_link=(), cannot_link=(),
                              threshold=2, reliability=0.75, exact_component_cap=12,
                              component_cache=None):
    """Contract attested links, decompose, and solve additive margin extrema.

    For a component of <= cap contracted units, subset DP enumerates connected
    conflict-free blocks, not whole partitions. The recurrence chooses the
    block containing the least remaining unit. Larger conflict-free trees and bounded-work unicyclic graphs use exact DP; other
    large components use a safe outer bound (not an attained extremum). Must-link conflicts are rejected
    even on the approximate path. Fragility is monotone in the unit margin.
    """
    from functools import lru_cache
    if (type(exact_component_cap) is not int or not 0<=exact_component_cap<=12
            or type(threshold) is not int or threshold<1 or not 0.5<reliability<1):
        raise ValueError("invalid model parameters")
    if any(not isinstance(k,str) or not k or type(v) is not int or v not in (-1,1)
           for k,v in votes.items()):
        raise ValueError("invalid signed report")
    if component_cache is not None and type(component_cache) is not PartitionComponentCache:
        raise ValueError("invalid component cache")
    ids=sorted(votes)
    parent={i:i for i in ids}
    def find(a):
        while parent[a]!=a:
            parent[a]=parent[parent[a]]
            a=parent[a]
        return a
    def edges(values):
        result=set()
        for a,b in values:
            if a==b or a not in votes or b not in votes:
                raise ValueError("invalid lineage edge")
            result.add(tuple(sorted((a,b))))
        return result
    required=edges(must_link)
    possible=edges(possible_link)|required
    forbidden=edges(cannot_link)
    for a,b in sorted(required):
        ra,rb=find(a),find(b)
        if ra!=rb:
            parent[max(ra,rb)]=min(ra,rb)
    units={}
    for i in ids:
        units.setdefault(find(i),[]).append(i)
    neighbors={u:set() for u in units}
    conflicts={u:set() for u in units}
    for a,b in forbidden:
        a,b=find(a),find(b)
        if a==b:
            raise ValueError("contradictory must/cannot lineage constraints")
        conflicts[a].add(b);conflicts[b].add(a)
    for a,b in possible:
        a,b=find(a),find(b)
        if a!=b and b not in conflicts[a]:
            neighbors[a].add(b);neighbors[b].add(a)
    signs={u:sum({votes[i] for i in members}) for u,members in units.items()}
    # A mixed must-link unit remains conflicting in any larger block.
    # Its sign is zero, but its presence suppresses the entire merged block.
    components=[]
    unseen=set(units)
    for root in sorted(units):
        if root not in unseen:
            continue
        unseen.remove(root)
        queue=[root]
        for u in queue:
            new=neighbors[u]&unseen
            unseen.difference_update(new)
            queue.extend(sorted(new))
        components.append(sorted(queue))
    lower=upper=0
    exact=True
    total_count=1
    min_partition,max_partition=[],[]
    details=[]
    reused=solved=0
    for comp in components:
        n=len(comp)
        if n>exact_component_cap:
            local=set(comp)
            if (sum(len(neighbors[u]) for u in comp)==2*(n-1)
                    and not any(conflicts[u]&local for u in comp)):
                lo,hi,count,low_part,high_part,states=_tree_partition_extrema(
                    comp,neighbors,signs,units)
                lower+=lo;upper+=hi
                if total_count is not None:
                    total_count*=count
                min_partition.extend(low_part);max_partition.extend(high_part)
                details.append({"units":n,"mode":"exact_tree_dp","lower":lo,"upper":hi,
                                "partitions":count,"states":states})
                solved+=1
                continue
            if (sum(len(neighbors[u]) for u in comp)==2*n
                    and not any(conflicts[u]&local for u in comp)):
                cycle=_unicyclic_partition_extrema(comp,neighbors,signs,units)
                if cycle is not None:
                    lo,hi,count,low_part,high_part,states,cycle_size=cycle
                    lower+=lo;upper+=hi
                    if total_count is not None:
                        total_count*=count
                    min_partition.extend(low_part);max_partition.extend(high_part)
                    details.append({"units":n,"mode":"exact_unicyclic_dp","lower":lo,"upper":hi,
                                    "partitions":count,"states":states,"cycle_size":cycle_size})
                    solved+=1
                    continue
            lo=-sum(signs[u]==-1 for u in comp)
            hi=sum(signs[u]==1 for u in comp)
            # A nonempty uniformly signed component must retain at least one
            # concordant block; forbidden links cannot remove all its roots.
            if all(signs[u]==1 for u in comp):
                lo=1
            elif all(signs[u]==-1 for u in comp):
                hi=-1
            # Each concordant root consumes at least one pure unit. Dropping
            # all other structural constraints can only widen the interval.
            exact=False
            total_count=None
            details.append({"units":n,"mode":"outer_bound","lower":lo,"upper":hi})
            lower+=lo;upper+=hi
            continue
        pos={u:i for i,u in enumerate(comp)}
        adjacency=[sum(1<<pos[v] for v in neighbors[u] if v in pos) for u in comp]
        conflict=[sum(1<<pos[v] for v in conflicts[u] if v in pos) for u in comp]
        key=(tuple(tuple(units[u]) for u in comp),tuple(signs[u] for u in comp),
             tuple(adjacency),tuple(conflict))
        cached=component_cache._get(key) if component_cache is not None else None
        if cached is not None:
            lo,hi,count,low_part,high_part,states=cached
            min_partition.extend(low_part);max_partition.extend(high_part)
            lower+=lo;upper+=hi
            if total_count is not None:
                total_count*=count
            details.append({"units":n,"mode":"exact_dp","lower":lo,"upper":hi,
                            "partitions":count,"states":states})
            reused+=1
            continue
        full=(1<<n)-1
        blocks=[[] for _ in comp]
        def indices(mask):
            while mask:
                bit=mask&-mask
                yield bit.bit_length()-1
                mask^=bit
        for mask in range(1,full+1):
            members=list(indices(mask))
            if any(conflict[i]&mask for i in members):
                continue
            reached=1<<members[0]
            while True:
                expanded=reached
                for i in indices(reached):
                    expanded|=adjacency[i]&mask
                if expanded==reached:
                    break
                reached=expanded
            if reached!=mask:
                continue
            local={signs[comp[i]] for i in members}
            value=next(iter(local)) if len(local)==1 else 0
            blocks[members[0]].append((mask,value))
        @lru_cache(None)
        def solve(mask):
            if not mask:
                return 0,0,1,0,0
            least=(mask&-mask).bit_length()-1
            lo,hi,count,low_choice,high_choice=None,None,0,0,0
            for block,value in blocks[least]:
                if block&mask!=block:
                    continue
                a,b,c,_,_=solve(mask^block)
                count+=c
                if lo is None or a+value<lo:
                    lo,low_choice=a+value,block
                if hi is None or b+value>hi:
                    hi,high_choice=b+value,block
            return lo,hi,count,low_choice,high_choice
        lo,hi,count,_,_=solve(full)
        def reconstruct(which):
            mask=full;out=[]
            while mask:
                block=solve(mask)[which]
                out.append(tuple(sorted(r for i in indices(block) for r in units[comp[i]])))
                mask^=block
            return out
        low_part,high_part=tuple(reconstruct(3)),tuple(reconstruct(4))
        states=solve.cache_info().currsize
        if component_cache is not None:
            component_cache._put(key,(lo,hi,count,low_part,high_part,states))
        solved+=1
        min_partition.extend(low_part);max_partition.extend(high_part)
        lower+=lo;upper+=hi
        if total_count is not None:
            total_count*=count
        details.append({"units":n,"mode":"exact_dp","lower":lo,"upper":hi,
                        "partitions":count,"states":solve.cache_info().currsize})
    def prob(m):
        z=m*math.log(reliability/(1-reliability))
        return 1/(1+math.exp(-z)) if z>=0 else math.exp(z)/(1+math.exp(z))
    return {"exact":exact,"admissible_partitions":total_count,
            "lower_margin":lower,"upper_margin":upper,
            "lower":prob(lower),"upper":prob(upper),
            "lower_fragility":max(0,lower-threshold+1),
            "upper_fragility":max(0,upper-threshold+1),
            "minimum_partition":min_partition if exact else None,
            "maximum_partition":max_partition if exact else None,
            "components":details,"reports":len(ids),"contracted_units":len(units),
            "reused_exact_components":reused,"solved_exact_components":solved,
            "scope":"conditional exact or conservative partition margin bounds; not calibrated confidence"}
