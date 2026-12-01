"""R251-R254 driver.

Stages:

    freeze    freeze the prospective holdout manifest before any candidate runs
    pilot     small correctness pilot on the stdlib blocks (all designs, all schemes)
    phasea    corrected temporal accounting, both representations, 8+1 layouts
    phaseb    exact coordinate transport: map encodings, verification, reads
    phasec    strong exact controls, index-only and complete-archive
    phasee    joint optimisation: independent / shared-compute / shared-persist
    phased    real temporal evaluation on the frozen git holdout
    timing    five paired counterbalanced repetitions for the finalists

Every stage writes its own raw JSON under ``research/round-251/raw`` and never
rewrites an earlier stage's file.
"""
import argparse
import collections
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-248"))
sys.path.insert(0, str(HERE.parent / "round-173"))

import qcodec as Q  # noqa: E402
import rq_core as C  # noqa: E402
import corpus251 as K  # noqa: E402
import temporal_ctl as TA  # noqa: E402
import transport as T  # noqa: E402
import controls251 as X  # noqa: E402

RAW = ROOT / "research" / "round-251" / "raw"
AP_DB = ROOT / "corpora" / "ap" / "ap.db"
_AP_CACHE = {}


def _ap(args):
    """One AP load per process: the frozen cohort is 425 MB and takes ~33 s to read."""
    key = args.ap_revisions
    if key not in _AP_CACHE:
        _AP_CACHE[key] = K.load_ap(AP_DB, key)
    return _AP_CACHE[key]


def out_json(name, payload):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path.relative_to(ROOT)}")
    return path


def environment():
    import sqlite3
    import zstandard
    return dict(python=sys.version.split()[0], platform=platform.platform(),
                sqlite=sqlite3.sqlite_version, zstandard=zstandard.__version__,
                cpu_count=os.cpu_count(), cwd=str(ROOT),
                resource_budget="2 workers, 3 GB RAM (verified: nproc=2, 3 GB)")


# ---------------------------------------------------------------- oracle
class Oracle:
    def __init__(self):
        self.postings = {}
        self.lengths = {}

    def build(self, corpus, cids):
        for cid in cids:
            toks = corpus.tokens_of(cid)
            self.lengths[cid] = len(toks)
            for p, t in enumerate(toks):
                self.postings.setdefault(t, {}).setdefault(cid, []).append(p)
        return self

    def counts(self, q, active):
        maps = [self.postings.get(t, {}) for t in q]
        cands = None
        for m in maps:
            cands = set(m) if cands is None else (cands & set(m))
            if not cands:
                return {}
        if active is not None:
            cands &= active
        out = {}
        for cid in cands:
            lists = [m[cid] for m in maps]
            n = T._count_lists(lists, self.lengths[cid], len(q))
            if n:
                out[cid] = n
        return out


def evaluate(arm, oracle, plan, active, name=None):
    work = collections.Counter()
    wrong = []
    per_class = collections.defaultdict(lambda: collections.Counter())
    for item in plan:
        q = item["terms"]
        got, w = arm.run_phrase(q, active)
        want = oracle.counts(tuple(q), active)
        for k, v in w.items():
            work[k] += v
        if got != want:
            wrong.append(dict(query=item["id"], cls=item["cls"], got=got, want=want))
            if len(wrong) > 3:
                break
        c = per_class[item["cls"]]
        c["queries"] += 1
        c["transport_engaged"] += w.get("transport_engaged", 0)
        c["window_text_bytes"] += w.get("window_text_bytes", 0)
        c["posting_bytes"] += w.get("posting_bytes", 0)
    return dict(
        name=name or getattr(arm, "name", type(arm).__name__),
        archive_bytes=arm.bytes.get("archive_total", 0),
        components={k: v for k, v in arm.bytes.items() if k != "archive_total"},
        correct=not wrong, mismatches=wrong, queries=len(plan),
        build_seconds=round(getattr(arm, "build_seconds", 0.0), 3),
        work=dict(work),
        per_class={k: dict(v) for k, v in per_class.items()},
    )


def _arm_bytes(arm, corpus, g, with_source=True):
    # Only arms that keep no source of their own get the shared source archive;
    # the transport archive charges its own source representation, and overwriting
    # it would hide the very difference Phase E measures.
    if with_source and not arm.bytes.get("source_payload"):
        X.attach_source(arm, corpus, g)
    return arm.bytes.get("archive_total", 0)


