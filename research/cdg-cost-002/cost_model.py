"""Cost equation, fitted terms and the crossover, from measured JSON only.

The equation (µs per query, one frame):

    C_full    = o_f + F·(c_r + c_df)
    C_partial = o_p + κ·k + S·c_r + v_S + F_h·c_r + e·(R̄·c_r + v_R + d_R) + q + A/ρ

Terms, all measured or counted, never assumed:

    F      frame bytes                                  measured (stat)
    S      side-car bytes per frame                     measured (manifest entry)
    k      token ids the query names                    counted
    e      blocks the query fetches                     counted (side-car read set)
    R̄      mean region bytes = postings bytes / blocks  counted
    c_r    read cost per byte                           measured (read-only call)
    c_df   full-frame decode cost per byte               measured (decode-only call)
    d_R    region decode cost per byte                  measured (per-region call)
    v_S    side-car digest + header parse, per read      measured (index call)
    v_R    region digest cost, R̄ bytes hashed           measured (per-region call)
    o_f    fixed default-path overhead                  measured (median full arm)
    o_p    fixed partial-path overhead                  fitted intercept
    κ      per-token side-car search cost                fitted slope on k
    β      per-block marginal cost = R̄·c_r + v_R + d_R   fitted slope on e
    q      query intersection work                      measured
    A      per-frame preprocessing (build + durable write)  measured
    ρ      queries served per frame (reuse)             a parameter

C_full does not depend on k or e, so the crossover in blocks is

    e*(ρ, k) = (o_f + F·(c_r + c_df) − o_p − κ·k − S·c_r − v_S − F_h·c_r − q − A/ρ)
               / (R̄·c_r + v_R + d_R)

and in byte selectivity θ = e·R̄/F, θ* = e*·R̄/F.  A partial read can only win
where e* ≥ 1, which is the frame-size bound this report defends.  The report also
prints the *measured* crossing: the θ at which the measured median ratio reaches
1.0, interpolated between the levels of one class.
"""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

HERE = Path(__file__).resolve().parent
REUSE = (1, 10, 100)


def load(results_dir: Path) -> list[dict]:
    out = []
    for path in sorted(results_dir.glob("cost-r*-*.json")):
        out.append(json.loads(path.read_text(encoding="utf-8")))
    return out


