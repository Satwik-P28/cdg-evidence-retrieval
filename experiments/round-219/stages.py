"""R219A: per-query stage timing with one boundary set shared by every arm.

R217 stopped the clock before `rank_from_tfs`, so its latency excluded BM25 scoring and
top-k ranking.  This module makes the whole serving path explicit:

    snapshot   active snapshot preparation (revision row lookup)
    parse      query tokenisation
    lookup     index/cache access (SQLite reads, dictionary lookups)
    decompress posting, event, position or source decoding and tokenisation
    filter     candidate intersection / constant-offset mapping
    verify     source-side phrase counting (only arms that need it)
    stats      historical statistics (N, avgdl, per-phrase df)
    score      BM25 accumulation
    topk       sort, tie-break and truncation
    total      wall time from the start of `snapshot` to the end of `topk`

An arm marks only the stages it performs; a stage it never enters stays 0 and the report
says so.  Oracle comparison always happens after `total`.
"""
import math
import statistics
import time

STAGES = ("snapshot", "parse", "lookup", "decompress", "filter", "verify",
          "stats", "score", "topk", "total")


class Timer:
    def __init__(self):
        self.start = time.perf_counter()
        self.last = self.start
        self.us = {s: 0.0 for s in STAGES}
        self.marks = 0

    def mark(self, stage):
        now = time.perf_counter()
        self.us[stage] += (now - self.last) * 1e6
        self.last = now
        self.marks += 1

    def finish(self):
        now = time.perf_counter()
        self.us["total"] = (now - self.start) * 1e6
        self.us["_residual"] = max(0.0, self.us["total"] - sum(
            self.us[s] for s in STAGES if s != "total"))
        return self.us


class NullTimer:
    """No-op timer so readers can be instrumented without a cost when unused."""

    def mark(self, _stage):
        pass


NULL = NullTimer()


def quant(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return {}
    def at(q):
        return xs[min(n - 1, max(0, int(math.ceil(q * n)) - 1))]
    return dict(samples=n, median_us=statistics.median(xs), p95_us=at(0.95),
                p99_us=at(0.99), max_us=xs[-1], min_us=xs[0])


def summarize(rows):
    """rows: list of {stage: us}.  Returns per-stage quantiles plus the share of total."""
    out = {}
    for stage in STAGES:
        xs = [r.get(stage, 0.0) for r in rows]
        q = quant(xs)
        out[stage] = q
    total = out["total"].get("median_us") or 0.0
    for stage in STAGES:
        if stage == "total":
            continue
        out[stage]["share_of_total_median"] = (
            out[stage]["median_us"] / total if total else 0.0)
    return out
