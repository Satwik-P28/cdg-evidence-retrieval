"""R219B: build every positional variant (with frequency headers) for one corpus."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import positions as P  # noqa: E402

VARIANTS = [
    ("pos-A", "A", 8), ("pos-B", "B", 8), ("pos-C", "C", 8),
    ("pos-D", "D", 8), ("pos-F", "F", 8), ("pos-G", "G", 8),
    ("pos-H", "H", 8), ("pos-I", "I", 8),
    ("pos-E8", "E", 8), ("pos-E4", "E", 4), ("pos-E2", "E", 2),
    ("pos-J8", "J", 8), ("pos-J4", "J", 4), ("pos-J2", "J", 2),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--variants", default=None,
                    help="comma-separated variant names (default: all)")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    wanted = set(a.variants.split(",")) if a.variants else None
    report = dict(corpus=Path(a.corpus).stem, source_bytes=Path(a.corpus).stat().st_size,
                  variants={})
    for name, arm, checkpoint in VARIANTS:
        if wanted and name not in wanted:
            continue
        path = out / (name + ".sqlite")
        stats = P.build(a.corpus, path, arm, checkpoint=checkpoint, tf_header=True)
        stats["components"] = P.component_bytes(path)
        report["variants"][name] = stats
        print(name, arm, checkpoint, stats["bytes"], flush=True)
    (out / ("variants-%s.json" % report["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")
    print("WROTE", out / ("variants-%s.json" % report["corpus"]))


if __name__ == "__main__":
    main()
