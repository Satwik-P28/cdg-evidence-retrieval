"""Contract tests for the HECG store, policy, identifiers and navigators.

These tests check mechanisms, not research claims: exact reconstruction,
bounded dependencies, budget feasibility, determinism and explicit counterexamples.  They do not benchmark retrieval quality.
"""

from __future__ import annotations

import hashlib
import math
import random
import tempfile
import unittest
from pathlib import Path

from cdg.hecg.datasets import sentence_spans
from cdg.hecg.ids import (
    HashedTfidfEmbedder,
    HierarchicalSemanticIds,
    ProductQuantizer,
    count_identifier_tokens,
    evidence_identifier,
    lexical_identifier,
    random_identifier,
)
from cdg.hecg.navigator import LogisticRouter, train_router
from cdg.hecg.policy import Candidate, EvidencePolicy, brute_force_optimum, greedy_select
from cdg.hecg.store import HierarchicalStore, StoreConfig

WORDS = [
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    "iota", "kappa", "lambda", "mu", "nu", "xi", "omicron", "pi",
]


def make_documents(count: int = 120, words: int = 60, seed: int = 7):
    rng = random.Random(seed)
    documents = []
    originals = {}
    for index in range(count):
        text = " ".join(rng.choice(WORDS) for _ in range(words))
        originals[index] = text
        documents.append((f"doc{index}", text.encode(), f"group{index % 6}", "v1"))
    for index in range(0, count // 3):
        tokens = originals[index].split()
        tokens.insert(len(tokens) // 2, "inserted-block")
        documents.append((f"doc{index}", " ".join(tokens).encode(), f"group{index % 6}", "v2"))
    return documents


class StoreTests(unittest.TestCase):
    def test_exact_reconstruction_ranges_reload_and_receipts(self):
        documents = make_documents()
        config = StoreConfig(
            chunking="cdc",
            average_chunk=256,
            dict_mode="hierarchical",
            group_size=24,
            level=9,
            leaf_dict_bytes=4096,
            parent_dict_bytes=4096,
        )
        store = HierarchicalStore.build(documents, config)
        report = store.storage_report()
        self.assertEqual(report["document_count"], len(store.docs))
        self.assertGreater(report["chunk_count"], 0)
        verification = store.verify(deep=True)
        self.assertEqual(verification["documents_verified"], len(store.docs))
        self.assertLessEqual(verification["max_dictionary_depth"], config.max_dict_depth)
        rng = random.Random(11)
        for doc_id in list(store.docs):
            raw = store.get(doc_id)
            for _ in range(2):
                start = rng.randrange(len(raw) + 1)
                end = rng.randrange(start, len(raw) + 1)
                result = store.read_range(doc_id, start, end)
                self.assertEqual(result["bytes"], raw[start:end])
                self.assertFalse(result["verified_whole_source"])
        blob = store.serialize()
        self.assertEqual(len(blob), report["total_bytes"])
        reloaded = HierarchicalStore.deserialize(blob)
        self.assertEqual(reloaded.storage_report()["total_bytes"], len(blob))
        for doc_id in store.docs:
            self.assertEqual(reloaded.get(doc_id), store.get(doc_id))
        receipt = store.issue_receipt(list(store.docs)[:5])
        store.verify_receipt(receipt)
        reloaded_receipt = reloaded.issue_receipt(list(reloaded.docs)[:5])
        reloaded.verify_receipt(reloaded_receipt)

    def test_delta_encoding_is_selected_and_exact(self):
        # High-entropy text lets CDC re-synchronise after an insertion.  A
        # periodic low-entropy stream is measured separately in the suite; it
        # can defeat delta savings, which is a recorded limitation.
        rng = random.Random(3)
        base = " ".join(f"token{rng.randrange(10**6)}" for _ in range(4000))
        documents = [(f"file{i}", (base + f" variant {i}").encode(), f"g{i%4}", "v1") for i in range(4)]
        edited = base.split()
        edited.insert(2000, "inserted-block")
        documents.append(("file0", " ".join(edited).encode(), "g0", "v2"))
        store = HierarchicalStore.build(
            documents,
            StoreConfig(chunking="cdc", average_chunk=256, dict_mode="none", group_size=4),
        )
        latest = store.latest("file0")
        self.assertIsNotNone(latest)
        self.assertIsNotNone(store.docs[latest].base)
        self.assertEqual(store.get(latest), " ".join(edited).encode())
        self.assertGreater(store.storage_report()["delta_documents"], 0)

    def test_identical_bytes_deduplicate(self):
        payload = b"the same bytes are stored once"
        store = HierarchicalStore.build(
            [("a", payload, "g", "v1"), ("b", payload, "g", "v1")],
            StoreConfig(chunking="whole", dict_mode="none", group_size=8),
        )
        self.assertEqual(len(store.docs), 1)
        self.assertEqual(store.storage_report()["chunk_count"], 1)

    def test_corruption_is_rejected(self):
        store = HierarchicalStore.build(
            [("a", b"alpha beta gamma", "g", "v1")],
            StoreConfig(chunking="whole", dict_mode="none", group_size=8),
        )
        doc_id = next(iter(store.docs))
        chunk_id = store.docs[doc_id].chunks[0]
        store._chunk_payloads[chunk_id] = b"corrupt"
        with self.assertRaises(ValueError):
            store.get(doc_id)
        blob = bytearray(store.serialize())
        blob[-1] ^= 0xFF
        with self.assertRaises(ValueError):
            HierarchicalStore.deserialize(bytes(blob))

    def test_stale_receipt_is_rejected(self):
        store = HierarchicalStore.build(
            [("a", b"alpha beta", "g", "v1")],
            StoreConfig(chunking="whole", dict_mode="none", group_size=8),
        )
        receipt = store.issue_receipt(list(store.docs))
        store.add("b", b"gamma delta", group_key="g")
        with self.assertRaises(ValueError):
            store.verify_receipt(receipt)

    def test_single_global_dictionary(self):
        documents = [
            (f"d{i}", (" ".join(f"word{i}-{j}" for j in range(40))).encode(), "g", "v1")
            for i in range(40)
        ]
        store = HierarchicalStore.build(
            documents,
            StoreConfig(chunking="whole", dict_mode="group", group_size=10**9, leaf_dict_bytes=8192),
        )
        report = store.storage_report()
        self.assertEqual(report["dictionary_count"], 1)
        self.assertEqual(store.verify(deep=True)["documents_verified"], len(store.docs))

    def test_incremental_add_is_exact_and_bounded(self):
        store = HierarchicalStore.build(
            [("a", b"alpha " * 200, "g", "v1")],
            StoreConfig(chunking="cdc", average_chunk=128, dict_mode="group", group_size=8),
        )
        before = store.storage_report()["total_bytes"]
        doc_id = store.add("a", b"alpha " * 200 + b"beta", group_key="g", version="v2")
        after = store.storage_report()["total_bytes"]
        self.assertEqual(store.get(doc_id), b"alpha " * 200 + b"beta")
        self.assertGreaterEqual(after, before)
        self.assertLessEqual(
            store.dependencies(doc_id)["decompression_depth"],
            store.config.max_dict_depth + 1,
        )


class PolicyTests(unittest.TestCase):
    def _candidates(self, seed: int) -> list[Candidate]:
        rng = random.Random(seed)
        candidates = []
        for index in range(8):
            vector = {index % 4: 1.0, (index + 2) % 4: 0.3}
            candidates.append(
                Candidate(
                    doc_id=f"d{index}",
                    relevance=rng.random(),
                    bytes=rng.randint(100, 900),
                    tokens=rng.randint(20, 160),
                    chunks=(f"c{index % 3}",),
                    chunk_sizes=(rng.randint(50, 300),),
                    dictionaries=("dict",) if index % 2 else (),
                    dictionary_sizes=(120,) if index % 2 else (),
                    metadata_bytes=32,
                    vector=vector,
                )
            )
        return candidates

    def test_greedy_respects_budgets_and_reports_no_guarantee(self):
        ratios = []
        for seed in range(20):
            candidates = self._candidates(seed)
            greedy = greedy_select(
                candidates,
                byte_budget=2000,
                token_budget=400,
                cost_mode="additive",
                use_best_singleton=True,
            )
            optimum = brute_force_optimum(candidates, byte_budget=2000, token_budget=400)
            self.assertLessEqual(greedy.bytes_read, 2000)
            self.assertLessEqual(greedy.tokens_read, 400)
            if optimum["utility"] > 0:
                ratios.append(greedy.utility / optimum["utility"])
        self.assertTrue(ratios)
        self.assertTrue(all(0.0 <= ratio <= 1.0 + 1e-9 for ratio in ratios))
        self.assertIn("none claimed", greedy.guarantee)

    def test_dual_budget_counterexample(self):
        # A byte-cheap item consumes the entire token budget; ten orthogonal
        # feasible alternatives together have ten times the utility.
        candidates = [Candidate("trap", 1.0, 1, 10, vector={0: 1.0})]
        candidates += [Candidate(f"d{i}", 1.0, 2, 1, vector={i+1: 1.0}) for i in range(10)]
        greedy = greedy_select(candidates, byte_budget=20, token_budget=10,
                               cost_mode="additive", use_best_singleton=True)
        optimum = brute_force_optimum(candidates, byte_budget=20, token_budget=10)
        self.assertEqual(greedy.selected, ["trap"])
        self.assertAlmostEqual(greedy.utility / optimum["utility"], 0.1)
        self.assertIn("none claimed", greedy.guarantee)

    def test_zero_item_budget_cannot_be_bypassed_by_singleton(self):
        candidates = [Candidate("one", 1.0, 1, 1, vector={0: 1.0})]
        greedy = greedy_select(candidates, byte_budget=10, token_budget=10,
                               cost_mode="additive", use_best_singleton=True, max_items=0)
        self.assertEqual(greedy.selected, [])
        self.assertEqual(greedy.bytes_read, 0)

    def test_greedy_caps_selected_items(self):
        candidates = self._candidates(6)
        result = greedy_select(
            candidates, byte_budget=10_000, token_budget=10_000, cost_mode="shared", max_items=3
        )
        self.assertLessEqual(len(result.selected), 3)

    def test_store_acquisition_cost_includes_dictionary_closure(self):
        store = HierarchicalStore.build(
            [
                (f"d{i}", (("alpha beta gamma delta epsilon " * 200) + str(i) * 100).encode(), "g", "v1")
                for i in range(16)
            ],
            StoreConfig(
                chunking="whole",
                dict_mode="hierarchical",
                group_size=8,
                leaf_dict_bytes=2048,
                parent_dict_bytes=2048,
            ),
        )
        doc_id = next(iter(store.docs))
        cost = store.acquisition_cost(doc_id)
        self.assertGreater(cost["warm_bytes"], 0)
        self.assertGreater(cost["cold_bytes"], 0)
        self.assertTrue(set(store.dependencies(doc_id)["dictionaries"]) >= set(cost["dictionaries"]))

    def test_shared_cost_never_exceeds_independent_cost(self):
        candidates = self._candidates(4)
        shared = greedy_select(candidates, byte_budget=5000, token_budget=900, cost_mode="shared")
        independent = greedy_select(candidates, byte_budget=5000, token_budget=900, cost_mode="additive")
        self.assertLessEqual(shared.bytes_read, independent.bytes_read)

    def test_uncertainty_fallback(self):
        candidates = self._candidates(2)
        policy = EvidencePolicy(byte_budget=3000, token_budget=800, uncertainty_threshold=0.3)
        confident = policy.select(candidates, route_confidence=0.9)
        self.assertFalse(confident.fallback_used)
        uncertain = policy.select(candidates, route_confidence=0.1, fallback_candidates=candidates[:2])
        self.assertTrue(uncertain.fallback_used)


class IdentifierTests(unittest.TestCase):
    def test_identifier_lengths_use_a_real_tokenizer_or_a_label(self):
        measured = count_identifier_tokens(random_identifier("doc"))
        self.assertIn(measured["tokenizer"], ("tiktoken/cl100k_base", "utf8-proxy"))
        self.assertGreater(measured["tokens"], 0)
        self.assertEqual(len(random_identifier("doc")), 32)
        self.assertEqual(len(evidence_identifier(b"abc")), 64)
        self.assertIn("alpha", lexical_identifier("Alpha Beta"))

    def test_semantic_paths_are_deterministic_and_stable_when_frozen(self):
        rng = random.Random(5)
        documents = [
            (" ".join(rng.choice(WORDS[:6]) for _ in range(30))).encode() for _ in range(120)
        ]
        keys = [str(index) for index in range(120)]
        first = HierarchicalSemanticIds(level1=4, level2=4, dim=32, seed=11).fit(keys[:90], documents[:90])
        paths = [first.encode_document(document) for document in documents]
        again = HierarchicalSemanticIds(level1=4, level2=4, dim=32, seed=11).fit(keys[:90], documents[:90])
        self.assertEqual(paths, [again.encode_document(document) for document in documents])
        frozen = [first.encode_document(document) for document in documents[:90]]
        self.assertEqual(paths[:90], frozen)

    def test_product_quantiser_roundtrip_shape(self):
        rng = random.Random(9)
        vectors = [[rng.random() for _ in range(16)] for _ in range(80)]
        quantiser = ProductQuantizer(16, subspaces=4, codes=4, seed=3).fit(vectors)
        code = quantiser.encode(vectors[0])
        self.assertEqual(len(code), 4)
        self.assertEqual(len(quantiser.reconstruct(code)), 16)
        self.assertGreaterEqual(quantiser.mse(vectors), 0.0)


class NavigatorTests(unittest.TestCase):
    def test_models_are_deterministic_and_learn_separable_data(self):
        rng = random.Random(13)
        vectors = []
        labels = []
        for index in range(120):
            label = index % 3
            vector = {label: 1.0, 3 + label: 0.8}
            if index % 7 == 0:
                vector[(label + 1) % 3] = 0.4
            vectors.append(vector)
            labels.append(label)
        train_vectors, train_labels = vectors[:80], labels[:80]
        dev_vectors, dev_labels = vectors[80:], labels[80:]
        for kind in ("logistic", "mlp", "gbdt"):
            router, report = train_router(
                kind, train_vectors, train_labels, dev_vectors, dev_labels, dim=8, tokens_processed=100
            )
            first = [router.predict_proba(vector) for vector in dev_vectors]
            second = [router.predict_proba(vector) for vector in dev_vectors]
            self.assertEqual(first, second)
            self.assertGreater(report.top1_path_accuracy, 0.8)
            self.assertGreater(report.flops_estimate, 0)
            self.assertGreaterEqual(report.peak_memory_bytes, 0)
        router = LogisticRouter(8, epochs=30, seed=2).fit(train_vectors, train_labels)
        self.assertEqual(len(router.predict_proba(dev_vectors[0])), 3)


class DatasetTests(unittest.TestCase):
    def test_sentence_spans_are_exact(self):
        source = "First sentence. Second sentence! Third?".encode()
        spans = sentence_spans(source)
        self.assertEqual(len(spans), 3)
        for start, end in spans:
            self.assertTrue(source[start:end].strip())
        self.assertEqual(source[spans[1][0] : spans[1][1]], b"Second sentence!")

    def test_sentence_spans_roundtrip_utf8(self):
        source = "Café résumé. Deuxième phrase.".encode()
        for start, end in sentence_spans(source):
            self.assertTrue(source[start:end].strip())




class DualBudgetPortfolioResearch(unittest.TestCase):
    def test_development_portfolio_against_exhaustive_oracle(self):
        """Fixed synthetic instances; exploratory, not a general guarantee or holdout."""
        import itertools
        import json
        import statistics
        import time
        from cdg.hecg.policy import _prepare, _utility

        def evaluate(candidates, byte_budget, token_budget, item_cap, mode):
            weights, similarity = _prepare(candidates)
            n = len(candidates)
            def cost(indices):
                if mode == "additive":
                    return sum(candidates[i].bytes for i in indices)
                chunks, dictionaries = {}, {}
                total = 0
                for i in indices:
                    c = candidates[i]
                    total += c.metadata_bytes
                    for keys, sizes, table in ((c.chunks, c.chunk_sizes, chunks),
                                               (c.dictionaries, c.dictionary_sizes, dictionaries)):
                        for key, size in zip(keys, sizes, strict=True):
                            if key in table and table[key] != size:
                                raise ValueError("inconsistent dependency")
                            table[key] = size
                return total + sum(chunks.values()) + sum(dictionaries.values())
            def tokens(indices):
                return sum(candidates[i].tokens for i in indices)
            def feasible(indices):
                return (len(indices) <= item_cap and cost(indices) <= byte_budget
                        and tokens(indices) <= token_budget)
            def utility(indices):
                return _utility(indices, weights, similarity)
            baseline_start = time.perf_counter_ns()
            baseline = greedy_select(candidates, byte_budget=byte_budget, token_budget=token_budget,
                                     max_items=item_cap, cost_mode=mode,
                                     use_best_singleton=(mode == "additive"))
            baseline_ns = time.perf_counter_ns() - baseline_start
            index = {c.doc_id: i for i, c in enumerate(candidates)}
            initial = tuple(index[d] for d in baseline.selected)
            self.assertTrue(feasible(initial))
            self.assertEqual(cost(initial), baseline.bytes_read)
            self.assertEqual(tokens(initial), baseline.tokens_read)
            self.assertAlmostEqual(utility(initial), baseline.utility)
            start = time.perf_counter_ns()
            options = [("baseline", initial)]
            for weight in (0.0, 0.25, 0.5, 0.75, 1.0):
                chosen = ()
                while len(chosen) < item_cap:
                    scores = []
                    base = utility(chosen)
                    b0, t0 = cost(chosen), tokens(chosen)
                    for i in range(n):
                        if i in chosen:
                            continue
                        trial = chosen + (i,)
                        if not feasible(trial):
                            continue
                        gain = utility(trial) - base
                        if gain <= 1e-12:
                            continue
                        normalized = (weight * (cost(trial)-b0)/max(1, byte_budget)
                                      + (1-weight) * (tokens(trial)-t0)/max(1, token_budget))
                        scores.append((gain/max(normalized, 1e-15), gain, -i, i))
                    if not scores:
                        break
                    chosen += (max(scores)[3],)
                options.append((str(weight), chosen))
            options.extend(("singleton", (i,)) for i in range(n) if feasible((i,)))
            label, selected = max(options, key=lambda x: (utility(x[1]), -cost(x[1]), -tokens(x[1])))
            portfolio_ns = time.perf_counter_ns() - start + baseline_ns
            optimum = max(utility(s) for k in range(min(n, item_cap)+1)
                          for s in itertools.combinations(range(n), k) if feasible(s))
            self.assertTrue(feasible(selected))
            self.assertGreaterEqual(utility(selected)+1e-10, baseline.utility)
            self.assertLessEqual(utility(selected), optimum+1e-10)
            return {"mode": mode, "baseline_ratio": baseline.utility/max(optimum, 1e-15),
                    "portfolio_ratio": utility(selected)/max(optimum, 1e-15),
                    "winner": label, "baseline_ns": baseline_ns, "portfolio_ns": portfolio_ns,
                    "optimum": optimum, "selected": list(selected)}

        rows = []
        # The published counterexample is an explicit control, not evidence of generalization.
        trap = [Candidate("trap", 1.0, 1, 10, vector={0: 1.0})]
        trap += [Candidate(f"d{i}", 1.0, 2, 1, vector={i+1: 1.0}) for i in range(10)]
        control = evaluate(trap, 20, 10, 10, "additive")
        self.assertAlmostEqual(control["baseline_ratio"], 0.1)
        self.assertAlmostEqual(control["portfolio_ratio"], 1.0)
        # Fixed seeds and three budget regimes, with shared chunks and dictionary costs.
        for seed in range(24):
            rng = random.Random(126000 + seed)
            cs = []
            for i in range(10):
                chunk = f"chunk-{i%4}"
                dictionary = f"dictionary-{i%2}"
                chunk_size = 11 + i%4
                dictionary_size = 7 + i%2
                metadata = rng.randint(1, 9)
                vector = {i%5: 1.0, 5+i: rng.random()}
                cs.append(Candidate(str(i), rng.uniform(0.1, 1.0),
                                    metadata + chunk_size + dictionary_size,
                                    rng.randint(1, 20), chunks=(chunk,), chunk_sizes=(chunk_size,),
                                    dictionaries=(dictionary,), dictionary_sizes=(dictionary_size,),
                                    metadata_bytes=metadata, vector=vector))
            for mode in ("additive", "shared"):
                budgets = ((60, 25, 5), (100, 15, 4), (38, 55, 6))
                b, t, cap = budgets[seed%len(budgets)]
                row = evaluate(cs, b, t, cap, mode)
                self.assertGreater(row["optimum"], 0)
                rows.append({"seed": seed, **row})
        summary = {}
        for mode in ("additive", "shared"):
            subset = [r for r in rows if r["mode"] == mode]
            summary[mode] = {
                "instances": len(subset),
                "baseline_mean_ratio": statistics.mean(r["baseline_ratio"] for r in subset),
                "portfolio_mean_ratio": statistics.mean(r["portfolio_ratio"] for r in subset),
                "baseline_min_ratio": min(r["baseline_ratio"] for r in subset),
                "portfolio_min_ratio": min(r["portfolio_ratio"] for r in subset),
                "strict_improvements": sum(r["portfolio_ratio"] > r["baseline_ratio"]+1e-10 for r in subset),
                "median_baseline_ns": statistics.median(r["baseline_ns"] for r in subset),
                "median_portfolio_ns": statistics.median(r["portfolio_ns"] for r in subset),
            }
        print("DUAL_BUDGET_PORTFOLIO", json.dumps({
            "scope": "fixed synthetic development; oracle utility only; no approximation claim",
            "control": control, "summary": summary, "rows": rows}, sort_keys=True), flush=True)



class EpistemicResearchTests(unittest.TestCase):
    def test_signed_fragility_matches_exhaustive_root_deletion(self):
        from itertools import product, combinations
        from cdg.hecg.epistemic import fragility
        cases = 0
        for n in range(7):
            for signs in product((-1,1), repeat=n):
                votes = dict(zip(map(str,range(n)), signs))
                for threshold in (1,2,3):
                    expected = next(k for k in range(n+1)
                                    if any(sum(v for r,v in votes.items() if r not in removed)<threshold
                                           for removed in combinations(votes,k)))
                    cert = fragility(votes, threshold)
                    self.assertEqual(cert["minimum_removals"],expected)
                    self.assertEqual(cert["lower_bound"],expected)
                    cases += 1
        print("QEPIC_FRAGILITY_CASES",cases,flush=True)

    def test_temporal_receipt_compressed_replay(self):
        from dataclasses import asdict, replace
        from cdg.hecg.epistemic import Report, canonical, receipt, verify_receipt, grouped_votes
        import json
        reports = [Report("r0","p0","o0",0,0,1,"initial"),
                   Report("r1","p1","o1",0,0,1,"independent"),
                   Report("r2","p2","o0",1,0,1,"derivative"),
                   Report("r0","p0","o0",2,1,0,"withdrawn"),
                   Report("r2","p2","o0",2,1,0,"withdrawn derivative"),
                   Report("r3","p3",None,1,0,1,"unknown origin")]
        raw = [canonical(asdict(r)) for r in reports]
        store = HierarchicalStore.build([(r.report_id,b,"qepic",str(r.revision))
                                         for r,b in zip(reports,raw)],
                                        StoreConfig(chunking="whole",dict_mode="none",max_delta_depth=0))
        restored = HierarchicalStore.deserialize(store.serialize())
        recovered = [Report(**json.loads(restored.get(hashlib.sha256(b).hexdigest()))) for b in raw]
        self.assertEqual(recovered,reports)
        before,digest = receipt(recovered,1)
        self.assertEqual(before["fragility"]["minimum_removals"],1)
        self.assertEqual(before["unknown_lineage_reports"],1)
        self.assertEqual(verify_receipt(recovered,before,digest),before)
        self.assertEqual(receipt(recovered,2)[0]["fragility"]["minimum_removals"],0)
        self.assertEqual(receipt(recovered,1),receipt(reports[:3]+reports[5:],1))
        changed = [replace(reports[0],text="tampered")]+reports[1:]
        with self.assertRaises(ValueError):
            verify_receipt(changed,before,digest)
        self.assertEqual(grouped_votes(reports,1),{"o0":1,"o1":1})
        conflict = reports+[Report("conflict","p4","o0",1,0,-1,"disagreement")]
        self.assertEqual(grouped_votes(conflict,1),{"o1":1})

    def test_controlled_lineage_calibration_stress(self):
        from cdg.hecg.epistemic import run_development
        import json
        results = run_development()
        self.assertEqual(len(results["conditions"]),9)
        print("QEPIC_DEVELOPMENT",json.dumps(results,sort_keys=True),flush=True)

if __name__ == "__main__":
    unittest.main()
