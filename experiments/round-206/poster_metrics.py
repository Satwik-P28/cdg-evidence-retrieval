"""Recompute the poster's headline results from the committed hosted artifacts.

Sources, all committed on this branch:

  research/rounds/round-194/hosted-qasper.json     (CI run 46183348983)
  research/rounds/round-195/hosted-qasper.json     (CI run 46183598115)
  research/rounds/round-196/hosted-19[67]-*.json   (CI run 46183860963)

R95 (CI 44457395997) and R98 (44458788401) committed no machine-readable result file:
their aggregates live only in `research/rounds/round-95/report.md` and
`round-98/report.md`, which record the per-seed and per-budget values the hosted jobs
printed. The GitHub Actions log endpoints return HTTP 403 without repository admin
rights, so those two tables are typed in here from the committed report and are
labelled TRANSCRIBED rather than recomputed. Every other number in this script is
recomputed from a committed JSON file.

Run:  python experiments/round-206/poster_metrics.py
Out:  research/POSTER_METRICS.json
"""

import json
import pathlib
import statistics

ROOT = pathlib.Path(__file__).resolve().parents[2]
ROUNDS = ROOT / "research" / "rounds"
OUT = ROOT / "research" / "POSTER_METRICS.json"

CHECKS = []


def check(name, got, want, tol=1e-6):
    ok = abs(got - want) <= tol if isinstance(want, (int, float)) else got == want
    CHECKS.append({"check": name, "recomputed": got, "published": want, "ok": bool(ok)})
    if not ok:
        raise SystemExit(f"MISMATCH {name}: recomputed {got!r} != published {want!r}")
    return got


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ---------------------------------------------------------------- R95 (transcribed)
# SciFact, 5,183 sources, 188 dev claims with expert-annotated evidence, means over
# fixed seeds 11/37/71. Values from research/rounds/round-95/report.md, tables
# "Test results" and "Selected policy per-seed outcomes".
R95 = {
    "provenance": "TRANSCRIBED from research/rounds/round-95/report.md; CI run 44457395997",
    "corpus": "SciFact original release",
    "sources": 5183,
    "denominator": 188,
    "full_footprint_bytes": {"conventional": 14544896, "compact": 9224192},
    "budgets": {
        "6MiB": {
            "cap_bytes": 6291456,
            "retained_docs_mean": {"conventional": 2220.0, "compact": 3436.0},
            "recall1_hits_mean": {"conventional": 110.0, "compact": 123.6667},
            "recall10_hits_mean": {"conventional": 136.0, "compact": 155.0},
            "recall10_hits_per_seed": {"conventional": [136, 136, 136], "compact": [155, 156, 154]},
        },
        "8MiB": {
            "cap_bytes": 8388608,
            "retained_docs_mean": {"conventional": 2946.33, "compact": 4651.0},
            "recall1_hits_mean": {"conventional": 115.0, "compact": 134.0},
            "recall10_hits_mean": {"conventional": 144.6667, "compact": 170.0},
            "recall10_hits_per_seed": {"conventional": [146, 145, 143], "compact": [170, 170, 170]},
        },
    },
}
for name, b in R95["budgets"].items():
    d = R95["denominator"]
    b["recall10_pct"] = {k: 100.0 * v / d for k, v in b["recall10_hits_mean"].items()}
    b["recall1_pct"] = {k: 100.0 * v / d for k, v in b["recall1_hits_mean"].items()}
    b["recall10_gain_pp"] = b["recall10_pct"]["compact"] - b["recall10_pct"]["conventional"]
R95["observed"] = {
    "stored_saving_pct": 100.0 * (1 - R95["full_footprint_bytes"]["compact"] / R95["full_footprint_bytes"]["conventional"]),
    "gain_pp_6MiB": R95["budgets"]["6MiB"]["recall10_gain_pp"],
    "gain_pp_8MiB": R95["budgets"]["8MiB"]["recall10_gain_pp"],
}
# Published sentences in the R95 report.
check("R95 storage saving pct (published to 2 dp)", round(R95["observed"]["stored_saving_pct"], 2), 36.58, 5e-3)
check("R95 6MiB gain pp", round(R95["observed"]["gain_pp_6MiB"], 4), 10.1064, 5e-4)
check("R95 8MiB gain pp", round(R95["observed"]["gain_pp_8MiB"], 4), 13.4752, 5e-4)
check("R95 6MiB compact R@10 pct", round(R95["budgets"]["6MiB"]["recall10_pct"]["compact"], 4), 82.4468, 5e-4)
check("R95 8MiB compact R@10 pct", round(R95["budgets"]["8MiB"]["recall10_pct"]["compact"], 4), 90.4255, 5e-4)

