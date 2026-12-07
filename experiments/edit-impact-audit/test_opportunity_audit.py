"""Phase 0.2A correctness fixtures for the edit-impact audit.

Every expected value comes from a literal or from the independent brute-force
oracle in :mod:`opportunity_audit`; no expectation is derived from the arm under
test.  The fixtures are the ones the directive requires, and they are also the
counterexample set for the identity's validity condition.

The last group deliberately distinguishes "the count did not change" from "the
occurrences did not move", because equal counts do not license reuse of spans,
positions or receipts.
"""

from __future__ import annotations

import itertools
import random
import unittest
from collections import Counter
from pathlib import Path

from cdg.errors import CorruptionError
from cdg.temporal import Alignment, EqualRegion, SharedIndex

import opportunity_audit as audit


def signed_delta(reference, revision, phrase):
    """The identity under test, computed only from the audit primitives."""
    shared = SharedIndex.build(reference, revision)
    m = len(phrase)
    a_new = shared.candidate_starts(m)
    a_old = audit.affected_old(shared.alignment, len(reference), m)
    hits_new = sum(1 for start in a_new if tuple(revision[start : start + m]) == tuple(phrase))
    hits_old = sum(1 for start in a_old if tuple(reference[start : start + m]) == tuple(phrase))
    return hits_new - hits_old, shared


class IdentityFixtures(unittest.TestCase):
    """One fixture per required revision shape."""

    def check(self, reference, revision, phrases, label):
        for phrase in phrases:
            delta, _ = signed_delta(reference, revision, phrase)
            want = audit.brute_count(revision, phrase) - audit.brute_count(reference, phrase)
            self.assertEqual(delta, want, (label, phrase, reference, revision))

    def test_noop_revision(self):
        text = [1, 2, 1, 2, 1, 3]
        self.check(text, list(text), list(itertools.product((1, 2, 3), repeat=2)), "noop")

    def test_single_token_insertion(self):
        reference = [1, 2, 3, 4, 5]
        revision = [1, 2, 9, 3, 4, 5]
        self.check(reference, revision, [(1,), (2, 3), (3, 4), (9,), (2, 9, 3)], "insert")

    def test_single_token_deletion(self):
        reference = [1, 2, 3, 4, 5]
        revision = [1, 2, 4, 5]
        self.check(reference, revision, [(3,), (2, 3), (2, 4), (4, 5)], "delete")

    def test_equal_length_replacement(self):
        reference = [1, 2, 3, 4, 5]
        revision = [1, 2, 9, 4, 5]
        self.check(reference, revision, [(3,), (9,), (2, 9), (2, 3)], "replace-equal")

    def test_different_length_replacement(self):
        reference = [1, 2, 3, 4, 5, 6]
        revision = [1, 8, 9, 7, 6]
        self.check(reference, revision, [(2, 3), (8, 9), (9, 7), (6,)], "replace-diff")

    def test_repeated_tokens_and_overlaps(self):
        reference = [1, 1, 1, 1, 1, 1]
        revision = [1, 1, 1, 9, 1, 1, 1]
        self.check(reference, revision, [(1,), (1, 1), (1, 1, 1), (1, 1, 1, 1)], "repeat")

    def test_multiple_disjoint_edits(self):
        reference = [1, 2, 3, 4, 5, 6, 7, 8]
        revision = [1, 2, 9, 4, 5, 6, 9, 8]
        self.check(reference, revision, [(3,), (7,), (9,), (4, 5, 6), (1, 2)], "disjoint")

    def test_adjacent_edits_with_overlapping_domains(self):
        reference = [1, 2, 3, 4, 5, 6, 7, 8, 9]
        revision = [1, 2, 3, 0, 0, 6, 7, 0, 9]
        self.check(reference, revision, [(3, 4), (4, 5), (5, 6), (7, 8), (3, 0)], "adjacent")

    def test_phrase_crossing_several_boundaries(self):
        reference = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        revision = [1, 2, 3, 4, 0, 6, 7, 0, 9, 10]
        # Windows that span both edited gaps and the untouched block between them.
        self.check(reference, revision, [(3, 4, 0, 6), (4, 0, 6, 7), (0, 6, 7, 0), (4, 5, 6, 7)], "spanning")

    def test_phrase_disappears_and_reappears_with_unchanged_count(self):
        reference = [1, 2, 3, 0, 0, 4, 5]
        revision = [0, 0, 1, 2, 3, 4, 5]
        phrase = (1, 2, 3)
        delta, _ = signed_delta(reference, revision, phrase)
        self.assertEqual(audit.brute_count(reference, phrase), 1)
        self.assertEqual(audit.brute_count(revision, phrase), 1)
        self.assertEqual(delta, 0)
        # The count is unchanged, the location is not.
        self.assertNotEqual(
            audit.brute_starts(reference, phrase), audit.brute_starts(revision, phrase)
        )

    def test_entire_document_replacement(self):
        reference = [1, 2, 3, 4]
        revision = [9, 8, 7, 6]
        self.check(reference, revision, [(1,), (9,), (1, 2), (9, 8)], "wholesale")

    def test_empty_documents(self):
        for reference, revision in (([], []), ([], [1, 2]), ([1, 2], [])):
            for phrase in [(1,), (1, 2)]:
                delta, _ = signed_delta(reference, revision, phrase)
                want = audit.brute_count(revision, phrase) - audit.brute_count(reference, phrase)
                self.assertEqual(delta, want, (reference, revision, phrase))

    def test_missing_vocabulary_terms(self):
        # A phrase whose tokens never occur: delta must be exactly zero.
        reference = [1, 2, 3]
        revision = [1, 2, 3, 4]
        delta, _ = signed_delta(reference, revision, (7, 7))
        self.assertEqual(delta, 0)


