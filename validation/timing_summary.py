"""Aggregate the five fresh builds per corpus into a descriptive timing summary.

What this can and cannot say
----------------------------
The frozen harness measures one build per run with a fixed arm order
(snapshot/revision, snapshot/quotient, marginal/revision, marginal/quotient) and
records 64 source reads, 32 rank samples and 3 batch replays per condition. Five
fresh builds per corpus are run here, each in a new process, and the summary
reports the *distribution of build-level medians and p95s* — not a confidence
interval and not a paired test, because arm order was not randomised and the
sample unit is a build on one shared 2-vCPU machine.

p99 is not reported: the recorded sample sizes (32 queries, 3 batches) cannot
support it, and inventing it is not an option. Warm and advisory-reopen labels
are kept separate; "advisory reopen" is POSIX_FADV_DONTNEED, which is advice, not
a cold cache.
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "validation" / "evidence" / "runs"
OUT = ROOT / "validation" / "evidence" / "timing_summary.json"
ARMS = ("snapshot_revision", "snapshot_quotient", "marginal_revision", "marginal_quotient")


def runs_for(corpus):
    found = []
    for d in sorted(RUNS.glob("R237-C2-*")):
        rp = d / "result.json"
        if not rp.exists():
            continue
        r = json.loads(rp.read_text())
        if r.get("corpus") == corpus:
            meta = json.loads((d / "metadata.json").read_text())
            found.append((d.name, r, meta))
    return found


def agg(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    return dict(n=len(values), median=statistics.median(values), min=min(values), max=max(values))


def summarise(corpus):
    runs = runs_for(corpus)
    out = dict(corpus=corpus, builds=len(runs),
               labels=dict(order="fixed arm order per build (not randomised)",
                           samples_per_build="64 source reads, 32 rank queries, 3 batch replays",
                           cache="warm and advisory-reopen reported separately; no cold-cache claim"),
               arms={}, byte_determinism=None, rss_kib=None)
    totals = {a: set() for a in ARMS}
    for arm in ARMS:
        keys = {
            "append_median_us": [], "append_p95_us": [],
            "warm_rank_median_us": [], "warm_rank_p95_us": [],
            "reopen_advised_rank_median_us": [], "reopen_advised_rank_p95_us": [],
            "ingestion_write_bytes": [],
        }
        for _name, r, _meta in runs:
            a = r["integrated"].get(arm)
            if not a:
                continue
            totals[arm].add(a["total_archive_bytes"])
            keys["append_median_us"].append(a["append"]["median_us"])
            keys["append_p95_us"].append(a["append"]["p95_us"])
            keys["warm_rank_median_us"].append(a["workloads"]["warm_rank"]["elapsed_us"]["median_us"])
            keys["warm_rank_p95_us"].append(a["workloads"]["warm_rank"]["elapsed_us"]["p95_us"])
            keys["reopen_advised_rank_median_us"].append(
                a["workloads"]["reopen_advised_rank"]["elapsed_us"]["median_us"])
            keys["reopen_advised_rank_p95_us"].append(
                a["workloads"]["reopen_advised_rank"]["elapsed_us"]["p95_us"])
            keys["ingestion_write_bytes"].append(a["ingestion_process_io"]["write_bytes"])
        out["arms"][arm] = {k: agg(v) for k, v in keys.items()}
    out["byte_determinism"] = {a: sorted(v) for a, v in totals.items() if v}
    out["rss_kib"] = agg([r["integrated"][ARMS[0]]["peak_rss_kib"] for _n, r, _m in runs])
    out["durations_s"] = agg([m["duration_s"] for _n, _r, m in runs])
    out["run_ids"] = [n for n, _r, _m in runs]
    return out


def main():
    corpora = [c for c in ("flaskdocs", "djangodocs") if runs_for(c)]
    if not corpora:
        print("no C2 timing runs found", file=sys.stderr)
        return 2
    summary = dict(description="five fresh builds per corpus; descriptive only", corpora={})
    for c in corpora:
        summary["corpora"][c] = summarise(c)
    OUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps({c: dict(builds=s["builds"],
                              namespace_ok=all(len(v) == 1 for v in s["byte_determinism"].values()))
                      for c, s in summary["corpora"].items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