# ---------------------------------------------------------------- R98 (transcribed)
# QASPER v0.3 dev, 281 papers, 13,266 paragraphs, 1,005 questions, 888 with exact
# text evidence, means over seeds 11/37/71. From research/rounds/round-98/report.md.
R98 = {
    "provenance": "TRANSCRIBED from research/rounds/round-98/report.md; CI run 44458788401",
    "corpus": "QASPER v0.3 dev (paper-scoped paragraph evidence)",
    "papers": 281,
    "paragraphs": 13266,
    "questions": 1005,
    "denominator": 888,
    "full_footprint_bytes": {"conventional": 12099584, "compact": 9822208},
    "full_corpus_recall10": {"hits": 664, "pct": 100.0 * 664 / 888},
    "cells": [
        {"budget": "6MiB", "cap_bytes": 6291456, "policy": "global_hash",
         "docs": {"conventional": 6809.67, "compact": 8434.67},
         "hits10": {"conventional": 460.67, "compact": 525.33},
         "hits1": {"conventional": None, "compact": None}},
        {"budget": "6MiB", "cap_bytes": 6291456, "policy": "paper_balanced_hash",
         "docs": {"conventional": 6483.67, "compact": 8125.67},
         "hits10": {"conventional": 514.67, "compact": 576.0},
         "hits1": {"conventional": None, "compact": None}},
        {"budget": "8MiB", "cap_bytes": 8388608, "policy": "global_hash",
         "docs": {"conventional": 9167.33, "compact": 11337.0},
         "hits10": {"conventional": 554.0, "compact": 612.67},
         "hits1": {"conventional": None, "compact": 224.333}},
        {"budget": "8MiB", "cap_bytes": 8388608, "policy": "paper_balanced_hash",
         "docs": {"conventional": 8798.33, "compact": 11134.0},
         "hits10": {"conventional": 598.33, "compact": 643.67},
         "hits1": {"conventional": None, "compact": 220.333}},
    ],
}
for c in R98["cells"]:
    c["recall10_pct"] = {k: 100.0 * v / R98["denominator"] for k, v in c["hits10"].items()}
    c["gain_pp"] = c["recall10_pct"]["compact"] - c["recall10_pct"]["conventional"]
R98["observed"] = {
    "storage_saving_pct": 100.0 * (1 - R98["full_footprint_bytes"]["compact"] / R98["full_footprint_bytes"]["conventional"]),
    "best_cell": max(R98["cells"], key=lambda c: c["recall10_pct"]["compact"]),
    "paper_balanced_recall1_negative_at_8MiB": {
        "global_hash": 224.333, "paper_balanced_hash": 220.333, "denominator": 888},
}
check("R98 storage saving pct", round(R98["observed"]["storage_saving_pct"], 4), 18.8219, 5e-4)
check("R98 6MiB global compact pct", round(R98["cells"][0]["recall10_pct"]["compact"], 3), 59.159, 5e-3)
check("R98 8MiB balanced compact pct", round(R98["cells"][3]["recall10_pct"]["compact"], 3), 72.485, 5e-3)
check("R98 8MiB balanced conv pct", round(R98["cells"][3]["recall10_pct"]["conventional"], 3), 67.380, 5e-3)
check("R98 6MiB balanced gain pp", round(R98["cells"][1]["gain_pp"], 3), 6.907, 5e-3)
check("R98 8MiB balanced gain pp", round(R98["cells"][3]["gain_pp"], 3), 5.105, 5e-3)

# ------------------------------------------------------------------------ R194
r194 = load(ROUNDS / "round-194" / "hosted-qasper.json")
BUDGETS = [(2048, 4096), (4096, 8192), (4096, 32768)]
R194 = {"provenance": "RECOMPUTED from research/rounds/round-194/hosted-qasper.json; CI 46183348983",
        "questions": r194["questions"], "denominator": r194["cohort"]["questions_with_at_least_one_exact_text_evidence"],
        "layouts": []}
check("R194 eligible questions", R194["denominator"], 888)
full = r194["full_top10_gold"]["recall"]["r10"]
R194["full_candidate_recall10"] = full
for lay in r194["layouts"]:
    entry = {"layout": f"group{lay['group']}-{lay['codec']}" if lay["group"] != "paper" else "whole-paper",
             "codec": lay["codec"], "sqlite_bytes": lay["sqlite_bytes"], "by_budget": {}}
    for bi, (cb, db) in enumerate(BUDGETS):
        rows = lay["rows"][bi * 4:(bi + 1) * 4]
        rank = [r for r in rows if r["policy"] == "rank"][0]
        entry["by_budget"][f"{cb}/{db}"] = {
            "hits": rank["hit"], "empty_queries": rank["empty"],
            "selected_passages": rank["selected_passages"],
            "decoded_bytes": rank["decoded_bytes"],
            "activated_payload_bytes": rank["activated_compressed_payload_bytes"],
            "policies": {r["policy"]: r["hit"] for r in rows},
        }
    R194["layouts"].append(entry)