# ---------------------------------------------------------------- freeze
def stage_freeze(args):
    corpus = K.load_git(ROOT, max_commits=args.git_commits)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_FINAL, n_per_class=args.per_class)
    payload = dict(
        corpus=corpus.manifest, content_sha256=corpus.content_sha(), revision=g,
        query_salt=K.SALT_FINAL, queries=len(plan),
        query_ids=sorted(i["id"] for i in plan),
        classes=sorted({i["cls"] for i in plan}),
        registered="before any R251 candidate is evaluated on this family",
        note=("This manifest is written by `run.py freeze` before phasea/phaseb/"
              "phasec/phasee run. The holdout corpus is this repository's own commit "
              "history; it is a different corpus family from AP, and the final query "
              "salt is disjoint from the development salt."),
        environment=environment(),
    )
    path = ROOT / "research" / "round-251" / "HOLDOUT_MANIFEST.json"
    digest = K.freeze_manifest(path, payload)
    print(f"froze {path.relative_to(ROOT)} sha256={digest}")
    return dict(path=str(path.relative_to(ROOT)), sha256=digest)


# ---------------------------------------------------------------- Phase A
def _series(corpus, g, representation):
    """Per-article version series, plus the keyed record dicts."""
    by_article = collections.defaultdict(list)
    for e in corpus.events[:g]:
        by_article[e["article"]].append(e["cid"])
    terms = sorted({t for cid in corpus.cids(g) for t in set(corpus.tokens_of(cid))})
    term_ids = {t: i + 1 for i, t in enumerate(terms)}
    mods = C.MODULUS_SETS["13+19"]
    sel = (lambda tf: C.EXACT if tf <= 8 else C.RESIDUE)
    blobs = {}
    recs = {}
    for article, cids in by_article.items():
        if len(cids) < 2:
            continue
        series_blobs = []
        series_recs = []
        for cid in cids:
            r = TA.records_of(corpus.tokens_of(cid), representation, mods, sel, term_ids)
            series_recs.append(r)
            series_blobs.append(TA.snapshot_blob(r))
        blobs[article] = series_blobs
        recs[article] = series_recs
    return blobs, recs, len(terms)


def stage_phasea(args):
    corpus = _ap(args)
    g = len(corpus.events)
    results = {}
    for representation in ("residue", "exact"):
        blobs, recs, nterms = _series(corpus, g, representation)
        # ``ckpt`` is excluded here and added below with explicit checkpoint values,
        # so no configuration is counted twice under the same key.
        layouts = [TA.Layout(n) for n in TA.LAYOUTS if n not in ("dict-comp", "ckpt")]
        layouts.append(TA.Layout("dict-comp", codec=_dict_codec(blobs)))
        ckpt = [TA.Layout("ckpt", checkpoint=k) for k in (2, 4, 8)]
        onehop = TA.Layout("ckpt", checkpoint=1, read_budget=None)
        variants = [l for l in layouts] + ckpt + [onehop]
        totals = collections.defaultdict(lambda: collections.Counter())
        ok = collections.defaultdict(lambda: True)
        for article, series in blobs.items():
            for layout in variants:
                res = TA.evaluate_series(series, recs[article], [layout])[
                    layout.name if layout.name != "ckpt" else "ckpt"]
                key = layout.name if layout.name != "ckpt" else f"ckpt-k{layout.checkpoint}"
                t = totals[key]
                if not res.get("reconstruct_ok"):
                    ok[key] = False
                    t["failures"] += 1
                    continue
                t["archive_bytes"] += res["archive_bytes"]
                t["versions"] += res["versions"]
                t["total_read_bytes"] += res["total_read_bytes"]
                t["total_decompressed_bytes"] += res["total_decompressed_bytes"]
                t["max_read_bytes"] = max(t["max_read_bytes"], res["max_read_bytes"])
                t["max_depth"] = max(t["max_depth"], res["max_depth"])
                t["series"] += 1
        rows = {}
        for key, t in totals.items():
            v = max(1, t["versions"])
            rows[key] = dict(reconstruct_ok=ok[key], archive_bytes=t["archive_bytes"],
                             versions=t["versions"], series=t["series"],
                             mean_read_bytes=round(t["total_read_bytes"] / v, 2),
                             max_read_bytes=t["max_read_bytes"],
                             total_decompressed_bytes=t["total_decompressed_bytes"],
                             max_depth=t["max_depth"])
        base = max(1, rows.get("full-comp", {}).get("archive_bytes", 0))
        for key in rows:
            rows[key]["relative_to_full_comp"] = round(rows[key]["archive_bytes"] / base, 4)
        results[representation] = dict(terms=nterms, layouts=rows)
        print(f"  {representation}: " + ", ".join(
            f"{k}={v['archive_bytes']}" for k, v in rows.items()))
    payload = dict(corpus=corpus.manifest, revision=g,
                   representations=results, environment=environment(),
                   note=("Every layout uses qcodec's single codec, level and framing. "
                         "Bytes read and decompressor output are summed over every "
                         "version, not only the final one."))
    out_json("phasea-temporal.json", payload)
    return payload


