"""Bounded randomized differential suite (the 100k runner lives in randomized.py)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from randomized import expected_spans, negative_controls, run


class DifferentialTests(unittest.TestCase):
    def test_bounded_differential_run(self):
        with tempfile.TemporaryDirectory() as temporary:
            report = run(3000, seed=20261203, out_dir=Path(temporary))
        self.assertEqual(report["mismatches"], [])
        self.assertGreaterEqual(report["total_comparisons"], 3000)
        self.assertTrue(report["negative_controls_all_detected"])
        self.assertGreater(report["comparisons"]["engine_positional"], 0)
        self.assertGreater(report["comparisons"]["engine_shared"], 0)
        self.assertGreater(report["comparisons"]["kernels"], 0)
        self.assertGreater(report["comparisons"]["temporal"], 0)

    def test_run_is_deterministic(self):
        first = run(1200, seed=7)
        second = run(1200, seed=7)
        self.assertEqual(first["comparisons"], second["comparisons"])
        self.assertEqual(first["total_comparisons"], second["total_comparisons"])
        self.assertEqual(first["mismatches"], second["mismatches"])

    def test_negative_controls_are_detected(self):
        controls = negative_controls()
        self.assertTrue(controls)
        for name, result in controls.items():
            self.assertTrue(result["detected"], name)

    def test_span_helper_is_exact_for_multibyte(self):
        source = "Café 東京 café 東京".encode("utf-8")
        spans = expected_spans(source, ("café", "東京"))
        self.assertEqual(spans, ((0, 12), (13, 25)))


if __name__ == "__main__":
    unittest.main()
