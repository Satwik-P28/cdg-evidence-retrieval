#!/usr/bin/env python3
"""Storage-only variants: frame checkpoints and compressed source payloads.

This is deliberately **not** a query benchmark.  It re-encodes the persisted
positional frames with several checkpoint block sizes and measures the effect
on index bytes, and it compresses the source pack to project a compressed-source
total.  The compressed-source projection is not a query-capable representation
and must not be reported as a baseline.
"""

from __future__ import annotations

import argparse
import json
import lzma
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import corpus as corpus_module  # noqa: E402

from cdg import Engine  # noqa: E402
from cdg.postings import decode_frame, encode_frame  # noqa: E402

try:  # optional; the report records which codec was available
    import zstandard as _zstandard
except ImportError:  # pragma: no cover - system interpreter
    _zstandard = None

BLOCK_SIZES = (0, 16, 32, 64, 128)


def measure(corpus_name: str) -> dict:
    corpus = corpus_module.load(corpus_name)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / "engine"
        engine = Engine(root, write=True)
        for revision in corpus.revisions:
            engine.add_revision(revision.document_id, revision.revision_id, revision.source)
        engine.commit_generation()
        stats = engine.storage_stats().as_dict()
        engine.close()

        frames = []
        for path in sorted((root / "frames").rglob("*.bin")):
            frames.append(decode_frame(path.read_bytes()))
        checkpoints = {}
        for block_size in BLOCK_SIZES:
            checkpoints[str(block_size)] = sum(
                len(
                    encode_frame(
                        frame.positions,
                        frame.spans,
                        frame.n_tokens,
                        block_size=block_size,
                    )
                )
                for frame in frames
            )

        source_pack = (root / "sources.pack").read_bytes()
        codecs = {"lzma": len(lzma.compress(source_pack, preset=6))}
        if _zstandard is not None:
            codecs["zstandard"] = len(_zstandard.ZstdCompressor(level=19).compress(source_pack))
        base = stats["components"]
        fixed = base["vocabulary"] + base["manifest"]
        return {
            "corpus": corpus_module.describe(corpus),
            "components": base,
            "frames_by_block_size": checkpoints,
            "compressed_sources": codecs,
            "source_pack_bytes": len(source_pack),
            "projected_total": {
                codec: checkpoints["0"] + size + fixed for codec, size in codecs.items()
            },
            "note": "storage-only; compressed sources are not query-capable here",
        }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpora", default="real_git,synthetic_append,synthetic_replace,synthetic_adversarial")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    report = {
        "codecs": {"lzma": True, "zstandard": _zstandard is not None},
        "corpora": {
            name: measure(name) for name in args.corpora.split(",") if name
        },
    }
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
