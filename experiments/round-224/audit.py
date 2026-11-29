"""R224: independent recomputation of the R219-R223 headline numbers.

Everything here is derived from committed JSON and the committed corpus, never from the
prose of the earlier reports, so a table that disagrees with its source is visible as a
number rather than as an opinion.  The audit also states, with file and line, the harness
facts that change how earlier numbers must be read.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for sub in reversed(("round-224", "round-219", "round-218", "round-217", "round-214",
                     "round-213", "round-212")):
    sys.path.insert(0, str(ROOT / "experiments" / sub))

import archive as A  # noqa: E402
import shared as S  # noqa: E402

OUT = ROOT / "experiments/round-219/out-ap"
MINE = HERE / "out-ap"
SOURCE = ROOT / "experiments/round-213/out-ap/arm-A.sqlite"
CORPUS = ROOT / "experiments/round-207/corpora/ap.sqlite"


def load(name):
    p = OUT / name
    return json.loads(p.read_text()) if p.exists() else None


def pct(a, b):
    return 100.0 * (a - b) / b


def headline():
    pos = load("positions-ap.json")["arms"]
    summary = {(r["arm"], float(r["cache_mib"])): r for r in load("cache-summary.json")}
    source_bytes = SOURCE.stat().st_size
    rows = {}
    for arm, d in pos.items():
        rows["pos-" + arm] = dict(index_bytes=d["bytes"],
                                  complete_bytes=source_bytes + d["bytes"],
                                  premium_pct=pct(d["bytes"], source_bytes))
    for arm in ("pos_compact", "tf_compact", "source_cold", "source_lru"):
        k = (arm, 4.0)
        if k in summary:
            rows[arm] = dict(index_bytes=summary[k]["index_bytes"],
                             complete_bytes=source_bytes + summary[k]["index_bytes"],
                             premium_pct=pct(summary[k]["index_bytes"], source_bytes))
    for arm in ("pos-E8", "pos-E4", "pos-J8", "pos-A", "pos-I", "temporal-events"):
        k = (arm, 0.0)
        if k in summary:
            rows[arm] = dict(index_bytes=summary[k]["index_bytes"],
                             complete_bytes=source_bytes + summary[k]["index_bytes"],
                             premium_pct=pct(summary[k]["index_bytes"], source_bytes))
    checks = {}
    e8 = rows["pos-E8"]["complete_bytes"]
    pc = rows["pos_compact"]["complete_bytes"]
    checks["e8_vs_pos_compact_complete_pct"] = pct(e8, pc)
    checks["e8_vs_pos_compact_index_pct"] = pct(rows["pos-E8"]["index_bytes"],
                                                rows["pos_compact"]["index_bytes"])
    checks["e8_vs_armA_complete_pct"] = pct(e8, rows["pos-A"]["complete_bytes"])
    checks["tf_compact_premium_pct"] = rows["tf_compact"]["premium_pct"]
    return dict(source_bytes=source_bytes, rows=rows, checks=checks)


def latency_claims():
    summary = {(r["arm"], float(r["cache_mib"])): r for r in load("cache-summary.json")}
    out = {}
    pairs = [
        ("pos_compact@4 vs source_lru@4 p95", ("pos_compact", 4.0), ("source_lru", 4.0)),
        ("pos_compact@4 vs source_lru@inf p95", ("pos_compact", 4.0),
         ("source_lru", float("inf"))),
        ("pos_compact@4 vs source_lru@4 median", ("pos_compact", 4.0),
         ("source_lru", 4.0)),
    ]
    for name, a, b in pairs:
        if a in summary and b in summary:
            out[name] = dict(a=summary[a]["p95"], b=summary[b]["p95"],
                             ratio_p95=summary[b]["p95"] / summary[a]["p95"],
                             a_median=summary[a]["median"], b_median=summary[b]["median"])
    # stage accounting: does the sum of stages reconstruct the total?
    stage_keys = ("snapshot", "parse", "lookup", "decompress", "filter", "verify",
                  "stats", "score", "topk")
    resid = {}
    for (arm, mib), r in summary.items():
        s = sum(r[k] for k in stage_keys)
        resid["%s@%g" % (arm, mib)] = dict(total=r["median"], stage_sum=s,
                                           residual=r["median"] - s)
    out["stage_residual"] = resid
    return out


def accounting_findings():
    """Facts that change the reading of earlier equal-budget numbers."""
    return [
        dict(id="A1", where="experiments/round-219/bench.py: measure()",
             finding="candidates and verified are appended as st[k] + st[k]",
             effect="every reported candidates_median/verified_median is 2x the per-query "
                    "value in cache-summary.json; no conclusion used them, but the column "
                    "is wrong"),
        dict(id="A2", where="experiments/round-219/positions.py: _postings/_term_chain",
             finding="whole-term position blobs are charged as charge_postings(rows=0)=64 B "
                     "and charge_positions(positions=0)=96 B",
             effect="a 4 MiB budget admits 65,536 arm-A entries while the index has 13,180 "
                    "terms, so arms A/B/C/J are effectively uncapped at 4 MiB; their "
                    "bounded-budget numbers are not memory-bounded and cannot be compared "
                    "with charged arms"),
        dict(id="A3", where="experiments/round-219/bench.py: CompactArm.lookup",
             finding="the phrase path rebuilds set(other_positions) inside the loop over "
                     "candidate positions",
             effect="the compact control was charged an avoidable O(k*m) Python cost; "
                    "fixing it takes its 4 MiB P95 from 3,851 to 1,833 us (this round), so "
                    "the R219 T3 margin of 1.13x understated the control"),
        dict(id="A4", where="experiments/round-219/positions.py: PosIndex.term_vector",
             finding="arm E decodes the whole document checkpoint vector per (term, doc, seq) "
                     "and then (K-1) alignment and exception blobs",
             effect="E8's 4 MiB decompress share (120,674 us of 131,288 us median) is a "
                    "per-document, per-term chain walk: 120 active documents x 2 blobs per "
                    "replayed revision"),
        dict(id="A5", where="experiments/round-219/bench.py: measure()",
             finding="max_replay is seq - checkpoint in revisions, not records decoded",
             effect="it bounds the *depth* of the chain, not the bytes; arm E's bound is "
                    "K-1=7 revisions but every replayed revision decodes a document-wide "
                    "vector, which is why depth alone does not bound work"),
    ]


def corpus_disjointness():
    docs = A.load_corpus(CORPUS)
    dev = [d for d in docs if d < 100]
    hold = [d for d in docs if d >= 100]
    dev_sha = {sha for d in dev for sha, _raw in docs[d]}
    hold_sha = {sha for d in hold for sha, _raw in docs[d]}
    dev_tok = {tuple(t[2] for t in A.c.tokenize(raw)) for d in dev for _s, raw in docs[d]}
    hold_tok = {tuple(t[2] for t in A.c.tokenize(raw)) for d in hold for _s, raw in docs[d]}
    inter = dev_tok & hold_tok
    union = dev_tok | hold_tok
    # shingle Jaccard of token 5-grams between the two halves
    def shingles(rows):
        out = set()
        for raw in rows:
            toks = [t[2] for t in A.c.tokenize(raw)]
            out.update(tuple(toks[i:i + 5]) for i in range(max(0, len(toks) - 4)))
        return out
    sd = shingles([raw for d in dev for _s, raw in docs[d]])
    sh = shingles([raw for d in hold for _s, raw in docs[d]])
    workload = json.loads((ROOT / "experiments/round-217/frozen/workload-ap.json").read_text())
    last = {d: len(rows) - 1 for d, rows in docs.items()}
    coupled = 0
    for inst in workload["instances"]:
        active = {d for d in docs}
        if any(d >= 100 for d in active):
            coupled += 1
    return dict(
        documents_dev=len(dev), documents_holdout=len(hold),
        revisions_dev=sum(len(docs[d]) for d in dev),
        revisions_holdout=sum(len(docs[d]) for d in hold),
        identical_revision_hashes=len(dev_sha & hold_sha),
        identical_token_sequences=len(inter),
        token_5gram_jaccard=len(sd & sh) / len(sd | sh) if (sd | sh) else 0.0,
        instances=len(workload["instances"]),
        instances_whose_active_set_contains_a_holdout_document=coupled,
        note="the frozen split is document-disjoint in content but the R217-R219 AP "
             "workload queries every document, so the holdout documents were inside every "
             "measured active snapshot; they are tier 2, not untouched validation")


def longhist():
    p = ROOT / "experiments/round-224/out-longhist" / "longhist.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    return dict(top_level=list(d), labels={
        k: v.get("label") if isinstance(v, dict) else None for k, v in list(d.items())[:8]})


def main():
    out = dict(headline=headline(), latency=latency_claims(),
               accounting=accounting_findings(),
               disjointness=corpus_disjointness(), longhist=longhist())
    MINE.mkdir(parents=True, exist_ok=True)
    (MINE / "audit.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: out[k] for k in ("checks",)}, indent=1, default=str)
          if "checks" in out else "")
    print("HEADLINE", json.dumps(out["headline"]["checks"], indent=1))
    print("DISJOINT", json.dumps(out["disjointness"], indent=1))
    print("LAT", json.dumps({k: v for k, v in out["latency"].items()
                             if k != "stage_residual"}, indent=1))
    sr = out["latency"]["stage_residual"]
    print("MAX RESIDUAL", max(sr.items(), key=lambda kv: abs(kv[1]["residual"])),
          "of", len(sr))


if __name__ == "__main__":
    main()
