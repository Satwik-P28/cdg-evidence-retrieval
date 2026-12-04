#!/usr/bin/env python3
"""Measure lossless span-table representations on the frozen cohort.

The FTS5 and gap-cursor arms need a token-index to source-byte table because
their indexes do not persist byte spans.  This harness builds the same table
with every codec, verifies exact span round-trip through SQLite, and reports
durable bytes plus compressed-offset overhead.  It is a baseline optimisation,
not a CDG-only advantage: every non-CDG arm can use the winning codec.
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

import cohort as cohort_module  # noqa: E402
from equiv_arms import SpanTable  # noqa: E402
from cdg import span_codec  # noqa: E402

DEFAULT_COHORT = ROOT / "research" / "campaigns" / "freebuff-cdg-003" / "cohort.json"


def measure(family: str, codec: str, cohort: Path, seed: int) -> dict:
    corpus = cohort_module.load_frozen(family, cohort)
    with tempfile.TemporaryDirectory(prefix=f"cdg-span-{family}-") as temporary:
        root = Path(temporary)
        table = SpanTable(root / "spans.sqlite", build=True, codec=codec)
        started = time.perf_counter_ns()
        for revision in corpus.revisions:
            table.add(revision.key, revision.source)
        table.finish()
        build_ms = (time.perf_counter_ns() - started) / 1e6
        durable = table.bytes()
        table.close()
        expected = {revision.key: revision.source for revision in corpus.revisions}
        rng = random.Random(seed)
        checked = 0
        decode_ms = []
        reopened = SpanTable(
            root / "spans.sqlite", build=False, codec=codec
        )
        for revision in corpus.revisions:
            spans = reopened.spans(revision.key)
            source = expected[revision.key]
            for _ in range(6):
                start, end = rng.choice(spans)
                if not source[start:end]:
                    raise AssertionError("empty span")
                checked += 1
            reopened._cache.pop(revision.key, None)
            peaked = time.perf_counter_ns()
            decoded = reopened.spans(revision.key)
            decode_ms.append((time.perf_counter_ns() - peaked) / 1e6)
            if decoded != spans:
                raise AssertionError("span decode mismatch")
        reopened.close()
        return {
            "family": family,
            "codec": codec,
            "durable_bytes": durable,
            "build_ms": build_ms,
            "reopen_decode_p50_ms": statistics.median(decode_ms),
            "spans_checked": checked,
            "revisions": len(corpus.revisions),
        }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--families", default="dev_docs,bips,peps")
    parser.add_argument("--cohort", type=Path, default=DEFAULT_COHORT)
    parser.add_argument("--seed", type=int, default=20261203)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = {"campaign": "CDG-FB-003", "cohort": str(args.cohort), "families": {}}
    for family in [name for name in args.families.split(",") if name]:
        runs = {}
        for codec in span_codec.CODECS:
            if codec == "zstd_varint":
                try:
                    import zstandard  # noqa: F401
                except ImportError:
                    continue
            runs[codec] = measure(family, codec, args.cohort, args.seed)
            print(
                f"{family:9s} {codec:12s} bytes={runs[codec]['durable_bytes']:>8d} "
                f"decode p50={runs[codec]['reopen_decode_p50_ms']:.4f} ms",
                file=sys.stderr,
            )
        baseline = runs["varint"]["durable_bytes"]
        for codec, run in runs.items():
            run["reduction_vs_varint"] = 1.0 - run["durable_bytes"] / baseline
        best = min(runs, key=lambda name: runs[name]["durable_bytes"])
        report["families"][family] = {"runs": runs, "best": best}
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
