#!/usr/bin/env python3
"""Measure the repaired shared-reference representations.

Three real persisted engines are compared: full positional, additive shared
(full frames plus corrections), and compact shared (reference frame plus
alignment/local postings, no non-reference frames).  All use CDC-4096 source
storage so source cost is held constant.
"""

from __future__ import annotations

import argparse
import json
import random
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
from cdg import Engine, Scope, tokenizer  # noqa: E402

CONFIGS = (
    ("positional", {}),
    ("shared_additive", {"shared_index": True}),
    ("shared_compact", {"shared_index": True, "compact_shared": True}),
)


def _build(corpus, root: Path, kwargs):
    started = time.perf_counter_ns()
    engine = Engine(
        root,
        write=True,
        source_mode="cdc",
        source_frame_size=4096,
        **kwargs,
    )
    for revision in corpus.revisions:
        engine.add_revision(revision.document_id, revision.revision_id, revision.source)
    engine.commit_generation()
    build_ms = (time.perf_counter_ns() - started) / 1e6
    return engine, build_ms


def _time(engine, corpus, blocks: int, seed: int) -> dict:
    rng = random.Random(seed)
    queries = list(corpus.queries)
    for phrase in queries[:5]:
        engine.count_phrase(phrase, Scope.active())
    count_times = []
    match_times = []
    evidence_times = []
    spans = []
    for block in range(blocks):
        shuffled = list(queries)
        rng.shuffle(shuffled)
        for phrase in shuffled:
            start = time.perf_counter_ns()
            engine.count_phrase(phrase, Scope.active())
            count_times.append((time.perf_counter_ns() - start) / 1e6)
            start = time.perf_counter_ns()
            found = engine.find_matches(phrase, Scope.active())
            match_times.append((time.perf_counter_ns() - start) / 1e6)
            if block == 0:
                for match in found:
                    for span in match.byte_spans:
                        spans.append((match.source_sha256, *span))
    for digest, start_byte, end_byte in spans:
        engine.reset_source_read_stats()
        start = time.perf_counter_ns()
        engine.source_span(digest, start_byte, end_byte)
        evidence_times.append((time.perf_counter_ns() - start) / 1e6)
    return {
        "count_ms": count_times,
        "match_ms": match_times,
        "evidence_ms": evidence_times,
        "summary": {
            "count_p50_ms": statistics.median(count_times),
            "count_mean_ms": statistics.fmean(count_times),
            "match_p50_ms": statistics.median(match_times),
            "match_mean_ms": statistics.fmean(match_times),
            "evidence_p50_ms": statistics.median(evidence_times) if evidence_times else None,
            "evidence_mean_ms": statistics.fmean(evidence_times) if evidence_times else None,
        },
    }


def run(corpus_name: str, blocks: int, seed: int) -> dict:
    corpus = corpus_module.load(corpus_name)
    active = set(corpus.active)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        result = {"corpus": corpus_module.describe(corpus), "configs": {}}
        engines = {}
        for name, kwargs in CONFIGS:
            engine, build_ms = _build(corpus, root / name, kwargs)
            reopened = time.perf_counter_ns()
            engine.close()
            engine = Engine(root / name, write=False)
            reopen_ms = (time.perf_counter_ns() - reopened) / 1e6
            # Correctness before timing.
            for phrase in corpus.queries:
                tokens = tokenizer.tokenize_phrase(phrase)
                got = engine.count_phrase(phrase, Scope.active()).total_count
                expected = sum(
                    oracle.count_occurrences(revision.tokens, tokens)
                    for revision in corpus.revisions
                    if revision.key in active
                )
                if got != expected:
                    raise AssertionError(f"{name} count mismatch for {phrase!r}: {got} != {expected}")
                if name != "positional":
                    for phrase2 in corpus.queries[:10]:
                        engine.count_phrase(phrase2, Scope.active(), strategy="shared")
            timing = _time(engine, corpus, blocks, seed)
            stats = engine.storage_stats()
            result["configs"][name] = {
                "build_ms": build_ms,
                "reopen_ms": reopen_ms,
                "storage": {
                    "durable_bytes": stats.durable_bytes,
                    "serialized_index_bytes": stats.serialized_index_bytes,
                    "components": dict(stats.components),
                },
                "timing": timing,
            }
            engines[name] = engine
        for engine in engines.values():
            engine.close()
        positional = result["configs"]["positional"]
        for name in result["configs"]:
            config = result["configs"][name]
            config["storage_reduction_vs_positional"] = (
                1.0 - config["storage"]["durable_bytes"] / positional["storage"]["durable_bytes"]
            )
            config["count_slowdown_vs_positional"] = (
                config["timing"]["summary"]["count_p50_ms"]
                / positional["timing"]["summary"]["count_p50_ms"]
            )
        return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpora", default="real_git,bips")
    parser.add_argument("--blocks", type=int, default=9)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = {"blocks": args.blocks, "seed": args.seed, "corpora": {}}
    failed = False
    for name in [item for item in args.corpora.split(",") if item]:
        try:
            report["corpora"][name] = run(name, args.blocks, args.seed)
        except Exception as exc:
            report["corpora"][name] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"{name}: {exc}", file=sys.stderr)
            failed = True
            continue
        for config, values in report["corpora"][name]["configs"].items():
            print(
                f"{name:10s} {config:16s} count p50={values['timing']['summary']['count_p50_ms']:.4f} "
                f"match p50={values['timing']['summary']['match_p50_ms']:.4f} "
                f"storage={values['storage']['durable_bytes']} "
                f"red={values['storage_reduction_vs_positional']:.3f}",
                file=sys.stderr,
            )
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
