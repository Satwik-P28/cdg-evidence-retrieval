"""Measure the open-time cost the head check adds: tokenize every source per open."""
import json
import os
import statistics
import tempfile
import time
from pathlib import Path

from cdg import Engine, tokenizer

N_REVISIONS = int(os.environ.get("N", "300"))
WORDS = "alpha bravo charlie delta echo foxtrot golf hotel india juliet " * 40


def build():
    base = Path(tempfile.mkdtemp(prefix="cost-"))
    root = base / "engine"
    engine = Engine(root, write=True)
    for index in range(N_REVISIONS):
        engine.add_revision(f"doc{index:04d}", "r1", (WORDS + f" tail{index} ").encode("utf-8"))
    engine.commit_generation()
    engine.close()
    return root


root = build()
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
sources = sorted(
    {
        record["source_sha256"]
        for document in manifest["documents"].values()
        for record in document["revisions"]
    }
)

times = []
for _ in range(5):
    started = time.perf_counter()
    reader = Engine(root, write=False)
    times.append(time.perf_counter() - started)
    reader.close()

reader = Engine(root, write=False)
payloads = [reader.source_bytes(digest) for digest in sources]
reader.close()

started = time.perf_counter()
for payload in payloads:
    tokenizer.tokenize(payload)
tokenizing = time.perf_counter() - started

print("revisions:", N_REVISIONS)
print("unique sources:", len(sources))
print("total source bytes:", sum(len(payload) for payload in payloads))
print("open seconds:", [round(value, 4) for value in times])
print("median open seconds:", round(statistics.median(times), 4))
print("tokenize-all seconds (per open cost added):", round(tokenizing, 4))
