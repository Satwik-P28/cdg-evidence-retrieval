#!/usr/bin/env python3
"""Independent recomputation for the CDG-COST-002 reproduction review (rv182).

Reads only the committed JSON files.  Imports nothing from
``research/cdg-cost-002``.  Implements its own ordinary least squares.

    python3 review/cdg-cost-002-rv182/recompute.py \
        --data research/cdg-cost-002

Every number the review quotes comes from this run or from a byte-level check
of the committed files that this script also performs.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import statistics
from pathlib import Path

LEVELS = ("rand1", "hot1", "hot4", "rand4", "rand16", "all")
CLASSES = ("S1", "S2", "S3", "S4", "S5")
REPORT_HASHES = {
    "PROTOCOL.md": "34c2a60f95903b5b6f6b2eb07e50308386256bf478f216866bd015aa98081e8a",
    "PROTOCOL-AMENDMENT-1.md": "f15ca35da02644afe7b876a5cdca1b65cfb13e722e685eb058ea4686c497db5b",
    "PROTOCOL-AMENDMENT-2.md": "03238ce348217ada9f904fc3802f58b99ffff54f6f1ad870dbd960976cadeb64",
}


def solve3(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Gaussian elimination with partial pivoting, 3x3."""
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


def fit(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """y = a + b*k + c*D over (k, D, y)."""
    s = [[0.0] * 4 for _ in range(3)]
    for k, d, y in points:
        x = (1.0, k, d)
        for i in range(3):
            for j in range(3):
                s[i][j] += x[i] * x[j]
            s[i][3] += x[i] * y
    return tuple(solve3([row[:3] for row in s], [row[3] for row in s]))  # type: ignore[return-value]


def load_runs(data: Path) -> list[dict]:
    return [json.loads(Path(p).read_text(encoding="utf-8"))
            for p in sorted(glob.glob(str(data / "results" / "cost-r*-*.json")))]


def pool(runs: list[dict]) -> dict[tuple[str, str], dict]:
    groups: dict[tuple[str, str], dict] = {}
    for run in runs:
        for name, block in run["classes"].items():
            key = (name, run["profile"])
            slot = groups.setdefault(key, {"cells": [], "reference": None,
                                           "frame_bytes": block["frame_bytes"]})
            slot["cells"].extend(block["cells"])
            if slot["reference"] is None:
                slot["reference"] = block["reference"]
    return groups


def model_for(slot: dict, a_total: float) -> dict:
    ref = slot["reference"]
    frame = slot["frame_bytes"]
    c_r = ref["t_full_read_us"] / frame
    c_df = ref["t_full_decode_us"] / frame
    region = ref["region_bytes_mean"]
    d_r = ref["t_region_decode_us_mean"] / region
    v_s = ref["t_index_us"]
    q = ref["t_query_us"]
    v_r = ref["t_region_digest_us_mean"]
    o_f = statistics.median(c["t_full_us_median"] for c in slot["cells"])
    points = [(float(c["k"]), float(c["decomposition"]["b_frame_ranges"]),
               c["t_partial_us_median"] - v_s - q) for c in slot["cells"]]
    o_p, kappa, chi = fit(points)
    return {
        "o_f": o_f, "o_p": o_p, "kappa": kappa, "chi": chi,
        "beta": chi * region, "beta_measured": region * (c_r + d_r) + v_r,
        "chi_composition": c_r + d_r + v_r / region,
        "c_r": c_r, "c_df": c_df, "d_r": d_r, "v_s": v_s, "q": q, "v_r": v_r,
        "region": region, "frame": frame, "a_total": a_total,
    }


def crossovers(m: dict) -> dict[int, dict]:
    out = {}
    for rho in (1, 10, 100):
        gain = m["o_f"] - m["o_p"] - m["v_s"] - m["q"] - m["a_total"] / rho
        d_star = (gain - m["kappa"] * 1) / m["chi"]
        floor = (m["o_p"] + m["kappa"] * 1 + m["v_s"] + m["q"]
                 + m["a_total"] / rho + m["beta"]) / (m["c_r"] + m["c_df"])
        out[rho] = {"gain_us": gain, "d_star": d_star, "e_star": d_star / m["region"],
                    "theta_star": d_star / m["frame"], "f_min": floor}
    return out


def level_rows(cells: list[dict]) -> list[tuple]:
    rows = []
    for level in LEVELS:
        group = [c for c in cells if c["level"] == level]
        rows.append((
            level,
            statistics.median(c["theta_bytes"] for c in group),
            statistics.median(c["ratio_median"] for c in group),
            min(c["ratio_median"] for c in group),
            max(c["ratio_median"] for c in group),
        ))
    return rows


def measured_crossing(rows: list[tuple]) -> float | None:
    ordered = sorted(rows, key=lambda r: r[1])
    for left, right in zip(ordered, ordered[1:]):
        if left[2] < 1.0 <= right[2]:
            span = right[2] - left[2]
            return left[1] + (1.0 - left[2]) / span * (right[1] - left[1])
    return None


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("research/cdg-cost-002"))
    args = parser.parse_args()
    data: Path = args.data
    runs = load_runs(data)
    setup = json.loads((data / "results" / "setup.json").read_text(encoding="utf-8"))
    committed = json.loads((data / "results" / "cost-model.json").read_text(encoding="utf-8"))

    print("== 1. cell counts ==")
    total = 0
    for run in runs:
        cells = sum(len(block["cells"]) for block in run["classes"].values())
        equal = sum(1 for block in run["classes"].values()
                    for c in block["cells"] if c["equivalent"])
        pairs = {(len(block["cells"]), block["cells"][0]["pairs"]) for block in run["classes"].values()}
        print(f"  {run['file']:24s} cells={cells:3d} equivalent={equal:3d} "
              f"per-class={{{', '.join(f'{k}:{len(v['cells'])}' for k, v in run['classes'].items())}}} "
              f"(cells,pairs)={sorted(pairs)}")
        total += cells
    groups = pool(runs)
    print(f"  total={total}  class+profile cells="
          f"{ {f'{k[0]}/{k[1]}': len(v['cells']) for k, v in sorted(groups.items())} }")
    print("  malformed cells:", sum(1 for run in runs for block in run["classes"].values()
                                    for c in block["cells"]
                                    if c["pairs"] != 8 or c["mismatched_pairs"] != 0
                                    or c["ratio_ci"][0] == c["ratio_ci"][1]))

    print("\n== 2. fitted terms (warm unless noted) ==")
    models = {}
    for key, slot in sorted(groups.items()):
        model = model_for(slot, setup["classes"][key[0]]["total_us"]["median"])
        models[key] = model
        print(f"  {key[0]}/{key[1]:8s} o_p={model['o_p']:9.2f} kappa={model['kappa']:6.3f} "
              f"chi={model['chi']:.5f} beta_fit={model['beta']:7.2f} "
              f"beta_meas={model['beta_measured']:7.2f} chi_comp={model['chi_composition']:.5f} "
              f"o_f={model['o_f']:9.2f}")

    print("\n== 3. theta* and F_min, dropped, k=1 ==")
    for name in CLASSES:
        model = models[(name, "dropped")]
        cross = crossovers(model)
        theta = " ".join("no win" if cross[r]["d_star"] < model["beta"]
                         else f"{cross[r]['theta_star']:.3f}" for r in (1, 10, 100))
        floor = " ".join(f"{cross[r]['f_min']/1000:.1f}KB" for r in (1, 10, 100))
        print(f"  {name}: theta*(1,10,100)=[{theta}]  F_min=[{floor}]")

    print("\n== 4. measured crossing and per-level ratios ==")
    for key in sorted(groups):
        rows = level_rows(groups[key]["cells"])
        print(f"  {key[0]}/{key[1]:8s} crossing={measured_crossing(rows)} "
              + "  ".join(f"{l}:{t:.3f}/{r:.3f}[{lo:.3f},{hi:.3f}]" for l, t, r, lo, hi in rows))

    print("\n== 5. verifier checks that reproduce or fail ==")
    all_ratios = [c["ratio_median"] for run in runs
                  for block in run["classes"].values() for c in block["cells"]]
    worst = models[("S5", "warm")]
    print(f"  min ratio {min(all_ratios):.9f} (1/x={1/min(all_ratios):.1f}), "
          f"max {max(all_ratios):.9f} ({100*(max(all_ratios)-1):.1f}% loss)")
    print(f"  S5 warm c_df/c_r = {worst['c_df']/worst['c_r']:.1f}")
    print(f"  max e per class = "
          f"{ {name: max(c['blocks_fetched'] for run in runs for c in run['classes'][name]['cells']) for name in CLASSES} }")
    d_ranges = {}
    for name in CLASSES:
        frames = [c["decomposition"]["b_frame_ranges"] for run in runs
                  for c in run["classes"][name]["cells"]]
        entries = [c["decomposition"]["b_entries"] for run in runs
                   for c in run["classes"][name]["cells"]]
        d_ranges[name] = (min(frames), max(frames), min(entries), max(entries))
    print(f"  frame-range bytes vs entry bytes per class = {d_ranges}")
    s1 = [c for run in runs if run["profile"] == "warm"
          for c in run["classes"]["S1"]["cells"] if c["level"] == "rand1"]
    saving = statistics.median(c["t_full_us_median"] - c["t_partial_us_median"] for c in s1)
    print(f"  S1 rand1 warm median saving = {saving:.1f} us, "
          f"A/saving = {models[('S1','warm')]['a_total']/saving:.1f}")
    print(f"  measured-run totals from the last (cumulative) file: wall="
          f"{max(r['wall_seconds'] for r in runs):.1f}s "
          f"cpu={max(r['resources']['cpu_user_s']+r['resources']['cpu_system_s'] for r in runs):.1f}s "
          f"rchar={max(r['resources']['rchar_bytes'] for r in runs)/1e6:.1f}MB "
          f"peak={max(r['resources']['vm_hwm_bytes'] for r in runs)/1e6:.1f}MB")

    print("\n== 6. protocol and amendment hashes ==")
    for name, expected in REPORT_HASHES.items():
        got = sha256(data / name)
        print(f"  {name:28s} {'OK' if got == expected else 'MISMATCH'} {got}")
    print("  cost-model.json", sha256(data / "results" / "cost-model.json"))

    print("\n== 7. round-1 reference choice, F_min sensitivity ==")
    for name in CLASSES:
        values = []
        for run in runs:
            if run["profile"] != "dropped":
                continue
            slot = {"cells": [c for other in runs if other["profile"] == "dropped"
                              for c in other["classes"][name]["cells"]],
                    "reference": run["classes"][name]["reference"],
                    "frame_bytes": run["classes"][name]["frame_bytes"]}
            model = model_for(slot, setup["classes"][name]["total_us"]["median"])
            values.append(crossovers(model)[1]["f_min"] / 1000)
        print(f"  {name}: F_min(rho=1) with round-1/2/3 reference = "
              f"{values[0]:.1f} / {values[1]:.1f} / {values[2]:.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
