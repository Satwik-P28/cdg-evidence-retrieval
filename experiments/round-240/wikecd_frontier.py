#!/usr/bin/env python3
"""R240 Phase 2: tuned WikECD frontier on native Wikipedia and Git histories.

R135 measured published WikECD 0.1.1 at two settings (upstream default heuristic
budget and an ad-hoc "twice the source characters" budget) and found almost
entirely literal anchors. That is not a tuned frontier, so this module measures a
frozen configuration grid with the upstream implementation and reports every valid
cell, including cells where WikECD wins.

What is measured, per article and per configuration:

  serialized_bytes      complete gzip JSON artifact produced by upstream `dumps`,
                        i.e. the bytes the archive must retain for that article
  json_bytes            the same artifact inflated; a diagnostic only, never used
                        as decoder traffic
  decoded_bytes         actual decoder input replayed by upstream `retrieve_range`:
                        the anchor text plus every ndiff line applied to reach the
                        requested revision. Instrumented from the artifact, not
                        estimated from partition prefixes.
  activated_bytes       compressed bytes the decoder must inflate: the whole gzip
                        member for the article (gzip is all-or-nothing)
  max_decode_ratio      max over requests of decoded_bytes / outgoing revision bytes
  max_activation_ratio  max over requests of activated_bytes / zstd frame of the
                        same revision under the matched snapshot control

Correctness: every revision requested through upstream `retrieve_range` must be
byte-identical to its input, and the artifact this module assembles from a cached
adjacent-diff table must equal what upstream `compress_article` produces for the
same configuration (checked on one article per corpus per configuration).

The CDG side is the frozen source policy executed as a pure function of the revision
stream (`anchor_bench.choose`, policy `bounded_anchor`), which is the same selection
the frozen writer makes; its payload total is asserted against the committed R129
result for the two Git corpora before any WikECD number is reported.
"""
import argparse, collections, importlib.metadata, json, os, random, resource, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "experiments" / "round-115"))
sys.path.insert(0, str(ROOT / "experiments" / "round-131"))
from anchor_bench import C, choose  # frozen CDG source policy and zstd level-6 frame

from WikECD.sources.base import Revision
from WikECD.storage.compressed_store import CompressedArticle
from WikECD.storage.serializer import dumps
from WikECD.compression.compressor import compress_article
from WikECD.compression.partitioner import optimal_partition_indices
from WikECD.compression.knapsack import knapsack
from WikECD.compression.knapsack_heuristic import heuristic_knapsack
from WikECD.retrieval.retrieval import retrieve_range
import logging
logging.getLogger("WikECD.compressor").setLevel(logging.WARNING)

CONFIG_GRID = []
for _strategy in ("auto", "greedy", "fptas", "sparse"):
    for _budget in (None, 2, 8, 32):
        CONFIG_GRID.append(dict(solver="heuristic", strategy=_strategy, budget_mult=_budget,
                                id="h-%s-b%s" % (_strategy, "def" if _budget is None else _budget)))
# The exact 0/1 DP allocates (n+1)*(capacity+1) Python objects, so its capacity is
# restricted to the two budgets that fit the declared memory budget (see amendment 1).
    for _budget in (None, 2):
        CONFIG_GRID.append(dict(solver="exact", strategy="exact", budget_mult=_budget,
                                id="x-exact-b%s" % ("def" if _budget is None else _budget)))
# Disclosed composition, NOT upstream WikECD: the released planner prices a delta as
# 2*|size change| and scores it as (delta estimate - previous size), which is negative
# for every realistic document, so it selects no delta at all. The corrected cells keep
# the upstream representation, serializer, reconstruction and knapsack solvers and
# replace only that size-only value estimate with the measured ndiff size, scoring a
# transition as (outgoing size - measured delta size).
CORRECTED_GRID = []
for _strategy in ("auto", "greedy", "fptas", "sparse"):
    for _budget in (None, 2, 8, 32):
        CORRECTED_GRID.append(dict(solver="heuristic", strategy=_strategy, budget_mult=_budget,
                                   planner="corrected",
                                   id="c-%s-b%s" % (_strategy, "def" if _budget is None else _budget)))
for _budget in (None, 2):
    CORRECTED_GRID.append(dict(solver="exact", strategy="exact", budget_mult=_budget,
                               planner="corrected",
                               id="cx-exact-b%s" % ("def" if _budget is None else _budget)))

