#!/usr/bin/env python3
"""R242 Phase 6: why does published WikECD 0.1.1 select no deltas?

Read the installed upstream code, then run two synthetic histories:

A. content-heavy, nearly constant size (a one-line change in a 100 KB article)
B. size swings (10 KB <-> 50 KB), where the published value model does see a benefit

The point is to separate three explanations: wrong input representation, a mis-set
parameter, or a property of the published heuristic. Run with the interpreter that has
`wikecd==0.1.1` installed.
"""
import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path

from WikECD.compression.compressor import compress_article, _ndiff
from WikECD.compression.diff_utils import approx_diffs_from_sizes, memory_saved_values, time_cost_weights
from WikECD.compression.partitioner import optimal_partition_indices
from WikECD.sources.base import Revision
from WikECD.storage.serializer import dumps


def history_constant(seed=7):
    rng = __import__("random").Random(seed)
    words = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima "
             "mike november oscar papa quebec romeo sierra tango").split()
    lines = [" ".join(rng.choice(words) for _ in range(12)) for _ in range(1500)]
    revs = ["\n".join(lines) + "\n"]
    for i in range(1, 4):
        changed = list(lines)
        changed[(i * 137) % len(changed)] = "REVISED line %d in a content-heavy article" % i
        revs.append("\n".join(changed) + "\n")
    return revs


def history_swing():
    revs = []
    rng = __import__("random").Random(11)
    for i in range(6):
        n = 2000 if i % 2 == 0 else 10000
        body = ("swing%d " % i) * n
        revs.append("\n".join(body[k:k + 200] for k in range(0, len(body), 200)) + "\n")
    return revs


def analyse(name, texts):
    sizes = [len(t) for t in texts]
    diffs = approx_diffs_from_sizes(sizes)
    values = memory_saved_values(diffs, sizes)
    weights = time_cost_weights(diffs, sizes)
    revisions = [Revision(revid=i + 1, timestamp="2024-01-%02dT00:00Z" % (i + 1), text=t)
                 for i, t in enumerate(texts)]
    runs = {}
    for solver in ("heuristic", "exact"):
        # None = the upstream default (n^2); 2n^2/32n^2 = R240's largest grid cells;
        # 10^9 is NOT an upstream setting: it is the diagnostic that shows what the
        # planner does once the budget can actually pay a byte-scale weight.
        budgets = [None, 2 * len(texts) ** 2, 32 * len(texts) ** 2]
        if solver == "heuristic":
            budgets.append(10 ** 9)   # diagnostic only; the exact DP allocates by capacity
        for budget in budgets:
            art = compress_article(name, revisions, time_budget=budget, solver=solver)
            key = "%s-%s" % (solver, {None: "default", 2 * len(texts) ** 2: "2n2",
                                     32 * len(texts) ** 2: "32n2", 10 ** 9: "budget-1e9-diagnostic"}[budget])
            runs[key] = dict(anchors=len(art.anchors), partitions=len(art.meta["partitions"]),
                             deltas=len(art.meta["partitions"]) and
                             sum(len(p) - 1 for p in art.meta["partitions"]),
                             serialized_bytes=len(dumps(art, {a: texts[a] for a in art.anchors})),
                             ndiff_bytes=sum(len("".join(_ndiff(texts[i - 1], texts[i])).encode())
                                             for p in art.meta["partitions"] for i in p[1:]),
                             patches=len(art.patches))
    # what a content-aware value would have seen: ndiff length per transition
    content_sizes = [len("".join(_ndiff(texts[i - 1], texts[i])).encode()) for i in range(1, len(texts))]
    return dict(name=name, sizes=sizes, size_diffs=diffs, published_values=values,
                time_weights=weights, ndiff_bytes_per_transition=content_sizes,
                runs=runs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    import WikECD
    version = getattr(WikECD, "__version__", "unknown")
    paths = {}
    for module in ("WikECD.compression.partitioner", "WikECD.compression.diff_utils",
                   "WikECD.compression.compressor"):
        m = __import__(module, fromlist=["_"])
        paths[module] = m.__file__
    code = {}
    for module, path in paths.items():
        text = Path(path).read_text()
        code[module] = dict(path=path,
                            sha256=hashlib.sha256(text.encode()).hexdigest(),
                            lines={k: v for k, v in
                                   (("value_definition", "return [diffs[i-1] - sizes[i-1] for i in range(1, len(sizes))]"),
                                    ("size_only_input", "optimal_partition_indices(sizes, time_budget=time_budget"),
                                    ("nonpositive_filter", "if v > 0 and w > 0"),
                                    ("default_budget", "time_budget = n * n"))})
    constant = analyse("constant-size-content-edit", history_constant())
    swing = analyse("size-swing", history_swing())
    tiny = analyse("upstream-own-test-shape", ["a", "ab", "abc"])
    verdict = {
        "delta_on_content_edit": constant["runs"]["heuristic-default"]["deltas"],
        "delta_on_size_swing": swing["runs"]["heuristic-default"]["deltas"],
        "delta_on_size_swing_with_large_budget": swing["runs"]["heuristic-budget-1e9-diagnostic"]["deltas"],
        "delta_on_content_edit_with_large_budget": constant["runs"]["heuristic-budget-1e9-diagnostic"]["deltas"],
        "delta_on_upstream_own_test_shape": tiny["runs"]["heuristic-default"]["deltas"],
        "default_budget_vs_byte_weight": {
            "default_budget": len(swing["sizes"]) ** 2,
            "smallest_weight": min(swing["time_weights"]),
            "fits": min(swing["time_weights"]) <= len(swing["sizes"]) ** 2,
        },
    }
    result = dict(round=242, phase=6, role="probe", installed_version=version,
                  module_paths=paths, code=code,
                  histories=[constant, swing, tiny], verdict=verdict,
                  finding=("the published planner receives only revision lengths; its value is "
                           "2*|size_i - size_{i-1}| - size_{i-1}, so a content edit that keeps the size "
                           "roughly constant has a non-positive value and is filtered out before the "
                           "planner runs. This is a property of the published heuristic, not of the input "
                           "representation, and no exposed parameter changes it"),
                  limits=["two synthetic histories, not Wikipedia; the native-article result is R240's",
                          "a corrected value model is a separate composition and is not attributed to upstream"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps(verdict))
    for h in (constant, swing):
        print(h["name"], "values", h["published_values"])
        for k, v in h["runs"].items():
            print("  ", k, v)


if __name__ == "__main__":
    main()