by_name = {e["layout"]: e for e in R194["layouts"]}
check("R194 group1-brotli5 hits 4096/8192", by_name["group1-brotli5"]["by_budget"]["4096/8192"]["hits"], 594)
check("R194 group1-brotli5 bytes", by_name["group1-brotli5"]["sqlite_bytes"], 10268672)
check("R194 group1-zstd9 bytes", by_name["group1-zstd9-dictionary"]["sqlite_bytes"], 9478144)
check("R194 group4 hits 4096/8192", by_name["group4-zstd9-dictionary"]["by_budget"]["4096/8192"]["hits"], 540)
check("R194 group4 bytes", by_name["group4-zstd9-dictionary"]["sqlite_bytes"], 8474624)
check("R194 group8 hits 4096/8192", by_name["group8-zstd9-dictionary"]["by_budget"]["4096/8192"]["hits"], 468)
check("R194 group8 bytes", by_name["group8-zstd9-dictionary"]["sqlite_bytes"], 8454144)
check("R194 whole-paper hits 4096/8192", by_name["whole-paper"]["by_budget"]["4096/8192"]["hits"], 13)
check("R194 whole-paper empty 4096/8192", by_name["whole-paper"]["by_budget"]["4096/8192"]["empty_queries"], 986)
check("R194 whole-paper hits 4096/32768", by_name["whole-paper"]["by_budget"]["4096/32768"]["hits"], 534)
g1 = by_name["group1-zstd9-dictionary"]
g8 = by_name["group8-zstd9-dictionary"]
R194["observed"] = {
    "group1_to_group8_hits_lost": g1["by_budget"]["4096/8192"]["hits"] - g8["by_budget"]["4096/8192"]["hits"],
    "storage_saving_group8_vs_group1_pct": 100.0 * (1 - g8["sqlite_bytes"] / g1["sqlite_bytes"]),
    "whole_paper_empty_fraction": 986 / 1005,
}

# ------------------------------------------------------------------------ R195
r195 = load(ROUNDS / "round-195" / "hosted-qasper.json")
R195 = {"provenance": "RECOMPUTED from research/rounds/round-195/hosted-qasper.json; CI 46183598115",
        "denominator": r195["cohort"]["questions_with_at_least_one_exact_text_evidence"],
        "budget": "4096/8192", "layouts": []}
check("R195 eligible questions", R195["denominator"], 888)
for lay in r195["layouts"]:
    rows = lay["rows"][4:8]
    rank = [r for r in rows if r["policy"] == "rank"][0]
    R195["layouts"].append({
        "mode": lay.get("mode") or lay.get("name"), "sqlite_bytes": lay["sqlite_bytes"],
        "hits": rank["hit"], "decoded_bytes": rank["decoded_bytes"],
        "empty_queries": rank["empty"],
        "policies": {r["policy"]: r["hit"] for r in rows},
    })
r195_by = {e["mode"]: e for e in R195["layouts"]}
check("R195 individual hits", r195_by["individual"]["hits"], 594)
check("R195 fixed4 hits", r195_by["fixed4"]["hits"], 540)
check("R195 greedy2048 hits", r195_by["greedy2048"]["hits"], 572)
check("R195 dp2048 hits", r195_by["dp2048"]["hits"], 564)
check("R195 dp2048_p4 hits", r195_by["dp2048_penalty4"]["hits"], 594)
check("R195 dp4096_p4 hits", r195_by["dp4096_penalty4"]["hits"], 594)
check("R195 dp4096_p4 decoded", r195_by["dp4096_penalty4"]["decoded_bytes"], 5308542)
ind, p4 = r195_by["individual"], r195_by["dp4096_penalty4"]
R195["observed"] = {
    "dp4096_p4_storage_vs_individual_pct": 100.0 * (1 - p4["sqlite_bytes"] / ind["sqlite_bytes"]),
    "dp4096_p4_decode_vs_individual_pct": 100.0 * (p4["decoded_bytes"] / ind["decoded_bytes"] - 1),
    "fixed4_storage_vs_individual_pct": 100.0 * (1 - r195_by["fixed4"]["sqlite_bytes"] / ind["sqlite_bytes"]),
    "fixed4_hits_vs_individual": r195_by["fixed4"]["hits"] - ind["hits"],
}
check("R195 dp4096_p4 storage pct", round(R195["observed"]["dp4096_p4_storage_vs_individual_pct"], 2), 7.56, 5e-3)
check("R195 dp4096_p4 decode pct", round(R195["observed"]["dp4096_p4_decode_vs_individual_pct"], 2), 47.56, 5e-3)

