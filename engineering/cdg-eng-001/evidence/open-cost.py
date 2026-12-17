"""Measure the open-time source-digest check and the token cache's memory.

Copy this file into an export of the tested commit and run it with the venv that
has zstandard:

    git archive <commit> | tar -x -C /tmp/cdgexp
    cp engineering/cdg-eng-001/evidence/open-cost.py /tmp/cdgexp/cost.py
    cd /tmp/cdgexp && PYTHONPATH=. /tmp/venv/bin/python cost.py

It prints one flat log.  Nothing here is part of the engine; it is the probe that
produced this directory's open-cost.txt at commit 5ce9de3.
"""

from __future__ import annotations

import hashlib
import platform
import shutil
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cdg  # noqa: E402
from cdg import Engine, Scope  # noqa: E402
from cdg import tokenizer  # noqa: E402

WORDS = (b"alpha beta gamma delta epsilon zeta eta theta",)
UNIT = b"alpha beta gamma delta "
CORPUS_BYTES = 4_190_000
REVISIONS = 4
OPENS = 6


def build(root: Path, mode: str) -> list[str]:
    """Build one generation over ``REVISIONS`` documents of equal size."""
    per = CORPUS_BYTES // REVISIONS
    size = len(WORDS[0] + b" ")
    body = (WORDS[0] + b" ") * (per // size)
    for index in range(8):
        body += (b"marker%d " % index) * 1
    engine = Engine(
        root,
        write=True,
        source_mode=mode,
        source_frame_size=4096,
    )
    digests = []
    for index in range(REVISIONS):
        source = body[:-1] + b"%d " % index
        engine.add_revision(f"doc{index}", "r1", source)
        digests.append(hashlib.sha256(source).hexdigest())
    engine.commit_generation()
    engine.close()
    return digests


def corpus_bytes(root: Path) -> int:
    engine = Engine(root, write=False)
    try:
        total = 0
        for digest in {record["source_sha256"] for record in engine._records.values()}:
            total += len(engine.source_bytes(digest))
        return total
    finally:
        engine.close()


def open_time(root: Path, check: bool) -> float:
    original = Engine._check_revision_source_digests
    if not check:
        Engine._check_revision_source_digests = lambda self: None
    try:
        best = None
        for _ in range(OPENS):
            start = time.perf_counter()
            engine = Engine(root, write=False)
            elapsed = time.perf_counter() - start
            engine.close()
            best = elapsed if best is None else min(best, elapsed)
        return best
    finally:
        Engine._check_revision_source_digests = original


def main() -> None:
    print(f"# python: {platform.python_version()}  platform: {platform.platform()}")
    print(f"# cdg module: {Path(cdg.__file__).resolve()}")
    print(f"# corpus bytes per archive: target {CORPUS_BYTES}, revisions {REVISIONS}")
    print(f"# opens per figure: {OPENS}, minimum reported")
    temporary = Path(tempfile.mkdtemp(prefix="cdg-cost-"))
    try:
        for mode in ("raw", "fixed"):
            root = temporary / mode
            digests = build(root, mode)
            total = corpus_bytes(root)
            print(f"\n## mode={mode} frame_size=4096 sources={len(digests)} "
                  f"revisions={REVISIONS} bytes={total}")
            head = open_time(root, True)
            without = open_time(root, False)
            print(f"open_head_min6_s={head:.4f}")
            print(f"open_without_check_min6_s={without:.4f}")
            print(f"marginal_s={head - without:.4f}")
            print(f"open_head_s_per_mb={head / (total / 1_000_000):.4f}")
            print(f"marginal_s_per_mb={(head - without) / (total / 1_000_000):.4f}")

        # Memory: one 4.19 MB source in one revision, raw store.
        root = temporary / "memory"
        source = (WORDS[0] + b" ") * (CORPUS_BYTES // len(WORDS[0] + b" "))
        engine = Engine(root, write=True)
        engine.add_revision("doc", "r1", source)
        engine.commit_generation()
        engine.close()
        tokens = len(tokenizer.tokenize(source))
        print(f"\n## memory mode=raw sources=1 revisions=1 bytes={len(source)} "
              f"tokens={tokens} bytes_per_token={len(source) / tokens:.2f}")
        tracemalloc.start()
        base, base_peak = tracemalloc.get_traced_memory()
        reader = Engine(root, write=False)
        after_open, open_peak = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        reader.find_matches("alpha", Scope.active())
        after_read, read_peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        reader.close()
        print(f"open_peak_bytes={open_peak - base}")
        print(f"read_peak_bytes={read_peak - after_open}")
        print(f"read_retained_bytes={after_read - after_open}")
        print(f"retained_bytes_per_source_mb={(after_read - after_open) / (len(source) / 1_000_000):.1f}")
    finally:
        shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main()