def _dict_codec(blobs):
    samples = [b for series in blobs.values() for b in series]
    d = Q.train_dictionary(samples)
    return Q.DictCodec(d)


# ---------------------------------------------------------------- Phase B
def stage_phaseb(args):
    corpus = _ap(args)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    oracle = Oracle().build(corpus, corpus.cids(g))
    rows = []
    for scheme in T.SCHEMES:
        for compress in (False, True):
            name = f"transport-{scheme}-{'comp' if compress else 'raw'}"
            arm = T.TransportArchive(name, design="independent", scheme=scheme,
                                     checkpoint=4, compress_map=compress)
            arm.build(corpus, g)
            _arm_bytes(arm, corpus, g)
            ver_pos = arm.verify_positions(corpus)
            ver_src = arm.verify_sources(corpus)
            res = evaluate(arm, oracle, plan, active, name=name)
            res["verify_positions"] = ver_pos
            res["verify_sources"] = ver_src
            res["stats"] = dict(arm.stats)
            rows.append(res)
            print(f"  {name}: archive={res['archive_bytes']} correct={res['correct']} "
                  f"pos_ok={ver_pos['ok']} src_ok={ver_src['ok']}")
    payload = dict(corpus=corpus.manifest, revision=g, queries=len(plan),
                   rows=rows, environment=environment(),
                   note=("Every coordinate interval must reproduce an independently "
                         "constructed child posting list exactly; every source record "
                         "must reproduce the original bytes exactly."))
    out_json("phaseb-transport.json", payload)
    return payload


# ---------------------------------------------------------------- Phase C
def stage_phasec(args):
    corpus = _ap(args)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    oracle = Oracle().build(corpus, corpus.cids(g))
    rows = []
    samples = [b for cid in corpus.cids(g) for b in [corpus.raw[cid]]]
    dict_ = Q.train_dictionary(samples)
    for kind in ("gap-comp", "gap-dedup", "gap-dict", "signed"):
        arm = X.GapHistory(kind, dictionary=dict_ if kind == "gap-dict" else None)
        arm.build(corpus, g)
        arm.finalize(corpus, g)
        _arm_bytes(arm, corpus, g)
        res = evaluate(arm, oracle, plan, active, name=kind)
        rows.append(res)
        print(f"  {kind}: archive={res['archive_bytes']} correct={res['correct']}")
    r173 = X.R173History()
    r173.build(corpus, g)
    _arm_bytes(r173, corpus, g)
    res = evaluate(r173, oracle, plan, active, name="r173-blocked-best-zstd")
    rows.append(res)
    print(f"  r173: archive={res['archive_bytes']} correct={res['correct']}")
    fts = X.Fts5History(RAW / "phasec-fts5.sqlite")
    fts.build(corpus, g)
    _arm_bytes(fts, corpus, g)
    res = evaluate(fts, oracle, plan, active, name="fts5-history")
    fts.close()
    Path(fts.path).unlink(missing_ok=True)
    rows.append(res)
    print(f"  fts5: archive={res['archive_bytes']} correct={res['correct']}")
    payload = dict(corpus=corpus.manifest, revision=g, queries=len(plan),
                   rows=rows, environment=environment(),
                   index_only={r["name"]: r["archive_bytes"] - r["components"].get(
                       "source_payload", 0) for r in rows},
                   note=("All arms retain the identical source archive "
                         "(qcodec.pack of the original bytes for every content id) "
                         "and the same head-revision df index, so the difference "
                         "between arms is the positional representation only."))
    out_json("phasec-controls.json", payload)
    return payload


