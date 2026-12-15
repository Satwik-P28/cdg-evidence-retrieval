#!/usr/bin/env python3
"""Constrained representation selection experiment (CDG-FB-003, P4).

The frozen cohort is split by repository: development fits models and validation
selects the policy and any Lagrange price.  Confirmation families are evaluated
by a separate command, but they were evaluated more than once during the
campaign, twice before the final policy was chosen; treat them as
repository-disjoint, repeatedly evaluated out-of-family results, never as
untouched prospective confirmation.  Before query timing, each policy's
active-scope and all-history per-revision counts are checked against the
independent oracle; store construction is timed separately.  Byte spans are not
checked here (the equivalent-baseline harness checks spans on the active
scope).

Measured per non-reference revision:

* measured compact/full byte ratio (shared blob versus positional frame, each
  plus record overhead; a byte-accounting estimate, not a physical measurement);
* measured compact/positional count-latency ratio on a one-document active
  scope;
* alignment feature extraction cost.

The five requested candidates are fixed threshold, analytic cost, ridge,
gradient-boosted trees and a Lagrangian policy.  Constant positional and
all-compact stores are reported as controls.  Training, inference, feature
extraction and stored-model bytes are recorded, and model bytes sit inside the
durable total through the manifest.  Cost accounting is still partial: the
selected policy's update overhead, target construction and the candidate search
over 11 evaluated configurations including two controls are not charged to any
reported total.  The 10,582 ms figure is the sum of the reported ``build_ms``
values, not a complete search wall-clock cost.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import cohort as cohort_module  # noqa: E402
import cdg.oracle as oracle  # noqa: E402
from cdg import Engine, Scope, adaptive, tokenizer  # noqa: E402
from cdg.engine import _frame_path, _shared_path  # noqa: E402

DEFAULT_COHORT = ROOT / "research" / "campaigns" / "freebuff-cdg-003" / "cohort.json"
LAMBDA_GRID = (0.25, 0.5, 1.0, 2.0, 4.0)


def _engine(corpus, root: Path, kwargs: Mapping[str, Any]):
    started = time.perf_counter_ns()
    engine = Engine(root, write=True, **kwargs)
    for revision in corpus.revisions:
        engine.add_revision(revision.document_id, revision.revision_id, revision.source)
    engine.commit_generation()
    build_ms = (time.perf_counter_ns() - started) / 1e6
    return engine, build_ms


def _marginal_bytes_at(compact_root: Path, full_root: Path, record, full_record) -> tuple[int, int]:
    shared_bytes = _shared_path(compact_root, record["shared_sha256"]).stat().st_size
    frame_bytes = (
        _frame_path(full_root, full_record["frame_sha256"]).stat().st_size
        if full_record.get("frame_sha256")
        else 0
    )
    record_overhead = len(json.dumps(record, sort_keys=True, default=str).encode("utf-8"))
    # The full positional store does not contain the shared blob; charge it
    # only to the compact arm.
    return shared_bytes + record_overhead, frame_bytes + record_overhead


def _expected(corpus) -> dict[str, dict[tuple[str, str], int]]:
    result = {}
    for phrase in corpus.queries:
        tokens = tokenizer.tokenize_phrase(phrase)
        result[phrase] = {
            revision.key: count
            for revision in corpus.revisions
            if (count := oracle.count_occurrences(revision.tokens, tokens))
        }
    return result


def _revision_targets(corpus, root: Path) -> dict[str, Any]:
    """Collect targets on one-document active-scope histories.

    Each document is built in commit order, so ``Scope.active()`` at revision
    ``i`` contains exactly that revision and nothing from another document.
    This mirrors the active-scope query workload used for policy evaluation;
    a revision-range query would instead measure a different workload with a
    different fixed tokenization cost.
    """
    documents = {}
    for revision in corpus.revisions:
        documents.setdefault(revision.document_id, []).append(revision)
    rows = []
    feature_ns = 0
    for document_id, revisions in documents.items():
        positional = Engine(root / document_id / "positional", write=True)
        compact = Engine(
            root / document_id / "compact",
            write=True,
            shared_index=True,
            compact_shared=True,
        )
        try:
            references = None
            for index, revision in enumerate(revisions):
                update_started = time.perf_counter_ns()
                positional.add_revision(revision.document_id, revision.revision_id, revision.source)
                positional.commit_generation()
                positional_update_ms = (time.perf_counter_ns() - update_started) / 1e6
                update_started = time.perf_counter_ns()
                compact.add_revision(revision.document_id, revision.revision_id, revision.source)
                compact.commit_generation()
                compact_update_ms = (time.perf_counter_ns() - update_started) / 1e6
                if index == 0:
                    references = revision
                    continue
                record = compact._records[(revision.document_id, revision.revision_id)]
                shared = compact._shared(record)
                started = time.perf_counter_ns()
                features = adaptive.features_from_shared(
                    shared, compact._records[(revision.document_id, references.revision_id)]["n_tokens"]
                )
                feature_ns += time.perf_counter_ns() - started
                full_record = positional._records[(record["document_id"], record["revision_id"])]
                compact_bytes, full_bytes = _marginal_bytes_at(
                    compact.root, positional.root, record, full_record
                )
                positional_times = []
                compact_times = []
                expected = {
                    phrase: oracle.count_occurrences(
                        revision.tokens, tokenizer.tokenize_phrase(phrase)
                    )
                    for phrase in corpus.queries
                }
                for phrase in corpus.queries:
                    for _ in range(3):
                        started = time.perf_counter_ns()
                        got = positional.count_phrase(phrase, Scope.active()).total_count
                        positional_times.append((time.perf_counter_ns() - started) / 1e6)
                        started = time.perf_counter_ns()
                        compact_count = compact.count_phrase(
                            phrase, Scope.active(), strategy="shared"
                        ).total_count
                        compact_times.append((time.perf_counter_ns() - started) / 1e6)
                        if got != expected[phrase] or compact_count != expected[phrase]:
                            raise AssertionError(
                                f"target extraction mismatch for {phrase!r} at {revision.revision_id}"
                            )
                rows.append(
                    {
                        "document_id": document_id,
                        "revision_id": revision.revision_id,
                        "generation": index,
                        "features": features.as_dict(),
                        "full_bytes": full_bytes,
                        "compact_bytes": compact_bytes,
                        "bytes_ratio": compact_bytes / max(1, full_bytes),
                        "taxonomy": {
                            "n_tokens": features.n_tokens,
                            "local_tokens": features.local_tokens,
                            "regions": features.regions,
                            "longest_region": features.longest_region,
                            "local_runs": features.local_runs,
                            "reference_tokens": features.reference_tokens,
                        },
                        "positional_update_ms": positional_update_ms,
                        "compact_update_ms": compact_update_ms,
                        "positional_p50_ms": statistics.median(positional_times),
                        "compact_p50_ms": statistics.median(compact_times),
                        "latency_ratio": statistics.median(compact_times)
                        / max(1e-9, statistics.median(positional_times)),
                    }
                )
        finally:
            positional.close()
            compact.close()
    return {
        "rows": rows,
        "feature_extraction_ms": feature_ns / 1e6,
        "documents": len(documents),
    }


def _fit(rows: Sequence[dict]) -> dict[str, Any]:
    features = [adaptive.Features(**row["taxonomy"]) for row in rows]
    bytes_ratio = [row["bytes_ratio"] for row in rows]
    latency_ratio = [row["latency_ratio"] for row in rows]
    result = {}
    started = time.perf_counter_ns()
    result["ridge"] = adaptive.fit_ridge(features, bytes_ratio, latency_ratio)
    ridge_ms = (time.perf_counter_ns() - started) / 1e6
    started = time.perf_counter_ns()
    result["gbdt"] = adaptive.fit_gbdt(features, bytes_ratio, latency_ratio)
    gbdt_ms = (time.perf_counter_ns() - started) / 1e6
    inference = {}
    for name, model in result.items():
        started = time.perf_counter_ns()
        for feature in features:
            adaptive.model_predict(model, feature)
        inference[name] = (time.perf_counter_ns() - started) / 1e6
    return {
        "models": result,
        "ridge_fit_ms": ridge_ms,
        "gbdt_fit_ms": gbdt_ms,
        "training_rows": len(rows),
        "inference_ms": inference,
        "model_bytes": {name: adaptive.model_bytes(model) for name, model in result.items()},
    }


def _policy_configs(fitted: Mapping[str, Any], lambdas: Sequence[float]) -> dict[str, dict]:
    ridge = fitted["models"]["ridge"]
    gbdt = fitted["models"]["gbdt"]
    configs = {
        "positional": {},
        "all_compact": {"shared_index": True, "compact_shared": True},
        "fixed": {
            "shared_index": True,
            "compact_shared": True,
            "compact_threshold": 0.10,
        },
        "analytic": {
            "shared_index": True,
            "compact_shared": True,
            "representation_policy": "analytic",
        },
        "ridge": {
            "shared_index": True,
            "compact_shared": True,
            "representation_policy": "ridge",
            "representation_model": ridge,
        },
        "gbdt": {
            "shared_index": True,
            "compact_shared": True,
            "representation_policy": "gbdt",
            "representation_model": gbdt,
        },
    }
    for value in lambdas:
        configs[f"lagrangian_{value:g}"] = {
            "shared_index": True,
            "compact_shared": True,
            "representation_policy": "lagrangian",
            "representation_model": gbdt,
            "representation_shadow_price": value,
        }
    return configs


def _evaluate_policy(corpus, root: Path, kwargs: Mapping[str, Any], blocks: int, seed: int) -> dict:
    engine, build_ms = _engine(corpus, root, kwargs)
    expected_all = _expected(corpus)
    active = set(corpus.active)
    expected_active = {
        phrase: {key: count for key, count in counts.items() if key in active}
        for phrase, counts in expected_all.items()
    }
    strategy = "shared" if kwargs.get("shared_index") else "positional"
    for phrase in corpus.queries:
        got = {
            (entry.document_id, entry.revision_id): entry.count
            for entry in engine.count_phrase(phrase, Scope.active(), strategy=strategy).entries
        }
        if got != expected_active[phrase]:
            raise AssertionError(f"{kwargs}: {phrase!r} mismatch")
        got = {
            (entry.document_id, entry.revision_id): entry.count
            for entry in engine.count_phrase(phrase, Scope.all_history(), strategy=strategy).entries
        }
        if got != expected_all[phrase]:
            raise AssertionError(f"{kwargs}: all-history {phrase!r} mismatch")
    rng = random.Random(seed)
    times = []
    block_totals = []
    for _ in range(blocks):
        order = list(corpus.queries)
        rng.shuffle(order)
        total = 0.0
        for phrase in order:
            started = time.perf_counter_ns()
            engine.count_phrase(phrase, Scope.active(), strategy=strategy)
            elapsed = (time.perf_counter_ns() - started) / 1e6
            times.append(elapsed)
            total += elapsed
        block_totals.append(total)
    stats = engine.storage_stats()
    representations = {
        "compact": sum(
            1 for record in engine._records.values() if not record["deleted"] and record["frame_sha256"] is None
        ),
        "full": sum(
            1 for record in engine._records.values() if not record["deleted"] and record["frame_sha256"] is not None
        ),
    }
    result = {
        "build_ms": build_ms,
        "count_p50_ms": statistics.median(times),
        "count_p95_ms": sorted(times)[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))],
        "count_p99_ms": sorted(times)[min(len(times) - 1, int(round(0.99 * (len(times) - 1))))],
        "block_totals_ms": block_totals,
        "durable_bytes": stats.durable_bytes,
        "serialized_index_bytes": stats.serialized_index_bytes,
        "representations": representations,
        "query_cache": engine.cache_stats(),
        "reference_cache": engine.reference_cache_stats(),
        "model_bytes": (
            adaptive.model_bytes(kwargs["representation_model"])
            if kwargs.get("representation_model")
            else 0
        ),
    }
    engine.close()
    return result


def _run_isolated(spec: Mapping[str, Any]) -> dict:
    completed = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve()),
            "--worker",
            json.dumps(spec),
        ],
        capture_output=True,
        text=True,
        timeout=1200,
        env={**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{HERE}"},
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"arm {spec['name']} failed: {completed.stderr.strip().splitlines()[-6:]}"
        )
    return json.loads(completed.stdout.strip().splitlines()[-1])


def _evaluate_isolated(corpus, config: Mapping[str, Any], blocks: int, seed: int, name: str, cohort_path: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix=f"cdg-policy-{name}-") as temporary:
        spec = {
            "family": corpus.name,
            "cohort": str(cohort_path),
            "name": name,
            "engine": dict(config),
            "blocks": blocks,
            "seed": seed,
            "root": temporary,
        }
        return _run_isolated(spec)


def select_dev_validation(cohort_path: Path, blocks: int, seed: int) -> dict:
    dev = cohort_module.load_frozen("dev_docs", cohort_path)
    validation = cohort_module.load_frozen("bips", cohort_path)
    output: dict[str, Any] = {"campaign": "CDG-FB-003", "cohort": str(cohort_path)}
    with tempfile.TemporaryDirectory(prefix="cdg-adaptive-") as temporary:
        root = Path(temporary)
        dev_targets = _revision_targets(dev, root / "dev")
        validation_targets = _revision_targets(validation, root / "validation")
        fitted = _fit(dev_targets["rows"])
        output["development"] = {
            "revisions": len(dev.revisions),
            "target_rows": len(dev_targets["rows"]),
            "feature_extraction_ms": dev_targets["feature_extraction_ms"],
            "targets": [
                {key: value for key, value in row.items() if key not in ("features_object",)}
                for row in dev_targets["rows"]
            ],
        }
        output["validation"] = {
            "revisions": len(validation.revisions),
            "target_rows": len(validation_targets["rows"]),
            "feature_extraction_ms": validation_targets["feature_extraction_ms"],
            "targets": [
                {key: value for key, value in row.items() if key not in ("features_object",)}
                for row in validation_targets["rows"]
            ],
        }
        output["model_fit"] = {
            key: value for key, value in fitted.items() if key not in ("models",)
        }
        output["update_cost_ms"] = {
            "development_positional_p50": statistics.median(
                row["positional_update_ms"] for row in dev_targets["rows"]
            ),
            "development_compact_p50": statistics.median(
                row["compact_update_ms"] for row in dev_targets["rows"]
            ),
            "validation_positional_p50": statistics.median(
                row["positional_update_ms"] for row in validation_targets["rows"]
            ),
            "validation_compact_p50": statistics.median(
                row["compact_update_ms"] for row in validation_targets["rows"]
            ),
        }
        configs = _policy_configs(fitted, LAMBDA_GRID)
        evaluations = {}
        for name, config in configs.items():
            evaluations[name] = _evaluate_isolated(
                validation, config, blocks, seed, name, cohort_path
            )
        positional = evaluations["positional"]
        for name, result in evaluations.items():
            result["latency_ratio_vs_positional"] = (
                result["count_p50_ms"] / positional["count_p50_ms"]
            )
            result["storage_reduction_vs_positional"] = (
                1.0 - result["durable_bytes"] / positional["durable_bytes"]
            )
        eligible = [
            name for name, result in evaluations.items()
            if name != "positional" and result["latency_ratio_vs_positional"] <= 2.0
        ]
        if not eligible:
            eligible = [name for name in evaluations if name != "positional"]
        selected = min(
            eligible,
            key=lambda name: (
                evaluations[name]["durable_bytes"],
                evaluations[name]["latency_ratio_vs_positional"],
            ),
        )
        output["validation_evaluations"] = evaluations
        output["selection"] = {
            "rule": "minimum durable bytes among policies with active count p50 <= 2x positional on validation; tie-break lower latency",
            "selected": selected,
            "eligible": eligible,
            "lambda_grid": list(LAMBDA_GRID),
        }
        output["selected_config"] = {
            "policy": selected,
            "engine": {
                key: value
                for key, value in configs[selected].items()
                if key != "representation_model"
            },
            "model": configs[selected].get("representation_model"),
            "shadow_price": configs[selected].get("representation_shadow_price", 0.0),
        }
    return output


def confirm(cohort_path: Path, selection_path: Path, blocks: int, seed: int) -> dict:
    selected = json.loads(selection_path.read_text(encoding="utf-8"))
    output: dict[str, Any] = {
        "campaign": "CDG-FB-003",
        "selection": selected["selection"],
        "families": {},
    }
    configs = {
        "positional": {},
        "all_compact": {"shared_index": True, "compact_shared": True},
        "fixed": {"shared_index": True, "compact_shared": True, "compact_threshold": 0.10},
        "selected": dict(selected["selected_config"]["engine"]),
    }
    if selected["selected_config"].get("model") is not None:
        configs["selected"]["representation_model"] = selected["selected_config"]["model"]
    with tempfile.TemporaryDirectory(prefix="cdg-confirm-") as temporary:
        root = Path(temporary)
        for family in ("peps", "rfcs"):
            corpus = cohort_module.load_frozen(family, cohort_path)
            evaluations = {}
            for name, config in configs.items():
                evaluations[name] = _evaluate_isolated(
                    corpus, config, blocks, seed, f"{family}-{name}", cohort_path
                )
            positional = evaluations["positional"]
            for name, result in evaluations.items():
                result["latency_ratio_vs_positional"] = (
                    result["count_p50_ms"] / positional["count_p50_ms"]
                )
                result["storage_reduction_vs_positional"] = (
                    1.0 - result["durable_bytes"] / positional["durable_bytes"]
                )
            output["families"][family] = {
                "revisions": len(corpus.revisions),
                "tokens": sum(len(revision.tokens) for revision in corpus.revisions),
                "evaluations": evaluations,
            }
    return output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--phase", choices=("select", "confirm"))
    parser.add_argument("--worker", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--selection", type=Path, default=None)
    parser.add_argument("--blocks", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    if args.worker:
        spec = json.loads(args.worker)
        corpus = cohort_module.load_frozen(spec["family"], Path(spec["cohort"]))
        result = _evaluate_policy(
            corpus,
            Path(spec["root"]),
            spec["engine"],
            int(spec["blocks"]),
            int(spec["seed"]),
        )
        print(json.dumps(result, sort_keys=True))
        return 0
    if args.phase is None or args.out is None:
        parser.error("--phase and --out are required outside worker mode")
    if args.phase == "select":
        report = select_dev_validation(args.cohort, args.blocks, args.seed)
    else:
        if args.selection is None:
            parser.error("--selection is required for confirm")
        report = confirm(args.cohort, args.selection, args.blocks, args.seed)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text, encoding="utf-8")
    if args.phase == "select":
        print(json.dumps(report["selection"], indent=2, sort_keys=True))
        print(
            json.dumps(
                {
                    name: {
                        "ratio": round(value["latency_ratio_vs_positional"], 3),
                        "storage_reduction": round(value["storage_reduction_vs_positional"], 3),
                        "compact": value["representations"]["compact"],
                    }
                    for name, value in report["validation_evaluations"].items()
                },
                indent=2,
                sort_keys=True,
            )
        )
    else:
        print(
            json.dumps(
                {
                    family: {
                        name: {
                            "ratio": round(value["latency_ratio_vs_positional"], 3),
                            "storage_reduction": round(value["storage_reduction_vs_positional"], 3),
                        }
                        for name, value in family_report["evaluations"].items()
                    }
                    for family, family_report in report["families"].items()
                },
                indent=2,
                sort_keys=True,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
