"""Open parent-built archives with the head engine, across store configurations."""
import tempfile
from pathlib import Path

from cdg import Engine
from cdg.compressed_store import MODES

A1 = b"red green blue green"
A2 = b"blue red"
B1 = b"green green"
LONG = ("alpha bravo charlie delta echo foxtrot " * 30).encode("utf-8")


def build(path, **kwargs):
    engine = Engine(path, write=True, **kwargs)
    engine.add_revision("alpha", "a1", A1)
    engine.add_revision("beta", "b1", B1)
    engine.add_revision("alpha", "a2", A2)
    engine.add_revision("gamma", "g1", LONG)
    engine.add_revision("gamma", "g2", LONG + b" zulu")
    engine.commit_generation()
    engine.add_deletion("beta", "b2")
    engine.commit_generation()
    engine.close()


configs = [("raw", {})]
for mode in sorted(MODES):
    configs.append((f"mode={mode}", {"source_mode": mode}))
configs.append(("shared", {"shared_index": True}))
configs.append(("compact", {"shared_index": True, "compact_shared": True}))
configs.append(("compact+threshold", {"shared_index": True, "compact_shared": True, "compact_threshold": 0.5}))
configs.append(("blocked", {"frame_block_size": 64}))
configs.append(("cache", {"query_cache": True, "reference_cache": False}))

failures = 0
for name, kwargs in configs:
    root = Path(tempfile.mkdtemp(prefix="compat-")) / "engine"
    try:
        build(root, **kwargs)
        reader = Engine(root, write=False)
        spans = reader.find_matches("green", __import__("cdg").Scope.active(generation=1))
        reader.close()
        print(f"{name}: OK ({len(spans)} matches)")
    except Exception as exc:  # noqa: BLE001
        failures += 1
        print(f"{name}: FAILED {type(exc).__name__}: {exc}")
print("failures:", failures)
