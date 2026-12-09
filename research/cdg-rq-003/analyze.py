"""Regenerate results.json from measurements.csv, with breakdowns.

The gate arithmetic lives in ``benchmark.evaluate``; this script reuses it and
adds per-L and per-density breakdowns plus the second-strongest control (E2).
It reads only the recorded CSV, so the numbers in the documents can be
regenerated without rerunning the experiment.

Warning: running this overwrites ``results.json``, which is the frozen run's
recorded output.  The frozen file is preserved in git history and its derived
``W(128)`` figures are superseded by ``corrected-analysis.json`` (see
``CORRECTIONS.md``).  Use ``corrected_analysis.py`` for the corrected numbers;
it writes a separate artifact and never touches ``results.json``.
"""

from __future__ import annotations

import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import benchmark  # noqa: E402

CONTROLS = ("C", "D", "E", "E2")


def load_rows(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            for key in ("build_s", "query_median_s", "w128_s", "alignment_s", "cancellation_rate"):
                row[key] = float(row[key])
            if row["density"] != "":
                row["density"] = float(row["density"])
            if row["seed"] != "":
                row["seed"] = int(row["seed"])
            for key in (
                "L",
                "n_old",
                "n_new",
                "regions",
                "mismatches",
                "materialized_tokens",
                "stored_tokens",
                "serialized_bytes",
                "affected_starts",
                "processed",
                "nodes",
                "peak_build_mem_bytes",
            ):
                row[key] = int(row[key])
            rows.append(row)
    return rows


def slice_table(rows, field, value):
    subset = [row for row in rows if row["family"] == "synth" and row[field] == value]
    table = benchmark.pooled(subset)
    order = [arm for arm in benchmark.CONTROL_CANDIDATES + ("F", "A", "B")]
    control = min(CONTROLS, key=lambda arm: table[arm]["w128_s"])
    return {
        "instances": table["F"]["instances"],
        "strongest_control": control,
        "arms": {arm: table[arm] for arm in order},
        "f_vs_control": {
            "bytes_reduction": 1 - table["F"]["serialized_bytes"] / table[control]["serialized_bytes"],
            "token_reduction": 1
            - table["F"]["materialized_tokens"] / table[control]["materialized_tokens"],
            "w128_speedup_pooled": table[control]["w128_s"] / table["F"]["w128_s"],
            "bytes_reduction_vs_E2": 1
            - table["F"]["serialized_bytes"] / table["E2"]["serialized_bytes"],
            "w128_speedup_vs_E2": table["E2"]["w128_s"] / table["F"]["w128_s"],
        },
    }


def main() -> int:
    rows = load_rows(os.path.join(HERE, "measurements.csv"))
    analysis = benchmark.evaluate(rows)
    analysis["rows"] = len(rows)
    analysis["breakdown_by_L"] = {
        str(L): slice_table(rows, "L", L) for L in benchmark.L_VALUES
    }
    analysis["breakdown_by_density"] = {
        str(density): slice_table(rows, "density", density) for density in benchmark.DENSITIES
    }
    analysis["breakdown_by_edit_type"] = {
        edit_type: slice_table(rows, "edit_type", edit_type)
        for edit_type in benchmark.EDIT_TYPES
    }
    analysis["edit_type_note"] = (
        "edit_type and density are empty strings for the committed-text families, "
        "so the breakdowns cover the synthetic family only"
    )
    analysis["git_family_status"] = (
        "unavailable: every preregistered path has exactly one commit in this checkout, "
        "so the frozen revision rule yields no consecutive pairs; no path was changed "
        "after the fact"
    )
    with open(os.path.join(HERE, "results.json"), "w", encoding="utf-8") as handle:
        json.dump(analysis, handle, indent=2, sort_keys=True)
    print(json.dumps(analysis["f_vs_control"], indent=2, sort_keys=True))
    for L, table in analysis["breakdown_by_L"].items():
        print(L, table["strongest_control"], json.dumps(table["f_vs_control"], sort_keys=True))
    for density, table in analysis["breakdown_by_density"].items():
        print(density, table["strongest_control"], json.dumps(table["f_vs_control"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
