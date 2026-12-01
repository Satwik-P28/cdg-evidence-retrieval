"""R248-R250 driver.

Stages::

    repro     reproduce R247 and record corpus/environment differences
    pilot     correctness pilot: every modulus set, every baseline, stdlib corpus
    main      development evaluation on AP: complete byte accounting + correctness
    temporal  certificate reuse strategies on the AP revision chain
    holdout   frozen corpus-family holdout (repository git history), final queries
    timing    paired counterbalanced repetitions for the finalist configurations

Every stage writes raw JSON; no stage rewrites an earlier stage's file.
"""
import argparse
import collections
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import rq_core as C  # noqa: E402
import rq_corpus as K  # noqa: E402
import rq_engine as E  # noqa: E402
import rq_temporal as T  # noqa: E402

RAW = ROOT / "research" / "round-248" / "raw"


def out_json(name, payload):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path.relative_to(ROOT)}")
    return path


def environment():
    import sqlite3
    return dict(
        python=sys.version.split()[0], platform=platform.platform(),
        sqlite=sqlite3.sqlite_version,
        zstandard=getattr(C.bp.h.C, "__class__", None) and "ctypes-libzstd",
        cpu_count=os.cpu_count(), tokenizer=K.TOKEN_SOURCE,
        cwd=str(ROOT),
    )


# ---------------------------------------------------------------- repro
def stage_repro(args):
    """Reproduce R247 from its committed standalone script and record differences."""
    probe = ROOT / "experiments" / "round-247" / "residue_probe.py"
    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, str(probe)], capture_output=True, text=True)
    payload = dict(
        script=str(probe.relative_to(ROOT)),
        exit_code=proc.returncode,
        seconds=round(time.perf_counter() - t0, 2),
        stderr_tail=proc.stderr[-2000:],
        environment=environment(),
        expected_reported=dict(
            python="3.13.5", libzstd="1.5.7",
            corpus_sha256="9e133ca3c6f8690da581898e10744ea3358930b4f1e9703f0727548c3e5ef2d2",
            blocks=1269, postings=139145, documents=1269),
        note=("The reproduction is of the committed standalone probe, not of the "
              "machine state it was first run on. Corpus identity is compared before "
              "any number is compared."),
    )
    if proc.returncode == 0:
        try:
            payload["observed"] = json.loads(proc.stdout)
        except json.JSONDecodeError:
            payload["observed"] = None
            payload["stdout_tail"] = proc.stdout[-2000:]
    out_json("repro-r247.json", payload)
    return payload


# ---------------------------------------------------------------- arms
def cdg_arms():
    """Candidate configurations.  Every one is recorded, including dominated ones."""
    arms = []
    # exact positional CDG control (R173 configuration, no residue certificates)
    for block in (128, 512):
        arms.append(dict(
            name=f"cdg-exact-b{block}", kind="cdg", mods=None, mode=C.TERM_MODE,
            block=block, sel=("exact-if-tf<=K", None), source="raw"))
    # single moduli
    for ms in ("32", "64", "128"):
        arms.append(dict(name=f"cdg-{ms}-b128-K8", kind="cdg", mods=ms,
                         mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", 8),
                         source="raw"))
    # dual moduli required by the protocol
    for ms in ("13+19", "29+35", "61+67"):
        arms.append(dict(name=f"cdg-{ms}-b128-K8", kind="cdg", mods=ms,
                         mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", 8),
                         source="raw"))
    # representation granularity and budget sweep on the strongest dual set
    for budget in (4, 16):
        arms.append(dict(name=f"cdg-13+19-b128-K{budget}", kind="cdg", mods="13+19",
                         mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", budget),
                         source="raw"))
    arms.append(dict(name="cdg-13+19-b128-posting", kind="cdg", mods="13+19",
                     mode=C.POSTING_MODE, block=128, sel=("exact-if-tf<=K", 8),
                     source="raw"))
    arms.append(dict(name="cdg-13+19-b128-bytesel", kind="cdg", mods="13+19",
                     mode=C.TERM_MODE, block=128, sel=("bytes", None), source="raw"))
    # hierarchical refinement (prefixes of 13+19+29)
    for ms in ("13", "13+19", "13+19+29"):
        arms.append(dict(name=f"cdg-hier-{ms}-b128-K8", kind="cdg", mods=ms,
                         mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", 8),
                         source="raw"))
    # source codec / projection axis on the best certificate arm
    arms.append(dict(name="cdg-13+19-b128-K8-group", kind="cdg", mods="13+19",
                     mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", 8),
                     source="group"))
    arms.append(dict(name="cdg-13+19-b128-K8-group-proj", kind="cdg", mods="13+19",
                     mode=C.TERM_MODE, block=128, sel=("exact-if-tf<=K", 8),
                     source="group", projection=True))
    return arms


