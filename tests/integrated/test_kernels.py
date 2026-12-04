"""Kernel equivalence, boundary controls and negative controls."""

from __future__ import annotations

import itertools
import random
import unittest
from bisect import bisect_left

from cdg.kernels import (
    KERNELS,
    EndpointRow,
    Prepared,
    count_with,
    kernel_names,
    reference_count,
)

REQUIRED = ("endpoint_major", "prepared_endpoint", "sweep", "occurrence_major", "hybrid")
ALL = REQUIRED + ("hybrid_weighted",)


def endpoint_rows():
    for size in range(0, 5):
        for endpoints in itertools.combinations(range(5), size):
            for coefficients in itertools.product((-1, 0, 1), repeat=size):
                yield EndpointRow(tuple(endpoints), tuple(coefficients))


class KernelTests(unittest.TestCase):
    def test_required_kernels_exist(self):
        for name in REQUIRED:
            self.assertIn(name, kernel_names())
            self.assertEqual(KERNELS[name].name, name)

    def test_exhaustive_equivalence_small(self):
        # Occurrences are sorted by contract; combinations_with_replacement
        # gives every multiset, including duplicate positions.
        occurrences = []
        for size in range(0, 4):
            occurrences.extend(itertools.combinations_with_replacement(range(4), size))
        cases = 0
        for row in endpoint_rows():
            for occurrence_tuple in occurrences:
                expected = reference_count(row, occurrence_tuple)
                for name in ALL:
                    self.assertEqual(
                        count_with(name, row, occurrence_tuple),
                        expected,
                        (row, occurrence_tuple, name),
                    )
                    cases += 1
        self.assertGreaterEqual(cases, 100_000)

    def test_empty_inputs(self):
        empty = EndpointRow((), ())
        for name in ALL:
            self.assertEqual(count_with(name, empty, (0, 1, 2)), 0)
            self.assertEqual(count_with(name, EndpointRow((0, 1), (1, -1)), ()), 0)
            self.assertEqual(count_with(name, empty, ()), 0)

    def test_duplicate_endpoint_combination_is_exact(self):
        row = EndpointRow.from_pairs([(3, 1), (1, -1), (3, 2), (1, 2)])
        self.assertEqual(row.endpoints, (1, 3))
        self.assertEqual(row.coefficients, (1, 3))
        # p < 1 contributes 1 * 1; p < 3 contributes 3 * 3.
        self.assertEqual(reference_count(row, (0, 1, 2, 3)), 10)

    def test_endpoint_boundaries_and_negative_coefficients(self):
        # p < e is strict: an occurrence exactly at an endpoint is excluded.
        row = EndpointRow.from_pairs([(3, 1), (3, -1), (0, -1), (5, 2)])
        for occurrence_tuple in ([0], [3], [2], [4], [5], [0, 3, 5]):
            expected = reference_count(row, occurrence_tuple)
            for name in ALL:
                self.assertEqual(count_with(name, row, occurrence_tuple), expected)

    def test_unsorted_row_is_rejected(self):
        with self.assertRaises(ValueError):
            EndpointRow((3, 1), (1, 1))
        with self.assertRaises(ValueError):
            EndpointRow((1, 1), (1, 1))

    def test_non_integer_and_bool_are_rejected(self):
        with self.assertRaises(ValueError):
            EndpointRow((True,), (1,))
        with self.assertRaises(ValueError):
            EndpointRow((1,), (True,))
        with self.assertRaises(TypeError):
            EndpointRow.from_pairs([("1", 2)])

    def test_random_large_rows_agree(self):
        rng = random.Random(20261203)
        for _ in range(300):
            size = rng.randrange(0, 60)
            endpoints = sorted(rng.sample(range(-50, 200), size))
            coefficients = [rng.randrange(-5, 6) for _ in endpoints]
            row = EndpointRow(tuple(endpoints), tuple(coefficients))
            occurrences = sorted(rng.choices(range(-60, 210), k=rng.randrange(0, 120)))
            expected = reference_count(row, occurrences)
            for name in ALL:
                self.assertEqual(count_with(name, row, occurrences), expected, name)

    def test_prepare_cost_is_charged_not_hidden(self):
        # prepare() must not depend on occurrences, so a benchmark can time it
        # separately and still reuse the result for many queries.
        row = EndpointRow.from_pairs([(i, 1 if i % 2 else -1) for i in range(100)])
        for name in ALL:
            kernel = KERNELS[name]
            prepared = kernel.prepare(row)
            self.assertIsInstance(prepared, Prepared)
            first = kernel.count(prepared, (0, 5, 7, 99))
            second = kernel.count(prepared, (0, 5, 7, 99))
            self.assertEqual(first, second)


class BrokenKernel:
    """Drops negative endpoints: a known-wrong candidate for negative controls."""

    name = "broken_drop_negative"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients)

    def count(self, prepared: Prepared, occurrences) -> int:
        return sum(
            coefficient * bisect_left(occurrences, endpoint)
            for endpoint, coefficient in zip(prepared.endpoints, prepared.coefficients)
            if coefficient > 0
        )


class BrokenBoundaryKernel:
    """Uses bisect_right, counting occurrences exactly on the boundary."""

    name = "broken_inclusive_boundary"

    def prepare(self, row: EndpointRow) -> Prepared:
        return Prepared(self.name, row.endpoints, row.coefficients)

    def count(self, prepared: Prepared, occurrences) -> int:
        from bisect import bisect_right

        return sum(
            coefficient * bisect_right(occurrences, endpoint)
            for endpoint, coefficient in zip(prepared.endpoints, prepared.coefficients)
        )


def verify_candidate(kernel, cases) -> list[dict]:
    mismatches = []
    for row, occurrences in cases:
        expected = reference_count(row, occurrences)
        actual = kernel.count(kernel.prepare(row), occurrences)
        if actual != expected:
            mismatches.append(
                {
                    "row": [list(pair) for pair in row.pairs()],
                    "occurrences": list(occurrences),
                    "expected": expected,
                    "actual": actual,
                    "candidate": kernel.name,
                }
            )
    return mismatches


class NegativeControlTests(unittest.TestCase):
    def cases(self):
        return [
            (EndpointRow.from_pairs([(3, -1), (5, 1)]), (0, 1, 2, 3, 4)),
            (EndpointRow.from_pairs([(0, -1), (2, 1)]), (0, 1)),
            (EndpointRow.from_pairs([(1, 2), (4, -3)]), (0, 3, 3)),
        ]

    def test_wrong_kernels_are_detected(self):
        self.assertTrue(verify_candidate(BrokenKernel(), self.cases()))
        self.assertTrue(verify_candidate(BrokenBoundaryKernel(), self.cases()))

    def test_correct_kernels_pass_the_same_verifier(self):
        for name in ALL:
            self.assertEqual(verify_candidate(KERNELS[name], self.cases()), [], name)


if __name__ == "__main__":
    unittest.main()