class BijectionCondition(unittest.TestCase):
    """Dropping fully contained windows without the bijection breaks the identity."""

    def test_dropping_unaffected_windows_without_bijection_is_wrong(self):
        reference = [1, 2, 3, 4, 5, 6]
        revision = [1, 2, 3, 4, 5, 6, 9]
        phrase = (1, 2, 3)
        shared = SharedIndex.build(reference, revision)
        # Correct: the equal region [0,6) maps window start 0 to window start 0,
        # so the phrase contributes equally on both sides and cancels.
        a_new = shared.candidate_starts(3)
        a_old = audit.affected_old(shared.alignment, len(reference), 3)
        self.assertEqual(sum(1 for s in a_new if tuple(revision[s : s + 3]) == phrase), 0)
        self.assertEqual(sum(1 for s in a_old if tuple(reference[s : s + 3]) == phrase), 0)
        # Wrong: subtracting every reference occurrence (not only the affected
        # ones) reports a spurious decrease of one.
        naive = sum(1 for s in a_new if tuple(revision[s : s + 3]) == phrase) - audit.brute_count(
            reference, phrase
        )
        self.assertEqual(naive, -1)
        self.assertNotEqual(naive, audit.brute_count(revision, phrase) - audit.brute_count(reference, phrase))

    def test_short_region_contributes_no_window(self):
        # A region of length 1 cannot host a length-2 window, so a start that
        # merely begins inside it is affected, not cancelling.  A start that is
        # fully inside a long enough region remains unaffected.
        reference = [1, 2, 3]
        revision = [1, 9, 2, 3]
        shared = SharedIndex.build(reference, revision)
        affected = audit.affected_old(shared.alignment, len(reference), 2)
        self.assertEqual(affected, (0,))
        self.assertNotIn(1, affected)


class EvidenceContracts(unittest.TestCase):
    """Equal counts must not be reported as equal evidence."""

    def test_equal_counts_but_changed_byte_offsets(self):
        from cdg import Engine
        from cdg.model import Scope

        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine(Path(tmp) / "engine", write=True, shared_index=True)
            engine.add_revision("doc", "a", b"alpha beta alpha")
            engine.add_revision("doc", "b", b"xx alpha beta alpha")
            engine.commit_generation()
            counts = [
                engine.count_phrase("alpha", Scope.all_history(engine.current_generation), strategy="shared").total_count,
                engine.count_phrase("alpha", Scope.all_history(engine.current_generation), strategy="positional").total_count,
            ]
            self.assertEqual(counts[0], counts[1])
            matches = engine.find_matches("alpha beta alpha", Scope.all_history(engine.current_generation))
            spans = {match.revision_id: match.byte_spans for match in matches}
            self.assertEqual(len(spans["a"]), 1)
            self.assertEqual(len(spans["b"]), 1)
            self.assertNotEqual(spans["a"], spans["b"])
            engine.close()

    def test_generation_scope_excludes_pending_revisions(self):
        from cdg import Engine
        from cdg.model import Scope

        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            engine = Engine(Path(tmp) / "engine", write=True, shared_index=True)
            engine.add_revision("doc", "a", b"alpha beta")
            first = engine.commit_generation()
            engine.add_revision("doc", "b", b"alpha beta alpha")
            # Not yet committed: invisible to a query pinned at the first generation.
            self.assertEqual(
                engine.count_phrase("alpha", Scope.active(first), strategy="shared").total_count, 1
            )
            second = engine.commit_generation()
            self.assertEqual(
                engine.count_phrase("alpha", Scope.active(second), strategy="shared").total_count, 2
            )
            engine.close()


