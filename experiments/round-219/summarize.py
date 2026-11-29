"""Aggregate bench part files into one table (used for the R219 report)."""
import argparse
import json
import sys
from pathlib import Path

STAGES = ("snapshot", "parse", "lookup", "decompress", "filter", "verify",
          "stats", "score", "topk")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parts", nargs="+", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    rows = []
    for directory in a.parts:
        for path in sorted(Path(directory).glob("*.json")):
            try:
                got = json.loads(path.read_text())
            except Exception:
                continue
            if "latency" not in got:
                continue
            row = dict(arm=got["name"], cache_mib=(got["cache_bytes"] / (1 << 20)
                                                   if got["cache_bytes"] is not None else "inf"),
                       index_bytes=got.get("index_bytes"), premium_pct=got.get("premium_pct"),
                       median=got["latency"].get("median_us"),
                       p95=got["latency"].get("p95_us"),
                       p99=got["latency"].get("p99_us"),
                       parity=got.get("parity_mismatches"),
                       false_negatives=got.get("false_negatives"),
                       rss_mb=got.get("rss_end_mb"),
                       cache_hit_rate=got.get("cache", {}).get("hit_rate"),
                       cache_peak_mb=(got.get("cache", {}).get("peak_bytes") or 0) / (1 << 20),
                       decoded=got.get("decoded_median"),
                       max_replay=got.get("max_replay"),
                       verified=got.get("verified_median"))
            for s in STAGES:
                row[s] = got.get("stages", {}).get(s, {}).get("median_us")
            rows.append(row)
    rows.sort(key=lambda r: (str(r["arm"]), str(r["cache_mib"])))
    head = ["arm", "cache_mib", "index_bytes", "median", "p95", "p99", "verified",
            "max_replay", "parity", "false_negatives", "cache_hit_rate", "rss_mb"] + list(STAGES)
    print(",".join(head))
    for r in rows:
        print(",".join(str(round(r[h], 1)) if isinstance(r[h], float) else str(r[h])
                       for h in head))
    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
