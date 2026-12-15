#!/usr/bin/env python3
"""Per-correction attribution for the PR #149 review fixes (B1-B4).

The corrected run changes the headline numbers.  This script isolates how much of
that change each repair is responsible for, by re-running the *same* seeded
subsample under a deliberately reverted behaviour and comparing to the corrected
result.  It is a diagnostic, not part of the experiment: nothing here feeds the
reported numbers, and nothing here tunes the gate.

Ablations
---------
``B1`` asymmetric co-access lookup: revert ``pair_count`` to a non-canonical
       ``counts.get((left, right), 0)``, which is exactly the pre-correction bug.
``B2`` shared-content concatenation: build the shared_para layout with
       ``dedupe_content=False`` and compare storage to the deduplicated layout.
``B3`` oracle-informed layouts in the blind space: let the blind rule and the
       reference storage minimum choose from all layouts again.
``B4`` store-formula storage for hypothetical layouts: charge grouped/shared
       layouts the store formula instead of their serialised bytes.

Usage::

    python3 experiments/joint-evidence/attribution.py --seeds 20
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for extra in (ROOT, HERE, HERE.parent / "round-33", HERE.parent / "round-34"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import benchmark  # noqa: E402
import candidate_layouts as cl  # noqa: E402
import oracle  # noqa: E402

PRIMARY_BUDGET = oracle.PRIMARY_BUDGET_FACTOR


def subset(seeds: int):
    return [
        (family, benchmark.build_instance(seed, family))
        for family in benchmark.FAMILIES
        for seed in range(seeds)
    ]


def headroom_rows(instances, protocol, weights) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {family: [] for family in benchmark.FAMILIES}
    for family, instance in instances:
        row = oracle.evaluate_instance(
            instance, protocol, weights, budget_factors=(PRIMARY_BUDGET,)
        )[0]
        out[family].append(row["headroom"])
    return out


def summarize(per_family: dict[str, list[float]]) -> dict:
    all_values = [value for values in per_family.values() for value in values]
    return {
        "overall_mean_headroom": round(statistics.mean(all_values), 8),
        "families": {
            family: round(statistics.mean(values), 8)
            for family, values in per_family.items()
        },
    }


def ablate_b1(instances, protocol, weights) -> dict:
    """Revert to the asymmetric lookup and re-evaluate."""
    original = cl.pair_count

    def asymmetric(counts, left, right):
        return counts.get((left, right), 0)

    cl.pair_count = asymmetric
    try:
        ablated = headroom_rows(instances, protocol, weights)
    finally:
        cl.pair_count = original
    corrected = headroom_rows(instances, protocol, weights)
    return {"asymmetric_lookup": summarize(ablated), "corrected": summarize(corrected)}


def ablate_b2(instances) -> dict:
    """Shared_para storage with duplicate content concatenated instead of shared."""
    saved_bytes = 0
    instances_with_savings = 0
    for _family, instance in instances:
        layouts = cl.enumerate_layouts(instance)
        corrected = layouts["shared_para"].storage_bytes
        # Rebuild the same grouping with concatenation (pre-correction behaviour).
        plan = []
        for document in instance.documents:
            rows = []
            for start, end, candidate_id in cl._tiling(instance, document.document_id):
                key = cl.sha256_hex(document.text[start:end])
                rows.append((start, end, f"shared_para:{key}"))
            plan.append(rows)
        compressor = __import__("zstandard").ZstdCompressor(level=cl.ZSTD_LEVEL, write_checksum=True)
        concatenated = cl._assemble(
            instance,
            name="shared_para_concatenated",
            family="shared_content_addressed_dependency",
            mode="shared",
            detail={},
            pieces=plan,
            compressor=compressor,
            compress_cache={},
            store_expressible=False,
            dedupe_content=False,
        ).storage_bytes
        delta = concatenated - corrected
        saved_bytes += delta
        instances_with_savings += int(delta > 0)
    return {
        "instances": len(instances),
        "instances_with_savings": instances_with_savings,
        "total_bytes_saved_by_deduplication": saved_bytes,
        "mean_bytes_saved_per_instance": round(saved_bytes / max(1, len(instances)), 1),
    }


def ablate_b3(instances, protocol, weights) -> dict:
    """Let the blind rule and the reference storage minimum see every layout."""
    original = oracle.conventional_layouts
    try:
        oracle.conventional_layouts = lambda layouts: dict(layouts)
        ablated = headroom_rows(instances, protocol, weights)
    finally:
        oracle.conventional_layouts = original
    corrected = headroom_rows(instances, protocol, weights)
    return {"oracle_informed_blind_space": summarize(ablated), "corrected": summarize(corrected)}


def ablate_b4(instances, protocol, weights) -> dict:
    """Charge hypothetical layouts the store formula instead of serialised bytes."""
    ablated: dict[str, list[float]] = {family: [] for family in benchmark.FAMILIES}
    corrected: dict[str, list[float]] = {family: [] for family in benchmark.FAMILIES}
    for family, instance in instances:
        layouts = cl.enumerate_layouts(instance)
        store_basis = {
            name: (
                layout
                if layout.store_expressible
                else __import__("dataclasses").replace(
                    layout, storage_bytes=layout.storage_store_bytes
                )
            )
            for name, layout in layouts.items()
        }
        ablated[family].append(
            oracle.evaluate_instance(
                instance, protocol, weights, budget_factors=(PRIMARY_BUDGET,), layouts=store_basis
            )[0]["headroom"]
        )
        corrected[family].append(
            oracle.evaluate_instance(
                instance, protocol, weights, budget_factors=(PRIMARY_BUDGET,), layouts=layouts
            )[0]["headroom"]
        )
    return {"store_formula_for_hypothetical": summarize(ablated), "corrected": summarize(corrected)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--out", type=Path, default=HERE / "attribution.json")
    args = parser.parse_args()

    protocol = oracle.load_protocol()
    weights = oracle.Weights.from_protocol(protocol)
    instances = subset(args.seeds)

    report = {
        "seeds_per_family": args.seeds,
        "instances": len(instances),
        "primary_budget_factor": PRIMARY_BUDGET,
        "scope": (
            "diagnostic attribution on a seeded subsample; not the reported experiment, "
            "and no reported number is derived from it"
        ),
        "B1_asymmetric_coaccess_lookup": ablate_b1(instances, protocol, weights),
        "B2_shared_content_concatenation": ablate_b2(instances),
        "B3_blind_arm_layout_space": ablate_b3(instances, protocol, weights),
        "B4_hypothetical_layout_storage": ablate_b4(instances, protocol, weights),
    }
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
