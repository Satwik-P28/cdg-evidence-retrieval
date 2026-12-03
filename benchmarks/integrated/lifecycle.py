#!/usr/bin/env python3
"""Lifecycle endpoints for the integrated engine.

Measures the endpoints the paired query benchmark does not: reopening, an
incremental commit, active/all-history/range query latency, source
reconstruction and receipt verification.  CDG arms only; baselines without
these operations are not comparable here.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import corpus as corpus_module  # noqa: E402

from cdg import Engine, Scope  # noqa: E402

PASSES = 5


def timed(callable_):
    started = time.perf_counter_ns()
    value = callable_()
    return time.perf_counter_ns() - started, value


def percentiles(values):
    ordered = sorted(values)
    return {
        f"p{point}": ordered[min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))]
        for point in (50, 95)
    }


def run(corpus_name: str, shared: bool) -> dict:
    corpus = corpus_module.load(corpus_name)
    result = {
        "corpus": corpus_module.describe(corpus),
        "engine": "cdg_shared" if shared else "cdg_positional",
        "reopen_seconds": [],
        "update_seconds": [],
        "scopes": {},
        "receipt": {},
        "storage": {},
    }
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "engine"
        started = time.perf_counter()
        engine = Engine(root, write=True, shared_index=shared)
        for revision in corpus.revisions:
            engine.add_revision(revision.document_id, revision.revision_id, revision.source)
        generation = engine.commit_generation()
        result["build_seconds"] = time.perf_counter() - started
        result["generation"] = generation
        result["storage"] = engine.storage_stats().as_dict()
        engine.close()

        for _ in range(5):
            elapsed, reader = timed(lambda: Engine(root, write=False))
            result["reopen_seconds"].append(elapsed / 1e9)
            reader.close()

        reader = Engine(root, write=False)
        scopes = {
            "active": Scope.active(),
            "all_history": Scope.all_history(),
            "range_0_all": Scope.revision_range(0, reader.storage_stats().revisions),
        }
        for name, scope in scopes.items():
            samples = []
            block_totals = []
            for _ in range(PASSES):
                total = 0
                for phrase in corpus.queries:
                    elapsed, _ = timed(
                        lambda phrase=phrase: reader.count_phrase(
                            phrase, scope, strategy="shared" if shared else "positional"
                        )
                    )
                    samples.append(elapsed)
                    total += elapsed
                block_totals.append(total)
            result["scopes"][name] = {
                "p50_ns": percentiles(samples)["p50"],
                "p95_ns": percentiles(samples)["p95"],
                "median_block_ns": statistics.median(block_totals),
                "queries": len(samples),
            }

        reader.close()

        # Receipts are issued by the single writer; verification and evidence
        # reads are timed on that engine, then a fresh engine measures updates.
        writer = Engine(root, write=True, shared_index=shared)
        result["receipt"]["verify_ns"] = []
        result["receipt"]["read_evidence_ns"] = []
        for phrase in corpus.queries[:10]:
            count_result = writer.count_phrase(phrase, Scope.active(), receipt=True)
            if count_result.receipt_id is None:
                continue
            elapsed, evidence = timed(lambda: writer.read_evidence(count_result.receipt_id))
            result["receipt"]["read_evidence_ns"].append(elapsed)
            result["receipt"]["evidence_revisions"] = len(evidence)
            elapsed, report = timed(lambda: writer.verify_receipt(count_result.receipt_id))
            result["receipt"]["verify_ns"].append(elapsed)
            if not report["verified"]:
                raise AssertionError("receipt did not verify")
        writer.close()

        engine = Engine(root, write=True, shared_index=shared)
        last = corpus.revisions[-1]
        for _ in range(3):
            elapsed, _ = timed(
                lambda: (
                    engine.add_revision(
                        last.document_id,
                        f"lifecycle-{time.perf_counter_ns()}",
                        last.source + b"\n\nlifecycle probe\n",
                    ),
                    engine.commit_generation(),
                )
            )
            result["update_seconds"].append(elapsed / 1e9)
        result["generations_after_update"] = engine.current_generation
        result["storage_after_update"] = engine.storage_stats().as_dict()
        engine.close()

    result["reopen_seconds_median"] = statistics.median(result["reopen_seconds"])
    result["update_seconds_median"] = statistics.median(result["update_seconds"])
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", default="real_git")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = {"corpus": args.corpus, "arms": {}}
    for shared in (False, True):
        entry = run(args.corpus, shared)
        report["arms"][entry["engine"]] = entry
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    summary = {
        "corpus": args.corpus,
        "arms": {
            name: {
                "build_seconds": value["build_seconds"],
                "reopen_seconds_median": value["reopen_seconds_median"],
                "update_seconds_median": value["update_seconds_median"],
                "active_p50_us": value["scopes"]["active"]["p50_ns"] / 1e3,
                "all_history_p50_us": value["scopes"]["all_history"]["p50_ns"] / 1e3,
                "range_p50_us": value["scopes"]["range_0_all"]["p50_ns"] / 1e3,
                "verify_p50_us": statistics.median(value["receipt"]["verify_ns"]) / 1e3,
                "read_evidence_p50_us": statistics.median(value["receipt"]["read_evidence_ns"]) / 1e3,
            }
            for name, value in report["arms"].items()
        },
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
