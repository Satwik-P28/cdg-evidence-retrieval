"""Manuscript-ready figures for the paper and the poster.

Every value is read from a committed result file or from POSTER_METRICS.json; the
R159/R160 constants are quoted from their committed reports and are named as such.
Outputs, for each figure: SVG (editable), PDF (manuscript), PNG at 300 dpi (review).

  python experiments/round-206/manuscript_figures.py
"""

import json
import pathlib

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAPER = ROOT / "research" / "PAPER_FIGURES"
POSTER = ROOT / "research" / "POSTER_FIGURES"
COL = 3.35      # ACM single-column width, inches
DCOL = 6.9      # ACM double-column width, inches

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 7.5, "axes.titlesize": 8.5,
    "axes.labelsize": 7.5, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "legend.fontsize": 7, "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6,
    "pdf.fonttype": 42, "ps.fonttype": 42, "savefig.bbox": "tight", "savefig.pad_inches": 0.02,
})
C1, C2, C3, C4 = "#1f4e79", "#c00000", "#8faadc", "#7f7f7f"


def load(rel):
    return json.loads((ROOT / rel).read_text())


def save(fig, path):
    for ext in ("svg", "pdf", "png"):
        fig.savefig(path.with_suffix("." + ext), dpi=300)
    plt.close(fig)
    return path.with_suffix(".png")


def annotate(ax, bars, fmt, dy=0.02, size=6.2, color="black"):
    lo, hi = ax.get_ylim()
    for b, v in zip(bars, fmt):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + (hi - lo) * dy, v,
                ha="center", va="bottom", fontsize=size, color=color)


