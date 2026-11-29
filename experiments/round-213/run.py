"""R213 measurement driver: build every arm, verify it, query it, compare with the oracle.

Reported separately:
  * build time, finalised database bytes, page/freelist accounting
  * full-archive reconstruction time and the two activation contracts
  * query setup (population table), then first-pass and repeated-pass query latency
  * logical bytes decoded and compressed bytes activated per query
  * exact result parity against the independent oracle

Latency is process time on a warm OS cache.  There is no attempt to drop the page cache,
so nothing here is presented as physical cold I/O.
"""
import argparse
import json
import math
import os
import resource
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-212"))

from archive import (ARMS, ARM_TITLE, archive_bytes, build_corpus, load_corpus,  # noqa: E402
                     open_archive, search)


def quant(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return {}
    def at(q):
        return xs[min(n - 1, max(0, int(math.ceil(q * n)) - 1))]
    return dict(samples=n, median_us=statistics.median(xs), p95_us=at(0.95),
                p99_us=at(0.99), max_us=xs[-1], min_us=xs[0])


def measure(corpus, out_dir, qpath, oracle_path, arms=ARMS, limit=None, passes=2):
    frozen = json.loads(Path(qpath).read_text())
    orc = {i["instance"]: i["hits"] for i in json.loads(Path(oracle_path).read_text())["instances"]}
    instances = frozen["instances"][:limit] if limit else frozen["instances"]
    out_dir = Path(out_dir)
    built = build_corpus(corpus, out_dir, arms=arms)
    report = dict(corpus=frozen["corpus"], corpus_sha256=built["corpus_sha256"],
                  frozen_sha256=frozen["frozen_sha256"], cutoffs=frozen["cutoffs"],
                  documents=built["documents"], revisions=built["revisions"],
                  vocabulary_tokens=built["vocabulary_tokens"],
                  prepare_s=built["prepare_s"],
                  query_instances=len(instances), arms={},
                  latency_basis="perf_counter, warm OS cache, single process")
    all_ok = True
    for arm in arms:
        path = out_dir / ("arm-%s.sqlite" % arm)
        t0 = time.perf_counter()
        ar = open_archive(path)
        open_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        for cut in frozen["cutoffs"]:
            ar.active(cut)
        setup_s = time.perf_counter() - t0
        t0 = time.perf_counter()
        ver = ar.verify()
        verify_s = time.perf_counter() - t0
        runs = []
        mismatch = []
        for p in range(passes):
            for inst in instances:
                ar.stats.clear()
                t0 = time.perf_counter()
                hits = [list(h) for h in search(ar, inst["cutoff"], inst["query"],
                                                cache=(arm != "A"))]
                us = (time.perf_counter() - t0) * 1e6
                runs.append(dict(pass_no=p, instance=inst["instance"], qid=inst["qid"],
                                 family=inst["query"]["family"], cutoff=inst["cutoff"],
                                 repeat=inst["repeat"], us=us,
                                 decoded_bytes=ar.stats["decoded_bytes"],
                                 payload_bytes=ar.stats["payload_bytes"],
                                 index_bytes=ar.stats["index_blob_bytes"],
                                 hits=hits))
                if p == 0 and hits != orc[inst["instance"]]:
                    all_ok = False
                    if len(mismatch) < 5:
                        mismatch.append(dict(instance=inst["instance"],
                                             got=hits[:3], want=orc[inst["instance"]][:3]))
        first = [r["us"] for r in runs if r["pass_no"] == 0]
        again = [r["us"] for r in runs if r["pass_no"] == 1]
        fam = {}
        for r in runs:
            if r["pass_no"] == 0:
                fam.setdefault(r["family"], []).append(r["us"])
        b = built["arms"][arm]
        report["arms"][arm] = dict(
            title=ARM_TITLE[arm], path=str(path), bytes=b["bytes"],
            build_s=b["build_s"], write_s=b["write_s"],
            page_size=b["page_size"], page_count=b["page_count"],
            freelist_pages=b["freelist"],
            component_payload=b["component_payload"], component_index=b["component_index"],
            component_vocabulary=b["component_vocabulary"],
            component_phrases=b["component_phrases"],
            component_postings=b["component_postings"],
            component_positions=b["component_positions"],
            component_presence=b["component_presence"],
            overhead_bytes=b["overhead_bytes"],
            open_s=open_s, population_setup_s=setup_s, verify_s=verify_s,
            reconstruction=ver,
            latency_first=quant(first), latency_repeat=quant(again),
            latency_by_family={k: quant(v) for k, v in fam.items()},
            decoded_bytes_per_query=statistics.median([r["decoded_bytes"] for r in runs
                                                       if r["pass_no"] == 0]),
            payload_bytes_per_query=statistics.median([r["payload_bytes"] for r in runs
                                                       if r["pass_no"] == 0]),
            parity=not mismatch, mismatches=mismatch,
            peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
            windows_samples_verified=built["windows_samples_verified"])
        ar.con.close()
    report["parity_all_arms"] = all_ok
    report["negative_or_mixed"] = []
    if not all_ok:
        report["negative_or_mixed"].append("at least one arm disagrees with the oracle")
    Path(out_dir / ("results-%s.json" % frozen["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--oracle", required=True)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    report = measure(a.corpus, a.out_dir, a.queries, a.oracle,
                     arms=[x for x in a.arms.split(",") if x], limit=a.limit)
    print(json.dumps({k: dict(bytes=v["bytes"], median_us=round(v["latency_first"]["median_us"], 1),
                              p95_us=round(v["latency_first"]["p95_us"], 1),
                              parity=v["parity"]) for k, v in report["arms"].items()}, indent=1))
    print("parity_all_arms", report["parity_all_arms"])


if __name__ == "__main__":
    main()
