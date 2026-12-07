#!/usr/bin/env python3
"""Apply the signed-multiplicity correction without re-measuring timings.

Independent review found that ``Counter.__sub__`` was used where a true signed
multiset difference was required, so residual multiplicities and the gold
ceiling were wrong for 180 of 240 rows.

The reviewed measurements are preserved untouched under
``reviewed-heads/ad7f219/``.  Re-running the corrected generator reproduces
every deterministic column bit-for-bit (the corpus, the edit process, the
phrase selection, the affected domains, the timings' *inputs*), and it
re-measures the clock columns, which on this host differ by a few percent from
run to run.

Substituting those new clock readings would silently replace the reviewed
measurements, so this script does not do that.  It builds the corrected
artifact set from two inputs:

* the reviewed rows, which supply every measured timing column unchanged;
* the corrected re-run, which supplies the corrected deterministic columns
  (``residual_window_multiplicity``, ``cancelled_window_pairs``,
  ``oracle_h_units``).

It fails closed if any other deterministic column disagrees between the two,
which is what licenses taking the deterministic columns from one and the
timings from the other.  The gold ceiling is then rescaled on the *reviewed*
batch-arm timing, using the corrected work units, so it stays on the reviewed
clock rather than on a new one.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import opportunity_audit as audit

RENAMES = {
    "exact_canceled_window_multiplicity": "cancelled_window_pairs",
    "uncanceled_window_multiplicity": "residual_window_multiplicity",
}

TIMING_COLUMNS = {
    "alignment_us",
    "baseline_a_query_us",
    "baseline_c_query_us",
    "candidate_e_query_us",
    "candidate_f_query_us",
    "baseline_a_us",
    "baseline_c_us",
    "candidate_e_us",
    "candidate_f_us",
    "oracle_h_us_est",
}

# Corrected in this commit; everything else deterministic must already agree.
CORRECTED_COLUMNS = set(RENAMES) | {"oracle_h_units"}

# Derived from committed columns alone; no measurement is involved.
DERIVED_COLUMNS = ("no_cancellation_units", "cancellation_specific_units")


def read(path):
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed", type=Path, required=True, help="directory holding the reviewed head's artifacts")
    parser.add_argument("--rerun", type=Path, required=True, help="directory holding the corrected generator's artifacts")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args(argv)

    reviewed_columns, reviewed = read(args.reviewed / "measurements.csv")
    rerun_columns, rerun = read(args.rerun / "measurements.csv")
    if len(reviewed) != len(rerun):
        raise SystemExit(f"row count differs: reviewed {len(reviewed)}, rerun {len(rerun)}")

    key = lambda row: (row["corpus_id"], int(row["step"]))
    rerun_by_key = {key(row): row for row in rerun}
    if len(rerun_by_key) != len(rerun):
        raise SystemExit("rerun has duplicate (family, step) keys")

    deterministic = [
        column
        for column in reviewed_columns
        if column not in TIMING_COLUMNS and column not in CORRECTED_COLUMNS
    ]
    disagreements = []
    for row in reviewed:
        other = rerun_by_key.get(key(row))
        if other is None:
            raise SystemExit(f"rerun is missing {key(row)}")
        for column in deterministic:
            rerun_column = RENAMES.get(column, column)
            if row[column] != other[rerun_column]:
                disagreements.append((key(row), column, row[column], other[rerun_column]))
    if disagreements:
        for item in disagreements[:20]:
            print(f"[correction] deterministic drift {item}", file=sys.stderr)
        raise SystemExit(
            f"{len(disagreements)} deterministic disagreements: the re-run does not "
            "reproduce the reviewed history, so transplanting is not licensed"
        )

    out_columns = [RENAMES.get(column, column) for column in reviewed_columns] + list(DERIVED_COLUMNS)
    corrected = []
    for row in reviewed:
        other = rerun_by_key[key(row)]
        merged = {RENAMES.get(column, column): row[column] for column in reviewed_columns}
        merged["cancelled_window_pairs"] = other["cancelled_window_pairs"]
        merged["residual_window_multiplicity"] = other["residual_window_multiplicity"]
        merged["oracle_h_units"] = other["oracle_h_units"]
        # Keep the gold ceiling on the reviewed clock.  It is a *query-stage*
        # estimate, exactly as the generator defined it: the reviewed batch arm's
        # query-stage cost rescaled by the corrected work units.
        merged["oracle_h_us_est"] = (
            float(row["candidate_f_query_us"])
            * float(other["oracle_h_units"])
            / float(row["candidate_f_units"])
        )
        f_units = float(merged["candidate_f_units"])
        h_units = float(merged["oracle_h_units"])
        queries = int(merged["query_count"])
        merged["no_cancellation_units"] = audit.no_cancellation_units(f_units, queries)
        merged["cancellation_specific_units"] = audit.cancellation_specific_units(f_units, h_units, queries)
        if int(merged["cancelled_window_pairs"]) == 0 and merged["cancellation_specific_units"] != 0:
            raise SystemExit(f"zero cancellation but non-zero cancellation-specific work at {key(row)}")

        residual = int(merged["residual_window_multiplicity"])
        expected = (
            int(merged["affected_old_starts"])
            + int(merged["affected_new_starts"])
            - 2 * int(merged["cancelled_window_pairs"])
        )
        if residual != expected:
            raise SystemExit(f"residual identity violated at {key(row)}: {residual} != {expected}")
        corrected.append(merged)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    with (out / "measurements.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=out_columns)
        writer.writeheader()
        writer.writerows(corrected)

    results = json.loads((args.reviewed / "results.json").read_text())
    typed = [audit.coerce(row) for row in corrected]
    families = sorted({row["corpus_id"] for row in typed}, key=lambda name: audit.FAMILIES.index(name))
    results["families"] = {family: audit.summarise(typed, family) for family in families}
    results["correction"] = {
        "reason": "signed multiset accounting: Counter.__sub__ drops zeros and negatives",
        "reviewed_head": "ad7f219ae531a10d26ef4991cc28ae3d47794a7f",
        "timing_columns": "carried unchanged from the reviewed rows; not re-measured",
        "deterministic_columns": "taken from the corrected re-run after bit-for-bit agreement",
        "regenerated_columns": sorted(RENAMES.get(column, column) for column in CORRECTED_COLUMNS),
        "oracle_h_us_est": (
            "reviewed candidate_f_query_us * corrected oracle_h_units / reviewed candidate_f_units"
        ),
        "derived_columns": list(DERIVED_COLUMNS),
        "no_cancellation_units": "(candidate_f_units + query_count) / 2, the matched no-cancellation reference",
        "cancellation_specific_units": "no_cancellation_units - oracle_h_units; modelled, not measured",
        "rerun_timings_used": False,
        "reviewed_measurements_sha256": hashlib.sha256(
            (args.reviewed / "measurements.csv").read_bytes()
        ).hexdigest(),
        "rerun_measurements_sha256": hashlib.sha256((args.rerun / "measurements.csv").read_bytes()).hexdigest(),
    }
    results["generator_code_sha256"] = results.pop("code_sha256", None)
    results["correction"]["code_sha256"] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    (out / "results.json").write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "rows": len(corrected),
                "deterministic_columns_verified": len(deterministic),
                "families": {
                    family: {
                        "residual_window_multiplicity": results["families"][family]["residual_window_multiplicity"],
                        "cancelled_window_pairs": results["families"][family]["cancelled_window_pairs"],
                        "cancelled_share_of_affected": results["families"][family]["cancelled_share_of_affected"],
                        "headroom_f_pct": results["families"][family]["headroom_f_pct"],
                        "headroom_h_pct": results["families"][family]["headroom_h_pct"],
                        "mean_build_share_of_incumbent": results["families"][family]["mean_build_share_of_incumbent"],
                    }
                    for family in families
                },
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
