#!/usr/bin/env python3
"""R242: regenerate the round's tables and two figures from the raw JSON files."""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "research" / "round-242" / "raw"
OUT = ROOT / "research" / "round-242" / "tables"
FIG = ROOT / "research" / "round-242" / "figures"


def write_csv(name, header, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / name).open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def bar_svg(path, rows, title, ylabel):
    width, height = 720, 320
    left, bottom, top = 60, 60, 40
    maxv = max(v for _l, v in rows) or 1
    bw = (width - left - 20) / len(rows)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
             f'<text x="{left}" y="24" font-family="sans-serif" font-size="14">{title}</text>',
             f'<text x="8" y="{height - bottom + 16}" font-family="sans-serif" font-size="10">{ylabel}</text>']
    for i, (label, value) in enumerate(rows):
        h = (height - bottom - top) * value / maxv
        x = left + i * bw + 8
        y = height - bottom - h
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw - 16:.1f}" height="{h:.1f}" fill="#3b6ea5"/>')
        parts.append(f'<text x="{x + (bw - 16) / 2:.1f}" y="{y - 4:.1f}" text-anchor="middle" font-family="sans-serif" font-size="10">{value:,.0f}</text>')
        parts.append(f'<text x="{x + (bw - 16) / 2:.1f}" y="{height - bottom + 16}" text-anchor="middle" font-family="sans-serif" font-size="10">{label}</text>')
    parts.append('</svg>')
    path.write_text("\n".join(parts) + "\n")


