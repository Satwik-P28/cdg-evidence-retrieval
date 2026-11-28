"""R207 Pareto figure: complete archive bytes against worst-case decode.

Two panels, one per corpus.  Only measured points are drawn; the frontier is the lower-left
envelope of (bytes, max decode), and every point is labelled so the figure can be read
without the report.
"""
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "research" / "JOINT_FIGURES"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    fig, axes = plt.subplots(1, 2, figsize=(6.9, 2.9))
    for ax, corpus, title in zip(axes, ("ap", "flaskdocs"),
                                 ("AP NewsEdits (685 revisions)", "Flask docs (273 revisions)")):
        data = json.loads((HERE / f"results-{corpus}.json").read_text())
        pts = [(a["total_bytes"], a["max_decode_ratio"], a["name"]) for a in data["arms"]]
        front = sorted(p for p in pts
                       if not any(q[0] <= p[0] and q[1] <= p[1] and q != p for q in pts))
        ax.plot([p[0] for p in front], [p[1] for p in front], "o-", color="#1f4e79",
                label="Pareto frontier", linewidth=1.0, markersize=3)
        # points that coincide are drawn once and labelled together; the marker stays at
        # the exact measured coordinates, the key is only used for grouping
        # merge only points that are genuinely the same place (within 1.5% bytes and
        # 0.01 decode); separate arms stay separate and their labels are staggered
        groups = []
        for point in sorted(pts):
            if groups and abs(point[0] - groups[-1][0][0]) <= 0.015 * groups[-1][0][0] \
                    and abs(point[1] - groups[-1][0][1]) <= 0.01:
                groups[-1].append(point)
            else:
                groups.append([point])
        for n, members in enumerate(groups):
            t, q = sum(m[0] for m in members) // len(members), members[0][1]
            filled = any(m[2] in front for m in members)
            ax.scatter([t], [q], s=46, zorder=3,
                       color="#1f4e79" if filled else "#9a9a9a",
                       edgecolor="black", linewidth=0.4)
            label = " / ".join(m[2].replace("_", " ") for m in members)
            lo, hi = ax.get_xlim()
            left = t < lo + 0.12 * (hi - lo)
            right = t > lo + 0.70 * (hi - lo)
            dy = (7, -13)[n % 2]
            if q >= 2.4:
                # the frontier descends to the right of these points, so the label goes
                # into the quadrant the line does not use
                if left:
                    xy, ha = (7, (6, -15)[n % 2]), "left"
                else:
                    xy, ha = (-7, (6, -14)[n % 2]), "right"
            elif right:
                xy, ha = (-7, dy), "right"
            else:
                xy, ha = (7, dy), "left"
            ax.annotate(label, (t, q), textcoords="offset points", xytext=xy,
                        fontsize=5.2, ha=ha)
        ax.axhline(2.5, color="#b03030", linestyle="--", linewidth=0.8)
        ax.annotate("2.5x admission bound", (0.005, 2.502), xycoords=("axes fraction", "data"),
                    fontsize=5, color="#b03030", ha="left", va="bottom")
        ax.set_title(title, fontsize=7)
        ax.set_xlabel("complete archive bytes", fontsize=6)
        ax.set_ylabel("worst-case decode amplification", fontsize=6)
        ax.tick_params(labelsize=5.5)
        ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
            lambda v, _: f"{v/1e6:.1f}M" if v >= 1e6 else f"{v/1e3:.0f}k"))
        ax.grid(alpha=0.25, linewidth=0.4)
    axes[0].legend(fontsize=5.2, loc="center right", frameon=False)
    fig.tight_layout(pad=0.4)
    for ext in ("svg", "pdf", "png"):
        fig.savefig(OUT / f"joint-pareto.{ext}", dpi=300)
    print("wrote", OUT / "joint-pareto.svg")
    return 0


if __name__ == "__main__":
    sys.exit(main())