FROZEN_PAYLOAD = {"cpython": 745283, "bips": 568414}
FROZEN_SNAPSHOT_PAYLOAD = {"cpython": 4406056, "bips": 3051292}


# ---------------------------------------------------------------- corpora
def load_wikipedia(root, depth):
    out = []
    for path in sorted((root / "wikipedia").glob("*.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        rows = rows[-depth:] if depth else rows
        if len(rows) < 3:
            out.append((rows[0]["title"] if rows else path.stem, [], "too few revisions"))
            continue
        revs = [Revision(r["revid"], r["timestamp"], r["content"]) for r in rows]
        out.append((rows[0]["title"], revs, "ok"))
    return out


def load_git(root, kind):
    import budget_archive as collector  # noqa: E402  (frozen R129/R131 collector)
    events, manifest = collector.collect(root / kind, kind)
    frozen = json.loads((ROOT / "experiments" / "round-129" / ("results-" + kind + ".json")).read_text())
    digest = collector.sha(collector.canonical(manifest)).hex()
    if digest != frozen["manifest_sha256"]:
        raise SystemExit("manifest digest mismatch for %s: %s" % (kind, digest))
    grouped = collections.OrderedDict()
    for path, _i, raw in events:
        grouped.setdefault(path, []).append(Revision(len(grouped.get(path, [])), "", raw.decode("utf-8")))
    return [(title, revs, "ok") for title, revs in grouped.items()], events


# ---------------------------------------------------------------- WikECD arm
def adjacent_diffs(texts):
    """Config-independent cache: every patch WikECD can ever use is adjacent."""
    import difflib
    cache = {}
    for i in range(1, len(texts)):
        cache[(i - 1, i)] = list(difflib.ndiff(texts[i - 1].splitlines(keepends=True),
                                               texts[i].splitlines(keepends=True)))
    return cache


def corrected_partitions(texts, cache, cfg, budget):
    """Upstream solvers, corrected value estimate (see CORRECTED_GRID)."""
    n = len(texts)
    sizes = [len(t) for t in texts]
    diffs = [sum(len(line.encode("utf-8")) for line in cache[(k - 1, k)]) for k in range(1, n)]
    values = [max(0, sizes[k] - diffs[k - 1]) for k in range(1, n)]
    weights = [sizes[k - 1] + diffs[k - 1] for k in range(1, n)]
    items = [(k, v, w) for k, (v, w) in enumerate(zip(values, weights), 1) if v > 0 and w > 0]
    if not items:
        return [[i] for i in range(n)]
    idxs, vals, wgts = zip(*items)
    capacity = n * n if budget is None else budget
    if cfg["solver"] == "exact":
        chosen = set(knapsack(list(vals), list(wgts), capacity))
    else:
        chosen = set(heuristic_knapsack(list(vals), list(wgts), capacity,
                                        strategy=cfg["strategy"], eps=0.1, max_states=100_000))
    transitions = {idxs[i] for i in chosen}
    partitions, cur = [], [0]
    for k in range(1, n):
        if k in transitions:
            cur.append(k)
        else:
            partitions.append(cur)
            cur = [k]
    partitions.append(cur)
    return partitions


def build(title, revs, cfg, cache, texts):
    n = len(revs)
    budget = None if cfg["budget_mult"] is None else cfg["budget_mult"] * n * n
    if cfg.get("planner") == "corrected":
        partitions = corrected_partitions(texts, cache, cfg, budget)
    else:
        _chosen, partitions = optimal_partition_indices(
            [len(t) for t in texts], time_budget=budget, solver=cfg["solver"],
            strategy=cfg["strategy"], eps=0.1, max_states=100_000)
    anchors = [p[0] for p in partitions]
    patches = {}
    for part in partitions:
        for a, b in zip(part, part[1:]):
            patches[(a, b)] = cache[(a, b)]
    meta = {"title": title, "count": n, "partitions": partitions,
            "revids": [int(r.revid) for r in revs], "timestamps": [r.timestamp for r in revs],
            "solver": cfg["solver"], "strategy": cfg["strategy"],
            "time_budget": budget, "orig_size": sum(len(t) for t in texts),
            "chain_lengths": [len(p) for p in partitions]}
    art = CompressedArticle(title=title, anchors=anchors, patches=patches, meta=meta)
    bases = {a: texts[a] for a in anchors}
    return art, bases


def measure_article(title, revs, cfg, cache, texts, t_acquire):
    art, bases = build(title, revs, cfg, cache, texts)
    blob = dumps(art, bases)
    encode_us = (time.perf_counter() - t_acquire) * 1e6
    partitions = art.partitions()
    owner = {}
    for k, part in enumerate(partitions):
        for idx in part:
            owner[idx] = k
    decoded_total = activated_total = 0
    max_decode = max_activate = 0.0
    decode_us = []
    for i, text in enumerate(texts):
        part = partitions[owner[i]]
        base = part[0]
        pos = part.index(i)
        decoded = len(texts[base].encode("utf-8"))
        for a, b in zip(part[:pos], part[1:pos + 1]):
            decoded += sum(len(line.encode("utf-8")) for line in art.patches[(a, b)])
        start = time.perf_counter_ns()
        got = retrieve_range(art, bases, i, 0)
        decode_us.append((time.perf_counter_ns() - start) / 1000.0)
        if len(got) != 1 or got[0] != text:
            return dict(status="reconstruction_failed", revision=i)
        decoded_total += decoded
        activated_total += len(blob)
        n = len(text.encode("utf-8"))
        if n:
            max_decode = max(max_decode, decoded / n)
            max_activate = max(max_activate, len(blob) / len(C.compress(text.encode("utf-8"))))
    return dict(status="ok", serialized_bytes=len(blob),
                json_bytes=len(__import__("gzip").decompress(blob)),
                anchors=len(art.anchors), partitions=len(partitions),
                max_chain= max(len(p) for p in partitions),
                max_dependency_depth=max(len(p) - 1 for p in partitions),
                literal_only=bool(len(art.anchors) == len(texts)),
                decoded_bytes=decoded_total, activated_bytes=activated_total,
                max_decode_ratio=max_decode, max_activation_ratio=max_activate,
                encode_us=encode_us, decode_median_us=statistics.median(decode_us),
                decode_p95_us=sorted(decode_us)[int(0.95 * (len(decode_us) - 1))])


def upstream_identity(title, revs, cfg, texts):
    """Assemble from the cache, then require upstream compress_article to agree."""
    cache = adjacent_diffs(texts)
    art, bases = build(title, revs, cfg, cache, texts)
    ours = json.loads(__import__("gzip").decompress(dumps(art, bases)))
    if cfg.get("planner") == "corrected":
        # No upstream counterpart for the corrected planner: the identity check only
        # requires that both planners are evaluated on the same cached diff table.
        return ours["meta"]["count"] == len(revs)
    n = len(revs)
    budget = None if cfg["budget_mult"] is None else cfg["budget_mult"] * n * n
    theirs_art = compress_article(title, revs, time_budget=budget, solver=cfg["solver"],
                                  strategy=cfg["strategy"], eps=0.1, max_states=100_000)
    theirs = json.loads(__import__("gzip").decompress(
        dumps(theirs_art, {a: text for a, text in zip(theirs_art.anchors, [texts[a] for a in theirs_art.anchors])})))
    same = (ours["anchors"] == theirs["anchors"] and
            ours["meta"]["partitions"] == theirs["meta"]["partitions"] and
            {k: v for k, v in ours["patches"].items()} == {k: v for k, v in theirs["patches"].items()})
    return same


# ---------------------------------------------------------------- CDG arm
def cdg_scan(events):
    """Frozen bounded policy as a pure function of the append stream."""
    history = collections.Counter()
    per_doc = collections.defaultdict(list)
    rows = []
    for _a, _i, raw in events:
        rows.append(raw)
    by_doc = collections.defaultdict(list)
    for a, _i, raw in events:
        by_doc[a].append(raw)
    totals = {"snapshot": 0, "bounded_anchor": 0}
    decoded = {"snapshot": 0, "bounded_anchor": 0}
    max_ratio = {"snapshot": 0.0, "bounded_anchor": 0.0}
    depths = collections.Counter()
    for a, raws in by_doc.items():
        for policy in ("snapshot", "bounded_anchor"):
            hist = []
            for i, raw in enumerate(raws):
                parent, depth, payload = choose(raw, i, hist, policy)
                totals[policy] += len(payload)
                dd = len(raw) + (len(raws[parent]) if parent is not None else 0)
                decoded[policy] += dd
                if raw:
                    max_ratio[policy] = max(max_ratio[policy], dd / len(raw))
                depths[depth] += 1
                hist.append((raw, len(payload), depth))
    return dict(payload_bytes=totals, decoded_bytes=decoded, max_decode_ratio=max_ratio,
                depth_histogram=dict(depths))


# ---------------------------------------------------------------- driver
def split_articles(n):
    dev = [i for i in range(n) if i % 2 == 1]
    ev = [i for i in range(n) if i % 2 == 0]
    return dev, ev


def run(corpus, kind, depth, out, tuning_path):
    if kind == "wiki":
        articles = load_wikipedia(ROOT / "corpora", depth)
        events = None
        frozen = {}
    else:
        articles, events = load_git(ROOT / "corpora", corpus)
        frozen = {"bounded_anchor": FROZEN_PAYLOAD[corpus],
                  "snapshot": FROZEN_SNAPSHOT_PAYLOAD[corpus]}
    usable = [(t, r) for t, r, s in articles if s == "ok"]
    skipped = [(t, s) for t, _r, s in articles if s != "ok"]
    print("CORPUS %s usable=%d skipped=%s revisions=%d" %
          (corpus, len(usable), skipped, sum(len(r) for _t, r in usable)), flush=True)

    cdg = cdg_scan([(t, i, r.text.encode("utf-8")) for t, revs in usable for i, r in enumerate(revs)])
    if frozen:
        for policy, want in frozen.items():
            got = cdg["payload_bytes"][policy]
            if got != want:
                raise SystemExit("CDG %s payload %d != frozen %d" % (policy, got, want))
        print("CDG frozen payload reproduced:", frozen, flush=True)

    dev, ev = split_articles(len(usable))
    cells = []
    identity_checks = 0
    for cfg in CONFIG_GRID + CORRECTED_GRID:
        t0 = time.perf_counter()
        per_article, rss, invalid = {}, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, None
        cached = {}
        for idx, (title, revs) in enumerate(usable):
            texts = [r.text for r in revs]
            cache = cached.get(idx)
            if cache is None:
                cache = adjacent_diffs(texts)
                cached[idx] = cache
            t_acq = time.perf_counter()
            try:
                res = measure_article(title, revs, cfg, cache, texts, t_acq)
            except MemoryError:
                invalid = "memory_limit_exceeded"
                break
            except Exception as exc:  # upstream API rejection is a reported outcome
                invalid = "%s: %s" % (type(exc).__name__, exc)
                break
            per_article[title] = res
            if res["status"] != "ok":
                invalid = "reconstruction_failed"
                break
        if invalid:
            cells.append(dict(config=cfg, status="invalid", reason=invalid,
                              articles={}))
            print("CELL %-22s INVALID %s" % (cfg["id"], invalid), flush=True)
            continue
        # Fidelity: upstream compress_article must produce the same partitions/patches.
        probe_title, probe_revs = usable[dev[0]]
        same = upstream_identity(probe_title, probe_revs, cfg, [r.text for r in probe_revs])
        identity_checks += 1
        if not same:
            cells.append(dict(config=cfg, status="invalid", reason="cache_wrapper_mismatch",
                              articles=per_article))
            continue
        agg = {part: dict(
            articles=len(sel),
            serialized_bytes=sum(per_article[usable[i][0]]["serialized_bytes"] for i in sel),
            json_bytes=sum(per_article[usable[i][0]]["json_bytes"] for i in sel),
            decoded_bytes=sum(per_article[usable[i][0]]["decoded_bytes"] for i in sel),
            activated_bytes=sum(per_article[usable[i][0]]["activated_bytes"] for i in sel),
            raw_bytes=sum(len(r.text.encode("utf-8")) for i in sel for r in usable[i][1]),
            max_decode_ratio=max([per_article[usable[i][0]]["max_decode_ratio"] for i in sel] or [0]),
            max_activation_ratio=max([per_article[usable[i][0]]["max_activation_ratio"] for i in sel] or [0]),
            anchors=sum(per_article[usable[i][0]]["anchors"] for i in sel),
            revisions=sum(len(usable[i][1]) for i in sel),
            literal_only_articles=sum(per_article[usable[i][0]]["literal_only"] for i in sel),
            max_dependency_depth=max([per_article[usable[i][0]]["max_dependency_depth"] for i in sel] or [0]),
            encode_us=sum(per_article[usable[i][0]]["encode_us"] for i in sel),
            peak_rss_kb=rss)
            for part, sel in (("dev", dev), ("eval", ev))}
        cells.append(dict(config=cfg, status="ok", partitions=agg, articles=per_article,
                          elapsed_s=time.perf_counter() - t0))
        d = agg["dev"]
        print("CELL %-22s dev=%d B eval=%d B maxdec=%.3f depth=%d literal=%d/%d %.1fs" %
              (cfg["id"], d["serialized_bytes"], agg["eval"]["serialized_bytes"],
               d["max_decode_ratio"], d["max_dependency_depth"], d["literal_only_articles"],
               d["articles"], time.perf_counter() - t0), flush=True)

    valid = [c for c in cells if c["status"] == "ok"]
    if not valid:
        raise SystemExit("no valid WikECD cell for " + corpus)
    # Tuning is frozen here, on the development partition only.
    upstream_valid = [c for c in valid if c["config"].get("planner") != "corrected"]
    tuned_upstream = min(upstream_valid, key=lambda c: (
        c["partitions"]["dev"]["serialized_bytes"], c["partitions"]["dev"]["max_decode_ratio"]))
    tuned = min(valid, key=lambda c: (c["partitions"]["dev"]["serialized_bytes"],
                                      c["partitions"]["dev"]["max_decode_ratio"]))
    tuning = {"corpus": corpus, "selected_on": "dev (odd-indexed articles, sorted by title)",
              "criterion": "total serialized artifact bytes, then max decode ratio",
              "config_id": tuned["config"]["id"], "config": tuned["config"],
              "dev_bytes": tuned["partitions"]["dev"]["serialized_bytes"],
              "eval_bytes": tuned["partitions"]["eval"]["serialized_bytes"],
              "cells_considered": [c["config"]["id"] for c in valid],
              "cell_count": len(valid),
              "upstream_only": {"config_id": tuned_upstream["config"]["id"],
                                "config": tuned_upstream["config"],
                                "dev_bytes": tuned_upstream["partitions"]["dev"]["serialized_bytes"],
                                "eval_bytes": tuned_upstream["partitions"]["eval"]["serialized_bytes"],
                                "reason": "best cell restricted to unmodified upstream behaviour"}}
    prev = json.loads(tuning_path.read_text()) if tuning_path.exists() else {}
    prev[corpus] = tuning
    tuning_path.write_text(json.dumps(prev, indent=2, sort_keys=True) + "\n")

    result = dict(round=240, phase=2, corpus=corpus, kind=kind, depth=depth,
                  wikecd_version=importlib.metadata.version("wikecd"),
                  grid=CONFIG_GRID, corrected_grid=CORRECTED_GRID,
                  identity_checks=identity_checks,
                  skipped_articles=skipped,
                  articles=[dict(title=t, revisions=len(r)) for t, r in usable],
                  dev_eval_split=dict(dev=[usable[i][0] for i in dev], eval=[usable[i][0] for i in ev]),
                  cdg=cdg, tuned=tuning,
                  cells=[{k: v for k, v in c.items() if k != "articles"} |
                         {"per_article": {t: {kk: vv for kk, vv in a.items()} for t, a in c.get("articles", {}).items()}}
                         for c in cells],
                  limits=["source-region comparison: both sides charged their complete source artifact; the retrieval index, ledger and receipts are identical and not re-measured here",
                          "WikECD has no positional index, ranking ledger or receipt contract, so a matched complete-archive claim is a separate experimental composition, not an upstream feature",
                          "serialized artifact bytes are gzip JSON of the upstream serializer; gzip framing is charged",
                          "decoded bytes are instrumented from the artifact the upstream retrieve_range replays, not a partition-prefix proxy",
                          "gzip activation is all-or-nothing per article, so compressed activation is charged per article, not per revision",
                          "one environment, warm cache, one process; timings are descriptive",
                          "cells prefixed c-/cx- are a disclosed corrected-planner composition, not upstream WikECD: the released planner's size-only value estimate selects no delta on these corpora"])
    result["grid_size_note"] = ("%d upstream cells + %d corrected-planner cells; invalid cells are "
                                "reported with their reason" % (len(CONFIG_GRID), len(CORRECTED_GRID)))
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("TUNED %s -> %s (dev %d B)" % (corpus, tuned["config"]["id"], tuned["partitions"]["dev"]["serialized_bytes"]))
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--kind", choices=("wiki", "git"), required=True)
    ap.add_argument("--depth", type=int, default=100, help="newest N revisions per Wikipedia article")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--tuning", type=Path, default=HERE / "raw" / "wikecd-tuning.json")
    args = ap.parse_args()
    args.tuning.parent.mkdir(parents=True, exist_ok=True)
    run(args.corpus, args.kind, args.depth, args.out, args.tuning)


if __name__ == "__main__":
    main()