def main():
    cdc_rows = []
    retained_rows, work_rows = [], []
    for c in ("cpython", "bips", "flaskdocs"):
        d = json.loads((RAW / f"cdc-{c}.json").read_text())
        arms = [a for a in d["arms"] if a["mode"] != "cdg-bounded-anchor"]
        ind = min((a for a in arms if a["mode"] == "individual"), key=lambda a: a["retained_bytes"])
        whole = min((a for a in arms if a["mode"] == "whole"), key=lambda a: a["retained_bytes"])
        g16 = max((a["max_decompressor_ratio"] for a in arms if a["mode"] == "grouped-16"), default=0)
        g256 = max((a["max_decompressor_ratio"] for a in arms if a["mode"] == "grouped-256"), default=0)
        cdg = d["arms"][-1]
        cdc_rows.append([c, d["revisions"], d["raw_bytes"], f'{ind["chunker"]}-{ind["target"]}',
                         ind["retained_bytes"], round(ind["retained_bytes"] / d["raw_bytes"], 4),
                         round(ind["max_decompressor_ratio"], 3), whole["retained_bytes"],
                         round(whole["max_decompressor_ratio"], 1), round(g16, 1), round(g256, 1),
                         cdg["retained_bytes"], round(cdg["retained_bytes"] / d["raw_bytes"], 4),
                         cdg["delta_revisions"], round(cdg["max_decode_ratio"], 3),
                         round(cdg["max_activation_ratio"], 3), round(cdg["decoded_bytes"] / d["raw_bytes"], 3)])
        retained_rows += [(f"{c} CDC", ind["retained_bytes"]), (f"{c} CDG", cdg["retained_bytes"]),
                          (f"{c} whole", whole["retained_bytes"])]
        work_rows += [(f"{c} CDC", 1.0), (f"{c} CDG", cdg["max_decode_ratio"]),
                      (f"{c} whole", whole["max_decompressor_ratio"])]
    n1 = write_csv("cdc.csv",
                   ["corpus", "revisions", "raw_bytes", "best_individual", "retained", "ratio",
                    "decode", "whole_retained", "whole_work", "g16_work", "g256_work",
                    "cdg_retained", "cdg_ratio", "cdg_deltas", "cdg_decode", "cdg_activation",
                    "cdg_logical_amplification"], cdc_rows)

    git_rows = []
    for c in ("cpython", "bips", "flaskdocs"):
        d = json.loads((RAW / f"git-{c}.json").read_text())
        for a in d["arms"]:
            git_rows.append([c, a["name"], a.get("causal"), a["retained_bytes"], a["pack_bytes"],
                             a["idx_bytes"], a["target_bytes"], a["dependency_bytes"],
                             a["inflated_delta_bytes"], a["max_depth"],
                             round(a.get("max_decode_ratio") or 0, 2)])
    n2 = write_csv("git.csv", ["corpus", "arm", "causal", "retained", "pack", "idx", "target",
                               "dependencies", "inflated_deltas", "max_depth", "max_decode_ratio"], git_rows)

    hrows = []
    for c in ("cpython", "bips", "flaskdocs"):
        d = json.loads((RAW / f"hybrid-{c}.json").read_text())
        for cell in d["cells"]:
            hrows.append([c, f'{cell["chunker"]}-{cell["target"]}', cell["pure"]["retained_bytes"],
                          cell["hybrid"]["retained_bytes"], cell["cdg"]["retained_bytes"],
                          cell["hybrid"]["delta_revisions"], cell["admitted"],
                          cell.get("beats_both_parents"), cell.get("reason", "")])
    n3 = write_csv("hybrid.csv", ["corpus", "cell", "pure", "hybrid", "cdg", "delta_revisions",
                                  "admitted", "beats_both", "reason"], hrows)

    g = json.loads((RAW / "generalization-wiki.json").read_text())
    grows = [[a["title"], a["revisions"], a["raw_bytes"], a["literal"]["retained_bytes"],
              a["gear_512"]["retained_bytes"], a["cdg"]["retained_bytes"],
              round(a["cdg"]["retained_bytes"] / a["raw_bytes"], 4)] for a in g["articles"]]
    grows.append(["TOTAL", sum(a["revisions"] for a in g["articles"]), g["totals"]["raw_bytes"],
                  g["totals"]["retained"]["literal"], g["totals"]["retained"]["gear_512"],
                  g["totals"]["retained"]["cdg"],
                  round(g["totals"]["ratios_bp"]["cdg_bp"] / 10000, 4)])
    n4 = write_csv("generalization.csv", ["article", "revisions", "raw", "literal", "gear_512",
                                          "cdg", "cdg_ratio"], grows)

    w = json.loads((RAW / "wikecd-probe.json").read_text())
    wrows = []
    for h in w["histories"]:
        for key, run in h["runs"].items():
            wrows.append([h["name"], key, run["deltas"], run["anchors"], run["serialized_bytes"],
                          run["patches"]])
    n5 = write_csv("wikecd.csv", ["history", "run", "deltas", "anchors", "serialized_bytes",
                                  "patches"], wrows)

    p = json.loads((RAW / "performance.json").read_text())
    prows = []
    for c, v in p["corpora"].items():
        for mode, stats in v["cdc_by_mode"].items():
            prows.append([c, mode, stats["arms"], round(stats["ingest_s_median"], 3),
                          round(v["ingest_mib_per_s"][mode], 2),
                          round(stats["retrieve_median_us_median"], 1),
                          round(stats["retrieve_p95_us_max"], 1), stats["peak_rss_kib_max"]])
    n6 = write_csv("performance.csv", ["corpus", "mode", "arms", "ingest_s_median",
                                       "mib_per_s", "retrieve_median_us", "p95_us_max",
                                       "peak_rss_kib"], prows)

    s = json.loads((RAW / "scope.json").read_text())
    write_csv("scope.csv", ["operation", "status", "detail"],
              [[r["operation"], r["status"], r.get("detail", "")] for r in s["rows"]])

    FIG.mkdir(parents=True, exist_ok=True)
    # retained bytes: label the source-arm families separately, values in bytes
    bar_svg(FIG / "retained.svg", retained_rows, "Retained source bytes by corpus (lower is better)", "bytes")
    # decode work is log scale on the page: show log10(work)
    import math
    bar_svg(FIG / "decode-work.svg", [(l, math.log10(max(1.0, v))) for l, v in work_rows],
            "Log10 worst-case decompressor output per request (CDC=0, CDG<=0.37, whole-store 3.7-5.0)",
            "log10 ratio")
    print(json.dumps(dict(cdc=n1, git=n2, hybrid=n3, generalization=n4, wikecd=n5,
                          performance=n6, figures=2)))


if __name__ == "__main__":
    main()
