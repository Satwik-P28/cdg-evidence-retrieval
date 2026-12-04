#!/usr/bin/env python3
"""Feature-equivalent three-arm comparison.

Tracks are kept separate: exact counts, exact match spans, evidence-span
reconstruction, and (CDG only) historical generations and receipts.  Every arm
uses the same CDC-4096 compressed source store.  Arms are built in separate
processes so build RSS is not a shared high-water mark.

Usage::

    CDG_FTS_EXTENSION=/path/phrasecount.so \
    .venv-test/bin/python benchmarks/integrated/equiv_run.py \
        --corpora real_git,bips --blocks 9 \
        --out research/campaigns/freebuff-cdg-002/equiv.json
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import random
import resource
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
import cdg.oracle as oracle  # noqa: E402
from cdg import Scope, tokenizer  # noqa: E402
from equiv_arms import ARM_CLASSES, open_arm  # noqa: E402

ARMS = ("cdg", "fts5", "gap")


def _build_worker(name: str, corpus_name: str, root: str, connection) -> None:
    try:
        corpus = corpus_module.load(corpus_name)
        started = time.perf_counter_ns()
        arm = open_arm(name, corpus, Path(root), build=True)
        build_ms = (time.perf_counter_ns() - started) / 1e6
        storage = arm.storage()
        arm.close()
        connection.send(
            {
                "arm": name,
                "storage": storage,
                "build_ms": build_ms,
                "peak_rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            }
        )
    except Exception as exc:  # pragma: no cover - reported, never hidden
        connection.send({"arm": name, "error": f"{type(exc).__name__}: {exc}"})
    finally:
        connection.close()


def build_isolated(corpus_name: str, root: Path) -> dict:
    context = mp.get_context("spawn")
    results = {}
    for name in ARMS:
        parent, child = context.Pipe(duplex=False)
        process = context.Process(
            target=_build_worker, args=(name, corpus_name, str(root), child), daemon=False
        )
        process.start()
        child.close()
        results[name] = parent.recv()
        process.join(timeout=300)
        if process.is_alive():
            process.terminate()
            results[name] = {"arm": name, "error": "build timed out"}
    return results


def validate(corpus, arms) -> dict:
    active = set(corpus.active)
    failures = []
    checked = {"queries": 0, "matches": 0, "spans": 0}
    for phrase in corpus.queries:
        tokens = tokenizer.tokenize_phrase(phrase)
        if " ".join(tokens) != phrase:
            failures.append({"query": phrase, "kind": "token identity"})
            continue
        expected = {
            revision.key: oracle.count_occurrences(revision.tokens, tokens)
            for revision in corpus.revisions
            if revision.key in active
        }
        expected = {key: value for key, value in expected.items() if value}
        expected_spans = {
            revision.key: tuple(oracle.spans(tokenizer.tokenize(revision.source), tokens))
            for revision in corpus.revisions
            if revision.key in active
        }
        expected_spans = {
            key: value for key, value in expected_spans.items() if value
        }
        checked["queries"] += 1
        reference_matches = None
        for name, arm in arms.items():
            counts = arm.count(phrase, tokens)
            if counts != expected:
                failures.append(
                    {"query": phrase, "arm": name, "kind": "count", "expected": expected, "got": counts}
                )
            matches = arm.matches(phrase, tokens)
            if {key: len(value) for key, value in matches.items()} != expected:
                failures.append(
                    {
                        "query": phrase,
                        "arm": name,
                        "kind": "match count",
                        "expected": expected,
                        "got": {key: len(value) for key, value in matches.items()},
                    }
                )
            for key, spans in matches.items():
                revision = corpus.revision(key)
                if tuple(sorted(spans)) != expected_spans.get(key, ()):
                    failures.append(
                        {
                            "query": phrase,
                            "arm": name,
                            "kind": "exact span set",
                            "key": list(key),
                            "expected": expected_spans.get(key, ()),
                            "got": tuple(sorted(spans)),
                        }
                    )
                for start, end in spans:
                    if name == "cdg":
                        # One physical span check per request; other arms are
                        # still validated but are not counted three times.
                        checked["spans"] += 1
                    if tokenizer.token_texts(revision.source[start:end]) != tokens:
                        failures.append(
                            {"query": phrase, "arm": name, "kind": "span", "key": list(key), "span": [start, end]}
                        )
            normalized = {
                key: tuple(sorted(spans)) for key, spans in matches.items() if spans
            }
            if reference_matches is None:
                reference_matches = normalized
            elif normalized != reference_matches:
                failures.append(
                    {"query": phrase, "arm": name, "kind": "cross-arm matches"}
                )
            checked["matches"] += sum(len(value) for value in matches.values())
    return {"checked": checked, "failures": failures}


def time_arm(arm, corpus, blocks: int, seed: int) -> dict:
    rng = random.Random(seed)
    queries = list(corpus.queries)
    # Fixed warm-up before any recorded block.
    for phrase in queries[: min(5, len(queries))]:
        tokens = tokenizer.tokenize_phrase(phrase)
        arm.count(phrase, tokens)
        arm.matches(phrase, tokens)
    count_times: list[float] = []
    match_times: list[float] = []
    evidence_times: list[float] = []
    evidence_spans = []
    for block in range(blocks):
        shuffled = list(queries)
        rng.shuffle(shuffled)
        for phrase in shuffled:
            tokens = tokenizer.tokenize_phrase(phrase)
            started = time.perf_counter_ns()
            arm.count(phrase, tokens)
            count_times.append((time.perf_counter_ns() - started) / 1e6)
            started = time.perf_counter_ns()
            matches = arm.matches(phrase, tokens)
            match_times.append((time.perf_counter_ns() - started) / 1e6)
            if block == 0:
                for key, spans in matches.items():
                    for start, end in spans:
                        evidence_spans.append((key, start, end))
    # Evidence reads use one deterministic set of spans, repeated per block.
    for block in range(blocks):
        for key, start, end in evidence_spans:
            digest = arm.source_digest(key)
            arm.reset_read_stats()
            started = time.perf_counter_ns()
            arm.read_span(digest, start, end)
            evidence_times.append((time.perf_counter_ns() - started) / 1e6)
    return {
        "count_ms": count_times,
        "match_ms": match_times,
        "evidence_ms": evidence_times,
        "evidence_requests": len(evidence_spans) * blocks,
        "summary": {
            "count_mean_ms": statistics.fmean(count_times),
            "count_p50_ms": statistics.median(count_times),
            "match_mean_ms": statistics.fmean(match_times),
            "match_p50_ms": statistics.median(match_times),
            "evidence_mean_ms": statistics.fmean(evidence_times) if evidence_times else None,
            "evidence_p50_ms": statistics.median(evidence_times) if evidence_times else None,
        },
    }


def run_corpus(corpus_name: str, blocks: int, seed: int) -> dict:
    corpus = corpus_module.load(corpus_name)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        builds = build_isolated(corpus_name, root)
        arms = {}
        for name in ARMS:
            if "error" in builds[name]:
                raise RuntimeError(f"{name}: {builds[name]['error']}")
            arms[name] = open_arm(name, corpus, root, build=False)
        try:
            validation = validate(corpus, arms)
            timings = {}
            rng = random.Random(seed)
            order = list(ARMS)
            # Nine paired blocks; arms are visited in a fresh randomized order.
            for block in range(blocks):
                rng.shuffle(order)
                for name in order:
                    if name not in timings:
                        timings[name] = time_arm(arms[name], corpus, 1, seed + block)
                    else:
                        extra = time_arm(arms[name], corpus, 1, seed + block + 1000)
                        timings[name]["count_ms"] += extra["count_ms"]
                        timings[name]["match_ms"] += extra["match_ms"]
                        timings[name]["evidence_ms"] += extra["evidence_ms"]
            for name, result in timings.items():
                result["summary"] = {
                    "count_mean_ms": statistics.fmean(result["count_ms"]),
                    "count_p50_ms": statistics.median(result["count_ms"]),
                    "match_mean_ms": statistics.fmean(result["match_ms"]),
                    "match_p50_ms": statistics.median(result["match_ms"]),
                    "evidence_mean_ms": statistics.fmean(result["evidence_ms"]) if result["evidence_ms"] else None,
                    "evidence_p50_ms": statistics.median(result["evidence_ms"]) if result["evidence_ms"] else None,
                }
            baseline = min(ARMS, key=lambda name: statistics.median(timings[name]["count_ms"]))
            for name in ARMS:
                timings[name]["count_speedup_vs_fastest"] = (
                    statistics.median(timings[baseline]["count_ms"])
                    / statistics.median(timings[name]["count_ms"])
                )
                timings[name]["match_speedup_vs_fastest"] = (
                    statistics.median(timings[baseline]["match_ms"])
                    / statistics.median(timings[name]["match_ms"])
                )
            storage = {name: arms[name].storage() for name in ARMS}
            # Capability checks that cannot be matched by the other arms.
            historical = None
            receipts = None
            cdg = arms["cdg"]
            current_generation = cdg.engine.current_generation
            phrase = corpus.queries[0]
            before = cdg.engine.count_phrase(phrase, Scope.active(generation=current_generation))
            # Reopen the same store writable to add a later generation without
            # changing any earlier pinned result.
            engine_root = cdg.engine.root
            cdg.engine.close()
            from cdg import Engine

            writable = Engine(engine_root, write=True)
            writable.add_revision("history-extra", "r1", b"a history-only revision")
            writable.commit_generation()
            after = writable.count_phrase(phrase, Scope.active(generation=current_generation))
            historical = {
                "pinned_generation": current_generation,
                "count_before": before.total_count,
                "count_after": after.total_count,
                "preserved": before.total_count == after.total_count,
                "new_generation": writable.current_generation,
            }
            receipt = writable.count_phrase(phrase, Scope.active(generation=current_generation), receipt=True)
            report = writable.verify_receipt(receipt.receipt_id)
            receipts = {"issued": receipt.receipt_id is not None, "verified": report["verified"]}
            writable.close()
            cdg.engine = writable
            for arm in arms.values():
                arm.close()
            return {
                "corpus": corpus_module.describe(corpus),
                "builds": builds,
                "validation": validation,
                "timings": timings,
                "storage": storage,
                "capabilities": {
                    "cdg": {"spans": True, "historical": historical, "receipts": receipts},
                    "fts5": {"spans": True, "historical": False, "receipts": False},
                    "gap": {"spans": True, "historical": False, "receipts": False},
                },
            }
        finally:
            for arm in arms.values():
                try:
                    arm.close()
                except Exception:
                    pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpora", default="real_git,bips")
    parser.add_argument("--blocks", type=int, default=9)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = {"blocks": args.blocks, "seed": args.seed, "corpora": {}}
    failed = False
    for corpus_name in [name for name in args.corpora.split(",") if name]:
        try:
            result = run_corpus(corpus_name, args.blocks, args.seed)
        except Exception as exc:
            report["corpora"][corpus_name] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"{corpus_name}: {exc}", file=sys.stderr)
            failed = True
            continue
        report["corpora"][corpus_name] = result
        for name in ARMS:
            timing = result["timings"][name]
            print(
                f"{corpus_name:10s} {name:5s} count p50={timing['summary']['count_p50_ms']:.4f} ms "
                f"match p50={timing['summary']['match_p50_ms']:.4f} ms "
                f"evidence p50={timing['summary']['evidence_p50_ms']:.4f} ms "
                f"storage={result['storage'][name]['durable_bytes']}",
                file=sys.stderr,
            )
        if result["validation"]["failures"]:
            print(f"{corpus_name}: {len(result['validation']['failures'])} validation failures", file=sys.stderr)
            failed = True
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
