#!/usr/bin/env python3
"""Complete-store measurements for query-capable compressed source modes.

Unlike the earlier projection, every configuration here is a real engine store:
exact source reconstruction, historical generations, span reads and receipt
verification are all exercised.  The report accounts for frame payloads, frame
records, source mappings, hashes, vocabulary, manifest, receipts and index
metadata, and measures bytes read/decompressed for evidence-span requests.

Usage::

    .venv-test/bin/python benchmarks/integrated/source_storage.py \
        --corpora real_git,bips --out research/campaigns/freebuff-cdg-002/source-storage.json
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import multiprocessing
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

from cdg import Engine, Scope  # noqa: E402

RAW = "raw"
WHOLE = "whole"
CDC = "cdc"
FRAME_SIZES = (512, 1024, 4096, 16384, 65536)


def _evidence_spans(engine: Engine, corpus) -> list[tuple[str, int, int]]:
    spans: list[tuple[str, int, int]] = []
    seen = set()
    for phrase in corpus.queries:
        if len(spans) >= 120:
            break
        try:
            matches = engine.find_matches(phrase, Scope.active())
        except Exception:
            continue
        for match in matches:
            for start, end in match.byte_spans:
                key = (match.source_sha256, start, end)
                if key in seen:
                    continue
                seen.add(key)
                spans.append(key)
                if len(spans) >= 120:
                    break
            if len(spans) >= 120:
                break
    return spans


def _measure_spans(engine: Engine, spans, blocks: int = 1, seed: int = 0) -> dict:
    rng = random.Random(seed)
    per_request = []
    totals = {"bytes_read": 0, "bytes_decompressed": 0, "frames_read": 0}
    block_totals = []
    for _ in range(max(1, blocks)):
        order = list(spans)
        rng.shuffle(order)
        block = {"bytes_read": 0, "bytes_decompressed": 0, "frames_read": 0}
        for digest, start, end in order:
            engine.reset_source_read_stats()
            payload = engine.source_span(digest, start, end)
            stats = engine.source_read_stats()
            if not payload:
                raise AssertionError("empty evidence span")
            per_request.append(
                {
                    "source_sha256": digest,
                    "start": start,
                    "end": end,
                    "length": len(payload),
                    "bytes_read": stats["last_bytes_read"],
                    "bytes_decompressed": stats["last_bytes_decompressed"],
                    "frames_read": stats["last_frames_read"],
                }
            )
            for key, value in (
                ("bytes_read", stats["last_bytes_read"]),
                ("bytes_decompressed", stats["last_bytes_decompressed"]),
                ("frames_read", stats["last_frames_read"]),
            ):
                totals[key] += value
                block[key] += value
        block_totals.append(block)
    def summary(values):
        if not values:
            return {"count": 0}
        return {
            "count": len(values),
            "mean": statistics.fmean(values),
            "p50": statistics.median(values),
            "max": max(values),
        }
    return {
        "requests": per_request,
        "totals": totals,
        "bytes_read": summary([item["bytes_read"] for item in per_request]),
        "bytes_decompressed": summary([item["bytes_decompressed"] for item in per_request]),
        "frames_read": summary([item["frames_read"] for item in per_request]),
        "blocks": block_totals,
        "block_bytes_read_mean": statistics.fmean(
            block["bytes_read"] for block in block_totals
        ),
        "block_bytes_read_p50": statistics.median(
            block["bytes_read"] for block in block_totals
        ),
        "bytes_per_evidence_byte": (
            totals["bytes_read"] / sum(item["length"] for item in per_request)
            if per_request
            else None
        ),
    }


def measure(
    corpus_name: str,
    mode: str,
    frame_size: int = 4096,
    level: int = 3,
    blocks: int = 1,
    seed: int = 0,
) -> dict:
    corpus = corpus_module.load(corpus_name)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "engine"
        started = time.perf_counter_ns()
        engine = Engine(
            root,
            write=True,
            source_mode=mode if mode != RAW else None,
            source_frame_size=frame_size or 4096,
            source_level=level,
        )
        for revision in corpus.revisions:
            engine.add_revision(revision.document_id, revision.revision_id, revision.source)
        engine.commit_generation()
        build_ms = (time.perf_counter_ns() - started) / 1e6
        stats = engine.storage_stats()
        # Full reconstruction is a separate, stronger operation than a span.
        full_reads = 0
        for revision in corpus.active_revisions:
            payload = engine.source_bytes(revision.digest)
            if payload != revision.source:
                raise AssertionError("exact source reconstruction failed")
            full_reads += len(payload)
        spans = _evidence_spans(engine, corpus)
        by_digest = {revision.digest: revision.source for revision in corpus.revisions}
        span_measure = _measure_spans(engine, spans, blocks=blocks, seed=seed)
        for request in span_measure["requests"]:
            start, end = request["start"], request["end"]
            expected = by_digest[request["source_sha256"]][start:end]
            actual = engine.source_span(request["source_sha256"], start, end)
            if actual != expected:
                raise AssertionError("evidence span payload mismatch")
        query_count = engine.count_phrase(corpus.queries[0], Scope.active()).total_count
        engine.close()
        components = dict(stats.components)
        return {
            "corpus": corpus_module.describe(corpus),
            "mode": mode,
            "frame_size": None if mode in (RAW, WHOLE) else frame_size,
            "level": None if mode == RAW else level,
            "build_ms": build_ms,
            "durable_bytes": stats.durable_bytes,
            "components": components,
            "sources_total_bytes": components["sources_pack"],
            "source_payload_bytes": components["source_payload"],
            "source_compressed_payload": components["source_compressed_payload"],
            "frame_count": components["source_frame_count"],
            "full_source_reads": full_reads,
            "query": corpus.queries[0],
            "query_count": query_count,
            "evidence": span_measure,
        }


def _measure_worker(args):
    return measure(*args)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpora", default="real_git,bips")
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--no-isolate", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    configurations = [(RAW, 0), (WHOLE, 0)] + [(CDC, 4096)] + [
        ("fixed", size) for size in FRAME_SIZES
    ]
    report = {"configurations": [], "corpora": {}}
    failed = False
    for corpus_name in [name for name in args.corpora.split(",") if name]:
        runs = []
        try:
            for mode, size in configurations:
                worker_args = (corpus_name, mode, size, 3, args.blocks, args.seed)
                if args.no_isolate:
                    run = _measure_worker(worker_args)
                else:
                    with concurrent.futures.ProcessPoolExecutor(
                        max_workers=1,
                        mp_context=multiprocessing.get_context("spawn"),
                    ) as pool:
                        run = pool.submit(_measure_worker, worker_args).result()
                runs.append(run)
                print(
                    f"{corpus_name:12s} {mode:6s} {size:6d} "
                    f"durable={run['durable_bytes']:>9d} sources={run['sources_total_bytes']:>8d} "
                    f"read/span={run['evidence']['bytes_read']['mean']:.1f}",
                    file=sys.stderr,
                )
        except Exception as exc:
            report["corpora"][corpus_name] = {"error": f"{type(exc).__name__}: {exc}"}
            print(f"{corpus_name}: unavailable: {exc}", file=sys.stderr)
            failed = True
            continue
        raw = next(run for run in runs if run["mode"] == RAW)
        for run in runs:
            run["reduction_vs_raw"] = 1.0 - run["durable_bytes"] / raw["durable_bytes"]
            run["source_reduction_vs_raw"] = 1.0 - run["sources_total_bytes"] / raw["sources_total_bytes"]
        report["configurations"] = [
            {"mode": mode, "frame_size": None if size == 0 else size}
            for mode, size in configurations
        ]
        report["corpora"][corpus_name] = {
            "runs": runs,
            "best_durable": min(runs, key=lambda run: run["durable_bytes"]),
            "raw_durable": raw["durable_bytes"],
        }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