# ------------------------------------------------------------------------ R196
files = ["hosted-196-balanced.json", "hosted-196-global.json",
         "hosted-197-balanced.json", "hosted-197-global.json"]
runs = [load(ROUNDS / "round-196" / f) for f in files]
MODES = ["compact_individual", "individual", "fixed4", "greedy2048", "dp4096_penalty4", "dp4096"]
CAPS = {"6MiB": 6291456, "8MiB": 8388608}
PUBLISHED_MEAN_HITS = {
    "6MiB": {"compact_individual": 514.5, "individual": 495.75, "fixed4": 478.5,
             "greedy2048": 503.0, "dp4096_penalty4": 512.0, "dp4096": 458.0},
    "8MiB": {"compact_individual": 589.0, "individual": 565.25, "fixed4": 538.0,
             "greedy2048": 568.0, "dp4096_penalty4": 586.5, "dp4096": 502.0},
}
PUBLISHED_MEAN_DOCS = {
    "6MiB": {"compact_individual": 9387.75, "individual": 8575.5, "fixed4": 9611.25,
             "greedy2048": 9578.5, "dp4096_penalty4": 9279.75, "dp4096": 9777.0},
    "8MiB": {"compact_individual": 12755.25, "individual": 11629.5, "fixed4": 13093.75,
             "greedy2048": 13080.5, "dp4096_penalty4": 12620.0, "dp4096": 13266.0},
}
R196 = {"provenance": "RECOMPUTED from four research/rounds/round-196/hosted-*.json; CI 46183860963",
        "runs": [{"seed": r["seed"], "policy": r["policy"]} for r in runs],
        "denominator": runs[0]["cohort"]["questions_with_at_least_one_exact_text_evidence"],
        "budget": "4096/8192", "caps": {}}
check("R196 eligible questions", R196["denominator"], 888)
for capname, cap in CAPS.items():
    per_mode = {}
    for mode in MODES:
        hits, docs, bytes_, bits = [], [], [], []
        for r in runs:
            lay = [l for l in r["layouts"] if l["mode"] == mode and l["storage_cap"] == cap][0]
            row = lay["rows"][1]
            assert (row["context_budget"], row["decode_budget"]) == (4096, 8192)
            hits.append(row["hits"]); docs.append(lay["docs_retained"])
            bytes_.append(lay["sqlite_bytes"]); bits.append(row["eligible_hit_bits"])
        per_mode[mode] = {
            "mean_hits": statistics.mean(hits), "hits_per_run": hits,
            "mean_docs": statistics.mean(docs), "sqlite_bytes": bytes_,
            "hit_bits": bits,
        }
        check(f"R196 {capname} {mode} mean hits", round(per_mode[mode]["mean_hits"], 4),
              PUBLISHED_MEAN_HITS[capname][mode], 5e-4)
        check(f"R196 {capname} {mode} mean docs", round(per_mode[mode]["mean_docs"], 4),
              PUBLISHED_MEAN_DOCS[capname][mode], 5e-4)
    R196["caps"][capname] = per_mode

# Paired comparison against the strongest control, per run (not a paired bootstrap).
PAIRED = {}
for mode in MODES[1:]:
    wins = losses = ties = 0
    delta_total = 0
    for capname in CAPS:
        comp = R196["caps"][capname]["compact_individual"]["hit_bits"]
        for i in range(len(runs)):
            c, m = comp[i], R196["caps"][capname][mode]["hit_bits"][i]
            cs, ms = sum(c), sum(m)
            delta_total += ms - cs
            if ms > cs:
                wins += 1
            elif ms < cs:
                losses += 1
            else:
                ties += 1
    PAIRED[mode] = {"wins": wins, "ties": ties, "losses": losses, "total_delta_hits": delta_total,
                    "comparisons": 2 * len(runs)}
R196["paired_vs_compact_individual"] = PAIRED
# Published: dp4096_penalty4 loses or ties in seven of eight, wins one by one question.
p4p = PAIRED["dp4096_penalty4"]
check("R196 dp4096_p4 wins vs compact", p4p["wins"], 1)
check("R196 dp4096_p4 non-wins", p4p["losses"] + p4p["ties"], 7)
check("R196 dp4096_p4 single win margin", max(
    sum(R196["caps"][c]["dp4096_penalty4"]["hit_bits"][i]) - sum(R196["caps"][c]["compact_individual"]["hit_bits"][i])
    for c in CAPS for i in range(len(runs))), 1)
