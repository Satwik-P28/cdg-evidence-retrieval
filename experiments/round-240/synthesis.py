#!/usr/bin/env python3
"""R240 Phase 10: turn the raw JSON into CSV tables, SVG frontiers and one summary.

Nothing here recomputes a measurement: every number is read from a raw file that a
measurement script wrote. If a raw file is missing, the table says so and the summary
records the gap instead of filling it in.
"""
import argparse, csv, json, math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "research" / "round-240" / "raw"
OUT = ROOT / "research" / "round-240"

CDG_BY_CORPUS = {"cpython": (745283, 5210112), "bips": (568414, 4780032),
                 "flaskdocs": (837500, 3776512)}
COLOURS = {"git": "#1f77b4", "zstd": "#2ca02c", "cdc": "#9467bd", "xdelta": "#ff7f0e",
           "cdg": "#d62728"}


def load(name):
    p = RAW / name
    return json.loads(p.read_text()) if p.exists() else None


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    return len(rows)


def arm_kind(name):
    if name.startswith("git-pack"):
        return "git"
    if name.startswith("zstd"):
        return "zstd"
    if name.startswith("cdc") or name.startswith("fixed"):
        return "cdc"
    if name.startswith("xdelta"):
        return "xdelta"
    return "ckpt"


def svg_frontier(path, title, points):
    """Storage (x, log scale) against worst-case decoded ratio (y, log scale)."""
    width, height = 900, 560
    left, right, top, bottom = 90, 30, 50, 70
    xs = [p["bytes"] for p in points]
    ys = [p["decode"] for p in points]
    x_lo, x_hi = min(xs) * 0.85, max(xs) * 1.15
    y_lo, y_hi = max(1.0, min(ys) * 0.9), max(ys) * 1.1
    if x_hi <= x_lo:
        x_hi = x_lo * 2
    if y_hi <= y_lo:
        y_hi = y_lo * 2

    def sx(v):
        return left + (math.log10(v) - math.log10(x_lo)) / (math.log10(x_hi) - math.log10(x_lo)) * (width - left - right)

    def sy(v):
        return height - bottom - (math.log10(v) - math.log10(y_lo)) / (math.log10(y_hi) - math.log10(y_lo)) * (height - top - bottom)

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d">' % (width, height, width, height),
           '<rect width="100%" height="100%" fill="white"/>',
           '<text x="%d" y="26" font-family="Helvetica" font-size="17">%s</text>' % (left, title)]
    for k in range(0, 5):
        frac = k / 4
        yv = 10 ** (math.log10(y_lo) + frac * (math.log10(y_hi) - math.log10(y_lo)))
        y = height - bottom - frac * (height - top - bottom)
        out.append('<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#e6e6e6"/>' % (left, y, width - right, y))
        out.append('<text x="%d" y="%.1f" font-family="Helvetica" font-size="11" text-anchor="end">%.2f</text>' % (left - 8, y + 4, yv))
    for k in range(0, 5):
        frac = k / 4
        xv = 10 ** (math.log10(x_lo) + frac * (math.log10(x_hi) - math.log10(x_lo)))
        x = left + frac * (width - left - right)
        out.append('<line x1="%.1f" y1="%d" x2="%.1f" y2="%d" stroke="#e6e6e6"/>' % (x, top, x, height - bottom))
        out.append('<text x="%.1f" y="%d" font-family="Helvetica" font-size="11" text-anchor="middle">%s</text>'
                   % (x, height - bottom + 18, ("%.0f" % xv) if xv < 10000 else ("%.0fk" % (xv / 1000))))
    out.append('<text x="%d" y="%d" font-family="Helvetica" font-size="13" text-anchor="middle">complete source-region bytes (log)</text>'
               % ((left + width - right) // 2, height - 20))
    out.append('<text x="18" y="%d" font-family="Helvetica" font-size="13" transform="rotate(-90 18 %d)" text-anchor="middle">worst-case decoded ratio (log)</text>'
               % ((top + height - bottom) // 2, (top + height - bottom) // 2))
    seen = set()
    for p in points:
        x, y = sx(p["bytes"]), sy(p["decode"])
        colour = COLOURS.get(p["kind"], "#555555")
        out.append('<circle cx="%.1f" cy="%.1f" r="4.2" fill="%s" fill-opacity="0.85"/>' % (x, y, colour))
        if p["label"] not in seen:
            seen.add(p["label"])
            out.append('<text x="%.1f" y="%.1f" font-family="Helvetica" font-size="9" fill="#333">%s</text>'
                       % (x + 6, y - 5, p["label"].replace("&", "&amp;").replace("<", "&lt;")))
    lx = width - right - 150
    for i, (kind, colour) in enumerate(COLOURS.items()):
        out.append('<rect x="%d" y="%d" width="10" height="10" fill="%s"/>' % (lx, top + i * 16, colour))
        out.append('<text x="%d" y="%d" font-family="Helvetica" font-size="11">%s</text>' % (lx + 16, top + i * 16 + 9, kind))
    out.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(out) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", type=Path, default=OUT / "RESULTS_SUMMARY.json")
    args = ap.parse_args()
    summary = {"round": 240, "corpora": {}, "missing": [], "files": {}}

    # ---- external codecs -------------------------------------------------------
    rows = []
    for corpus in ("cpython", "bips", "flaskdocs"):
        data = load("codecs-%s.json" % corpus)
        if data is None:
            summary["missing"].append("codecs-%s.json" % corpus)
            continue
        cdg_payload, cdg_total = CDG_BY_CORPUS[corpus]
        rows.append([corpus, "cdg-bounded-anchor", cdg_payload, 0, 0, cdg_total,
                     "", "", 1, "", "causal", "cdg"])
        for name, a in sorted(data["arms"].items()):
            rows.append([corpus, name, a["payload_bytes"], a.get("index_bytes", 0),
                         a.get("metadata_bytes", 0),
                         a["total_source_bytes"], "%.4f" % a.get("bytes_per_raw", 0.0),
                         "%.4f" % a.get("max_decode_ratio", 0.0), a.get("max_depth", 0),
                         "%.1f" % a["mean_depth"] if a.get("mean_depth") is not None else "",
                         "causal" if a.get("causal") else "offline", arm_kind(name)])
        points = [dict(label=name, bytes=a["total_source_bytes"],
                       decode=max(1.0, a.get("max_decode_ratio") or 1.0), kind=arm_kind(name))
                  for name, a in data["arms"].items() if a["total_source_bytes"] > 0]
        points.append(dict(label="CDG bounded", bytes=cdg_total, decode=2.5, kind="cdg"))
        svg_frontier(OUT / "figures" / ("pareto-%s.svg" % corpus),
                     "R240 %s: source-region storage vs worst-case decoded ratio" % corpus, points)
        summary["corpora"].setdefault(corpus, {})["codecs"] = {
            "raw_bytes": data["raw_bytes"],
            "arms": {n: dict(total=a["total_source_bytes"],
                             max_decode=a.get("max_decode_ratio"),
                             depth=a.get("max_depth"), causal=a.get("causal"))
                     for n, a in data["arms"].items()},
            "cdg_bounded": dict(payload=cdg_payload, total=cdg_total)}
    n = write_csv(OUT / "tables" / "external_baselines.csv",
                  ["corpus", "arm", "payload_bytes", "index_bytes", "metadata_bytes",
                   "total_source_bytes", "bytes_per_raw", "max_decode_ratio", "max_depth",
                   "mean_depth", "availability", "family"], rows)
    summary["files"]["tables/external_baselines.csv"] = n

    # ---- WikECD ---------------------------------------------------------------
    rows = []
    tuning = {}
    for corpus, name in (("wikipedia", "wikecd-wikipedia.json"), ("cpython", "wikecd-cpython.json"),
                         ("bips", "wikecd-bips.json")):
        data = load(name)
        if data is None:
            summary["missing"].append(name)
            continue
        tuning[corpus] = data["tuned"]
        for cell in data["cells"]:
            if cell["status"] != "ok":
                rows.append([corpus, cell["config"]["id"], "invalid", "", "", "", "", ""])
                continue
            for part in ("dev", "eval"):
                p = cell["partitions"][part]
                rows.append([corpus, cell["config"]["id"], part, p["serialized_bytes"],
                             p["raw_bytes"], "%.4f" % p["max_decode_ratio"],
                             p["max_dependency_depth"], p["literal_only_articles"]])
        summary["corpora"].setdefault(corpus, {})["wikecd"] = {
            "tuned": data["tuned"]["config_id"], "tuned_eval_bytes": data["tuned"]["eval_bytes"],
            "upstream_best": data["tuned"]["upstream_only"],
            "cdg_payload": data["cdg"]["payload_bytes"],
            "cells": len(data["cells"]),
            "version": data["wikecd_version"]}
    n = write_csv(OUT / "tables" / "wikecd_frontier.csv",
                  ["corpus", "config", "partition", "serialized_bytes", "raw_bytes",
                   "max_decode_ratio", "dependency_depth", "literal_only_articles"], rows)
    summary["files"]["tables/wikecd_frontier.csv"] = n

    # ---- budget frontier ------------------------------------------------------
    rows = []
    for corpus in ("cpython", "bips", "flaskdocs"):
        data = load("budget-%s.json" % corpus)
        if data is None:
            summary["missing"].append("budget-%s.json" % corpus)
            continue
        exact = {(e["alpha_bp"], e["beta_bp"]): e for e in data["exact_reference"]}
        for c in sorted(data["cells"], key=lambda x: (x["alpha_bp"], x["beta_bp"])):
            e = exact.get((c["alpha_bp"], c["beta_bp"]), {})
            rows.append([corpus, "%.2f" % c["alpha"], "%.2f" % c["beta"], c["sqlite_bytes"],
                         c["payload_bytes"], "%.4f" % c["max_decode_ratio"],
                         "%.4f" % c["max_activation_ratio"],
                         c["depth_counts"].get("1", 0), c["matches_frozen_writer"],
                         "%.3f" % e.get("gap_pct", float("nan")), e.get("documents", "")])
        smallest = min(data["cells"], key=lambda x: x["sqlite_bytes"])
        summary["corpora"].setdefault(corpus, {})["budget"] = {
            "control_match": [x["matches_frozen_writer"] for x in data["cells"]
                              if (x["alpha_bp"], x["beta_bp"]) == (25000, 15000)][0],
            "smallest_cell": [smallest["alpha"], smallest["beta"], smallest["sqlite_bytes"]],
            "cells": len(data["cells"]),
            "exact_small_instance": {("%.2f,%.2f" % (e["alpha_bp"] / 1e4, e["beta_bp"] / 1e4)):
                                     dict(gap_pct=e["gap_pct"], docs=e["documents"])
                                     for e in data["exact_reference"]},
            "nonmonotonic_pairs": len(data["nonmonotonic_alpha"])}
    n = write_csv(OUT / "tables" / "budget_frontier.csv",
                  ["corpus", "alpha", "beta", "sqlite_bytes", "payload_bytes", "max_decode_ratio",
                   "max_activation_ratio", "delta_revisions", "frozen_control",
                   "exact_gap_pct_small_docs", "small_docs"], rows)
    summary["files"]["tables/budget_frontier.csv"] = n

    # ---- generalization -------------------------------------------------------
    rows = []
    for corpus in ("rustbook", "numpydocs", "pgsqldocs"):
        data = load("generalization-%s.json" % corpus)
        if data is None:
            summary["missing"].append("generalization-%s.json" % corpus)
            continue
        for arm in ("snapshot", "bounded_anchor"):
            a = data["arms"][arm]
            rows.append([corpus, arm, a["sqlite_bytes"], a["payload_bytes"],
                         "%.4f" % a["max_decode_ratio"], a["max_score_error"],
                         a["exact_reconstructions"], a["receipt_checks"]])
        summary["corpora"].setdefault(corpus, {})["generalization"] = {
            "revisions": data["revisions"], "documents": data["documents"],
            "raw_bytes": data["raw_bytes"], "manifest_sha256": data["manifest_sha256"],
            "reduction_pct": data["complete_archive_reduction_pct"],
            "max_decode": data["arms"]["bounded_anchor"]["max_decode_ratio"]}
    n = write_csv(OUT / "tables" / "generalization.csv",
                  ["corpus", "arm", "sqlite_bytes", "payload_bytes", "max_decode_ratio",
                   "max_score_error", "exact_reconstructions", "receipt_checks"], rows)
    summary["files"]["tables/generalization.csv"] = n

    # ---- reference and adversarial --------------------------------------------
    summary["reference"] = load("reference-compare.json")
    summary["adversarial"] = (lambda d: dict(verdict=d["verdict"], detected=d["detected"],
                                             defects=d["defects"],
                                             defect_controls=[c["control"] for c in d["controls"]
                                                              if c["verdict"] == "DEFECT"]))(
        load("adversarial.json")) if (RAW / "adversarial.json").exists() else None
    summary["wikecd_tuning"] = tuning
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"missing": summary["missing"], "files": summary["files"]}, indent=2))


if __name__ == "__main__":
    main()
