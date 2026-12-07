#!/usr/bin/env python3
"""Regression tests for the Phase 0.1 joint-optimization oracle.

These pin the properties the research claim depends on:

* every admissible layout reconstructs exact source bytes and, for the modes the
  shipped store format can express, matches ``FrameSourceStore`` byte-for-byte
  including per-span read accounting;
* exhaustive search and the integer program agree on every small problem;
* the joint optimum never exceeds the acquisition-blind arm it is compared with,
  so the reported headroom cannot be manufactured by definition;
* deployable policies have no gold channel and are invariant to gold labels.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import statistics
import sys
import tempfile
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
    raise unittest.SkipTest(
        "the joint-evidence oracle requires the optional 'zstandard' dependency"
    )

import benchmark  # noqa: E402
import candidate_layouts as cl  # noqa: E402
import oracle  # noqa: E402
import selection_lab  # noqa: E402

REQUIRED_FAMILIES = {
    "independent_zstd",
    "fixed_size",
    "content_defined",
    "adjacent_paragraph_group",
    "evidence_coaccess_group",
    "shared_content_addressed_dependency",
}


def small_instance(family: str = "clustered", seed: int = 0):
    return benchmark.build_instance(
        seed, family, n_docs=3, paragraphs_per_doc=3, n_queries=3, n_facets=6
    )


class LayoutTests(unittest.TestCase):
    def test_all_six_layout_families_are_enumerated(self):
        layouts = cl.enumerate_layouts(small_instance())
        families = {layout.family for layout in layouts.values()}
        self.assertEqual(families, REQUIRED_FAMILIES)
        self.assertEqual(len(layouts), 15)

    def test_every_layout_reconstructs_exact_source_bytes(self):
        for family in benchmark.FAMILIES:
            instance = small_instance(family)
            for layout in cl.enumerate_layouts(instance).values():
                outcome = cl.verify_reconstruction(layout, instance)
                self.assertEqual(outcome["candidates_verified"], len(instance.candidates))

    def test_modelled_storage_and_reads_match_frame_source_store(self):
        instance = small_instance()
        layouts = cl.enumerate_layouts(instance)
        with tempfile.TemporaryDirectory() as temporary:
            for name in ("independent_zstd", "fixed_4096", "cdc_1024"):
                layout = layouts[name]
                outcome = cl.verify_with_store(
                    layout, instance, Path(temporary) / name
                )
                self.assertEqual(
                    outcome["modelled_bytes"],
                    outcome["store_bytes"],
                    f"{name} storage accounting diverged from the real store",
                )
                self.assertGreater(outcome["candidates_verified"], 0)

    def test_shared_layout_reuses_one_frame_across_documents(self):
        instance = benchmark.build_instance(
            3, "redundant", n_docs=3, paragraphs_per_doc=3, n_queries=3, n_facets=6
        )
        layout = cl.enumerate_layouts(instance)["shared_para"]
        frame_users: dict[int, set[str]] = {}
        for candidate in instance.candidates:
            for frame in layout.candidate_frames[candidate.candidate_id]:
                frame_users.setdefault(frame, set()).add(candidate.document_id)
        self.assertTrue(
            any(len(users) > 1 for users in frame_users.values()),
            "duplicated paragraph text should share one physical frame",
        )

    def test_storage_minimum_is_not_larger_than_any_layout(self):
        instance = small_instance("redundant")
        layouts = cl.enumerate_layouts(instance)
        smallest = min(layout.storage_bytes for layout in layouts.values())
        for layout in layouts.values():
            self.assertGreaterEqual(layout.storage_bytes, smallest)


class SolverTests(unittest.TestCase):
    def test_exhaustive_and_ilp_agree_on_every_small_problem(self):
        weights = oracle.Weights.from_protocol(oracle.load_protocol())
        checked = 0
        for family in ("uniform", "redundant"):
            instance = small_instance(family, seed=1)
            for layout in cl.enumerate_layouts(instance).values():
                for query in instance.queries:
                    problem, _ids = oracle.selection_problem(
                        instance, layout, query.required, weights
                    )
                    if not oracle._problem_is_feasible(problem):
                        continue
                    exhaustive = oracle.solve_exhaustive(problem)
                    integer = oracle.solve_ilp(problem)
                    self.assertIsNotNone(exhaustive)
                    self.assertIsNotNone(integer)
                    self.assertAlmostEqual(
                        selection_lab.cost(problem, exhaustive),
                        selection_lab.cost(problem, integer),
                        places=6,
                    )
                    self.assertLessEqual(
                        selection_lab.cost(problem, integer),
                        selection_lab.cost(problem, exhaustive) + 1e-9,
                    )
                    checked += 1
        self.assertGreater(checked, 50)

    def test_infeasible_problem_returns_none_from_both_solvers(self):
        instance = small_instance()
        problem = selection_lab.Problem(
            required=frozenset({999}),
            candidates=(
                selection_lab.Candidate(frozenset({0}), frozenset({0}), 1),
            ),
            frame_cost=(1.0,),
            token_weight=0.25,
        )
        self.assertIsNone(oracle.solve_ilp(problem))
        self.assertIsNone(oracle.solve_exhaustive(problem))
        self.assertFalse(oracle._problem_is_feasible(problem))
        self.assertGreater(len(instance.candidates), 0)

    def test_dropping_zero_gain_candidates_preserves_the_optimum(self):
        weights = oracle.Weights.from_protocol(oracle.load_protocol())
        instance = small_instance("mixed", seed=2)
        layout = cl.enumerate_layouts(instance)["independent_zstd"]
        for query in instance.queries:
            restricted, _ = oracle.selection_problem(
                instance, layout, query.required, weights, restrict_to_relevant=True
            )
            full, _ = oracle.selection_problem(
                instance, layout, query.required, weights, restrict_to_relevant=False
            )
            chosen_restricted = oracle.solve_ilp(restricted)
            chosen_full = oracle.solve_ilp(full)
            self.assertAlmostEqual(
                selection_lab.cost(restricted, chosen_restricted),
                selection_lab.cost(full, chosen_full),
                places=6,
            )


class ObjectiveTests(unittest.TestCase):
    def test_joint_optimum_never_exceeds_the_independent_arm(self):
        protocol = oracle.load_protocol()
        weights = oracle.Weights.from_protocol(protocol)
        checked = 0
        for family in ("uniform", "clustered", "redundant"):
            for seed in (0, 1):
                instance = benchmark.build_instance(
                    seed, family, n_docs=4, paragraphs_per_doc=3, n_queries=3, n_facets=8
                )
                rows = oracle.evaluate_instance(
                    instance,
                    protocol,
                    weights,
                    budget_factors=(1.0, 1.25, 2.0),
                )
                for row in rows:
                    self.assertLessEqual(row["J_joint"], row["J_independent"] + 1e-6)
                    self.assertGreaterEqual(row["headroom"], -1e-12)
                    self.assertGreaterEqual(row["headroom_conventional"], -1e-12)
                    self.assertGreaterEqual(row["layouts_feasible"], 1)
                    checked += 1
        self.assertGreaterEqual(checked, 18)

    def test_headroom_is_recomputed_from_the_two_objectives(self):
        protocol = oracle.load_protocol()
        instance = small_instance("clustered", seed=4)
        row = oracle.evaluate_instance(
            instance, protocol, budget_factors=(1.25,)
        )[0]
        expected = (row["J_independent"] - row["J_joint"]) / row["J_independent"]
        self.assertAlmostEqual(row["headroom"], expected, places=6)

    def test_tight_budget_confines_both_arms_to_minimal_storage(self):
        protocol = oracle.load_protocol()
        instance = small_instance("redundant", seed=5)
        rows = oracle.evaluate_instance(instance, protocol, budget_factors=(1.0,))
        layouts = cl.enumerate_layouts(instance)
        minimal = rows[0]["storage_min_bytes"]
        expected = sum(1 for layout in layouts.values() if layout.storage_bytes == minimal)
        self.assertEqual(rows[0]["layouts_feasible"], expected)

    def test_baseline_arms_report_witness_completeness(self):
        protocol = oracle.load_protocol()
        instance = small_instance("mixed", seed=6)
        row = oracle.evaluate_instance(instance, protocol, budget_factors=(1.25,))[0]
        for arm in (
            "r33_exact",
            "r33_greedy",
            "r34_repair",
            "r34_observed",
            "strong_sequential",
        ):
            self.assertIn(f"witness_complete_{arm}", row)
            self.assertGreaterEqual(row[f"witness_complete_{arm}"], 0)
            self.assertLessEqual(row[f"witness_complete_{arm}"], row["witness_total"])
        self.assertEqual(row["witness_complete_r33_exact"], row["witness_total"])


class GoldSeparationTests(unittest.TestCase):
    def test_deployable_observation_has_no_gold_channel(self):
        fields = {field.name for field in dataclasses.fields(cl.DeployableObservation)}
        self.assertEqual(
            fields, {"query_id", "predicted_required", "candidates", "frame_read_costs"}
        )
        self.assertNotIn("required", fields)
        candidate_fields = {field.name for field in dataclasses.fields(cl.DeployableCandidate)}
        self.assertNotIn("facets", candidate_fields)
        self.assertIn("predicted_facets", candidate_fields)

    def test_deployable_policies_are_typed_to_the_observable_view(self):
        for function in (
            oracle.deployable_greedy,
            oracle.deployable_repair,
            oracle.deployable_observation_problem,
        ):
            signature = inspect.signature(function)
            self.assertIn("observation", signature.parameters)
            annotation = str(signature.parameters["observation"].annotation)
            self.assertIn("DeployableObservation", annotation)
            for name in signature.parameters:
                self.assertNotIn("gold", name.lower())
                self.assertNotIn("true", name.lower())

    def test_deployable_selection_is_invariant_to_gold_labels(self):
        weights = oracle.Weights.from_protocol(oracle.load_protocol())
        instance = small_instance("mixed", seed=7)
        layout = cl.enumerate_layouts(instance)["independent_zstd"]
        query = instance.queries[0]
        covers, predicted_required = cl.noisy_prediction(instance, query, seed=11, label_noise=0.15)
        observation = cl.deployable_observation(
            instance, layout, query, covers, predicted_required
        )
        # Same observable view, different gold annotations on the instance.
        relabelled = dataclasses.replace(
            instance,
            candidates=tuple(
                dataclasses.replace(candidate, facets=frozenset({(candidate.end % 7)}))
                for candidate in instance.candidates
            ),
        )
        mirrored = cl.deployable_observation(
            relabelled, layout, query, covers, predicted_required
        )
        self.assertEqual(
            oracle.deployable_greedy(observation, weights),
            oracle.deployable_greedy(mirrored, weights),
        )
        self.assertEqual(
            oracle.deployable_repair(observation, weights),
            oracle.deployable_repair(mirrored, weights),
        )

    def test_protocol_declares_the_separation_and_the_gate(self):
        protocol = oracle.load_protocol()
        self.assertIn("gold_separation", protocol)
        self.assertIn("deployable_side", protocol["gold_separation"])
        self.assertEqual(float(protocol["gold_separation"]["label_noise"]), 0.15)
        self.assertIn("less than 10% headroom", protocol["falsification_gate"]["rule"])
        self.assertEqual(protocol["budget"]["primary_operating_point"], 2.0)


class DeliverableTests(unittest.TestCase):
    def test_csv_and_plot_are_produced_with_the_declared_schema(self):
        protocol = oracle.load_protocol()
        rows = oracle.evaluate_instance(
            small_instance("uniform", seed=8), protocol, budget_factors=(1.0, 1.25)
        )
        self.assertEqual(len(rows), 2)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "oracle_headroom.csv"
            benchmark.write_rows(rows, path)
            stored = benchmark.read_rows(path)
            self.assertEqual(len(stored), 2)
            self.assertEqual(list(stored[0]), benchmark.CSV_FIELDS)
            svg = Path(temporary) / "headroom.svg"
            outcome = benchmark.write_svg(stored, svg)
            self.assertTrue(svg.read_text().startswith("<svg"))
            self.assertEqual(outcome["panels"], ["rho", "redundancy", "budget"])
            summary = benchmark.summarize(stored)
            self.assertIn("uniform", summary["families"])
            self.assertIn("budget_curve", summary)

    def test_summary_reports_the_primary_budget_only(self):
        protocol = oracle.load_protocol()
        rows = oracle.evaluate_instance(
            small_instance("clustered", seed=9), protocol, budget_factors=(1.0, 1.25, 2.0)
        )
        summary = benchmark.summarize(rows)
        self.assertEqual(summary["families"]["clustered"]["n_instances"], 1)
        self.assertEqual(len(summary["budget_curve"]), 3)
        self.assertAlmostEqual(
            summary["families"]["clustered"]["mean_headroom"],
            round(
                next(
                    r
                    for r in rows
                    if r["budget_factor"] == oracle.PRIMARY_BUDGET_FACTOR
                )["headroom"],
                6,
            ),
            places=6,
        )

    def test_synthetic_families_are_seeded_and_distinct(self):
        first = benchmark.build_instance(0, "clustered")
        second = benchmark.build_instance(0, "clustered")
        self.assertEqual(
            [c.candidate_id for c in first.candidates],
            [c.candidate_id for c in second.candidates],
        )
        self.assertEqual(
            [d.text for d in first.documents], [d.text for d in second.documents]
        )
        other = benchmark.build_instance(0, "uniform")
        self.assertNotEqual(first.documents[0].text, other.documents[0].text)
        self.assertEqual(first.parameters["sweep"], "main")

    def test_five_family_workloads_cover_all_facets(self):
        for family in benchmark.FAMILIES:
            instance = benchmark.build_instance(1, family)
            for query in instance.queries:
                self.assertTrue(query.required)
                coverable = set()
                for candidate in instance.candidates:
                    coverable |= candidate.facets
                self.assertLessEqual(query.required, coverable)


if __name__ == "__main__":
    unittest.main()
