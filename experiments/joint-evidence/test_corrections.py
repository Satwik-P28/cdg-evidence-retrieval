#!/usr/bin/env python3
"""Regression tests for the PR #149 review corrections (B1-B4).

Each class pins one repaired defect so it cannot silently return:

* B1 co-access counts are symmetric, and non-adjacent co-accessed paragraphs
  are actually grouped;
* B2 identical paragraph content is stored once and referenced by offset, not
  concatenated;
* B3 the acquisition-blind arm cannot see oracle-informed layouts, even when one
  of them has the smallest storage footprint;
* B4 every layout round-trips through its own serialised bytes, hypothetical
  layouts are charged exactly those bytes, and the mapping carries the
  frame-relative offset.
"""

from __future__ import annotations

import dataclasses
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
import oracle  # noqa: E402


def small_instance(family: str = "clustered", seed: int = 0):
    return benchmark.build_instance(
        seed, family, n_docs=3, paragraphs_per_doc=3, n_queries=3, n_facets=6
    )


def instance_from_paragraphs(
    paragraphs: list[bytes], facets: list[set[int]], queries: list[set[int]]
):
    """One document, one paragraph per candidate, gold facets supplied explicitly."""
    text = b"\n".join(paragraphs) + b"\n"
    candidates = []
    cursor = 0
    for index, paragraph in enumerate(paragraphs):
        candidates.append(
            cl.Candidate(
                candidate_id=f"p{index}",
                document_id="d0",
                start=cursor,
                end=cursor + len(paragraph),
                facets=frozenset(facets[index]),
            )
        )
        cursor += len(paragraph) + 1
    return cl.Instance(
        instance_id="synthetic-correction-fixture",
        family="test",
        documents=(cl.Document("d0", text),),
        candidates=tuple(candidates),
        queries=tuple(
            cl.Query(f"q{index}", frozenset(required)) for index, required in enumerate(queries)
        ),
    )


class CoaccessSymmetryTests(unittest.TestCase):
    """B1: canonical pair keys and symmetric lookups."""

    def test_pair_count_is_symmetric(self):
        counts = {cl.pair_key("a", "b"): 3}
        self.assertEqual(cl.pair_count(counts, "a", "b"), 3)
        self.assertEqual(cl.pair_count(counts, "b", "a"), 3)

    def test_coaccess_counts_stores_canonical_keys_only(self):
        instance = instance_from_paragraphs([b"p0 body", b"p1 body"], [{0}, {1}], [{0, 1}])
        counts = cl.coaccess_counts(instance)
        for left, right in counts:
            self.assertLessEqual(left, right)

    def test_reversed_argument_order_does_not_lose_edges(self):
        """The pre-correction bug: stored (a,b) was invisible to lookup (b,a)."""
        instance = instance_from_paragraphs(
            [b"aaa evidence", b"bbb filler", b"ccc evidence", b"ddd filler"],
            [{0}, {1}, {0}, {1}],
            [{0}, {0}, {0}, {1}],
        )
        counts = cl.coaccess_counts(instance)
        self.assertGreater(cl.pair_count(counts, "p0", "p2"), 0)
        self.assertEqual(cl.pair_count(counts, "p2", "p0"), cl.pair_count(counts, "p0", "p2"))

    def test_nonadjacent_coaccessed_paragraphs_are_grouped(self):
        instance = instance_from_paragraphs(
            [b"aaa evidence", b"bbb filler", b"ccc evidence", b"ddd filler"],
            [{0}, {1}, {0}, {1}],
            [{0}, {0}, {0}, {1}],
        )
        counts = cl.coaccess_counts(instance)
        clusters = cl._coaccess_clusters(instance, "d0", 2, counts)
        self.assertEqual(
            clusters["p0"],
            clusters["p2"],
            "frequently co-accessed, non-adjacent paragraphs must share a frame",
        )

    def test_identifier_permutation_preserves_cluster_membership(self):
        instance = instance_from_paragraphs(
            [b"aaa", b"bbb", b"ccc", b"ddd"],
            [{0}, {1}, {0}, {1}],
            [{0}, {0}, {1}],
        )
        baseline = cl._coaccess_clusters(instance, "d0", 2, cl.coaccess_counts(instance))
        renaming = {"p0": "z3", "p1": "z0", "p2": "z1", "p3": "z2"}
        renamed = dataclasses.replace(
            instance,
            candidates=tuple(
                dataclasses.replace(candidate, candidate_id=renaming[candidate.candidate_id])
                for candidate in instance.candidates
            ),
        )
        permuted = cl._coaccess_clusters(renamed, "d0", 2, cl.coaccess_counts(renamed))
        groups = lambda clusters, mapping: {  # noqa: E731 - test-local helper
            frozenset(mapping[name] for name, group in clusters.items() if group == value)
            for value in set(clusters.values())
        }
        identity = {name: name for name in renaming}
        inverse = {renamed: original for original, renamed in renaming.items()}
        self.assertEqual(groups(baseline, identity), groups(permuted, inverse))