def baseline_arms():
    return [dict(name="baseline-fts5-pos", kind="fts5"),
            dict(name="baseline-gap-varint", kind="gap"),
            dict(name="baseline-bitpacked", kind="bitpacked"),
            dict(name="baseline-adaptive-bitmap", kind="bitmap"),
            dict(name="baseline-freq-only", kind="freq"),
            dict(name="baseline-biword", kind="biword"),
            dict(name="baseline-bloom-8b3h", kind="bloom")]


def build_arm(spec, corpus, g, fts_path):
    k = spec["kind"]
    if k == "cdg":
        mods = C.MODULUS_SETS[spec["mods"]] if spec["mods"] else None
        rule, budget = spec["sel"]
        sel = E.make_selection(rule, mods, budget)
        return E.CdgArchive(spec["name"], mods, spec["mode"], spec["block"], sel,
                            spec.get("source", "raw"),
                            spec.get("projection", False))
    if k == "fts5":
        return E.Fts5Archive(fts_path)
    if k in ("gap", "bitpacked", "bitmap"):
        return E.ExactFlat(k)
    if k == "freq":
        return E.FreqArchive()
    if k == "biword":
        return E.BiwordArchive()
    if k == "bloom":
        return E.BloomArchive()
    raise ValueError(k)


def evaluate_arm(arm, oracle, plan, active, arm_bytes, name=None):
    """Run every plan item once; return correctness verdict and work totals."""
    work = collections.Counter()
    wrong = []
    per_class = collections.defaultdict(lambda: collections.Counter())
    exact_arms = 0
    for item in plan:
        q = item["terms"]
        got, w = arm.run_phrase(q, active)
        work.update(w)
        want = oracle.counts(q, active)
        if got != want:
            wrong.append(dict(query=item["id"], cls=item["cls"],
                              got_n=len(got), want_n=len(want),
                              got_sample=dict(list(got.items())[:3]),
                              want_sample=dict(list(want.items())[:3])))
            if len(wrong) > 5:
                break
        c = per_class[item["cls"]]
        c["queries"] += 1
        c["fallbacks"] += w.get("fallbacks", 0)
        c["rejections"] += w.get("rejections", 0)
        c["exact_positives"] += w.get("exact_positives", 0)
        c["source_records"] += w.get("source_records", 0)
        c["source_bytes"] += w.get("source_bytes", 0)
        c["decompressed"] += w.get("decompressed", 0)
        c["cert_bytes"] += w.get("cert_bytes", 0)
    rows = sum(len(oracle.counts(it["terms"], active)) for it in plan)
    return dict(
        name=name or getattr(arm, "name", type(arm).__name__),
        archive_bytes=arm_bytes,
        position_payload_bytes=arm.bytes.get("position_payload", 0),
        position_directory_bytes=arm.bytes.get("position_directory", 0),
        source_payload_bytes=arm.bytes.get("source_payload", 0),
        source_header_bytes=arm.bytes.get("source_header", 0),
        token_map_bytes=arm.bytes.get("token_map", 0),
        lexicon_bytes=arm.bytes.get("lexicon", 0),
        df_index_bytes=arm.bytes.get("df_index", 0),
        extra_bytes={k: v for k, v in arm.bytes.items()
                     if k not in ("archive_total", "position_payload",
                                  "position_directory", "source_payload",
                                  "source_header", "token_map", "lexicon",
                                  "df_index")},
        queries=len(plan),
        distinct_result_rows=rows,
        correct=not wrong,
        mismatches=wrong,
        build_seconds=round(arm.build_seconds, 3),
        work=dict(work),
        source_fallback_rate=work.get("fallbacks", 0) / max(1, work.get("candidates", 1)),
        per_class={k: dict(v) for k, v in per_class.items()},
    )


