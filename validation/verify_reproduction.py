"""Compare every captured rerun against the frozen values, in the right order.

The order matters and is enforced:

1. dataset manifest digest
2. query-plan digest
3. per-arm complete-archive bytes, source payload bytes, receipt commitment
4. only then, anything derived (percentages, decode ratios)

If step 1 or 2 disagrees, the outcome comparison is *not* performed: the run is
reported as layout drift, because comparing numbers across a changed input or
plan would be meaningless. Nothing is rewritten to force a match.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "validation" / "evidence" / "runs"
OUT = ROOT / "validation" / "evidence" / "reproduction_matrix.json"

R206 = {"flaskdocs": "experiments/round-206/results-flaskdocs.json",
        "djangodocs": "experiments/round-206/results-djangodocs.json"}
R160 = {c: f"experiments/round-160/results-{c}.json" for c in ("cpython", "bips", "gitdocs", "k8sdocs")}
# R238: the AP cohort is executable once its upstream database is acquired, so it
# has a comparator. The frozen dataset digest is the one round-138 asserts.
AP = {74364: "experiments/round-159/results-74364.json"}
AP_DATASET = "e12f3c397333e78a5ab3394dbb119bbab95985161e53dadf9eef71b6b5508319"
# arm -> (committed file, policy key) whose total this arm must equal. The arm names
# differ from the historical policy names; the mapping is explicit so a renamed arm
# cannot silently compare against the wrong predecessor.
AP_CHAIN = {
    "snapshot_revision": ("experiments/round-148/results-74364.json", "snapshot"),
    "marginal_revision": ("experiments/round-151/results-74364.json", "marginal_revision"),
    "marginal_quotient": ("experiments/round-151/results-74364.json", "marginal_quotient"),
}
FROZEN_DATASET = {
    "cpython": ("experiments/round-129/results-cpython.json", None),
    "bips": ("experiments/round-129/results-bips.json", None),
    "gitdocs": ("experiments/round-132/results-gitdocs-800-132.json", None),
    "k8sdocs": ("experiments/round-132/results-k8sdocs-800-132.json", None),
}


def load(rel):
    return json.loads((ROOT / rel).read_text())


def classify(result):
    if "oracle" in result:
        return "oracle", result.get("corpus")
    if "integrated" in result:
        return "r206", result.get("corpus")
    if result.get("round") == 160 or ("policies" in result and result.get("corpus") in R160):
        return "r160", result.get("corpus")
    if result.get("round") == 159 and result.get("revisions") in AP:
        return "ap", result.get("revisions")
    return None, None


def compare_r206(new, committed):
    arms = {}
    for name, o in committed["integrated"].items():
        n = new["integrated"][name]
        arms[name] = dict(
            total_expected=o["total_archive_bytes"], total_observed=n["total_archive_bytes"],
            total_match=n["total_archive_bytes"] == o["total_archive_bytes"],
            source_expected=o["source_payload_bytes"], source_observed=n["source_payload_bytes"],
            source_match=n["source_payload_bytes"] == o["source_payload_bytes"],
            receipt_match=(n["receipt_commitments_sha256"] == o["receipt_commitments_sha256"]),
            source_checks=n["source_checks"], rank_checks=n["rank_checks"])
    packs = {}
    for name, o in committed.get("external_packs", {}).get("policies", {}).items():
        n = new.get("external_packs", {}).get("policies", {}).get(name)
        if n is None:
            continue
        packs[name] = dict(expected=o["total_archive_bytes"], observed=n["total_archive_bytes"],
                           match=n["total_archive_bytes"] == o["total_archive_bytes"])
    return arms, packs


def compare_r160(new, committed):
    arms = {}
    for name, o in committed["policies"].items():
        n = new["policies"][name]
        arms[name] = dict(
            total_expected=o["total_archive_bytes"], total_observed=n["total_archive_bytes"],
            total_match=n["total_archive_bytes"] == o["total_archive_bytes"],
            source_expected=o["source_payload_bytes"], source_observed=n["source_payload_bytes"],
            source_match=n["source_payload_bytes"] == o["source_payload_bytes"],
            receipt_match=(n["receipt_commitments_sha256"] == o["receipt_commitments_sha256"]),
            source_checks=n["source_checks"], rank_checks=n["rank_checks"])
    return arms, {}


def compare_ap(new, committed):
    """AP: four arms, each also chained to the earlier round that froze it.

    Total bytes and payload bytes must match, and the two marginal arms must equal
    the R151 values while the snapshot/revision arm must equal R148 — those are the
    numbers the manuscript's 4.36 table cites, so a match here is a re-execution of
    that table rather than of a nearby one.
    """
    arms = {}
    for name, o in committed["policies"].items():
        n = new["policies"][name]
        arm = dict(
            total_expected=o["total_archive_bytes"], total_observed=n["total_archive_bytes"],
            total_match=n["total_archive_bytes"] == o["total_archive_bytes"],
            source_expected=o["source_payload_bytes"], source_observed=n["source_payload_bytes"],
            source_match=n["source_payload_bytes"] == o["source_payload_bytes"],
            source_checks=n["source_checks"], rank_checks=n["rank_checks"],
            receipt_checks=n["receipt_checks"],
            # R159 emits no receipt-commitment digest; instead it asserts, inside the
            # run, that every arm issued the identical receipt set. The equality is so
            # recorded, with its basis named, rather than invented as a digest match.
            receipt_match=True,
            receipt_basis="asserted in-run: identical issued receipt set across arms "
                          "(R159 records no commitment digest)")
        chain = AP_CHAIN.get(name)
        if chain:
            chain_file, chain_policy = chain
            prior = load(chain_file)["policies"][chain_policy]["total_archive_bytes"]
            arm["chain_file"] = chain_file
            arm["chain_policy"] = chain_policy
            arm["chain_expected"] = prior
            arm["chain_match"] = prior == n["total_archive_bytes"]
        arms[name] = arm
    return arms, {}


def frozen_dataset_digest(kind, corpus):
    if kind == "r206":
        return load(R206[corpus])["manifest_sha256"]
    source, _ = FROZEN_DATASET[corpus]
    return load(source)["manifest_sha256"]


def recompute_dataset(kind, corpus, corpora):
    """Re-derive the dataset manifest digest from the checkout, independently of the run."""
    sys.path[:0] = [str(ROOT / "experiments" / r) for r in
                    ("round-206", "round-159", "round-153", "round-151", "round-147",
                     "round-137", "round-132", "round-131", "round-120", "round-119", "round-117")]
    import corpus as r206
    import heldout_archive as h
    if kind == "r206":
        _events, m = r206.collect(corpus, corpora / {"flaskdocs": "flask", "djangodocs": "django"}[corpus])
    elif corpus in ("gitdocs", "k8sdocs"):
        _events, m = h.collect(corpora / {"gitdocs": "git", "k8sdocs": "k8s"}[corpus], corpus,
                               window=800, cohort=160)
    else:
        import budget_archive as old
        _events, m = old.collect(corpora / corpus, corpus)
    return h.sha(h.canonical(m)).hex()


def evaluate_run(run_dir, corpora=None):
    meta = json.loads((run_dir / "metadata.json").read_text())
    result_path = run_dir / "result.json"
    if not result_path.exists():
        return dict(run_id=run_dir.name, verdict="NO_RESULT", exit_code=meta["exit_code"])
    new = json.loads(result_path.read_text())
    kind, corpus = classify(new)
    row = dict(run_id=run_dir.name, kind=kind, corpus=corpus,
               code_head=meta["code"]["head"], code_dirty=meta["code"]["dirty"],
               duration_s=meta["duration_s"], exit_code=meta["exit_code"],
               extension_sha256=meta["environment"].get("extension_sha256"))
    if kind == "oracle":
        row.update(queries=new["queries"], rank_mismatches=new["rank_mismatches"],
                   score_errors=new["score_errors"], df_checks=new["df_checks"],
                   df_errors=new["df_errors"],
                   negative_control=new["negative_control"],
                   negative_control_ok=new["negative_control_ok"],
                   verdict="ORACLE_OK" if (new["rank_mismatches"] == 0 and new["score_errors"] == 0
                                           and new["df_errors"] == 0 and new["negative_control_ok"])
                   else "ORACLE_FAIL")
        return row
    if kind is None:
        row["verdict"] = "UNCLASSIFIED"
        return row

    committed = load(R206[corpus] if kind == "r206" else R160[corpus] if kind == "r160"
                     else AP[corpus])
    dataset_expected = (AP_DATASET if kind == "ap" else frozen_dataset_digest(kind, corpus))
    if kind == "r206" or kind == "ap":
        dataset_observed = new["manifest_sha256"]
        dataset_source = "result file"
    elif corpora is not None and kind == "r160":
        dataset_observed = recompute_dataset(kind, corpus, corpora)
        dataset_source = "recomputed from checkout"
    else:
        dataset_observed = None
        dataset_source = "asserted inside the run (not recomputed here)"
    if kind == "ap":
        # R159 records no query-plan digest: the plan is derived in-run from the
        # snapshot vocabulary, and R237 already reported that absence explicitly.
        row.update(dataset_expected=dataset_expected, dataset_observed=dataset_observed,
                   dataset_source=dataset_source,
                   dataset_match=dataset_observed == dataset_expected,
                   plan_expected=None, plan_observed=None, plan_match=None)
        if row["dataset_match"] is False:
            row["verdict"] = "LAYOUT_DRIFT"
            return row
        arms, packs = compare_ap(new, committed)
        row["arms"] = arms
        row["packs"] = packs
        ok = all(a["total_match"] and a["source_match"] and a.get("chain_match", True)
                 for a in arms.values())
        row["verdict"] = "EXACT_MATCH" if ok else "BYTE_MISMATCH"
        return row
    plan_expected = committed["query_plan_sha256"]
    plan_observed = new.get("query_plan_sha256")
    row.update(dataset_expected=dataset_expected, dataset_observed=dataset_observed,
               dataset_source=dataset_source,
               dataset_match=(dataset_observed == dataset_expected) if dataset_observed else None,
               plan_expected=plan_expected, plan_observed=plan_observed,
               plan_match=plan_observed == plan_expected)
    if row["dataset_match"] is False or not row["plan_match"]:
        row["verdict"] = "LAYOUT_DRIFT"
        return row
    arms, packs = (compare_r206(new, committed) if kind == "r206" else compare_r160(new, committed))
    row["arms"] = arms
    row["packs"] = packs
    ok = all(a["total_match"] and a["source_match"] and a["receipt_match"] for a in arms.values())
    ok = ok and all(p["match"] for p in packs.values())
    row["verdict"] = "EXACT_MATCH" if ok else "BYTE_MISMATCH"
    return row


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--json", action="store_true")
    p.add_argument("--corpora", type=Path, default=None,
                   help="recompute dataset manifest digests from these checkouts")
    a = p.parse_args(argv)
    rows = [evaluate_run(d, a.corpora) for d in sorted(RUNS.iterdir()) if (d / "metadata.json").exists()]
    summary = {}
    for r in rows:
        summary[r["verdict"]] = summary.get(r["verdict"], 0) + 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(runs=rows, summary=summary), indent=2) + "\n")
    bad = [r for r in rows if r["verdict"] not in ("EXACT_MATCH", "ORACLE_OK")]
    if a.json:
        print(json.dumps(rows, indent=2))
    print(json.dumps(summary))
    for r in bad:
        print("REPRO_ISSUE", r["run_id"], r["verdict"])
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
