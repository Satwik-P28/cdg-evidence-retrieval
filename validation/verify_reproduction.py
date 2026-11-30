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

    committed = load(R206[corpus] if kind == "r206" else R160[corpus])
    dataset_expected = frozen_dataset_digest(kind, corpus)
    if kind == "r206":
        dataset_observed = new["manifest_sha256"]
        dataset_source = "result file"
    elif corpora is not None:
        dataset_observed = recompute_dataset(kind, corpus, corpora)
        dataset_source = "recomputed from checkout"
    else:
        dataset_observed = None
        dataset_source = "asserted inside the run (not recomputed here)"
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