# ---------------------------------------------------------------- pilot
def stage_pilot(args):
    corpus = K.load_stdlib()
    g = len(corpus.events)
    oracle = E.Oracle().build(corpus, g)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=12)
    rows = []
    specs = cdg_arms()[:14] + baseline_arms()
    for spec in specs:
        arm = build_arm(spec, corpus, g, Path("/tmp/r248-pilot.sqlite"))
        arm.build(corpus, g)
        res = evaluate_arm(arm, oracle, plan, corpus.active(g),
                           arm.bytes.get("archive_total", 0), name=spec["name"])
        res["spec"] = spec
        if isinstance(arm, E.Fts5Archive):
            arm.close()
        rows.append(res)
        if not res["correct"]:
            print(f"  INCORRECT {spec['name']}: {res['mismatches'][:1]}")
        else:
            print(f"  OK        {spec['name']:34s} archive={res['archive_bytes']:>10}")
    payload = dict(corpus=corpus.manifest, queries=len(plan), arms=rows,
                   environment=environment())
    out_json("pilot-stdlib.json", payload)
    return payload


# ---------------------------------------------------------------- main
def stage_main(args):
    corpus = K.load_ap(ROOT / "corpora" / "ap" / "ap.db", args.ap_revisions)
    g = len(corpus.events)
    oracle = E.Oracle().build(corpus, g)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    rows = []
    for spec in baseline_arms() + cdg_arms():
        arm = build_arm(spec, corpus, g, RAW / f"{spec['name']}.sqlite")
        arm.build(corpus, g)
        res = evaluate_arm(arm, oracle, plan, active,
                           arm.bytes.get("archive_total", 0), name=spec["name"])
        res["spec"] = spec
        if isinstance(arm, E.Fts5Archive):
            arm.close()
            Path(arm.path).unlink(missing_ok=True)
        rows.append(res)
        status = "OK " if res["correct"] else "BAD"
        print(f"  {status} {spec['name']:34s} archive={res['archive_bytes']:>10} "
              f"fallbacks={res['work'].get('fallbacks', 0):>6} "
              f"src_bytes={res['work'].get('source_bytes', 0):>9}")
        if not res["correct"]:
            print(f"      first mismatch: {res['mismatches'][0]}")
    payload = dict(corpus=corpus.manifest, queries=len(plan), revision=g,
                   active_documents=len(active), arms=rows,
                   environment=environment())
    out_json("main-ap.json", payload)
    return payload


# ---------------------------------------------------------------- temporal
def stage_temporal(args):
    corpus = K.load_ap(ROOT / "corpora" / "ap" / "ap.db", args.ap_revisions)
    g = len(corpus.events)
    mods = C.MODULUS_SETS["13+19"]
    sel = E.make_selection("exact-if-tf<=K", mods, 8)
    # certificate blob for one document = ordered concatenation of term payloads
    by_article = collections.defaultdict(list)
    for e in corpus.events:
        by_article[e["article"]].append(e["cid"])
    series_by_article = {}
    for article, cids in by_article.items():
        if len(cids) < 4:
            continue
        series = []
        for cid in cids:
            toks = corpus.tokens_of(cid)
            pos = collections.defaultdict(list)
            for p, t in enumerate(toks):
                pos[t].append(p)
            blob = bytearray()
            for t in sorted(pos):
                ps = pos[t]
                if sel(len(ps)) == C.EXACT:
                    blob += C.encode_exact(ps)
                else:
                    blob += C.bitmask(ps, mods).to_bytes(C.mask_bytes(mods), "little")
            series.append(bytes(blob))
        series_by_article[article] = series
    results = {}
    totals = collections.Counter()
    ok_all = True
    for article, series in series_by_article.items():
        res = T.evaluate(series, checkpoint=4)
        results[article] = res
        for name, r in res.items():
            if r.get("archive_bytes"):
                totals[name + "_archive"] += r["archive_bytes"]
                totals[name + "_read"] += r["final_version_read_bytes"]
                totals[name + "_meta"] += r.get("metadata_bytes") or 0
                totals[name + "_payload"] += r.get("payload_bytes") or 0
            if not r.get("reconstruct_ok"):
                ok_all = False
    payload = dict(
        articles=len(series_by_article),
        versions=sum(len(s) for s in series_by_article.values()),
        modulus_set="13+19", selection="exact-if-tf<=K with K=8",
        all_reconstructions_exact=ok_all,
        totals={k: v for k, v in sorted(totals.items())},
        relative_to_full={name: round(totals[name + "_archive"] /
                                      max(1, totals["full_archive"]), 4)
                          for name in ("full", "xor", "sparse", "dedup", "checkpoints")},
        per_article_sample=dict(list(results.items())[:5]),
        environment=environment(),
    )
    out_json("temporal-ap.json", payload)
    return payload


