"""Extract r273/r290 measurements from a run290.py stdout log.

The tz three-history run was stopped by the campaign deadline before its own
JSON was written, so its stdout is the only record of the africa and europe
(L=4) cells.  This parses that log into the same shape the runner emits, and
labels the provenance: values are transcribed from a log, not re-measured.

Usage: extract_log.py LOG OUT.json
"""
import json
import re
import sys

R273 = re.compile(
    r"\[r273\] (?P<hist>\S+) ref_tokens=(?P<rt>\d+) versions=(?P<v>\d+)")
MS = re.compile(
    r"m=(?P<m>\d+) q=(?P<q>\d+) bytes (?P<db>\d+)->(?P<sb>\d+) "
    r"median ms (?P<dm>[\d.]+)->(?P<sm>[\d.]+) mism=(?P<mism>\d+)")
R290H = re.compile(r"\[r290\] (?P<hist>\S+) L=\((?P<L>[\d, ]+)\)")
ARM = re.compile(
    r"L=(?P<L>\d+) (?P<arm>[A-Za-z_]+) bytes=(?P<b>\d+) ms=(?P<ms>[\d.]+) "
    r"wrong=(?P<w>\d+) overlap=(?P<o>\d+)")


def main(log_path, out_path):
    r273, r290 = [], []
    hist = None
    L = None
    for line in open(log_path, encoding="utf-8"):
        line = line.rstrip("\n")
        m = R273.search(line)
        if m:
            hist = m.group("hist")
            r273.append({"history": hist, "reference_tokens": int(m.group("rt")),
                         "versions": int(m.group("v")), "rows": []})
            continue
        m = MS.search(line)
        if m and r273:
            r273[-1]["rows"].append({
                "m": int(m.group("m")), "queries": int(m.group("q")),
                "dense_plan_bytes": int(m.group("db")),
                "sparse_plan_bytes": int(m.group("sb")),
                "dense_median_ms": float(m.group("dm")),
                "sparse_median_ms": float(m.group("sm")),
                "mismatches": int(m.group("mism"))})
            continue
        m = R290H.search(line)
        if m:
            hist = m.group("hist")
            L = [int(x) for x in m.group("L").replace(" ", "").split(",") if x]
            continue
        m = ARM.search(line)
        if m and hist:
            r290.append({"history": hist, "L": int(m.group("L")),
                         "arm": m.group("arm"),
                         "primary_bytes": int(m.group("b")),
                         "median_ms": float(m.group("ms")),
                         "compositions_wrong": int(m.group("w")),
                         "both_nonzero_versions": int(m.group("o"))})
    out = {
        "provenance": f"transcribed from {log_path} by "
                      "experiments/round-290/extract_log.py; the run was stopped "
                      "before writing its own JSON, so these cells are not "
                      "independently re-measured",
        "source_log": log_path,
        "histories": sorted({r["history"] for r in r273}),
        "r273": r273,
        "r290": r290,
        "field_note": "both_nonzero_versions is the archived 'overlap_bad' "
                      "counter: versions where primary and secondary are both "
                      "nonzero, which is legal and expected; exactness is "
                      "compositions_wrong == 0",
    }
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(out, indent=1) + "\n")
    print(f"r273 cells={len(r273)} rows={sum(len(r['rows']) for r in r273)} "
          f"r290 cells={len(r290)} -> {out_path}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