def solve(matrix: list[list[float]], vector: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting; None if singular."""
    size = len(vector)
    rows = [list(matrix[index]) + [vector[index]] for index in range(size)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda index: abs(rows[index][column]))
        if abs(rows[pivot][column]) < 1e-9:
            return None
        rows[column], rows[pivot] = rows[pivot], rows[column]
        for index in range(column + 1, size):
            factor = rows[index][column] / rows[column][column]
            for inner in range(column, size + 1):
                rows[index][inner] -= factor * rows[column][inner]
    solution = [0.0] * size
    for row in range(size - 1, -1, -1):
        total = rows[row][size] - sum(rows[row][col] * solution[col] for col in range(row + 1, size))
        solution[row] = total / rows[row][row]
    return solution


def fit_plane(points: list[tuple[float, float, float]]) -> tuple[float, float, float]:
    """Least squares y = a + κ·k + χ·bytes over (k, bytes, y)."""
    if len(points) < 3:
        mean = statistics.fmean(y for _k, _e, y in points) if points else 0.0
        return mean, 0.0, 0.0
    ones = len(points)
    sk = sum(k for k, _e, _y in points)
    se = sum(e for _k, e, _y in points)
    sy = sum(y for _k, _e, y in points)
    skk = sum(k * k for k, _e, _y in points)
    see = sum(e * e for _k, e, _y in points)
    ske = sum(k * e for k, e, _y in points)
    sky = sum(k * y for k, _e, y in points)
    sey = sum(e * y for _k, e, y in points)
    matrix = [
        [ones, sk, se],
        [sk, skk, ske],
        [se, ske, see],
    ]
    solution = solve(matrix, [sy, sky, sey])
    if solution is None:
        mean = sy / ones
        return mean, 0.0, 0.0
    return solution[0], solution[1], solution[2]


def regression(points: list[tuple[float, float, float]], coefficients) -> dict:
    _a, b, c = coefficients
    errors = [y - (coefficients[0] + b * k + c * e) for k, e, y in points]
    mean_y = statistics.fmean(y for _k, _e, y in points)
    total = sum((y - mean_y) ** 2 for _k, _e, y in points)
    residual = sum(error * error for error in errors)
    return {
        "r2": 1.0 - residual / total if total else None,
        "residual_sd": statistics.pstdev(errors) if len(errors) > 1 else None,
        "residual_max_abs": max((abs(error) for error in errors), default=None),
    }


def measured_crossing(rows: list[dict]) -> dict:
    """Where the measured median ratio reaches 1.0, interpolated in θ."""
    ordered = sorted(rows, key=lambda row: row["theta_bytes"])
    for left, right in zip(ordered, ordered[1:]):
        if left["ratio_median"] < 1.0 <= right["ratio_median"]:
            span = right["ratio_median"] - left["ratio_median"]
            fraction = (1.0 - left["ratio_median"]) / span if span else 0.0
            return {
                "theta_crossing": left["theta_bytes"] + fraction * (right["theta_bytes"] - left["theta_bytes"]),
                "between_levels": [left["level"], right["level"]],
                "theta_bounds": [left["theta_bytes"], right["theta_bytes"]],
            }
    if ordered and all(row["ratio_median"] < 1.0 for row in ordered):
        return {"theta_crossing": None, "note": "partial won at every measured level of this class"}
    if ordered and all(row["ratio_median"] >= 1.0 for row in ordered):
        return {"theta_crossing": 0.0, "note": "partial lost at every measured level of this class"}
    return {"theta_crossing": None, "note": "no monotone crossing between adjacent levels"}


def summarise(cells: list[dict]) -> list[dict]:
    """One row per level, pooled over documents and rounds."""
    grouped: dict[str, list[dict]] = {}
    for cell in cells:
        grouped.setdefault(cell["level"], []).append(cell)
    rows = []
    for level, group in grouped.items():
        ratios = [cell["ratio_median"] for cell in group]
        rows.append(
            {
                "level": level,
                "k": statistics.median([cell["k"] for cell in group]),
                "theta_bytes": statistics.median([cell["theta_bytes"] for cell in group]),
                "theta_min": min(cell["theta_bytes"] for cell in group),
                "theta_max": max(cell["theta_bytes"] for cell in group),
                "blocks": statistics.median([cell["blocks_fetched"] for cell in group]),
                "cells": len(group),
                "ratio_median": statistics.median(ratios),
                "ratio_min": min(ratios),
                "ratio_max": max(ratios),
                "t_full_us_median": statistics.median([cell["t_full_us_median"] for cell in group]),
                "t_partial_us_median": statistics.median([cell["t_partial_us_median"] for cell in group]),
                "partial_faster_cells": sum(1 for cell in group if cell["ratio_median"] < 1.0),
                "equivalent_cells": sum(1 for cell in group if cell["equivalent"]),
                "reuse_break_even": (
                    statistics.median([cell["reuse_break_even"] for cell in group if cell["reuse_break_even"]])
                    if any(cell["reuse_break_even"] for cell in group)
                    else None
                ),
            }
        )
    return sorted(rows, key=lambda row: row["theta_bytes"])


def analyse(runs: list[dict], setup: dict | None = None) -> dict:
    grouped: dict[str, dict] = {}
    for run in runs:
        for name, item in run["classes"].items():
            key = f"{name}/{run['profile']}"
            slot = grouped.setdefault(
                key,
                {
                    "class": name,
                    "profile": run["profile"],
                    "cells": [],
                    "setup": item.get("setup", {}),
                    "frame_bytes": item["frame_bytes"],
                    "n_blocks": item["n_blocks"],
                    "n_distinct": item["n_distinct"],
                    "sidecar_bytes": item["sidecar_bytes"],
                    "reference": item.get("reference", {}),
                    "rounds": set(),
                },
            )
            slot["cells"].extend(item["cells"])
            slot["rounds"].add(run["round"])
    report = {"per_class": {}, "runs": [run["file"] for run in runs], "source_files": []}
    for key, slot in sorted(grouped.items()):
        cells = slot["cells"]
        frame_bytes = slot["frame_bytes"]
        reference = slot["reference"]
        c_r = reference["t_full_read_us"] / frame_bytes
        c_df = reference["t_full_decode_us"] / frame_bytes
        d_R = reference["t_region_decode_us_mean"] / reference["region_bytes_mean"]
        region_bytes = reference["region_bytes_mean"]
        sidecar_bytes = slot["sidecar_bytes"]
        v_S = reference["t_index_us"]
        setup_entry = (setup or {}).get("classes", {}).get(slot["class"], {})
        a_total = (setup_entry.get("total_us") or {}).get("median")
        setup_source = "setup.json median of 15 samples"
        if not a_total:
            a_total = (slot.get("setup") or {}).get("total_mean_us", 0.0)
            setup_source = "measured-run mean of 3 frames"
        a_build = (setup_entry.get("build_us") or {}).get("median")
        a_write = (setup_entry.get("write_us") or {}).get("median")
        o_f = statistics.median([cell["t_full_us_median"] for cell in cells])
        points = [
            (
                float(cell["k"]),
                float(cell["decomposition"]["b_frame_ranges"]),
                cell["t_partial_us_median"],
            )
            for cell in cells
        ]
        coefficients = fit_plane(points)
        o_p, kappa, chi = coefficients
        for cell in cells:
            saving = cell["t_full_us_median"] - cell["t_partial_us_median"]
            cell["reuse_break_even"] = (a_total / saving) if saving > 0 else None
        rows = summarise(cells)
        crossing = measured_crossing(rows)
        crossovers = {}
        for reuse in REUSE:
            gain = o_f - o_p - sidecar_bytes * c_r - v_S - a_total / reuse
            entry = {"gain_us": gain}
            for query_tokens in (1, 4, 16):
                budget = gain - kappa * query_tokens
                entry[f"bytes_star_k{query_tokens}"] = budget / chi if chi > 0 else None
                entry[f"theta_star_k{query_tokens}"] = (
                    budget / chi / frame_bytes if chi > 0 else None
                )
            entry["min_frame_bytes_k1"] = (
                (o_p + kappa + sidecar_bytes * c_r + v_S + a_total / reuse + chi)
                / (c_r + c_df)
                if (c_r + c_df) > 0
                else None
            )
            crossovers[f"reuse_{reuse}"] = entry
        report["per_class"][key] = {
            "class": slot["class"],
            "profile": slot["profile"],
            "rounds": sorted(slot["rounds"]),
            "cells": len(cells),
            "equivalent_cells": sum(1 for cell in cells if cell["equivalent"]),
            "frame_bytes": frame_bytes,
            "n_blocks": slot["n_blocks"],
            "n_distinct": slot["n_distinct"],
            "sidecar_bytes": sidecar_bytes,
            "sidecar_share": sidecar_bytes / frame_bytes,
            "c_r_us_per_byte": c_r,
            "c_df_us_per_byte": c_df,
            "d_R_us_per_byte": d_R,
            "region_bytes_mean": region_bytes,
            "v_S_us": v_S,
            "o_f_us": o_f,
            "o_p_us": o_p,
            "kappa_us_per_token": kappa,
            "chi_us_per_byte": chi,
            "chi_predicted_us_per_byte": (
                d_R + reference["t_region_digest_us_mean"] / region_bytes + c_r
            ),
            "fit": regression(points, coefficients),
            "setup_total_us": a_total,
            "setup_build_us": a_build,
            "setup_write_us": a_write,
            "setup_source": setup_source,
            "per_frame_setup_over_one_query": a_total / o_f if o_f else None,
            "rows": rows,
            "measured_crossing": crossing,
            "crossovers": crossovers,
            # Measured composition of one body, not a fitted one: the mean region
            # decode and digest are timed per region, the read term uses the
            # measured read rate, and the rest of the timed body is the remainder.
            "composition_measured": {
                "t_body_us": reference["t_body_us"],
                "t_index_us": reference["t_index_us"],
                "t_query_us": reference["t_query_us"],
                "t_full_read_us": reference["t_full_read_us"],
                "t_full_decode_us": reference["t_full_decode_us"],
                "region_decode_mean_us": reference["t_region_decode_us_mean"],
                "region_digest_mean_us": reference["t_region_digest_us_mean"],
                "region_bytes_mean": region_bytes,
                "digest_over_decode": (
                    reference["t_region_digest_us_mean"] / reference["t_region_decode_us_mean"]
                    if reference["t_region_decode_us_mean"]
                    else None
                ),
                "read_over_decode_for_one_region": (
                    region_bytes * c_r / reference["t_region_decode_us_mean"]
                    if reference["t_region_decode_us_mean"]
                    else None
                ),
                "full_decode_per_byte": c_df,
                "full_read_per_byte": c_r,
                "decode_over_read": c_df / c_r if c_r else None,
            },
        }
    return report


def main() -> int:
    runs = load(HERE / "results")
    setup_path = HERE / "results" / "setup.json"
    setup = json.loads(setup_path.read_text(encoding="utf-8")) if setup_path.exists() else None
    report = analyse(runs, setup)
    report["setup_source"] = "results/setup.json" if setup else "measured-run means"
    report["source_files"] = [run["file"] for run in runs]
    target = HERE / "results" / "cost-model.json"
    target.write_text(json.dumps(report, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    for key, item in report["per_class"].items():
        cross = item["crossovers"]
        theta = cross["reuse_1"]["theta_star_k1"]
        print(
            f"{key:14s} F={item['frame_bytes']:>8.0f} o_p={item['o_p_us']:8.1f} "
            f"kappa={item['kappa_us_per_token']:6.2f} chi={item['chi_us_per_byte']:.4f} "
            f"o_f={item['o_f_us']:8.1f} A={item['setup_total_us']/1000:7.2f}ms "
            f"theta*_r1={None if theta is None else round(theta, 3)} "
            f"theta*_r100={None if cross['reuse_100']['theta_star_k1'] is None else round(cross['reuse_100']['theta_star_k1'], 3)} "
            f"theta_cross={item['measured_crossing'].get('theta_crossing')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