# ---------------------------------------------------------------- holdout
def stage_holdout(args):
    corpus = K.load_git(ROOT, max_commits=args.git_commits)
    g = len(corpus.events)
    oracle = E.Oracle().build(corpus, g)
    plan = K.plan_queries(corpus, g, K.SALT_FINAL, n_per_class=args.per_class)
    active = corpus.active(g)
    rows = []
    for spec in baseline_arms() + cdg_arms()[:10]:
        arm = build_arm(spec, corpus, g, RAW / f"holdout-{spec['name']}.sqlite")
        arm.build(corpus, g)
        res = evaluate_arm(arm, oracle, plan, active,
                           arm.bytes.get("archive_total", 0), name=spec["name"])
        res["spec"] = spec
        if isinstance(arm, E.Fts5Archive):
            arm.close()
            Path(arm.path).unlink(missing_ok=True)
        rows.append(res)
    manifest = K.freeze_manifest(RAW / "holdout-manifest.json", dict(
        corpus=corpus.manifest, query_salt=K.SALT_FINAL, queries=len(plan),
        content_sha256=corpus.content_sha(), revision=g,
        frozen="yes: this file is written before the holdout arms are compared"))
    payload = dict(corpus=corpus.manifest, queries=len(plan), manifest_sha256=manifest,
                   arms=rows, environment=environment())
    out_json("holdout-git.json", payload)
    return payload


# ---------------------------------------------------------------- timing
def stage_timing(args):
    corpus = K.load_ap(ROOT / "corpora" / "ap" / "ap.db", args.ap_revisions)
    g = len(corpus.events)
    plan = K.plan_queries(corpus, g, K.SALT_DEV, n_per_class=args.per_class)
    active = corpus.active(g)
    finalists = [s for s in baseline_arms() if s["kind"] in ("fts5", "gap", "freq")]
    finalists += [s for s in cdg_arms()
                  if s["name"] in ("cdg-exact-b128", "cdg-13+19-b128-K8",
                                   "cdg-13+19-b128-group")]
    built = []
    for spec in finalists:
        arm = build_arm(spec, corpus, g, RAW / f"timing-{spec['name']}.sqlite")
        arm.build(corpus, g)
        built.append((spec, arm))
    reps = args.reps
    times = {spec["name"]: [] for spec, _ in built}
    for rep in range(reps):
        order = built if rep % 2 == 0 else list(reversed(built))
        for spec, arm in order:
            t0 = time.perf_counter()
            for item in plan:
                arm.run_phrase(item["terms"], active)
            times[spec["name"]].append((time.perf_counter() - t0) * 1000 / len(plan))
    for spec, arm in built:
        if isinstance(arm, E.Fts5Archive):
            arm.close()
            Path(arm.path).unlink(missing_ok=True)
    summary = {}
    for name, xs in times.items():
        summary[name] = dict(median_ms=round(statistics.median(xs), 4),
                             min_ms=round(min(xs), 4), max_ms=round(max(xs), 4),
                             samples_ms=[round(x, 4) for x in xs])
    payload = dict(reps=reps, queries=len(plan), counterbalanced=True,
                   order="alternating forward/reverse per repetition",
                   per_query_ms=summary,
                   caveat=("Warm in-process timings on the same host. No cold device "
                           "I/O, no page-fault or cache-drop claim."),
                   environment=environment())
    out_json("timing-ap.json", payload)
    return payload


STAGES = dict(repro=stage_repro, pilot=stage_pilot, main=stage_main,
              temporal=stage_temporal, holdout=stage_holdout, timing=stage_timing)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=sorted(STAGES) + ["all"])
    p.add_argument("--ap-revisions", type=int, default=2400)
    p.add_argument("--per-class", type=int, default=40)
    p.add_argument("--git-commits", type=int, default=240)
    p.add_argument("--reps", type=int, default=5)
    a = p.parse_args(argv)
    names = sorted(STAGES) if a.stage == "all" else [a.stage]
    for n in names:
        print(f"=== {n} ===")
        STAGES[n](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
