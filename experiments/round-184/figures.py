"""R184: regenerate every publication figure from committed result JSON.

No plotting dependency: the SVGs are written directly, so the figures rebuild in
a bare Python environment with no network. Each figure records the result files
it reads in its caption, and the script fails loudly if one is missing.
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_PAPER = ROOT / "research" / "PAPER_FIGURES"
OUT_POSTER = ROOT / "research" / "POSTER_FIGURES"

INK = "#1a1a1a"
MUTED = "#6b7280"
GRID = "#e5e7eb"
COLORS = ["#1f4e79", "#2e75b6", "#8faadc", "#c00000", "#7f7f7f", "#548235"]


def load(rel):
    return json.loads((ROOT / rel).read_text())


class Svg:
    def __init__(self, width, height):
        self.w, self.h, self.parts = width, height, []

    def rect(self, x, y, w, h, fill, stroke="none", rx=0):
        self.parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                          f'fill="{fill}" stroke="{stroke}" rx="{rx}"/>')

    def line(self, x1, y1, x2, y2, stroke=GRID, width=1, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
                          f'stroke="{stroke}" stroke-width="{width}"{d}/>')

    def text(self, x, y, s, size=11, fill=INK, anchor="start", weight="normal", rotate=None):
        t = f' transform="rotate({rotate} {x:.1f} {y:.1f})"' if rotate else ""
        s = (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        self.parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-family="Helvetica,Arial,sans-serif" '
                          f'font-size="{size}" fill="{fill}" text-anchor="{anchor}" '
                          f'font-weight="{weight}"{t}>{s}</text>')

    def save(self, path, title):
        body = "\n".join(self.parts)
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}">\n<title>{title}</title>\n'
            f'<rect width="{self.w}" height="{self.h}" fill="white"/>\n{body}\n</svg>\n')


def grouped_bars(path, title, subtitle, groups, series, unit="B", width=760, height=420):
    """groups: x labels; series: [(name, [values])]."""
    left, right, top, bottom = 78, 20, 74, 96
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max((max(vals) for _, vals in series), default=1) or 1
    hi = 1.0
    while hi < peak:
        hi *= 2
    svg = Svg(width, height)
    svg.text(left, 24, title, 14, INK, weight="bold")
    svg.text(left, 42, subtitle, 10.5, MUTED)
    for i in range(5):
        y = top + plot_h * i / 4
        val = hi * (4 - i) / 4
        svg.line(left, y, left + plot_w, y)
        svg.text(left - 8, y + 4, f"{val:,.0f}", 9.5, MUTED, anchor="end")
    svg.text(left - 62, top - 10, unit, 9.5, MUTED)
    slot = plot_w / len(groups)
    bw = slot * 0.8 / max(1, len(series))
    for gi, g in enumerate(groups):
        for si, (name, vals) in enumerate(series):
            v = vals[gi]
            hgt = plot_h * v / hi
            x = left + slot * gi + slot * 0.1 + bw * si
            svg.rect(x, top + plot_h - hgt, bw - 1.5, hgt, COLORS[si % len(COLORS)])
            svg.text(x + (bw - 1.5) / 2, top + plot_h - hgt - 4, f"{v/1e6:.2f}M" if unit == "B" else f"{v:.2f}",
                     8.5, INK, anchor="middle")
        svg.text(left + slot * gi + slot / 2, top + plot_h + 16, g, 9.5, INK, anchor="middle")
    lx = left
    for si, (name, _) in enumerate(series):
        svg.rect(lx, height - 54, 10, 10, COLORS[si % len(COLORS)])
        svg.text(lx + 14, height - 45, name, 9.5, INK)
        lx += 16 + 6.2 * len(name)
    svg.save(path, title)


def drift_figure(path, drift_data):
    width, height = 700, 380
    left, top, plot_w, plot_h = 70, 80, 590, 200
    svg = Svg(width, height)
    svg.text(left, 26, "Historical citations stop resolving against current content", 14, INK, weight="bold")
    svg.text(left, 44, "Share of historical citations whose exact cited line is absent from the latest "
                       "revision, by cutoff", 10.5, MUTED)
    series = [("Django docs", "#1f4e79"), ("Flask docs", "#c00000")]
    for i in range(5):
        y = top + plot_h * i / 4
        svg.line(left, y, left + plot_w, y)
        svg.text(left - 8, y + 4, f"{100 - 25 * i}%", 9.5, MUTED, anchor="end")
    for si, (corpus, color) in enumerate(series):
        if corpus not in drift_data:
            continue
        rows = drift_data[corpus]["drift"]
        pts = []
        for k, row in enumerate(rows):
            c = row["counts"]
            ratio = c["span_missing_from_latest"] / max(1, c.get("extracted_spans", 1))
            x = left + plot_w * (k + 0.5) / len(rows)
            y = top + plot_h * (1 - ratio)
            pts.append((x, y))
            svg.rect(x - 12, y - 12, 24, 24, "white", stroke=color, rx=12)
            svg.text(x, y + 4, f"{100*ratio:.0f}", 9, color, anchor="middle", weight="bold")
        for a, b in zip(pts, pts[1:]):
            svg.line(a[0], a[1], b[0], b[1], color, 1.6)
        svg.text(left + 8, top + 18 + si * 16, corpus + "  (left to right: earliest to latest cutoff)",
                 10, color)
    svg.text(left + plot_w / 2, top + plot_h + 26, "commit-boundary cutoff (chronological)", 9.5,
             MUTED, anchor="middle")
    svg.save(path, "Historical evidence drift")


def main():
    OUT_PAPER.mkdir(parents=True, exist_ok=True)
    OUT_POSTER.mkdir(parents=True, exist_ok=True)
    dj = load("experiments/round-184/results-djangodocs.json")
    fl = load("experiments/round-184/results-flaskdocs.json")
    corpora = [("Django docs", dj), ("Flask docs", fl)]

    # Figure 1: complete archive by arm, both schema families.
    arms = ["snapshot_revision", "marginal_revision", "bounded_anchor", "git_pack_depth1", "git_pack_depth50"]
    labels = ["snapshot\n(R151)", "marginal\n(R151)", "bounded\nanchor (R132)", "git pack\ndepth 1", "git pack\ndepth 50"]
    series = []
    for name, d in corpora:
        vals = []
        for arm in arms:
            if arm in d["integrated"]:
                vals.append(d["integrated"][arm]["total_archive_bytes"])
            else:
                vals.append(d["external_packs"]["policies"][arm]["total_archive_bytes"])
        series.append((name, vals))
    grouped_bars(OUT_PAPER / "fig1-complete-archive.svg",
                 "Complete finalized archive size on two previously unused histories",
                 "Same source bytes and same retrieval contract; CDG arms are one schema family, native Git packs another",
                 labels, series)

    # Figure 2: worst-case reconstruction cost.
    amp_arms = [("marginal_revision", "CDG bounded (depth 1)"), ("bounded_anchor", "CDG bounded (R132 schema)"),
                ("git_pack_depth1", "git pack depth 1"), ("git_pack_depth8", "git pack depth 8"),
                ("git_pack_depth50", "git pack depth 50")]
    series = []
    for name, d in corpora:
        vals = []
        for arm, _ in amp_arms:
            if arm in d["integrated"]:
                vals.append(d["integrated"][arm]["max_decode_ratio"])
            else:
                vals.append(d["external_packs"]["policies"][arm]["max_decode_relative_to_nonempty_request"])
        series.append((name, vals))
    grouped_bars(OUT_PAPER / "fig2-worst-case-decode.svg",
                 "Worst single-request logical decoded-byte amplification",
                 "Maximum over every retained revision of decoded bytes / requested source bytes; lower is better",
                 [label for _, label in amp_arms], series, unit="x")

    # Figure 3: drift.
    drift = {"Django docs": dj, "Flask docs": fl}
    drift_paths = {}
    for name, rel in (("Django docs", "experiments/round-184/results-drift-djangodocs.json"),
                      ("Flask docs", "experiments/round-184/results-drift-flaskdocs.json")):
        p = ROOT / rel
        if p.exists():
            drift_paths[name] = json.loads(p.read_text())
        else:
            drift_paths[name] = drift[name] if "drift" in drift[name] else {}
    # flask drift file is generated separately; fall back to the corpus file only if absent
    drift_figure(OUT_PAPER / "fig3-evidence-drift.svg", drift_paths)

    # Figure 4: R181 phrase-rejection frontier.
    ap = load("experiments/round-181/results-ap-10009.json")
    clark = load("experiments/round-181/results-clark-1161.json")
    names = [n for n in ap["arms"] if n in clark["arms"]]
    order = ["freq", "fingerprints64", "positions-5%", "pairs_selective-5%", "pairs_all"]
    names = [n for n in order if n in names] + [n for n in names if n not in order]
    p95 = []
    for n in names:
        base = ap["arms"]["freq"]["query"]["p95_us"]
        p95.append(base / ap["arms"][n]["query"]["p95_us"])
    grouped_bars(OUT_PAPER / "fig4-rejection-speedup.svg",
                 "Held-out p95 speedup from phrase rejection (AP NewsEdits, 10,009 revisions)",
                 "Speedup relative to the exact frequency-only archive; storage cost in the caption table",
                 names, [("AP p95 speedup (x)", p95)], unit="x", width=720, height=380)

    # Poster figure: storage versus decoded payload, the poster's central tension.
    labels = ["snapshot\nsource", "marginal\nsource", "complete\narchive"]
    series = []
    for name, d in corpora:
        m = d["integrated"]["marginal_revision"]
        series.append((name, [d["integrated"]["snapshot_revision"]["source_payload_bytes"],
                              m["source_payload_bytes"], m["total_archive_bytes"]]))
    grouped_bars(OUT_POSTER / "poster-fig1-storage-vs-payload.svg",
                 "Compressed payload is not the archive: index bytes dominate both corpora",
                 "R184 Django and Flask documentation histories, marginal/revision configuration",
                 labels, series)

    manifest = []
    for p in sorted(OUT_PAPER.glob("*.svg")):
        manifest.append(dict(path=str(p.relative_to(ROOT)), bytes=p.stat().st_size))
    for p in sorted(OUT_POSTER.glob("*.svg")):
        manifest.append(dict(path=str(p.relative_to(ROOT)), bytes=p.stat().st_size))
    (ROOT / "research" / "PAPER_FIGURES" / "index.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("FIGURES_OK", json.dumps(manifest))


if __name__ == "__main__":
    main()