class SharedDeduplicationTests(unittest.TestCase):
    """B2: content sharing must store one copy, not a concatenation."""

    def build(self):
        shared = b"the same paragraph appears in all three documents."
        documents = []
        candidates = []
        for index in range(3):
            head = f"document {index} unique head ".encode() * 2
            tail = f" document {index} unique tail".encode() * 2
            text = head + shared + tail
            document_id = f"d{index}"
            documents.append(cl.Document(document_id, text))
            candidates.append(cl.Candidate(f"{document_id}p0", document_id, 0, len(head), frozenset()))
            candidates.append(
                cl.Candidate(
                    f"{document_id}p1",
                    document_id,
                    len(head),
                    len(head) + len(shared),
                    frozenset(),
                )
            )
            candidates.append(
                cl.Candidate(
                    f"{document_id}p2",
                    document_id,
                    len(head) + len(shared),
                    len(text),
                    frozenset(),
                )
            )
        return cl.Instance(
            instance_id="three-identical-paragraphs",
            family="redundant",
            documents=tuple(documents),
            candidates=tuple(candidates),
            queries=(cl.Query("q0", frozenset()),),
        ), shared

    def test_identical_paragraphs_share_one_frame_and_one_offset(self):
        instance, shared = self.build()
        layout = cl.enumerate_layouts(instance)["shared_para"]
        segments = [
            next(segment for segment in layout.segments[index] if segment.document_start > 0)
            for index in range(3)
        ]
        self.assertEqual(len({segment.frame_id for segment in segments}), 1)
        self.assertEqual(len({segment.frame_start for segment in segments}), 1)
        frame = layout.frames[segments[0].frame_id]
        self.assertEqual(
            frame.raw.count(shared),
            1,
            "the shared frame must contain exactly one copy of the duplicated paragraph",
        )
        self.assertEqual(len(frame.raw), len(shared))

    def test_shared_layout_still_reconstructs_every_source(self):
        instance, _shared = self.build()
        for layout in cl.enumerate_layouts(instance).values():
            cl.verify_reconstruction(layout, instance)