# ---------------------------------------------------------------- Phase E
def stage_phasee(args):
    corpus = _ap(args)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    oracle = Oracle().build(corpus, corpus.cids(g))
    rows = []
    configs = [("independent", "windows", 4)]
    configs.append(("shared-compute", "windows", 4))
    for k in (2, 4, 8):
        configs.append(("shared-persist", "windows", k))
    configs.append(("independent", "windows", 1))
    for design, scheme, ckpt in configs:
        name = f"{design}-{scheme}-k{ckpt}"
        arm = T.TransportArchive(name, design=design, scheme=scheme, checkpoint=ckpt)
        arm.build(corpus, g)
        _arm_bytes(arm, corpus, g)
        ver_pos = arm.verify_positions(corpus)
        ver_src = arm.verify_sources(corpus)
        res = evaluate(arm, oracle, plan, active, name=name)
        res["verify_positions"] = ver_pos
        res["verify_sources"] = ver_src
        res["design"] = design
        res["checkpoint"] = ckpt
        res["stats"] = dict(arm.stats)
        rows.append(res)
        print(f"  {name}: archive={res['archive_bytes']} map="
              f"{arm.bytes.get('map_payload', 0)} source={arm.bytes.get('source_payload', 0)}"
              f" correct={res['correct']} pos_ok={ver_pos['ok']} src_ok={ver_src['ok']}")
    payload = dict(corpus=corpus.manifest, revision=g, queries=len(plan),
                   rows=rows, environment=environment(),
                   note=("Design 3 persists only the token-aligned source script and "
                         "derives the coordinate map from its copy instructions, so a "
                         "byte saving exists only if the map bytes actually disappear."))
    out_json("phasee-joint.json", payload)
    return payload


# ---------------------------------------------------------------- Phase D
def stage_phased(args):
    corpus = K.load_git(ROOT, max_commits=args.git_commits)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_FINAL, n_per_class=args.per_class)
    active = corpus.active(g)
    oracle = Oracle().build(corpus, corpus.cids(g))
    rows = []
    arms = [("transport-independent-windows-k4",
             lambda: T.TransportArchive("transport-independent-windows-k4",
                                        design="independent", scheme="windows",
                                        checkpoint=4)),
            ("transport-shared-persist-k4",
             lambda: T.TransportArchive("transport-shared-persist-k4",
                                        design="shared-persist", scheme="windows",
                                        checkpoint=4)),
            ("gap-comp", lambda: X.GapHistory("gap-comp")),
            ("signed", lambda: X.GapHistory("signed")),
            ("r173-blocked-best-zstd", lambda: X.R173History())]
    for name, make in arms:
        arm = make()
        arm.build(corpus, g)
        if hasattr(arm, "finalize"):
            arm.finalize(corpus, g)
        _arm_bytes(arm, corpus, g)
        res = evaluate(arm, oracle, plan, active, name=name)
        if hasattr(arm, "verify_positions"):
            res["verify_positions"] = arm.verify_positions(corpus)
            res["verify_sources"] = arm.verify_sources(corpus)
        rows.append(res)
        print(f"  {name}: archive={res['archive_bytes']} correct={res['correct']}")
    fts = X.Fts5History(RAW / "phased-fts5.sqlite")
    fts.build(corpus, g)
    _arm_bytes(fts, corpus, g)
    res = evaluate(fts, oracle, plan, active, name="fts5-history")
    fts.close()
    Path(fts.path).unlink(missing_ok=True)
    rows.append(res)
    payload = dict(corpus=corpus.manifest, revision=g, queries=len(plan),
                   rows=rows, environment=environment(),
                   manifest=str((ROOT / "research" / "round-251" /
                                 "HOLDOUT_MANIFEST.json").relative_to(ROOT)))
    out_json("phased-holdout.json", payload)
    return payload