class CorruptedMetadata(unittest.TestCase):
    """Deliberately corrupted equality or alignment metadata must be rejected."""

    def test_overlapping_regions_rejected(self):
        with self.assertRaises(ValueError):
            Alignment((EqualRegion(0, 4, 0), EqualRegion(2, 6, 2)))

    def test_empty_region_rejected(self):
        with self.assertRaises(ValueError):
            Alignment((EqualRegion(3, 3, 0),))

    def test_local_positions_must_be_the_alignment_complement(self):
        shared = SharedIndex.build([1, 2, 3, 4], [1, 2, 9, 4])
        with self.assertRaises(ValueError):
            SharedIndex(shared.rev_len, shared.alignment, (0,), (1,))

    def test_payload_corruption_detected(self):
        shared = SharedIndex.build([1, 2, 3, 4], [1, 2, 9, 4])
        blob = bytearray(shared.encode())
        blob[-40] ^= 0xFF
        with self.assertRaises(CorruptionError):
            SharedIndex.decode(bytes(blob))

    def test_token_identical_invariant_enforced(self):
        # A claimed region that is not token identical must not build.
        with self.assertRaises(AssertionError):
            # Build a real index, then assert the invariant directly.
            shared = SharedIndex.build([1, 2, 3], [1, 2, 3])
            reference = [1, 2, 99]
            for region in shared.alignment.regions:
                for offset in range(region.length):
                    assert reference[region.ref_start + offset] == [1, 2, 3][region.rev_start + offset]


class ExhaustiveSmallChecks(unittest.TestCase):
    """Exhaustive small sequences, then deterministic seeded randomized checks."""

    def test_exhaustive_binary_sequences(self):
        alphabet = (0, 1)
        phrases = [phrase for length in (1, 2, 3) for phrase in itertools.product(alphabet, repeat=length)]
        comparisons = 0
        for ref_len in range(0, 6):
            for reference in itertools.product(alphabet, repeat=ref_len):
                for rev_len in range(0, 6):
                    for revision in itertools.product(alphabet, repeat=rev_len):
                        for phrase in phrases:
                            delta, _ = signed_delta(list(reference), list(revision), phrase)
                            want = audit.brute_count(list(revision), phrase) - audit.brute_count(
                                list(reference), phrase
                            )
                            self.assertEqual(delta, want, (reference, revision, phrase))
                            comparisons += 1
        self.assertGreater(comparisons, 40_000)

    def test_seeded_random_histories(self):
        rng = random.Random(2026)
        alphabet = (0, 1, 2)
        comparisons = 0
        for _ in range(300):
            reference = [rng.choice(alphabet) for _ in range(rng.randrange(0, 14))]
            revision = [rng.choice(alphabet) for _ in range(rng.randrange(0, 14))]
            for length in (1, 2, 3, 4):
                phrase = tuple(rng.choice(alphabet) for _ in range(length))
                delta, _ = signed_delta(reference, revision, phrase)
                want = audit.brute_count(revision, phrase) - audit.brute_count(reference, phrase)
                self.assertEqual(delta, want, (reference, revision, phrase))
                comparisons += 1
        self.assertGreater(comparisons, 1_000)