class BlockedBaselineTests(unittest.TestCase):
    """B3: the acquisition-blind arm may not see oracle-informed layouts."""

    def weights(self):
        return oracle.Weights.from_protocol(oracle.load_protocol())

    def test_layout_spaces_are_disjoint_and_complete(self):
        layouts = cl.enumerate_layouts(small_instance())
        conventional = oracle.conventional_layouts(layouts)
        informed = oracle.oracle_informed_layouts(layouts)
        self.assertFalse(set(conventional) & set(informed))
        self.assertEqual(set(conventional) | set(informed), set(layouts))

    def test_blind_choice_never_returns_an_oracle_informed_layout(self):
        for seed in range(5):
            layouts = cl.enumerate_layouts(small_instance("clustered", seed))
            choice = oracle.blind_layout_choice(oracle.conventional_layouts(layouts), self.weights())
            for name in choice.values():
                self.assertNotIn("coaccess", name)

    def test_smallest_storage_oracle_layout_is_never_selected_by_the_blind_arm(self):
        instance = small_instance("clustered", seed=1)
        layouts = dict(cl.enumerate_layouts(instance))
        probe = dataclasses.replace(
            layouts["coaccess_para_2"],
            name="coaccess_probe",
            storage_bytes=1,
            storage_store_bytes=1,
            storage_serialized_bytes=1,
            update_bytes=0.0,
        )
        layouts[probe.name] = probe
        rows = oracle.evaluate_instance(
            instance, oracle.load_protocol(), budget_factors=(2.0,), layouts=layouts
        )
        row = rows[0]
        self.assertGreater(row["storage_min_bytes"], 1)
        self.assertNotEqual(row["independent_layout"], "coaccess_probe")
        self.assertNotEqual(row["independent_rule"], "coaccess_probe")

    def test_blind_selection_is_invariant_to_gold_coaccess_annotations(self):
        """Same source bytes, different gold structure: blind choice must not move."""
        base = small_instance("clustered", seed=2)
        rewritten = dataclasses.replace(
            base,
            candidates=tuple(
                dataclasses.replace(candidate, facets=frozenset({index % 6}))
                for index, candidate in enumerate(base.candidates)
            ),
            queries=tuple(
                cl.Query(query.query_id, frozenset({index % 6}))
                for index, query in enumerate(base.queries)
            ),
        )
        weights = self.weights()
        first = oracle.blind_layout_choice(
            oracle.conventional_layouts(cl.enumerate_layouts(base)), weights
        )
        second = oracle.blind_layout_choice(
            oracle.conventional_layouts(cl.enumerate_layouts(rewritten)), weights
        )
        self.assertEqual(first, second)


class SerializationTests(unittest.TestCase):
    """B4: hypothetical layouts carry and are charged their real metadata."""

    def test_every_layout_round_trips_through_serialised_bytes(self):
        for family in ("clustered", "redundant", "mixed"):
            instance = small_instance(family)
            for layout in cl.enumerate_layouts(instance).values():
                outcome = cl.verify_serialized_roundtrip(layout, instance)
                self.assertEqual(outcome["serialized_bytes"], outcome["charged_serialized_bytes"])

    def test_hypothetical_layouts_are_charged_their_serialised_bytes(self):
        instance = small_instance("redundant")
        charged = 0
        for layout in cl.enumerate_layouts(instance).values():
            if not layout.store_expressible:
                self.assertEqual(layout.storage_bytes, layout.storage_serialized_bytes)
                charged += 1
        self.assertGreater(charged, 0)

    def test_grouped_layout_mapping_records_frame_relative_offsets(self):
        instance = small_instance("clustered")
        layout = cl.enumerate_layouts(instance)["adjacent_para_2"]
        blob = cl.serialize_linked_layout(layout, instance)
        parsed = cl.deserialize_linked_layout(blob)
        offsets = [
            start
            for source in parsed["sources"].values()
            for _frame_id, start, _length in source["segments"]
        ]
        self.assertTrue(
            any(start > 0 for start in offsets),
            "a grouped layout must record non-zero frame-relative starts",
        )

    def test_tampered_serialisation_is_rejected(self):
        instance = small_instance("mixed")
        layout = cl.enumerate_layouts(instance)["coaccess_para_2"]
        blob = bytearray(cl.serialize_linked_layout(layout, instance))
        blob[len(blob) // 2] ^= 0xFF
        with self.assertRaises(cl.LinkedLayoutFormatError):
            cl.reconstruct_from_serialized(bytes(blob))

    def test_truncated_serialisation_is_rejected(self):
        instance = small_instance("mixed")
        layout = cl.enumerate_layouts(instance)["shared_para"]
        blob = cl.serialize_linked_layout(layout, instance)
        with self.assertRaises(cl.LinkedLayoutFormatError):
            cl.deserialize_linked_layout(blob[: len(blob) // 2])


if __name__ == "__main__":
    unittest.main()
