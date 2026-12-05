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