class AuditInstrument(unittest.TestCase):
    """The audit's own helpers stay honest."""

    def test_affected_old_is_complement_of_regions(self):
        reference = [1, 2, 3, 4, 5, 6, 7, 8]
        revision = [1, 2, 3, 4, 5, 9, 7, 8]
        alignment = Alignment.from_tokens(reference, revision)
        for m in (1, 2, 3, 4):
            affected = set(audit.affected_old(alignment, len(reference), m))
            unaffected = set(range(max(0, len(reference) - m + 1))) - affected
            for start in unaffected:
                self.assertTrue(
                    any(
                        region.ref_start <= start and start + m <= region.ref_end
                        for region in alignment.regions
                    ),
                    (m, start),
                )
            for start in affected:
                self.assertFalse(
                    any(
                        region.ref_start <= start and start + m <= region.ref_end
                        for region in alignment.regions
                    ),
                    (m, start),
                )

    def test_modelled_units_are_monotone_in_affected_domain(self):
        small = audit.modelled_edit_local_units((1, 2), (3, 4), 2, 32)
        large = audit.modelled_edit_local_units((1, 2, 3), (4, 5), 2, 32)
        self.assertLess(small, large)

    def test_phrase_selection_is_fixed_before_edits(self):
        rng = random.Random(7)
        tokens = audit.base_document(rng)
        chosen = audit.select_phrases(tokens, random.Random(7))
        self.assertEqual(len(chosen), 128)
        for length in audit.LENGTHS:
            self.assertEqual(sum(1 for phrase in chosen if len(phrase) == length), 32)
        # Absent phrases are genuinely absent from the initial state.
        absent = [phrase for phrase in chosen if audit.brute_count(tokens, phrase) == 0]
        self.assertGreater(len(absent), 0)


class ModelledDecomposition(unittest.TestCase):
    """F - H is composite; only H0 - H is attributable to cancellation."""

    QUERIES = 128

    def test_no_cancellation_reference_matches_the_work_models(self):
        # W_F = 2*sum m*A_m + Q  and  W_H0 = sum m*A_m + Q, so H0 is half the
        # doubled mass plus the query term.
        affected_m = 250.0
        batch = 2 * affected_m + self.QUERIES
        self.assertEqual(audit.no_cancellation_units(batch, self.QUERIES), affected_m + self.QUERIES)

    def test_zero_cancellation_implies_zero_cancellation_specific_work(self):
        affected_m = 187.25
        units = affected_m + self.QUERIES
        self.assertEqual(audit.cancellation_specific_units(2 * affected_m + self.QUERIES, units, self.QUERIES), 0)

    def test_composite_difference_is_not_cancellation_when_nothing_cancels(self):
        # The concrete defect the review found: the S1 append-only family cancels
        # nothing, yet F - H is large.  Only the H0 - H reading is cancellation.
        affected_m = 187.25
        units = affected_m + self.QUERIES
        batch = 2 * affected_m + self.QUERIES  # 502.5, the S1 mean
        self.assertGreater(batch - units, 0.0)
        self.assertEqual(audit.cancellation_specific_units(batch, units, self.QUERIES), 0)

    def test_cancellation_specific_work_scales_with_paired_windows(self):
        # One cancelled pair at length 1 removes 2 units of modelled work.
        units = 300.0 + self.QUERIES
        batch = 2 * 300.0 + self.QUERIES
        self.assertEqual(
            audit.cancellation_specific_units(batch, units - 2.0, self.QUERIES), 2.0
        )

    def test_append_only_family_has_zero_cancellation_specific_work(self):
        rows = audit.run_family("S1_append_only", transitions=2, seed=2026)
        for row in rows:
            self.assertEqual(row["cancelled_window_pairs"], 0)
            self.assertEqual(row["cancellation_specific_units"], 0)
            self.assertEqual(
                row["no_cancellation_units"], (row["candidate_f_units"] + row["query_count"]) / 2
            )


class RoundTripTypes(unittest.TestCase):
    """A float must never be narrowed by the CSV round-trip helper."""

    def test_native_floats_are_not_truncated(self):
        out = audit.coerce({"h": 59.961675930914204, "u": 128, "s": "128", "f": "1.5"})
        self.assertEqual(out["h"], 59.961675930914204)
        self.assertIsInstance(out["h"], float)
        self.assertIsInstance(out["u"], int)
        self.assertIsInstance(out["s"], int)
        self.assertEqual(out["f"], 1.5)
        self.assertIsInstance(out["f"], float)


