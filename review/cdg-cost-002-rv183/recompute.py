#!/usr/bin/env python3
"""Independent recomputation for the CDG-COST-002 exact-head review (rv183).

Reads the committed JSON files and REPORT.md.  Imports nothing from
``research/cdg-cost-002`` and implements its own ordinary least squares.

    python3 review/cdg-cost-002-rv183/recompute.py \
        --data research/cdg-cost-002

Every number the review quotes is printed by this script, except the
byte-identity run of ``cost_model.py`` (run separately on a clean copy) and
git-level checks on the commit history.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import re
import statistics
from pathlib import Path

LEVELS = ("rand1", "hot1", "hot4", "rand4", "rand16", "all")
CLASSES = ("S1", "S2", "S3", "S4", "S5")


def solve3(matrix, vector):
    rows = [list(matrix[i]) + [vector[i]] for i in range(3)]
    for column in range(3):
        pivot = max(range(column, 3), key=lambda r: abs(rows[r][column]))
        rows[column], rows[pivot] = rows[pivot], rows[column]
        if abs(rows[column][column]) < 1e-12:
            raise SystemExit("singular fit")
        for r in range(column + 1, 3):
            factor = rows[r][column] / rows[column][column]
            for c in range(column, 4):
                rows[r][c] -= factor * rows[column][c]
    out = [0.0, 0.0, 0.0]
    for r in (2, 1, 0):
        out[r] = (rows[r][3] - sum(rows[r][c] * out[c] for c in range(r + 1, 3))) / rows[r][r]
    return out


def fit(points):
    """y = a + b*k + c*D over (k, D, y)."""
    normal = [[0.0] * 4 for _ in range(3)]
    for k, d, y in points:
        x = (1.0, k, d)
        for i in range(3):
            for j in range(3):
                normal[i][j] += x[i] * x[j]
            normal[i][3] += x[i] * y
    return tuple(solve3([row[:3] for row in normal], [row[3] for row in normal]))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(data: Path):
    runs = [
        json.loads(Path(p).read_text(encoding="utf-8"))
        for p in sorted(glob.glob(str(data / "results" / "cost-r*-*.json")))
    ]
    setup = json.loads((data / "results" / "setup.json").read_text(encoding="utf-8"))
    controls = json.loads((data / "results" / "controls.json").read_text(encoding="utf-8"))
    committed_model = json.loads(
        (data / "results" / "cost-model.json").read_text(encoding="utf-8")
    )
    return runs, setup, controls, committed_model


def build_pools(runs):
    pools = {}
    for run in runs:
        for name, block in run["classes"].items():
            key = (name, run["profile"])
            if key not in pools:
                pools[key] = {
                    "cells": [],
                    "refs": {},
                    "frame_bytes": block["frame_bytes"],
                    "n_blocks": block["n_blocks"],
                    "sidecar_bytes": block["sidecar_bytes"],
                }
            pools[key]["cells"].extend(block["cells"])
            pools[key]["refs"][run["round"]] = block["reference"]
    return pools


def model_for(slot, reference, a_total):
    frame = slot["frame_bytes"]
    region = reference["region_bytes_mean"]
    c_r = reference["t_full_read_us"] / frame
    c_df = reference["t_full_decode_us"] / frame
    d_r = reference["t_region_decode_us_mean"] / region
    v_s = reference["t_index_us"]
    q = reference["t_query_us"]
    v_r = reference["t_region_digest_us_mean"]
    o_f = statistics.median(cell["t_full_us_median"] for cell in slot["cells"])
    points = [
        (
            float(cell["k"]),
            float(cell["decomposition"]["b_frame_ranges"]),
            cell["t_partial_us_median"] - v_s - q,
        )
        for cell in slot["cells"]
    ]
    o_p, kappa, chi = fit(points)
    errors = [
        y - (o_p + kappa * k + chi * d) for k, d, y in points
    ]
    mean_y = statistics.fmean(y for _k, _d, y in points)
    total = sum((y - mean_y) ** 2 for _k, _d, y in points)
    residual = sum(e * e for e in errors)
    return {
        "frame": frame,
        "region": region,
        "c_r": c_r,
        "c_df": c_df,
        "d_R": d_r,
        "v_S": v_s,
        "q": q,
        "v_R": v_r,
        "o_f": o_f,
        "o_p": o_p,
        "kappa": kappa,
        "chi": chi,
        "beta": chi * region,
        "beta_comp": region * (c_r + d_r) + v_r,
        "chi_comp": c_r + d_r + v_r / region,
        "a": a_total,
        "r2": 1.0 - residual / total if total else None,
        "residual_sd": statistics.pstdev(errors),
        "residual_max": max(abs(e) for e in errors),
    }


def cross_values(m, rho):
    gain = m["o_f"] - m["o_p"] - m["v_S"] - m["q"] - m["a"] / rho
    d_star = (gain - m["kappa"]) / m["chi"]
    f_min = (
        m["o_p"] + m["kappa"] + m["v_S"] + m["q"] + m["a"] / rho + m["beta"]
    ) / (m["c_r"] + m["c_df"])
    return {
        "gain": gain,
        "d_star": d_star,
        "theta_star": d_star / m["frame"],
        "f_min_kb": f_min / 1000.0,
    }


def level_rows(cells):
    rows = []
    for level in LEVELS:
        group = [cell for cell in cells if cell["level"] == level]
        rows.append(
            (
                level,
                statistics.median(cell["theta_bytes"] for cell in group),
                statistics.median(cell["ratio_median"] for cell in group),
                min(cell["ratio_median"] for cell in group),
                max(cell["ratio_median"] for cell in group),
            )
        )
    return rows


def measured_crossing(rows):
    ordered = sorted(rows, key=lambda row: row[1])
    for left, right in zip(ordered, ordered[1:]):
        if left[2] < 1.0 <= right[2]:
            span = right[2] - left[2]
            return left[1] + (1.0 - left[2]) / span * (right[1] - left[1])
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("research/cdg-cost-002"))
    args = parser.parse_args()
    data = args.data
    runs, setup, controls, committed_model = load(data)
    pools = build_pools(runs)

    print("== 1. cells ==")
    total = 0
    for run in runs:
        cells = [cell for block in run["classes"].values() for cell in block["cells"]]
        total += len(cells)
        print(
            f"  {run['file']:24s} cells={len(cells)} equivalent={sum(c['equivalent'] for c in cells)} "
            f"pairs={ {c['pairs'] for c in cells} } mismatches={ {c['mismatched_pairs'] for c in cells} }"
        )
    print(f"  total={total}  per class+profile="
          f"{ {f'{k[0]}/{k[1]}': len(v['cells']) for k, v in sorted(pools.items())} }")

    print("\n== 2. the four corrected values ==")
    worst = model_for(pools[("S5", "warm")], pools[("S5", "warm")]["refs"][1],
                      setup["classes"]["S5"]["total_us"]["median"])
    print(f"  S5 warm c_df/c_r = {worst['c_df'] / worst['c_r']:.4f}  (report: 4,008x)")
    all_ratios = [cell["ratio_median"] for run in runs
                  for block in run["classes"].values() for cell in block["cells"]]
    print(f"  min ratio {min(all_ratios):.9f} -> {1 / min(all_ratios):.2f}x win; "
          f"max {max(all_ratios):.9f} -> {100 * (max(all_ratios) - 1):.2f}% loss "
          f"(report: 293x, 22%)")
    s1_rand1_warm = [cell for run in runs if run["profile"] == "warm"
                     for cell in run["classes"]["S1"]["cells"] if cell["level"] == "rand1"]
    saving = statistics.median(
        cell["t_full_us_median"] - cell["t_partial_us_median"] for cell in s1_rand1_warm
    )
    a_s1 = setup["classes"]["S1"]["total_us"]["median"]
    print(f"  S1 rand1 warm saving = {saving:.3f} us; A/saving = {a_s1 / saving:.3f} "
          f"(report: 433.6 us, 85 uses)")
    max_e = {name: max(cell["blocks_fetched"] for run in runs
                       for cell in run["classes"][name]["cells"]) for name in CLASSES}
    print(f"  max blocks_fetched = {max_e} (report: S2 <= 13)")

    print("\n== 3. D definition, occupancy and regressor ==")
    for name in CLASSES:
        frames = [cell["decomposition"]["b_frame_ranges"] for run in runs
                  for cell in run["classes"][name]["cells"]]
        entries = [cell["decomposition"]["b_entries"] for run in runs
                   for cell in run["classes"][name]["cells"]]
        print(f"  {name}: b_frame_ranges {min(frames)}-{max(frames)}  b_entries {min(entries)}-{max(entries)}")
    # Show that fitting on b_frame_ranges reproduces the committed cost-model
    # coefficients; fitting on b_frame_ranges + b_entries does not.
    slot = pools[("S1", "warm")]
    ref = slot["refs"][1]
    a = setup["classes"]["S1"]["total_us"]["median"]
    base = model_for(slot, ref, a)
    pts_entry = [
        (float(c["k"]),
         float(c["decomposition"]["b_frame_ranges"] + c["decomposition"]["b_entries"]),
         c["t_partial_us_median"] - ref["t_index_us"] - ref["t_query_us"])
        for c in slot["cells"]
    ]
    alt = fit(pts_entry)
    cm = committed_model["per_class"]["S1/warm"]
    print(f"  S1/warm fit on b_frame_ranges: o_p={base['o_p']:.3f} kappa={base['kappa']:.4f} chi={base['chi']:.5f} "
          f"vs committed o_p={cm['o_p_us']:.3f} kappa={cm['kappa_us_per_token']:.4f} chi={cm['chi_us_per_byte']:.5f}")
    print(f"  S1/warm fit on b_frame_ranges+b_entries differs: chi={alt[2]:.5f}")
    print("  D row now says frame ranges only, entries charged to v_S; matches regressor.")

    print("\n== 4. reference cell and F_min / theta* sensitivity ==")
    first = runs[0]["classes"]["S1"]["cells"][0]
    print(f"  first cell of r1-dropped S1: level={first['level']} document={first['document_id']}; "
          f"reference == decomposition of first cell: "
          f"{runs[0]['classes']['S1']['reference'] == first['decomposition']}")
    for profile in ("dropped", "warm"):
        for name in CLASSES:
            slot = pools[(name, profile)]
            a = setup["classes"][name]["total_us"]["median"]
            f_by_rho = {rho: [] for rho in (1, 10, 100)}
            theta_by_rho = {rho: [] for rho in (1, 10, 100)}
            for rnd in sorted(slot["refs"]):
                m = model_for(slot, slot["refs"][rnd], a)
                for rho in (1, 10, 100):
                    c = cross_values(m, rho)
                    f_by_rho[rho].append(c["f_min_kb"])
                    theta_by_rho[rho].append(c["theta_star"])
            moves = {
                rho: 100 * (max(f_by_rho[rho]) / min(f_by_rho[rho]) - 1)
                for rho in (1, 10, 100)
            }
            if profile == "dropped":
                print(f"  dropped {name}: F_min rho=1 {min(f_by_rho[1]):.1f}-{max(f_by_rho[1]):.1f} KB; "
                      f"max moved {max(moves.values()):.2f}%")
            elif name == "S1":
                print(f"  warm S1: F_min rho=1 {min(f_by_rho[1]):.1f}-{max(f_by_rho[1]):.1f} KB; "
                      f"max moved {max(moves.values()):.2f}%")
            if name == "S1":
                print(f"  {profile} S1 theta* rho=100 with refit across refs: "
                      f"{[round(v, 6) for v in theta_by_rho[100]]} "
                      f"(spread {max(theta_by_rho[100]) - min(theta_by_rho[100]):.6f})")
    # Mixed calculation: hold round-1 fit and swap v_S/q only.
    slot = pools[("S1", "dropped")]
    a = setup["classes"]["S1"]["total_us"]["median"]
    m1 = model_for(slot, slot["refs"][1], a)
    mixed = []
    for rnd in (1, 2, 3):
        ref = slot["refs"][rnd]
        gain = m1["o_f"] - m1["o_p"] - ref["t_index_us"] - ref["t_query_us"] - a / 100
        mixed.append(round((gain - m1["kappa"]) / (m1["chi"] * m1["frame"]), 4))
    print(f"  S1 dropped rho=100 only if fit held fixed and v_S/q swapped: {mixed} "
          f"(report quotes 0.173-0.195)")
    # Warm S1 reference times
    slot = pools[("S1", "warm")]
    print("  warm S1 reference times by round: " + "; ".join(
        f"r{rnd}: read={slot['refs'][rnd]['t_full_read_us']:.3f} "
        f"decode={slot['refs'][rnd]['t_full_decode_us']:.3f}"
        for rnd in sorted(slot["refs"])
    ))
    slot = pools[("S1", "dropped")]
    print("  dropped S1 reference times by round: " + "; ".join(
        f"r{rnd}: read={slot['refs'][rnd]['t_full_read_us']:.3f} "
        f"decode={slot['refs'][rnd]['t_full_decode_us']:.3f}"
        for rnd in sorted(slot["refs"])
    ))

    print("\n== 5. resident medians (item 5) ==")
    full_meds = []
    part_meds = []
    for profile in ("warm", "dropped"):
        for name in CLASSES:
            slot = pools[(name, profile)]
            full = statistics.median(c["warm_full_us_median"] for c in slot["cells"])
            part = statistics.median(c["warm_partial_us_median"] for c in slot["cells"])
            full_meds.append(full)
            part_meds.append(part)
    print(f"  resident compared median range: full {min(full_meds):.2f}-{max(full_meds):.2f}, "
          f"partial {min(part_meds):.2f}-{max(part_meds):.2f} us "
          f"(report: 3.6-10.5 us)")

    print("\n== 6. blocks per frame and per-class block counts (item 6) ==")
    for name in CLASSES:
        docs = {}
        for run in runs:
            for cell in run["classes"][name]["cells"]:
                docs[cell["document_id"]] = cell["decomposition"]["n_blocks"]
        print(f"  {name}: reference n_blocks={pools[(name, 'warm')]['n_blocks']}  per-document={sorted(docs.items())}")

    print("\n== 7. beta definition (item 7) ==")
    for name in CLASSES:
        m = model_for(pools[(name, "warm")], pools[(name, "warm")]["refs"][1],
                      setup["classes"][name]["total_us"]["median"])
        cmi = committed_model["per_class"][f"{name}/warm"]
        print(f"  {name}/warm fitted beta={m['beta']:.2f} (committed {cmi['beta_us_per_block']:.2f}), "
              f"beta_hat={m['beta_comp']:.2f} (committed "
              f"{cmi['beta_measured_composition_us_per_block']:.2f})")
    code = (data / "cost_model.py").read_text(encoding="utf-8")
    old_def = "β = R̄·(c_r + d_R) + v_R" in code
    print(f"  cost_model.py module docstring still contains old 'β = R_bar·(c_r + d_R) + v_R': {old_def}")

    print("\n== 8. reported statistics that reproduce (item 9 list) ==")
    m = model_for(pools[("S5", "warm")], pools[("S5", "warm")]["refs"][1],
                  setup["classes"]["S5"]["total_us"]["median"])
    cmi = committed_model["per_class"]["S5/warm"]
    print(f"  fit S5/warm r2={m['r2']:.4f} sd={m['residual_sd']:.1f} max={m['residual_max']:.1f} "
          f"(committed {cmi['fit']['r2']:.4f} {cmi['fit']['residual_sd']:.1f} "
          f"{cmi['fit']['residual_max_abs']:.1f})")
    for name in CLASSES:
        slot = pools[(name, "warm")]
        rows = level_rows(slot["cells"])
        crossing = measured_crossing(rows)
        print(f"  {name}/warm measured crossing={crossing if crossing is None else round(crossing, 3)}; "
              f"per-level ratios={[round(r[2], 3) for r in rows]}")
    # reuse break-evens from cell summaries
    for name, profile in (("S1", "warm"), ("S5", "warm")):
        slot = pools[(name, profile)]
        a = setup["classes"][name]["total_us"]["median"]
        vals = []
        for cell in slot["cells"]:
            saving = cell["t_full_us_median"] - cell["t_partial_us_median"]
            cell["_reuse"] = a / saving if saving > 0 else None
        for level in LEVELS:
            group = [c["_reuse"] for c in slot["cells"] if c["level"] == level and c["_reuse"]]
            vals.append((level, round(statistics.median(group), 1) if group else None))
        print(f"  {name}/{profile} break-evens={vals}")
    cell = runs[0]["classes"]["S1"]["cells"][0]
    print(f"  cell has pairs={cell['pairs']} but no pair list; controls arms pairs="
          f"{ {k: v['pairs'] for k, v in controls['arms'].items()} } and no pair list; "
          f"setup sample={setup['classes']['S1']['sample']} and keys={sorted(setup['classes']['S1'])}")

    print("\n== 9. section 8.4 measured/modelled ==")
    for name in CLASSES:
        for profile in ("warm", "dropped"):
            slot = pools[(name, profile)]
            rows = level_rows(slot["cells"])
            worst_row = max(rows, key=lambda row: row[2])
            print(f"  {name}/{profile} worst level={worst_row[0]} theta={worst_row[1]:.3f} ratio={worst_row[2]:.3f}")
    for name in CLASSES:
        slot = pools[(name, "dropped")]
        a = setup["classes"][name]["total_us"]["median"]
        m = model_for(slot, slot["refs"][1], a)
        wins = [rho for rho in (1, 10, 100) if cross_values(m, rho)["d_star"] >= m["region"]]
        print(f"  {name}/dropped model win at reuse {wins}")

    print("\n== 10. hashes ==")
    report = (data / "REPORT.md").read_text(encoding="utf-8")
    print(f"  PROTOCOL.md       {sha256(data / 'PROTOCOL.md')}")
    print(f"  AMENDMENT-1       {sha256(data / 'PROTOCOL-AMENDMENT-1.md')}")
    print(f"  AMENDMENT-2       {sha256(data / 'PROTOCOL-AMENDMENT-2.md')}")
    print(f"  cost-model.json   {sha256(data / 'results' / 'cost-model.json')}")
    for line in report.splitlines():
        match = re.search(r"`([0-9a-f]{64})`", line)
        if not match:
            continue
        recorded = match.group(1)
        names = re.findall(r"`([^`]+)`", line)
        candidates = [n for n in names if ("/" in n or n.endswith(".md")) and not re.fullmatch(r"[0-9a-f]{64}", n)]
        if not candidates:
            continue
        name = candidates[0]
        path = data / name
        if path.exists():
            actual = sha256(path)
            print(f"  {'OK ' if actual == recorded else 'BAD'} {name}  recorded={recorded[:12]} actual={actual[:12]}")
        else:
            print(f"  MISSING {name}  recorded={recorded[:12]} (no committed file)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