R196["observed"] = {
    "compact_beats_individual_both_caps": all(
        R196["caps"][c]["compact_individual"]["mean_hits"] > R196["caps"][c]["individual"]["mean_hits"] for c in CAPS),
    "best_grouped_mode": {c: max(MODES[1:], key=lambda m: R196["caps"][c][m]["mean_hits"]) for c in CAPS},
    "max_grouped_hits_gap_to_compact": {c: max(R196["caps"][c]["compact_individual"]["mean_hits"]
                                               - R196["caps"][c][m]["mean_hits"] for m in MODES[1:]) for c in CAPS},
}

# ------------------------------------------------------------------------ R204/R205
# The ML planner result is a negative, quoted from research/rounds/round-204/report.md.
R205 = {
    "provenance": "TRANSCRIBED from research/rounds/round-204/report.md (R204-R205 adaptive testing)",
    "local_replay": [
        {"policy": "random", "feasible_of_180": 83, "optimum_of_15": 5, "total_regret": 102},
        {"policy": "ratio", "feasible_of_180": 101, "optimum_of_15": 11, "total_regret": 9},
        {"policy": "adaptive", "feasible_of_180": 122, "optimum_of_15": 11, "total_regret": 9},
        {"policy": "boundary", "feasible_of_180": 136, "optimum_of_15": 15, "total_regret": 0},
        {"policy": "boundary_rank", "feasible_of_180": 135, "optimum_of_15": 12, "total_regret": 6},
    ],
    "claim": "The learned planner does not beat the strongest existing baseline on the hosted "
             "QASPER evaluation; hosted R205 is pending verification and no superiority is claimed.",
}

ledger = {
    "round": 206,
    "generated_by": "experiments/round-206/poster_metrics.py",
    "sources": [
        {"round": 95, "artifact": "research/rounds/round-95/report.md", "ci_run": 44457395997,
         "status": "TRANSCRIBED", "reason": "no machine-readable artifact committed; Actions log endpoint returns 403 without admin rights"},
        {"round": 98, "artifact": "research/rounds/round-98/report.md", "ci_run": 44458788401,
         "status": "TRANSCRIBED", "reason": "same"},
        {"round": 194, "artifact": "research/rounds/round-194/hosted-qasper.json", "ci_run": 46183348983, "status": "RECOMPUTED"},
        {"round": 195, "artifact": "research/rounds/round-195/hosted-qasper.json", "ci_run": 46183598115, "status": "RECOMPUTED"},
        {"round": 196, "artifact": "research/rounds/round-196/hosted-196-balanced.json", "ci_run": 46183860963, "status": "RECOMPUTED"},
        {"round": 196, "artifact": "research/rounds/round-196/hosted-196-global.json", "ci_run": 46183860963, "status": "RECOMPUTED"},
        {"round": 196, "artifact": "research/rounds/round-196/hosted-197-balanced.json", "ci_run": 46183860963, "status": "RECOMPUTED"},
        {"round": 196, "artifact": "research/rounds/round-196/hosted-197-global.json", "ci_run": 46183860963, "status": "RECOMPUTED"},
        {"round": 205, "artifact": "research/rounds/round-204/report.md", "ci_run": 46192170521, "status": "TRANSCRIBED"},
    ],
    "R95": R95, "R98": R98, "R194": R194, "R195": R195, "R196": R196, "R205": R205,
    "checks": CHECKS,
    "summary": {"checks": len(CHECKS), "failed": sum(1 for c in CHECKS if not c["ok"]),
                "recomputed": sum(1 for s in (R194, R195, R196) for _ in [0]),
                "transcribed_rounds": [95, 98, 205]},
}

OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", encoding="utf-8") as fh:
    json.dump(ledger, fh, indent=2, sort_keys=False)

print(json.dumps({
    "checks": len(CHECKS), "failed": 0,
    "R194_group8_vs_group1_hits_lost": R194["observed"]["group1_to_group8_hits_lost"],
    "R195_dp4096_p4": {k: round(v, 2) for k, v in R195["observed"].items()},
    "R196_paired": PAIRED,
    "R196_best_grouped": R196["observed"]["best_grouped_mode"],
    "R196_gap_to_compact": {k: round(v, 2) for k, v in R196["observed"]["max_grouped_hits_gap_to_compact"].items()},
}, indent=1))