# ---------------------------------------------------------------- timing
def stage_timing(args):
    corpus = _ap(args)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    built = []

    def add(name, arm):
        arm.build(corpus, g)
        if hasattr(arm, "finalize"):
            arm.finalize(corpus, g)
        _arm_bytes(arm, corpus, g)
        built.append((name, arm))

    add("transport-independent-k4", T.TransportArchive(
        "transport-independent-k4", design="independent", scheme="windows", checkpoint=4))
    add("transport-shared-persist-k4", T.TransportArchive(
        "transport-shared-persist-k4", design="shared-persist", scheme="windows",
        checkpoint=4))
    add("gap-comp", X.GapHistory("gap-comp"))
    add("signed", X.GapHistory("signed"))
    add("r173-blocked-best-zstd", X.R173History())
    fts = X.Fts5History(RAW / "timing-fts5.sqlite")
    fts.build(corpus, g)
    _arm_bytes(fts, corpus, g)
    built.append(("fts5-history", fts))
    reps = args.reps
    times = {name: [] for name, _ in built}
    for rep in range(reps):
        order = built if rep % 2 == 0 else list(reversed(built))
        for name, arm in order:
            arm.clear_cache()
            t0 = time.perf_counter()
            for item in plan:
                arm.run_phrase(item["terms"], active)
            times[name].append((time.perf_counter() - t0) * 1000 / len(plan))
    summary = {}
    for name, xs in times.items():
        summary[name] = dict(median_ms=round(statistics.median(xs), 4),
                             min_ms=round(min(xs), 4), max_ms=round(max(xs), 4),
                             samples_ms=[round(x, 4) for x in xs])
    fts.close()
    Path(fts.path).unlink(missing_ok=True)
    payload = dict(reps=reps, queries=len(plan), counterbalanced=True,
                   order="alternating forward/reverse per repetition",
                   caches="cleared before every repetition so each run pays reconstruction",
                   per_query_ms=summary, environment=environment(),
                   caveat=("Warm in-process timings on the same host; no cold device "
                           "I/O and no page-fault claim."))
    out_json("timing-ap.json", payload)
    return payload


# ---------------------------------------------------------------- pilot
def stage_pilot(args):
    corpus = K.load_stdlib()
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=4)
    active = corpus.active(g)
    oracle = Oracle().build(corpus, corpus.cids(g))
    rows = []
    for design in ("independent", "shared-compute", "shared-persist"):
        arm = T.TransportArchive(f"pilot-{design}", design=design, scheme="windows",
                                 checkpoint=2)
        arm.build(corpus, g)
        _arm_bytes(arm, corpus, g)
        res = evaluate(arm, oracle, plan, active)
        res["verify_positions"] = arm.verify_positions(corpus)
        res["verify_sources"] = arm.verify_sources(corpus)
        rows.append(res)
        print(f"  {design}: correct={res['correct']} pos={res['verify_positions']['ok']} "
              f"src={res['verify_sources']['ok']}")
    for kind in ("gap-comp", "gap-dedup", "gap-dict", "signed"):
        arm = X.GapHistory(kind, dictionary=Q.train_dictionary(
            [corpus.raw[c] for c in corpus.cids(g)]) if kind == "gap-dict" else None)
        arm.build(corpus, g)
        arm.finalize(corpus, g)
        _arm_bytes(arm, corpus, g)
        res = evaluate(arm, oracle, plan, active)
        rows.append(res)
        print(f"  {kind}: correct={res['correct']}")
    # temporal layouts on the exact representation
    blobs, recs, _ = _series(corpus, g, "exact")
    layouts = [TA.Layout(n) for n in TA.LAYOUTS if n != "dict-comp"]
    layouts.append(TA.Layout("dict-comp", codec=_dict_codec(blobs)))
    totals = collections.defaultdict(lambda: collections.Counter())
    bad = []
    for layout in layouts:
        for article, series in blobs.items():
            res = TA.evaluate_series(series, recs[article], [layout])[layout.name]
            if not res.get("reconstruct_ok"):
                bad.append((layout.name, article))
            totals[layout.name]["archive_bytes"] += res["archive_bytes"]
            totals[layout.name]["versions"] += res["versions"]
    payload = dict(corpus=corpus.manifest, queries=len(plan), rows=rows,
                   temporal={k: dict(v) for k, v in totals.items()},
                   temporal_failures=bad, environment=environment())
    out_json("pilot-stdlib.json", payload)
    return payload


STAGES = dict(freeze=stage_freeze, pilot=stage_pilot, phasea=stage_phasea,
              phaseb=stage_phaseb, phasec=stage_phasec, phasee=stage_phasee,
              phased=stage_phased, timing=stage_timing)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=sorted(STAGES))
    p.add_argument("--ap-revisions", type=int, default=1000)
    p.add_argument("--per-class", type=int, default=24)
    p.add_argument("--git-commits", type=int, default=200)
    p.add_argument("--reps", type=int, default=5)
    a = p.parse_args(argv)
    t0 = time.time()
    print(f"=== {a.stage} ===")
    STAGES[a.stage](a)
    print(f"[{a.stage}] wall {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
