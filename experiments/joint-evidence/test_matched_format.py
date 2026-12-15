#!/usr/bin/env python3
"""Regression tests for the matched-format ablation (review C1).

The scientific point of the ablation is that arm B charges *every* layout by its
actual ``CDGLK1`` serialised length, including whole-source, fixed-size and CDC
modes.  If any layout kept its store-formula size, arm B would silently revert to
heterogeneous accounting and the comparison would be meaningless.  These tests
pin that property, the regime construction, and the common-absolute-cap mode.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for extra in (ROOT, HERE, HERE.parent / "round-33", HERE.parent / "round-34"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

try:  # pragma: no cover - dependency gate
    import zstandard  # noqa: F401
except ImportError:  # pragma: no cover
    raise unittest.SkipTest("the joint-evidence oracle requires 'zstandard'")

import benchmark  # noqa: E402
import candidate_layouts as cl  # noqa: E402
import matched_format as mf  # noqa: E402
import oracle  # noqa: E402


def small_instance(family: str = "clustered", seed: int = 0):
    return benchmark.build_instance(
        seed, family, n_docs=3, paragraphs_per_doc=3, n_queries=3, n_facets=6
    )


class MatchedAccountingTests(unittest.TestCase):
    def weights(self):
        return oracle.Weights.from_protocol(oracle.load_protocol())

    def test_arm_b_charges_every_layout_its_serialised_length(self):
        instance = small_instance()
        spaces = mf.regime_layouts(instance)
        serialized = {
            name: layout.storage_serialized_bytes
            for name, layout in cl.enumerate_layouts(instance).items()
        }
        self.assertEqual(set(spaces["B"]), set(serialized))
        for name, layout in spaces["B"].items():
            self.assertEqual(layout.storage_bytes, serialized[name], name)
            self.assertGreater(layout.storage_bytes, 0)

    def test_store_expressible_modes_are_also_recharged_in_arm_b(self):
        """Whole/fixed/CDC must not keep their store-formula size in arm B."""
        instance = small_instance("uniform")
        layouts = cl.enumerate_layouts(instance)
        spaces = mf.regime_layouts(instance)
        for name in ("independent_zstd", "fixed_4096", "cdc_1024"):
            self.assertTrue(layouts[name].store_expressible)
            self.assertEqual(
                spaces["B"][name].storage_bytes,
                layouts[name].storage_serialized_bytes,
                f"{name} kept heterogeneous accounting in arm B",
            )

    def test_arm_a_is_the_reported_heterogeneous_accounting(self):
        # Paper scale, where per-segment record overhead actually diverges.
        instance = benchmark.build_instance(0, "redundant")
        layouts = cl.enumerate_layouts(instance)
        spaces = mf.regime_layouts(instance)
        for name, layout in layouts.items():
            self.assertEqual(spaces["A"][name].storage_bytes, layout.storage_bytes)
        grouped = [n for n, l in layouts.items() if not l.store_expressible]
        self.assertTrue(grouped)
        differences = [
            spaces["A"][name].storage_store_bytes - spaces["A"][name].storage_serialized_bytes
            for name in grouped
        ]
        self.assertTrue(
            any(difference != 0 for difference in differences),
            "the two representations must actually differ for this test to mean anything",
        )

    def test_arm_c_is_restricted_to_store_expressible_layouts(self):
        instance = small_instance("mixed")
        layouts = cl.enumerate_layouts(instance)
        spaces = mf.regime_layouts(instance)
        self.assertEqual(
            set(spaces["C"]), {name for name, layout in layouts.items() if layout.store_expressible}
        )
        for name, layout in spaces["C"].items():
            self.assertEqual(layout.storage_bytes, layout.storage_store_bytes, name)
            self.assertNotIn("coaccess", name)


class MatchedEvaluationTests(unittest.TestCase):
    def weights(self):
        return oracle.Weights.from_protocol(oracle.load_protocol())

    def test_rows_carry_every_required_comparison(self):
        instance = small_instance("mixed")
        rows = mf.evaluate_instance_rows(instance, self.weights(), "synthetic")
        required = {
            "blind_layout",
            "conventional_layout",
            "joint_layout",
            "J_blind",
            "J_conventional",
            "J_joint",
            "H",
            "incremental_coaccess",
            "storage_min",
            "cap",
            "storage_term",
            "acquisition_term",
            "update_term",
        }
        for row in rows:
            self.assertTrue(required <= set(row), required - set(row))
            self.assertLessEqual(row["J_joint"], row["J_conventional"] + 1e-6)
            self.assertLessEqual(row["J_conventional"], row["J_blind"] + 1e-6)
            self.assertGreaterEqual(row["H"], -1e-12)
            self.assertGreaterEqual(row["incremental_coaccess"], -1e-12)

    def test_all_arms_and_cap_modes_are_produced(self):
        instance = small_instance("redundant")
        rows = mf.evaluate_instance_rows(instance, self.weights(), "synthetic")
        arms = {(row["arm"], row["cap_mode"]) for row in rows}
        self.assertEqual(
            arms,
            {
                ("A", "relative"),
                ("B", "relative"),
                ("C", "relative"),
                ("A", "common_absolute"),
                ("B", "common_absolute"),
            },
        )
        self.assertEqual(len(rows), 5 * len(mf.BUDGETS))

    def test_common_absolute_mode_uses_the_same_byte_cap_for_a_and_b(self):
        instance = small_instance("uniform", seed=1)
        rows = mf.evaluate_instance_rows(instance, self.weights(), "synthetic")
        for factor in mf.BUDGETS:
            caps = {
                row["cap"]
                for row in rows
                if row["cap_mode"] == "common_absolute"
                and abs(float(row["budget_factor"]) - factor) < 1e-9
            }
            self.assertEqual(len(caps), 1, "A and B must share one absolute cap")

    def test_relative_mode_uses_each_regimes_own_storage_minimum(self):
        instance = small_instance("paper_like", seed=2)
        rows = mf.evaluate_instance_rows(instance, self.weights(), "synthetic")
        for factor in mf.BUDGETS:
            for arm in ("A", "B"):
                subset = [
                    row
                    for row in rows
                    if row["arm"] == arm
                    and row["cap_mode"] == "relative"
                    and abs(float(row["budget_factor"]) - factor) < 1e-9
                ]
                self.assertEqual(len(subset), 1)
                row = subset[0]
                self.assertAlmostEqual(
                    float(row["cap"]), factor * float(row["storage_min"]), places=3
                )


if __name__ == "__main__":
    unittest.main()
