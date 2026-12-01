"""R288: deterministic regeneration of R272 selector statistics, errata, and a
provenance manifest for every numerical claim in the report.

`--check` recomputes each statistic from `raw/r270-kernels.json` and compares it
with the numbers committed in `research/round-268/REPORT.md`.  Exit status 1 on
any disagreement, so CI can fail a report that drifts from its artifact.

Also reconciles the coordinate-transport storage figure under two accounting
boundaries (index-only and complete archive) and records which one each number
belongs to.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "research" / "round-268" / "raw" / "r270-kernels.json"
REPORT = ROOT / "research" / "round-268" / "REPORT.md"
FRONTIER = ROOT / "research" / "PARETO_FRONTIER.json"
OUT = ROOT / "research" / "round-288"


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def selector_table() -> dict:
    raw = json.loads(RAW.read_text())
    out = {}
    for m, block in raw["m"].items():
        s = block["selector"]
        out[m] = {
            "queries": s["queries"],
            "picks": s["picks"],
            "oracle": s["oracle_counts"],
            "regret_median": s["regret_median"],
            "regret_p95": s["regret_p95"],
            "regret_max": s["regret_max"],
            "chosen_median_ms": s["chosen_median_ms"],
            "oracle_median_ms": s["oracle_median_ms"],
            "median_kernel_ms": block["median_kernel_ms"],
        }
    return out


def report_numbers() -> dict:
    """Parse the committed R272 table rows out of REPORT.md."""
    text = REPORT.read_text()
    rows = re.findall(
        r"\|\s*(\d)\s*\|\s*1\.000\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*"
        r"([\d,]+)\s*/\s*([\d,]+)\s*/\s*([\d,]+)\s*\|\s*([\d,]+)\s*/\s*([\d,]+)\s*/\s*([\d,]+)\s*\|",
        text,
    )
    out = {}
    for m, p95, mx, p1, p2, p3, o1, o2, o3 in rows:
        out[m] = {
            "regret_p95": float(p95),
            "regret_max": float(mx),
            "picks": {"primal": int(p1.replace(",", "")), "differential": int(p2.replace(",", "")),
                      "dual": int(p3.replace(",", ""))},
            "oracle": {"primal": int(o1.replace(",", "")), "differential": int(o2.replace(",", "")),
                       "dual": int(o3.replace(",", ""))},
        }
    return out


def compare() -> list[dict]:
    truth = selector_table()
    stated = report_numbers()
    diffs = []
    for m, t in truth.items():
        s = stated.get(m)
        if s is None:
            diffs.append({"m": m, "field": "row", "raw": t, "report": None})
            continue
        for field in ("picks", "oracle"):
            for k in t[field]:
                if t[field][k] != s[field][k]:
                    diffs.append({"m": m, "field": f"{field}.{k}", "raw": t[field][k], "report": s[field][k]})
        for field in ("regret_p95", "regret_max"):
            if abs(t[field] - s[field]) > 5e-3:
                diffs.append({"m": m, "field": field, "raw": round(t[field], 3), "report": s[field]})
    return diffs


def direction() -> dict:
    """Does the selector under- or over-select the differential kernel?"""
    truth = selector_table()
    out = {}
    for m, t in truth.items():
        d_pick = t["picks"]["differential"]
        d_oracle = t["oracle"]["differential"]
        out[m] = {"picks_differential": d_pick, "oracle_differential": d_oracle,
                  "ratio": round(d_pick / d_oracle, 2) if d_oracle else None,
                  "direction": "over-selects" if d_pick > d_oracle else "under-selects"}
    return out


def transport_accounting() -> dict:
    f = json.loads(FRONTIER.read_text())
    pt = {p["name"]: p for p in f["points"]}
    cand, ref = pt["transport"], pt["r173-blocked-best-zstd"]
    idx = 100 * (ref["index_only_bytes"] - cand["index_only_bytes"]) / ref["index_only_bytes"]
    comp = 100 * (ref["complete_bytes"] - cand["complete_bytes"]) / ref["complete_bytes"]
    return {
        "reference": {"arm": ref["name"], "index_only": ref["index_only_bytes"],
                      "complete": ref["complete_bytes"]},
        "candidate": {"arm": cand["name"], "index_only": cand["index_only_bytes"],
                      "complete": cand["complete_bytes"]},
        "index_only_reduction_pct": round(idx, 2),
        "complete_reduction_pct": round(comp, 2),
        "verdict": ("35.23% is the index-only figure; 19.00% is the complete-archive figure. "
                    "The 28% quoted in the monitor dashboard matches neither boundary and is a "
                    "monitor-side arithmetic error, not a repository claim."),
    }


def provenance() -> dict:
    claims = {
        "R272_picks_and_regret": {"artifact": str(RAW.relative_to(ROOT)), "sha256": sha256_file(RAW),
                                  "command": ".venv/bin/python experiments/round-288/consistency.py --check"},
        "transport_reduction": {"artifact": str(FRONTIER.relative_to(ROOT)), "sha256": sha256_file(FRONTIER),
                                "command": ".venv/bin/python experiments/round-288/consistency.py"},
        "report_under_test": {"artifact": str(REPORT.relative_to(ROOT)), "sha256": sha256_file(REPORT)},
    }
    return claims


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail on report/artifact drift")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    diffs = compare()
    dirn = direction()
    acct = transport_accounting()
    prov = provenance()

    errata = {
        "round": 288,
        "status": "ERRATUM",
        "affects": ["research/round-268/REPORT.md §6", "research/FAILURES.md F7",
                    "research/HYPOTHESES.json H272-SELECTOR", "research/EXPERIMENTS.jsonl R272-DISPATCH"],
        "historical_evidence_preserved": True,
        "corrections": [
            "The selector oracle distribution and regret tails must be taken from raw/r270-kernels.json; "
            "the report table disagrees with it for all three phrase lengths.",
            "The selector over-selects the differential kernel relative to the oracle. The report's "
            "'under-picks the differential kernel' sentence is inverted and is withdrawn.",
            "'dual under-picked' in EXPERIMENTS.jsonl R272-DISPATCH is withdrawn.",
        ],
        "raw_selector": selector_table(),
        "direction_measured": dirn,
        "diffs": diffs,
        "null_verdict_unchanged": True,
    }
    (OUT / "errata.json").write_text(json.dumps(errata, indent=2) + "\n")
    (OUT / "transport-accounting.json").write_text(json.dumps(acct, indent=2) + "\n")
    (OUT / "provenance-manifest.json").write_text(json.dumps(prov, indent=2) + "\n")

    print(json.dumps({"drift_findings": len(diffs), "differences": diffs[:8]}, indent=2))
    print(json.dumps(dirn, indent=2))
    print(json.dumps(acct, indent=2))
    if args.check and diffs:
        print("DRIFT: report disagrees with artifact (%d fields)" % len(diffs))
        return 1
    print("CONSISTENT" if not diffs else "DRIFT_RECORDED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