def main():
    PAPER.mkdir(parents=True, exist_ok=True)
    POSTER.mkdir(parents=True, exist_ok=True)
    dj = load("experiments/round-206/results-djangodocs.json")
    fl = load("experiments/round-206/results-flaskdocs.json")
    pm = load("research/POSTER_METRICS.json")
    made = []

    # ---------------------------------------------------------------- paper fig 1
    # R159/R160 constants transcribed from research/rounds/round-159/report.md and
    # research/rounds/round-160/report.md (both audited as recomputed claims M-series).
    corpora = [
        ("AP full", 245412623, 157256231),
        ("CPython", 8601555, 4975688),
        ("BIPs", 7033959, 4611175),
        ("Git src", 8440385, 5242971),
        ("K8s docs", 2912939, 2094000),
        ("Django docs", dj["integrated"]["snapshot_revision"]["total_archive_bytes"],
         dj["integrated"]["marginal_quotient"]["total_archive_bytes"]),
        ("Flask docs", fl["integrated"]["snapshot_revision"]["total_archive_bytes"],
         fl["integrated"]["marginal_quotient"]["total_archive_bytes"]),
    ]
    names = [c[0] for c in corpora]
    snap = np.array([c[1] for c in corpora], dtype=float)
    marg = np.array([c[2] for c in corpora], dtype=float)
    saving = 100 * (1 - marg / snap)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(DCOL, 2.05), gridspec_kw={"width_ratios": [1.35, 1]})
    y = np.arange(len(names))
    ax1.barh(y + 0.19, snap / 1e6, height=0.36, color=C3, label="snapshot / revision")
    ax1.barh(y - 0.19, marg / 1e6, height=0.36, color=C1, label="marginal / quotient")
    ax1.set_yticks(y, names)
    ax1.set_xscale("log")
    ax1.set_xlabel("complete finalized archive (MB, log scale)")
    ax1.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=6.4)
    for i, (s_, m_) in enumerate(zip(snap, marg)):
        ax1.text(max(s_, m_) / 1e6 * 1.12, i, f"{s_/1e6:.1f} / {m_/1e6:.1f}",
                 va="center", ha="left", fontsize=5.6, color=C4)
    ax1.set_xlim(1, 1500)
    bars = ax2.barh(y, saving, height=0.55, color=C1)
    ax2.set_yticks(y, ["" for _ in names])
    ax2.set_xlim(0, 42)
    ax2.set_xlabel("complete archive saved (%)")
    for b, v in zip(bars, saving):
        ax2.text(v + 0.6, b.get_y() + b.get_height() / 2, f"{v:.1f}", va="center", fontsize=6)
    ax1.set_title("(a) absolute archive bytes", loc="left")
    ax2.set_title("(b) saving against matched snapshots", loc="left")
    made.append(save(fig, PAPER / "fig1-complete-archive"))

    # ---------------------------------------------------------------- paper fig 2
    arms = [("CDG marginal/revision", lambda d: d["integrated"]["marginal_revision"]),
            ("CDG bounded anchor", lambda d: d["external_packs"]["policies"]["bounded_anchor"]),
            ("git pack depth 1", lambda d: d["external_packs"]["policies"]["git_pack_depth1"]),
            ("git pack depth 8", lambda d: d["external_packs"]["policies"]["git_pack_depth8"]),
            ("git pack depth 50", lambda d: d["external_packs"]["policies"]["git_pack_depth50"])]
    fig, ax = plt.subplots(figsize=(COL, 2.0))
    x = np.arange(len(arms))
    w = 0.38
    for off, (name, corpus, color) in zip((-w / 2 + 0.01, w / 2 - 0.01),
                                          [("Django docs", dj, C1), ("Flask docs", fl, C2)]):
        vals = []
        for label, getter in arms:
            obj = getter(corpus)
            vals.append(obj.get("max_decode_ratio")
                        or obj.get("max_decode_relative_to_nonempty_request"))
        bars = ax.bar(x + off, vals, width=w, color=color, label=name)
        if name.startswith("Django"):
            for b, v in zip(bars, vals):
                ax.text(b.get_x() + b.get_width() / 2, v * 1.10, f"{v:.2f}",
                        ha="center", va="bottom", fontsize=6, color="black")
        else:
            for b, v in zip(bars, vals):
                ax.text(b.get_x() + b.get_width() / 2, v * 0.80, f"{v:.2f}",
                        ha="center", va="top", fontsize=6, color="white")
    bound = ax.axhline(2.5, color=C4, lw=0.7, ls="--", zorder=0, label="2.5x admission bound")
    ax.set_yscale("log")
    ax.set_ylim(1.2, 70)
    ax.set_yticks([2, 5, 10, 25])
    ax.yaxis.set_major_formatter(matplotlib.ticker.ScalarFormatter())
    ax.minorticks_off()
    ax.set_xticks(x, ["CDG\nmarginal", "CDG\nbounded", "git\nd1", "git\nd8", "git\nd50"])
    ax.set_ylabel("max decoded / requested bytes")
    ax.legend(frameon=False, loc="upper left", labelcolor="linecolor")
    made.append(save(fig, PAPER / "fig2-worst-case-decode"))

    # ---------------------------------------------------------------- paper fig 3
    fig, ax = plt.subplots(figsize=(COL, 2.05))
    series = [("Django docs", "results-drift-djangodocs.json", C1, "o"),
              ("Flask docs", "results-drift-flaskdocs.json", C2, "s")]
    for name, rel, color, marker in series:
        d = load("experiments/round-206/" + rel)
        spans = [(100 * r["counts"]["span_missing_from_latest"] / r["counts"]["extracted_spans"])
                 for r in d["drift"]]
        docs = [(100 * r["counts"]["historical_documents_absent_from_current_top10"] / r["counts"]["citations"])
                for r in d["drift"]]
        xs = np.arange(len(spans))
        ax.plot(xs, spans, marker=marker, color=color, lw=1.2, ms=4, label=f"{name}: cited span lost")
        ax.plot(xs, docs, marker=marker, color=color, lw=0.9, ls=":", ms=3, label=f"{name}: document out of top 10")
        for x, v, c in zip(xs, spans, d["drift"]):
            ax.annotate(f"{v:.0f}%\n{c['counts']['span_missing_from_latest']}/{c['counts']['extracted_spans']}",
                        (x, v), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=5.6, color=color)
    ax.set_xticks([0, 1, 2], ["earliest", "middle", "latest"])
    ax.set_xlabel("commit-boundary cutoff within the retained history")
    ax.set_ylabel("percent of citations")
    ax.set_ylim(0, 90)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.28), ncol=2, fontsize=6.2)
    made.append(save(fig, PAPER / "fig3-evidence-drift"))

    # ---------------------------------------------------------------- paper fig 4
    ap = load("experiments/round-181/results-ap-10009.json")
    clark = load("experiments/round-181/results-clark-1161.json")
    order = ["fingerprints64", "positions-5%", "pairs_selective-5%", "pairs_all"]
    labels = ["fingerprints\n64-bit", "positions\n5%", "selective\npairs 5%", "complete\npairs"]
    fig, ax = plt.subplots(figsize=(COL, 1.95))
    x = np.arange(len(order))
    w = 0.38
    for off, (name, d, color) in zip((-w / 2 + 0.01, w / 2 - 0.01),
                                     [("AP NewsEdits", ap, C1), ("CLARK", clark, C2)]):
        base = d["arms"]["freq"]["query"]["p95_us"]
        vals = [base / d["arms"][k]["query"]["p95_us"] for k in order]
        bars = ax.bar(x + off, vals, width=w, color=color, label=name)
        annotate(ax, bars, [f"{v:.1f}" for v in vals], dy=0.02)
    ax.axhline(1.0, color=C4, lw=0.7, ls="--")
    ax.set_xticks(x, labels)
    ax.set_ylabel("p95 speedup vs frequency-only")
    ax.legend(frameon=False, loc="upper left")
    made.append(save(fig, PAPER / "fig4-rejection-speedup"))

    # ---------------------------------------------------------------- poster fig 1
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(DCOL, 1.9))
    for ax, key, title in ((ax1, "R95", "SciFact, 188 annotated claims"),
                           (ax2, "R98", "QASPER, 888 eligible questions")):
        if key == "R95":
            buds = ["6MiB", "8MiB"]
            conv = [pm["R95"]["budgets"][b]["recall10_pct"]["conventional"] for b in buds]
            comp = [pm["R95"]["budgets"][b]["recall10_pct"]["compact"] for b in buds]
            denom = 188
        else:
            buds = ["6MiB", "8MiB"]
            cells = {c["budget"]: c for c in pm["R98"]["cells"] if c["policy"] == "paper_balanced_hash"}
            conv = [cells[b]["recall10_pct"]["conventional"] for b in buds]
            comp = [cells[b]["recall10_pct"]["compact"] for b in buds]
            denom = 888
        x = np.arange(2)
        w = 0.36
        b1 = ax.bar(x - w / 2 - 0.01, conv, width=w, color=C4, label="complete-source FTS5")
        b2 = ax.bar(x + w / 2 + 0.01, comp, width=w, color=C1, label="compact verified source")
        annotate(ax, b1, [f"{v:.1f}" for v in conv], dy=0.012)
        annotate(ax, b2, [f"{v:.1f}" for v in comp], dy=0.012)
        ax.set_xticks(x, ["6 MiB", "8 MiB"])
        ax.set_ylim(0, 116)
        ax.set_ylabel(f"Recall@10 (%)  n={denom}")
        ax.set_title(title, loc="left")
        for a, b_, c in zip(x, conv, comp):
            ax.annotate(f"+{c-a:.1f} pp", (a, max(b_, c) + 13), ha="center", fontsize=6.5, color=C1)
        if key == "R95":
            ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(1.05, -0.16), ncol=2, fontsize=6.6)
    made.append(save(fig, POSTER / "poster-fig1-binding-budgets"))

    # ---------------------------------------------------------------- poster fig 2
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(DCOL, 2.6),
                                   gridspec_kw={"width_ratios": [1, 1.25]})
    r194 = [lay for lay in pm["R194"]["layouts"]]
    r194_sorted = sorted(r194, key=lambda l: l["by_budget"]["4096/8192"]["hits"])
    labels, hits = [], []
    for lay in r194_sorted:
        b = lay["by_budget"]["4096/8192"]
        name = {"group1-brotli5": "group 1\nBrotli", "group1-zstd9-dictionary": "group 1\nZstd9",
                "group4-zstd9-dictionary": "group 4", "group8-zstd9-dictionary": "group 8",
                "whole-paper": "whole paper"}[lay["layout"]]
        labels.append(f"{name}\n{lay['sqlite_bytes']/1e6:.2f} MB")
        hits.append(b["hits"])
    y = np.arange(len(labels))
    bars = ax1.barh(y, hits, height=0.62, color=[C2 if "paper" in l else C1 for l in labels])
    for b, v, lay in zip(bars, hits, r194_sorted):
        extra = ""
        if lay["layout"] == "whole-paper":
            extra = f"  ({lay['by_budget']['4096/8192']['empty_queries']}/1005 queries empty)"
        ax1.text(v + 8, b.get_y() + b.get_height() / 2, f"{v}{extra}", va="center", fontsize=6.2)
    ax1.set_yticks(y, labels, fontsize=6.2)
    ax1.set_xlim(0, 760)
    ax1.set_xlabel("gold evidence hits (of 888)")
    ax1.set_title("(a) R194: bytes down, evidence down", loc="left")

    base = [l for l in pm["R195"]["layouts"] if l["mode"] == "individual"][0]["decoded_bytes"]
    r195_sorted = sorted(pm["R195"]["layouts"], key=lambda l: (l["hits"], -l["sqlite_bytes"]))
    names = [l["mode"].replace("_penalty4", " p4").replace("_", " ") for l in r195_sorted]
    h195 = [l["hits"] for l in r195_sorted]
    y2 = np.arange(len(names))
    bars2 = ax2.barh(y2, h195, height=0.62,
                     color=[C1 if "individual" == n or "compact" in n else C3 for n in names])
    for b, l in zip(bars2, r195_sorted):
        ax2.text(l["hits"] + 8, b.get_y() + b.get_height() / 2,
                 f"{l['sqlite_bytes']/1e6:.2f} MB, {l['decoded_bytes']/base:.2f}x decode",
                 va="center", fontsize=5.4, color=C4)
    ax2.set_yticks(y2, names, fontsize=6.2)
    ax2.set_xlim(0, 900)
    ax2.set_xlabel("gold evidence hits (of 888)")
    ax2.set_title("(b) R195: partition variants at 4 KiB / 8 KiB", loc="left")
    made.append(save(fig, POSTER / "poster-fig2-decode-collapse"))

    # ---------------------------------------------------------------- poster fig 3
    fig, ax = plt.subplots(figsize=(COL, 2.55))
    modes = ["compact_individual", "individual", "fixed4", "greedy2048", "dp4096_penalty4", "dp4096"]
    labels = ["compact\nindep.", "matched\nindiv.", "fixed\n4", "greedy\n2048", "DP4096\np4", "DP4096"]
    x = np.arange(len(modes))
    w = 0.38
    for off, cap, color in ((-w / 2 - 0.01, "6MiB", C3), (w / 2 + 0.01, "8MiB", C1)):
        vals = [pm["R196"]["caps"][cap][m]["mean_hits"] for m in modes]
        bars = ax.bar(x + off, vals, width=w, color=color, label=f"{cap} archive")
        annotate(ax, bars, [f"{v:.1f}" for v in vals], dy=0.008, size=5.6)
    for cap, color in (("6MiB", C3), ("8MiB", C1)):
        base = pm["R196"]["caps"][cap]["compact_individual"]["mean_hits"]
        ax.axhline(base, color=color, lw=0.7, ls="--", zorder=0)
    ax.set_xticks(x, labels, fontsize=6.2)
    ax.set_ylabel("mean gold hits (of 888)")
    ax.set_ylim(430, 630)
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=2, fontsize=6.4)
    made.append(save(fig, POSTER / "poster-fig3-strong-baseline"))

    index = []
    for p in sorted(PAPER.glob("*.svg")) + sorted(POSTER.glob("*.svg")):
        entry = {"path": str(p.relative_to(ROOT)), "bytes": p.stat().st_size,
                 "pdf": p.with_suffix(".pdf").exists(), "png": p.with_suffix(".png").exists()}
        index.append(entry)
    (PAPER / "index.json").write_text(json.dumps(index, indent=2) + "\n")
    print("FIGURES_OK")
    for p in made:
        print(" ", p.relative_to(ROOT))


if __name__ == "__main__":
    main()