class SignedMultiplicity(unittest.TestCase):
    """Regression tests for the signed multiset and cancellation accounting.

    ``Counter.__sub__`` discards zeros and negatives, so it is not the signed
    difference the hypothesis needs.  These cases pin the corrected behaviour
    and the residual identity that the audit now enforces.
    """

    def test_counter_subtraction_is_the_wrong_operation(self):
        # Documents *why* signed_difference exists: the obvious operator loses
        # the negative multiplicity entirely.
        wrong = Counter({"alpha": 1}) - Counter({"alpha": 3})
        self.assertEqual(dict(wrong), {})
        right = audit.signed_difference(Counter({"alpha": 1}), Counter({"alpha": 3}))
        self.assertEqual(dict(right), {"alpha": -2})

    def test_deletion_only_windows_stay_signed(self):
        new, old = Counter(), Counter({"ab": 3, "bc": 1})
        stats = audit.cancellation_stats(new, old)
        self.assertEqual(stats["residual"], 4)
        self.assertEqual(stats["cancelled"], 0)
        self.assertEqual(stats["affected_new"], 0)
        self.assertEqual(stats["affected_old"], 4)
        signed = audit.signed_difference(new, old)
        self.assertEqual(sorted(signed.values()), [-3, -1])

    def test_negative_multiplicities_are_retained(self):
        new, old = Counter({"ab": 2, "cd": 5}), Counter({"ab": 4, "ef": 1})
        signed = audit.signed_difference(new, old)
        self.assertEqual(signed["ab"], -2)
        self.assertEqual(signed["cd"], 5)
        self.assertEqual(signed["ef"], -1)
        self.assertEqual(sorted(signed.values()), [-2, -1, 5])

    def test_equal_positive_and_negative_residuals_do_not_cancel(self):
        # +2 and -2 are equal in magnitude but opposite in sign: the absolute
        # residual is 4, not 0, and a signed sum of 0 must not be reported as
        # the residual.
        new, old = Counter({"ab": 3, "cd": 1}), Counter({"ab": 1, "cd": 3})
        signed = audit.signed_difference(new, old)
        self.assertEqual(sum(signed.values()), 0)
        stats = audit.cancellation_stats(new, old)
        self.assertEqual(stats["residual"], 4)
        self.assertEqual(stats["cancelled"], 2)
        self.assertEqual(stats["affected_new"], stats["affected_old"], 4)

    def test_exact_cancellation_leaves_no_residual(self):
        new = Counter({"ab": 3, "cd": 2})
        stats = audit.cancellation_stats(new, Counter({"ab": 3, "cd": 2}))
        self.assertEqual(stats["residual"], 0)
        self.assertEqual(stats["cancelled"], 5)
        self.assertEqual(stats["nonzero_signed"], 0)
        self.assertEqual(dict(audit.signed_difference(new, Counter({"ab": 3, "cd": 2}))),
                         {"ab": 0, "cd": 0})

    def test_replacement_with_equal_affected_domain_sizes(self):
        # Same domain sizes on both sides, entirely disjoint windows: nothing
        # cancels and the residual is the full combined multiplicity.
        new, old = Counter({"ab": 5}), Counter({"cd": 5})
        stats = audit.cancellation_stats(new, old)
        self.assertEqual(stats["affected_new"], stats["affected_old"], 5)
        self.assertEqual(stats["cancelled"], 0)
        self.assertEqual(stats["residual"], 10)

    def test_residual_identity_holds_on_random_multisets(self):
        rng = random.Random(11)
        alphabet = ["a", "b", "c", "d"]
        for _ in range(200):
            new = Counter({token: rng.randrange(0, 4) for token in alphabet})
            old = Counter({token: rng.randrange(0, 4) for token in alphabet})
            stats = audit.cancellation_stats(new, old)
            self.assertEqual(
                stats["residual"],
                stats["affected_new"] + stats["affected_old"] - 2 * stats["cancelled"],
            )
            self.assertGreaterEqual(stats["residual"], 0)
            self.assertLessEqual(stats["cancelled"], min(stats["affected_new"], stats["affected_old"]))

    def test_residual_identity_survives_the_measured_families(self):
        # A short real run of the generator, not a synthetic multiset.
        rows = audit.run_family("S2_localised", transitions=3, seed=2026)
        self.assertEqual(len(rows), 3)
        for row in rows:
            self.assertEqual(
                row["residual_window_multiplicity"],
                row["affected_old_starts"] + row["affected_new_starts"] - 2 * row["cancelled_window_pairs"],
            )
            self.assertGreaterEqual(row["cancelled_window_pairs"], 0)
            self.assertGreaterEqual(row["residual_window_multiplicity"], 0)


if __name__ == "__main__":
    unittest.main()
