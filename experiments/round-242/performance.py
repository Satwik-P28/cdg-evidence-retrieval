#!/usr/bin/env python3
"""R242 Phase 10: summarize the timing fields the corrected runs already recorded.

No new timing loop is introduced here. This module reads the R242 CDC, Git and hybrid
result files and reports what those single-process runs measured, with the limits of
that measurement stated next to the numbers. It does not claim a speedup: the arms
differ in work performed, and no paired repeated measurement exists.
"""
import argparse
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "research" / "round-242" / "raw"


def pct(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * (len(values) - 1)))] if values else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=RAW / "performance.json")
    a = ap.parse_args()
    corpora = {}
    for corpus in ("cpython", "bips", "flaskdocs"):
        cdc = json.loads((RAW / ("cdc-" + corpus + ".json")).read_text())
        git = json.loads((RAW / ("git-" + corpus + ".json")).read_text())
        hyb = json.loads((RAW / ("hybrid-" + corpus + ".json")).read_text())
        arms = cdc["arms"]
        measured = [x for x in arms if x.get("ingest_s")]
        by_mode = {}
        for mode in ("individual", "grouped-16", "grouped-256", "whole"):
            rows = [x for x in measured if x.get("mode") == mode]
            if not rows:
                continue
            by_mode[mode] = dict(
                arms=len(rows),
                ingest_s_median=statistics.median(x["ingest_s"] for x in rows),
                ingest_s_min=min(x["ingest_s"] for x in rows),
                ingest_s_max=max(x["ingest_s"] for x in rows),
                retrieve_median_us_median=statistics.median(x["retrieval_median_us"] for x in rows),
                retrieve_p95_us_max=max(x["retrieval_p95_us"] for x in rows),
                peak_rss_kib_max=max(x["peak_rss_kib"] for x in rows),
            )
        corpora[corpus] = dict(
            revisions=cdc["revisions"], raw_bytes=cdc["raw_bytes"], documents=cdc["documents"],
            cdc_arms=len(arms), cdc_measured_arms=len(measured),
            cdc_by_mode=by_mode,
            ingest_mib_per_s=dict(
                (mode, (cdc["raw_bytes"] / 1048576.0) / v["ingest_s_median"])
                for mode, v in by_mode.items()),
            retrieval_median_us_range=[min(x["retrieval_median_us"] for x in measured),
                                       max(x["retrieval_median_us"] for x in measured)],
            retrieval_p95_us_range=[min(x["retrieval_p95_us"] for x in measured),
                                    max(x["retrieval_p95_us"] for x in measured)],
            git_arms=[dict(name=x["name"], causal=x.get("causal"), retained=x["retained_bytes"])
                      for x in git["arms"]],
            hybrid_cells=[dict(chunker=c.get("chunker"), target=c.get("target"),
                               admitted=c.get("admitted"),
                               pure=c["pure"]["retained_bytes"],
                               hybrid=c["hybrid"]["retained_bytes"],
                               cdg=c["cdg"]["retained_bytes"])
                          for c in hyb["cells"]],
        )
    payload = dict(
        round=242, phase=10,
        sources=[str((RAW / ("cdc-" + c + ".json")).relative_to(ROOT)) for c in corpora] +
                [str((RAW / ("git-" + c + ".json")).relative_to(ROOT)) for c in corpora] +
                [str((RAW / ("hybrid-" + c + ".json")).relative_to(ROOT)) for c in corpora],
        corpora=corpora,
        method=dict(
            process="one CPython 3.12 process per corpus; arms run sequentially",
            clock="time.perf_counter / perf_counter_ns on this host",
            repetitions=1,
            retrieval="every revision reconstructed from the serialized image with no warm frame cache; "
                      "the per-request time is stored, and only median/IQR/p95 are reported",
            ingest="wall time from the start of store construction to the serialized image in memory",
            rss="process high-water mark (ru_maxrss), not an isolated arm measurement",
        ),
        limits=[
            "descriptive single-run measurements on one 2-vCPU host, not a benchmark and not a speedup claim",
            "medians across arms mix different amounts of work (66 arms per corpus), so the per-mode table is the only comparable view",
            "page cache is warm after the first arm; no cache drop and no repetition is available on this host",
            "the CDG accounting arm is not timed: it reports storage and decode accounting, not a reader implementation",
            "the Git arm times pack parsing and inflation once per corpus, not a steady-state query path",
            "no confidence interval is claimed; a repeated, randomized-order measurement remains P2 and incomplete"],
    )
    a.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(json.dumps({c: v["ingest_mib_per_s"] for c, v in corpora.items()}, indent=1))


if __name__ == "__main__":
    main()
