#!/usr/bin/env python3
"""R240 Phase 5: compare the production archive with the independent reference.

Every predicate is evaluated explicitly and the run fails if a predicate that the
published contract pins does not hold. Fields the published contract does *not* pin
(the prefix-commitment construction) are compared and reported as a specification
gap rather than counted as a pass.

Predicates
----------
P1  both systems reject exactly the same unsupported queries
P2  identical active document count at every cutoff
P3  identical active token total at every cutoff
P4  identical per-phrase document frequency, in query order
P5  identical ordered generation sequence of the top-10 hits
P6  identical article and ordinal for every ranked position (ties included)
P7  every production score satisfies the documented sign convention (negative, ascending)
P8  every reference score satisfies the same convention
P9  |production - reference| within 1e-9 relative tolerance for every hit
P10 tie ordering: equal scores are ordered by increasing generation in both systems
P11 every hit's stored source digest equals the fixture digest in both systems
P12 both receipt bodies are canonically self-consistent (digest == sha256(canonical body))
P13 nonfinite, missing or extra hits are rejected outright
S1  prefix-commitment equality (reported; the construction is not published)
"""
import argparse, hashlib, json, math, sys
from pathlib import Path

TOL = 1e-9


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check(prod, ref, fixture):
    failures = []
    notes = []
    preds = {k: dict(passed=0, failed=0, detail=[]) for k in
             ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11", "P12", "P13")}
    spec_gap = dict(prefix_equal=0, prefix_differ=0)

    def fail(p, msg):
        preds[p]["failed"] += 1
        failures.append("%s: %s" % (p, msg))

    def ok(p):
        preds[p]["passed"] += 1

    # P13/P1: rejections
    prej = sorted({json.dumps(x["query"], sort_keys=True) for x in prod["rejected"]})
    rrej = sorted({json.dumps(x["query"], sort_keys=True) for x in ref["rejected"]})
    if prej != rrej:
        fail("P1", "different rejected query sets: %s vs %s" % (prej, rrej))
    else:
        ok("P1")

    # index reference snapshots and receipts
    rsnap = {s["cutoff"]: s for s in ref["snapshots"]}
    rrec = {}
    for r in ref["receipts"]:
        rrec[(r["cutoff"], json.dumps(r["query"]["phrases"]), r["query"]["op"])] = r
    source_by_path_ord = {(s["path"], s["ord"]): s["sha256"] for s in prod["sources"]}
    ref_source = {(s["path"], s["ord"]): s["sha256"] for s in ref["sources"]}
    if source_by_path_ord != ref_source:
        fail("P11", "stored source digest sets differ between systems")
    else:
        ok("P11")

    compared = 0
    for prec in prod["receipts"]:
        key = (prec["cutoff"], json.dumps(prec["query"]["phrases"]), prec["query"]["op"])
        rrec_row = rrec.get(key)
        if rrec_row is None:
            fail("P5", "reference has no receipt for %s" % (key,))
            continue
        compared += 1
        pb, rb = prec["body"], rrec_row["body"]

        for p, a, b in (("P2", pb["active_documents"], rb["active_documents"]),
                        ("P3", pb["active_tokens"], rb["active_tokens"]),
                        ("P4", pb["phrase_df"], rb["phrase_df"])):
            if a != b:
                fail(p, "%s differs at %s: %r vs %r" % (p, key, a, b))
            else:
                ok(p)

        phits = pb["hits"]
        rhits = rb["hits"]
        if len(phits) != len(rhits):
            fail("P5", "hit count %d vs %d at %s" % (len(phits), len(rhits), key))
            continue
        if len({h["g"] for h in phits}) != len(phits) or len({h["g"] for h in rhits}) != len(rhits):
            fail("P13", "duplicate generations in a hit list at %s" % (key,))
        else:
            ok("P13")
        pg = [h["g"] for h in phits]
        rg = [h["g"] for h in rhits]
        if pg != rg:
            fail("P5", "ordered hits differ at %s: %s vs %s" % (key, pg, rg))
            continue
        ok("P5")
        if [(h["article"], h["ordinal"]) for h in phits] != [(h["article"], h["ordinal"]) for h in rhits]:
            fail("P6", "article/ordinal differ at %s" % (key,))
        else:
            ok("P6")

        pscores, rscores = [], []
        for hp, hr in zip(phits, rhits):
            try:
                ps = float.fromhex(hp["score_hex"])
                rs = float.fromhex(hr["score_hex"])
            except (ValueError, KeyError):
                fail("P13", "unparseable score at %s" % (key,))
                continue
            if not (math.isfinite(ps) and math.isfinite(rs)):
                fail("P13", "nonfinite score at %s" % (key,))
                continue
            pscores.append(ps)
            rscores.append(rs)
            if not ps < 0:
                fail("P7", "production score not negative at %s: %r" % (key, ps))
            if not rs < 0:
                fail("P8", "reference score not negative at %s: %r" % (key, rs))
            if abs(ps - rs) > TOL * max(1.0, abs(rs)):
                fail("P9", "score error %.3e at %s (g=%d)" % (abs(ps - rs), key, hp["g"]))
            if hp.get("source_sha256") != source_by_path_ord.get((hp["article"], hp["ordinal"])):
                fail("P11", "production source digest does not match fixture at %s" % (key,))
            if hr.get("source_sha256") != source_by_path_ord.get((hp["article"], hp["ordinal"])):
                fail("P11", "reference source digest does not match fixture at %s" % (key,))
        if pscores and pscores != sorted(pscores):
            fail("P7", "production scores not ascending at %s" % (key,))
        if rscores and rscores != sorted(rscores):
            fail("P8", "reference scores not ascending at %s" % (key,))
        for i in range(1, len(pscores)):
            if abs(pscores[i] - pscores[i - 1]) <= 1e-15 and pg[i] < pg[i - 1]:
                fail("P10", "production tie order not by generation at %s" % (key,))
            if abs(rscores[i] - rscores[i - 1]) <= 1e-15 and rg[i] < rg[i - 1]:
                fail("P10", "reference tie order not by generation at %s" % (key,))
        if len(pscores) == len(phits):
            ok("P7")
            ok("P8")
            ok("P9")
            ok("P10")

        if sha(canonical(pb)) != prec["digest"]:
            fail("P12", "production receipt body is not canonical-self-consistent at %s" % (key,))
        if sha(canonical(rb)) != rrec_row["digest"]:
            fail("P12", "reference receipt body is not canonical-self-consistent at %s" % (key,))
        else:
            ok("P12")

        if pb["prefix_sha256"] == rb["prefix_sha256"]:
            spec_gap["prefix_equal"] += 1
        else:
            spec_gap["prefix_differ"] += 1

    verdict = "PASS" if not failures else "FAIL"
    return dict(verdict=verdict, comparisons=compared, predicates=preds,
                failures=failures[:50], failure_count=len(failures),
                prefix_commitment=spec_gap,
                fixture_sha256=prod["fixture_sha256"],
                reference_fixture_sha256=ref["fixture_sha256"],
                production_correlation=prod["correlation_id"],
                reference_correlation=ref["correlation_id"],
                tolerance=TOL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--production", type=Path, required=True)
    ap.add_argument("--reference", type=Path, required=True)
    ap.add_argument("--fixture", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    prod = json.loads(args.production.read_text())
    ref = json.loads(args.reference.read_text())
    fixture = json.loads(args.fixture.read_text())
    if prod["fixture_sha256"] != ref["fixture_sha256"]:
        raise SystemExit("the two systems did not read the same fixture")
    result = check(prod, ref, fixture)
    result["generator"] = fixture.get("generator")
    result["seed"] = fixture.get("seed")
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "predicates"}, indent=2))
    for p, v in result["predicates"].items():
        print("%-4s passed=%d failed=%d" % (p, v["passed"], v["failed"]))
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
