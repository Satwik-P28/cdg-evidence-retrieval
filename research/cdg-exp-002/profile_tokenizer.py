#!/usr/bin/env python3
"""CDG-EXP-002: paired, interleaved timing of two tokenizers on the same path.

The engine has no tokenizer switch, so the harness installs a per-instance
replacement for ``Engine._phrase`` on both arms (`harness.install`).  One process
measures both arms on the same store, on the same host, in the same run:

* arm A  harness phrase step -> ``cdg.tokenizer.tokenize_phrase``
* arm B  harness phrase step -> ``cdg.tokenizer_fast.tokenize_phrase``

Every timed query is a triple ``(A, B, A2)`` where ``A2`` is the default arm run
a second time.  ``A/B`` gives the paired speedup and ``A/A2`` gives the null
ratio, which is the noise floor of the pairing itself.  The order of the three
calls alternates per query index so that a position effect cannot favour one
arm.

The schedule matches CDG-EXP-001: ``--repeat`` passes x ``--blocks`` randomised
blocks x 61 queries per process, and several processes are run by the caller.

Usage:
    python research/cdg-exp-002/profile_tokenizer.py --process 1
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

from cdg import Engine, Scope, tokenizer  # noqa: E402
from cdg import tokenizer_fast  # noqa: E402
from harness import install  # noqa: E402
from load_corpus import load_corpus  # noqa: E402

SEED = 20261203
NOW = time.perf_counter_ns


def percentiles(values, points=(50, 95, 99)) -> dict[str, float]:
    ordered = sorted(values)
    out = {}
    for point in points:
        index = min(len(ordered) - 1, int(round(point / 100 * (len(ordered) - 1))))
        out[f"p{point}"] = ordered[index] / 1000.0
    return out


def run_block(engine_a, engine_b, queries, repeat_index: int, block_index: int, seed: int):
    order = list(queries)
    random.Random(seed + repeat_index * 1000 + block_index).shuffle(order)
    pairs = []
    for index, phrase in enumerate(order):
        if index % 2 == 0:
            started = NOW()
            result_a = engine_a.count_phrase(phrase, Scope.active())
            a = NOW() - started
            started = NOW()
            result_b = engine_b.count_phrase(phrase, Scope.active())
            b = NOW() - started
            started = NOW()
            result_a2 = engine_a.count_phrase(phrase, Scope.active())
            a2 = NOW() - started
        else:
            started = NOW()
            result_a2 = engine_a.count_phrase(phrase, Scope.active())
            a2 = NOW() - started
            started = NOW()
            result_b = engine_b.count_phrase(phrase, Scope.active())
            b = NOW() - started
            started = NOW()
            result_a = engine_a.count_phrase(phrase, Scope.active())
            a = NOW() - started
        if not (
            result_a.total_count == result_b.total_count == result_a2.total_count
            and result_a.entries == result_b.entries == result_a2.entries
        ):
            raise SystemExit(f"the two arms disagree on the answer for {phrase!r}")
        pairs.append({"query": phrase, "a_ns": a, "b_ns": b, "a2_ns": a2})
    return pairs


def run_phrase_block(queries, index, repeat_index: int, block_index: int, seed: int):
    """Standalone tokenizer cost, paired and interleaved the same way.

    ``standalone`` is ``tokenize_phrase`` alone; ``part`` is the whole
    ``Engine._phrase`` measurement (tokenize + vocabulary-id tuple).
    """

    order = list(queries)
    random.Random(seed + 77 + repeat_index * 1000 + block_index).shuffle(order)
    rows = []
    for i, phrase in enumerate(order):
        if i % 2 == 0:
            started = NOW()
            tokens_d = tokenizer.tokenize_phrase(phrase)
            standalone_d = NOW() - started
            started = NOW()
            tokens_c = tokenizer_fast.tokenize_phrase(phrase)
            standalone_c = NOW() - started
            started = NOW()
            tokens_d2 = tokenizer.tokenize_phrase(phrase)
            standalone_d2 = NOW() - started
        else:
            started = NOW()
            tokens_d2 = tokenizer.tokenize_phrase(phrase)
            standalone_d2 = NOW() - started
            started = NOW()
            tokens_c = tokenizer_fast.tokenize_phrase(phrase)
            standalone_c = NOW() - started
            started = NOW()
            tokens_d = tokenizer.tokenize_phrase(phrase)
            standalone_d = NOW() - started
        if not tokens_d == tokens_c == tokens_d2:
            raise SystemExit(f"phrase tokens differ for {phrase!r}")
        started = NOW()
        ids_d = tuple(index.get(token, -1) for token in tokens_d)
        part_d = NOW() - started
        started = NOW()
        ids_c = tuple(index.get(token, -1) for token in tokens_c)
        part_c = NOW() - started
        started = NOW()
        ids_d2 = tuple(index.get(token, -1) for token in tokens_d2)
        part_d2 = NOW() - started
        if not ids_d == ids_c == ids_d2:
            raise SystemExit(f"phrase token ids differ for {phrase!r}")
        rows.append(
            {
                "query": phrase,
                "standalone_ns": [standalone_d, standalone_c, standalone_d2],
                "part_ns": [standalone_d + part_d, standalone_c + part_c, standalone_d2 + part_d2],
            }
        )
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--process", type=int, default=1)
    parser.add_argument("--blocks", type=int, default=5)
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    out = args.out or (HERE / "results" / f"paired-{args.process}.json")

    corpus, manifest = load_corpus()
    queries = list(corpus.queries)
    print(
        f"process {args.process}: {len(corpus.revisions)} revisions, "
        f"{len(corpus.active)} active, {len(queries)} queries",
        file=sys.stderr,
    )

    runs = []
    with tempfile.TemporaryDirectory(prefix=f"cdg-exp002-p{args.process}-") as temporary:
        root = Path(temporary)
        started = NOW()
        builder = Engine(root, write=True, source_mode="cdc", source_frame_size=4096)
        for revision in corpus.revisions:
            builder.add_revision(revision.document_id, revision.revision_id, revision.source)
        generation = builder.commit_generation()
        build_ms = (NOW() - started) / 1e6
        builder.close()

        engine_a = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
        engine_b = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
        if engine_a._vocab_list != engine_b._vocab_list:
            raise SystemExit("the two engines opened different vocabularies")

        # The replacement must reproduce the engine's own phrase step first.
        reference = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
        install(engine_a, tokenizer.tokenize_phrase)
        install(engine_b, tokenizer_fast.tokenize_phrase)
        for phrase in queries:
            expected = reference._phrase(phrase)
            if engine_a._phrase(phrase) != expected or engine_b._phrase(phrase) != expected:
                raise SystemExit(f"harness phrase step differs from the engine: {phrase!r}")
        reference.close()

        # Warm both frame caches so every timed call is the warm steady state the
        # CDG-EXP-001 decomposition measured.
        for engine in (engine_a, engine_b):
            for _ in range(2):
                for phrase in queries:
                    engine.count_phrase(phrase, Scope.active())

        index = engine_a._vocab_index
        for repeat in range(args.repeat):
            pairs = []
            phrase_rows = []
            for block in range(args.blocks):
                pairs.extend(run_block(engine_a, engine_b, queries, repeat, block, args.seed))
                phrase_rows.extend(run_phrase_block(queries, index, repeat, block, args.seed))
            a = [row["a_ns"] for row in pairs]
            b = [row["b_ns"] for row in pairs]
            a2 = [row["a2_ns"] for row in pairs]
            ratios = [row["a_ns"] / row["b_ns"] for row in pairs]
            null_ratios = [row["a_ns"] / row["a2_ns"] for row in pairs]
            standalone = {
                "default": [row["standalone_ns"][0] for row in phrase_rows],
                "candidate": [row["standalone_ns"][1] for row in phrase_rows],
                "default_repeat": [row["standalone_ns"][2] for row in phrase_rows],
            }
            part = {
                "default": [row["part_ns"][0] for row in phrase_rows],
                "candidate": [row["part_ns"][1] for row in phrase_rows],
                "default_repeat": [row["part_ns"][2] for row in phrase_rows],
            }
            runs.append(
                {
                    "repeat": repeat,
                    "count_phrase": {
                        "queries": len(pairs),
                        "p50_us": percentiles(a)["p50"],
                        "p50_us_candidate": percentiles(b)["p50"],
                        "p50_us_default_repeat": percentiles(a2)["p50"],
                        "mean_us": statistics.fmean(a) / 1000.0,
                        "mean_us_candidate": statistics.fmean(b) / 1000.0,
                        "speedup_median": statistics.median(ratios),
                        "speedup_mean": statistics.fmean(ratios),
                        "speedup_min": min(ratios),
                        "speedup_max": max(ratios),
                        "null_median": statistics.median(null_ratios),
                        "null_mean": statistics.fmean(null_ratios),
                        "null_min": min(null_ratios),
                        "null_max": max(null_ratios),
                    },
                    "standalone_tokenizer": {
                        "default_median_us": statistics.median(standalone["default"]) / 1000.0,
                        "candidate_median_us": statistics.median(standalone["candidate"]) / 1000.0,
                        "default_mean_us": statistics.fmean(standalone["default"]) / 1000.0,
                        "candidate_mean_us": statistics.fmean(standalone["candidate"]) / 1000.0,
                        "speedup_median": statistics.median(
                            d / c
                            for d, c in zip(standalone["default"], standalone["candidate"], strict=True)
                        ),
                        "null_median": statistics.median(
                            d / d2
                            for d, d2 in zip(
                                standalone["default"], standalone["default_repeat"], strict=True
                            )
                        ),
                    },
                    "phrase_part": {
                        "default_median_us": statistics.median(part["default"]) / 1000.0,
                        "candidate_median_us": statistics.median(part["candidate"]) / 1000.0,
                        "default_mean_us": statistics.fmean(part["default"]) / 1000.0,
                        "candidate_mean_us": statistics.fmean(part["candidate"]) / 1000.0,
                        "speedup_median": statistics.median(
                            d / c for d, c in zip(part["default"], part["candidate"], strict=True)
                        ),
                        "null_median": statistics.median(
                            d / d2 for d, d2 in zip(part["default"], part["default_repeat"], strict=True)
                        ),
                    },
                }
            )
            print(
                f"process {args.process} repeat {repeat}: "
                f"A p50 {percentiles(a)['p50']:.3f} us, B p50 {percentiles(b)['p50']:.3f} us, "
                f"paired speedup median {statistics.median(ratios):.4f}x, "
                f"A/A2 null {statistics.median(null_ratios):.4f}x",
                file=sys.stderr,
            )
        engine_a.close()
        engine_b.close()

    result = {
        "process": args.process,
        "schedule": {
            "blocks": args.blocks,
            "repeat": args.repeat,
            "seed": args.seed,
            "queries_per_process_per_arm": args.blocks * args.repeat * len(queries),
        },
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "python": platform.python_version(),
            "cpus": __import__("os").cpu_count(),
            "tokenizer_fingerprint": tokenizer.fingerprint(),
        },
        "corpus": {
            "revisions": len(corpus.revisions),
            "queries": len(queries),
            "corpus_file_sha256": manifest["corpus_file_sha256"],
        },
        "build_ms": build_ms,
        "generation": generation,
        "runs": runs,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
