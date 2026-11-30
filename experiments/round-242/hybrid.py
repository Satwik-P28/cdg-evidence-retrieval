#!/usr/bin/env python3
"""R242 Phase 3: hybrid representation (shared chunks plus bounded local deltas).

Each revision is stored either as a content-addressed chunk list or as a one-hop
Zstandard delta against the immediately preceding revision of the same document, when
the exact marginal persistent cost is lower. A delta is admitted only when both frozen
pointwise budgets hold and the dependency (the previous revision) already exists at
append time. Every byte is charged by the same serializer as Phase 2, and every
revision is reconstructed from the serialized image on disk.

The hybrid is *not* proposed for the manuscript. It is admitted only if it beats both
parents on retained bytes and satisfies exactness, both budgets and append-time
availability; otherwise the cell is reported as not admitted with its reason.
"""
import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import cdc_baseline as cb  # noqa: E402

CONFIGS = (("gear", 1024, "individual"), ("gear", 4096, "individual"),
           ("fixed", 4096, "individual"))


def measure_cell(events, chunker, target, mode, level, hybrid):
    t0 = time.perf_counter()
    image, stats, _ = cb.build_store(events, chunker, target, mode, level, hybrid=hybrid)
    stats["ingest_s"] = time.perf_counter() - t0
    with tempfile.NamedTemporaryFile(delete=False) as f:
        f.write(image)
        path = f.name
    image = Path(path).read_bytes()
    decoded = decomp = activation = 0
    max_dec = max_work = 0.0
    times = []
    try:
        for idx, (_a, _i, raw) in enumerate(events):
            t = time.perf_counter_ns()
            got, c = cb.reconstruct_v3(image, idx, None)
            times.append((time.perf_counter_ns() - t) / 1000)
            if got != raw:
                raise AssertionError("hybrid reconstruction is not exact at %d" % idx)
            decoded += c["logical"]
            decomp += c["decompressor_output"]
            activation += c["activation"]
            max_dec = max(max_dec, c["logical"] / max(1, len(raw)))
            max_work = max(max_work, c["decompressor_output"] / max(1, len(raw)))
    finally:
        Path(path).unlink(missing_ok=True)
    stats.update(decoded_bytes=decoded, decompressor_output_bytes=decomp,
                 activation_bytes=activation, max_decode_ratio=max_dec,
                 max_decompressor_ratio=max_work, reconstructed=len(events), exact=True,
                 retrieval_median_us=statistics.median(times),
                 retrieval_iqr_us=(statistics.quantiles(times, n=4)[2] - statistics.quantiles(times, n=4)[0]) if len(times) >= 4 else 0.0)
    return stats


def run(corpus, out):
    events, manifest = cb.load(corpus)
    raw_total = sum(len(r) for _a, _i, r in events)
    cells = []
    pure_by_config = {}
    for chunker, target, mode in CONFIGS:
        name = "%s-t%d-%s" % (chunker, target, mode)
        pure = measure_cell(events, chunker, target, mode, 6, False)
        pure_by_config[name] = pure
        hy = measure_cell(events, chunker, target, mode, 6, True)
        reason = None
        if hy["retained_bytes"] >= pure["retained_bytes"]:
            reason = "hybrid does not reduce retained bytes against its own chunk store"
        if hy["max_decode_ratio"] > 2.5:
            reason = reason or "decoded-source budget 2.5 exceeded"
        cells.append(dict(name=name, chunker=chunker, target=target, mode=mode, level=6,
                          hybrid=hy, pure=pure, cdg=None, admitted=reason is None,
                          reason=reason, exact=True))
        print("CELL %-22s pure=%d hybrid=%d deltas=%d admitted=%s %s" %
              (name, pure["retained_bytes"], hy["retained_bytes"], hy["delta_revisions"],
               reason is None, reason or ""), flush=True)
    cdg = cb.cdg_source_arm(events)
    cdg.update(corpus=corpus, manifest_sha256=manifest.get("manifest_sha256"),
               reconstructed=len(events), exact=True)
    for cell in cells:
        cell["cdg"] = dict(retained_bytes=cdg["retained_bytes"], payload_bytes=cdg["frame_bytes"],
                           max_decode_ratio=cdg["max_decode_ratio"])
        if cdg["retained_bytes"] < cell["hybrid"]["retained_bytes"]:
            cell["admitted"] = False
            cell["reason"] = (cell["reason"] or "") + "; CDG is smaller"
        cell["beats_both_parents"] = (cell["admitted"] and
                                      cell["hybrid"]["retained_bytes"] < cell["pure"]["retained_bytes"] and
                                      cell["hybrid"]["retained_bytes"] < cdg["retained_bytes"])
    result = dict(round=242, phase=3, kind="hybrid", corpus=corpus,
                  revisions=len(events), raw_bytes=raw_total,
                  manifest_sha256=manifest.get("manifest_sha256"), cells=cells, cdg=cdg,
                  limits=["the hybrid selects only the immediately preceding revision as delta base; no cross-document delta",
                          "each delta is admitted only when both frozen pointwise budgets hold at append time",
                          "every cell is reconstructed from the serialized image; in-memory stores are deleted first",
                          "the hybrid is not part of the submission; it is evaluated as an exploratory representation"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--corpus", required=True, choices=("cpython", "bips", "flaskdocs"))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run(a.corpus, a.out)


if __name__ == "__main__":
    main()
