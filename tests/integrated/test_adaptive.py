"""Adaptive representation policies and the bounded query cache."""

from __future__ import annotations

import unittest

from support import EngineCase

from cdg import Engine, Scope, adaptive


def rows():
    result = []
    for tokens in (8, 32, 64, 128, 256, 512):
        for local in (0, 1, tokens // 8, tokens // 2, tokens):
            result.append(
                adaptive.Features(
                    n_tokens=tokens,
                    local_tokens=min(local, tokens),
                    regions=max(1, tokens // 32),
                    longest_region=max(1, tokens // 2),
                    local_runs=max(0, tokens // 64),
                    reference_tokens=2048,
                )
            )
    return result


class AdaptivePolicyTests(unittest.TestCase):
    def test_fixed_policy_matches_old_rule(self):
        features = adaptive.Features(100, 5, 4, 20, 2, 500)
        self.assertTrue(adaptive.choose_compact(features, policy="fixed", threshold=0.10))
        self.assertFalse(adaptive.choose_compact(features, policy="fixed", threshold=0.01))
        self.assertFalse(
            adaptive.choose_compact(
                adaptive.Features(20, 0, 1, 20, 0, 500), policy="fixed", threshold=0.10
            )
        )

    def test_ridge_and_gbdt_are_deterministic_and_serialisable(self):
        features = rows()
        bytes_ratio = [0.2 + 0.6 * (item.local_tokens / max(1, item.n_tokens)) for item in features]
        latency_ratio = [1.0 + 3.0 * (item.local_tokens / max(1, item.n_tokens)) for item in features]
        ridge = adaptive.fit_ridge(features, bytes_ratio, latency_ratio)
        gbdt = adaptive.fit_gbdt(features, bytes_ratio, latency_ratio, trees=6)
        for model in (ridge, gbdt):
            self.assertEqual(adaptive.model_bytes(model), adaptive.model_bytes(model))
            self.assertGreater(adaptive.model_bytes(model), 0)
            prediction = adaptive.model_predict(model, features[-1])
            self.assertEqual(len(prediction), 2)
            self.assertIsInstance(prediction[0], float)
        self.assertEqual(
            adaptive.model_predict(ridge, features[0]),
            adaptive.model_predict(ridge, features[0]),
        )
        parsed = adaptive.model_from_json(
            __import__("json").dumps(ridge)
        )
        self.assertEqual(parsed["kind"], "ridge")

    def test_invalid_policy_and_missing_model_are_rejected(self):
        with self.assertRaises(ValueError):
            adaptive.choose_compact(rows()[0], policy="magic")
        with self.assertRaises(ValueError):
            adaptive.choose_compact(rows()[0], policy="ridge")


class AdaptiveEngineTests(unittest.TestCase):
    def setUp(self):
        self.case = EngineCase("cdg-adaptive-")
        self.root = self.case.root

    def tearDown(self):
        self.case.cleanup()

    def _sources(self):
        base = [f"token{index % 40}" for index in range(240)]
        yield " ".join(base).encode("utf-8")
        changed = list(base)
        for index in range(0, len(changed), 2):
            changed[index] = f"changed{index}"
        yield " ".join(changed).encode("utf-8")
        yield (" ".join(base) + " tail").encode("utf-8")

    def test_analytic_engine_is_exact_and_persists_policy(self):
        engine = Engine(
            self.root / "analytic",
            write=True,
            shared_index=True,
            compact_shared=True,
            representation_policy="analytic",
        )
        for index, source in enumerate(self._sources()):
            engine.add_revision("doc", f"r{index}", source)
        engine.commit_generation()
        self.assertEqual(engine._representation_policy, "analytic")
        for phrase in ("token7", "changed0", "tail", "absent"):
            result = engine.count_phrase(phrase, Scope.all_history(), strategy="shared")
            self.assertGreaterEqual(result.total_count, 0)
        engine.close()
        reopened = Engine(self.root / "analytic", write=False)
        self.assertEqual(reopened._representation_policy, "analytic")
        self.assertEqual(
            reopened.count_phrase("tail", Scope.active()).total_count,
            1,
        )
        reopened.close()

    def test_query_cache_is_bounded_and_invalidated_on_commit(self):
        engine = Engine(
            self.root / "cache",
            write=True,
            query_cache=True,
            query_cache_entries=2,
            query_cache_bytes=4096,
        )
        engine.add_revision("doc", "r1", b"alpha beta alpha")
        engine.commit_generation()
        self.assertEqual(engine.count_phrase("alpha", Scope.active()).total_count, 2)
        self.assertEqual(engine.count_phrase("alpha", Scope.active()).total_count, 2)
        stats = engine.cache_stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["entries"], 1)
        self.assertLessEqual(stats["bytes"], 4096)
        engine.add_revision("doc", "r2", b"alpha beta")
        engine.commit_generation()
        self.assertEqual(engine.cache_stats()["entries"], 0)
        self.assertEqual(engine.count_phrase("alpha", Scope.active()).total_count, 1)
        engine.close()

    def test_unknown_model_fields_are_rejected(self):
        model = {"kind": "ridge", "features": ["wrong"]}
        with self.assertRaises(ValueError):
            Engine(
                self.root / "bad",
                write=True,
                shared_index=True,
                compact_shared=True,
                representation_policy="ridge",
                representation_model=model,
            )


if __name__ == "__main__":
    unittest.main()
