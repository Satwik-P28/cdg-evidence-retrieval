"""R184: frozen-architecture validation on two previously unused real Git histories.

Nothing here changes a frozen round. The R132 collection rule, the R151/R160
integrated archive, the R153 fair receipt and the R134 native Git pack control
are imported unmodified and pointed at two histories that no earlier round used:

  djangodocs  django/django  docs/**/*.txt   (window 900, cohort 160)
  flaskdocs   pallets/flask  docs/**/*.rst   (window 400, cohort  60)

Both are real first-parent ancestry histories with Git blob identities. The
selection rule is the frozen one (salted SHA256 over the baseline tree, exclude
paths missing from an observed snapshot), so it is not chosen per outcome.

Two schema families are measured, and never mixed in one comparison:

  integrated  R151 schema (shared frame catalog, sidecar payload, quotient
              option): snapshot/marginal x revision/quotient, with append,
              reconstruction and rank timings, process IO and receipts.
  packs       R132 schema plus native `git pack-objects` at depth 1/8/50,
              exactly as R134 measured it, so the archive totals are matched.

Measurements are warm and process-accounted. No physical-device IO or cold
cache claim is made.
"""
import argparse, json, os, platform, resource, sqlite3, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
for _name in ("round-134", "round-159", "round-153", "round-151", "round-132",
              "round-131", "round-120", "round-119", "round-146", "round-160"):
    sys.path.insert(0, str(EXP / _name))

import heldout_archive as h
import pack_archive as pack
from physical_io import j, pv, tp, bv, fr, recover, proc_io, difference, workloads, reader, IO_FIELDS
import real_histories as rh

CORPORA = {
    "djangodocs": dict(repo="https://github.com/django/django",
                       pin="c896b3e536e55ca6cf55515b236ba11cfda072b0",
                       pathspec="docs/", suffix=(".txt",), window=900, cohort=160,
                       license="BSD-3-Clause (Django LICENSE)"),
    "flaskdocs": dict(repo="https://github.com/pallets/flask",
                      pin="49943b5a94413a530761350f04e896f76e8d620e",
                      pathspec="docs/", suffix=(".rst",), window=400, cohort=60,
                      license="BSD-3-Clause (Flask LICENSE.txt)"),
}

_ORIGINAL_ELIGIBLE = h.eligible
FTS_TABLES = ("docs_data", "docs_idx", "docs_docsize", "docs_config", "docs_content")
SOURCE_TABLES = ("frame_catalog",)


def register(kind):
    """Register a new corpus spec on the frozen collector without editing it."""
    spec = CORPORA[kind]
    h.SPECS[kind] = dict(repo=spec["repo"], pin=spec["pin"], pathspec=[spec["pathspec"]],
                         license=spec["license"])
    original = _ORIGINAL_ELIGIBLE

    def eligible(name, k, _orig=original, _kind=kind, _spec=spec):
        if k == _kind:
            return name.startswith(_spec["pathspec"]) and name.endswith(_spec["suffix"])
        return _orig(name, k)

    h.eligible = eligible


def collect(kind, root):
    register(kind)
    spec = CORPORA[kind]
    events, manifest = h.collect(root, kind, window=spec["window"], cohort=spec["cohort"])
    assert manifest["pin"] == spec["pin"]
    return events, manifest


def dataset_profile(events, manifest):
    by_path = {}
    for a, i, raw in events:
        by_path.setdefault(a, []).append(len(raw))
    lengths = sorted(len(raw) for _, _, raw in events)
    digests = [h.sha(raw) for _, _, raw in events]
    revs = sorted(len(v) for v in by_path.values())

    def q(xs, frac):
        return xs[min(len(xs) - 1, int(frac * (len(xs) - 1)))]

    return dict(documents=len(by_path), revisions=len(events),
                raw_bytes=sum(lengths),
                length_p50=q(lengths, .5), length_p95=q(lengths, .95), length_max=lengths[-1],
                revisions_per_document_p50=q(revs, .5), revisions_per_document_max=revs[-1],
                documents_with_one_revision=sum(1 for x in revs if x == 1),
                unique_contents=len(set(digests)),
                duplicate_content_occurrences=len(digests) - len(set(digests)),
                mean_revisions_per_document=len(events) / len(by_path),
                independent_zstd6_bytes=sum(len(h.C.compress(raw)) for _, _, raw in events))


def regions(path):
    """Split finalized archive pages into FTS index, source catalog, rest."""
    db = sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)
    try:
        rows = db.execute("SELECT name,SUM(pgsize) FROM dbstat GROUP BY name").fetchall()
        page = db.execute("PRAGMA page_size").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0] * page
    finally:
        db.close()
    out = dict(fts_index_bytes=0, source_catalog_bytes=0, metadata_bytes=0)
    for name, size in rows:
        if name in FTS_TABLES:
            out["fts_index_bytes"] += size
        elif name in SOURCE_TABLES:
            out["source_catalog_bytes"] += size
        else:
            out["metadata_bytes"] += size
    out["free_bytes"] = free
    out["page_total_bytes"] = sum(size for _, size in rows) + free
    out["dbstat_ok"] = out["page_total_bytes"] == path.stat().st_size
    return out


def measure_integrated(folder, ext, events, manifest):
    """The four frozen Stage-3 configurations on the R151 integrated schema."""
    cuts = manifest["cutoffs"]
    refs = {c: h.active_oracle(events, c) for c in cuts}
    qs = h.plan_queries(refs[cuts[0]])
    assert qs
    expected = {(c, p, o): h.native(ref, p, o) for c, ref in refs.items() for p, o in qs}
    origins = [h.origin_tuple(x) for x in manifest["origins"]]
    results = {}
    reference = None
    for policy, quotient in (("snapshot", False), ("snapshot", True),
                             ("marginal", False), ("marginal", True)):
        name = policy + ("_quotient" if quotient else "_revision")
        mode = "quotient" if quotient else "fast_revision"
        path = folder / (name + ".sqlite")
        db = j.setup(path, ext, manifest, quotient)
        fd = os.open(tp.side(path), os.O_RDWR)
        db.execute("PRAGMA wal_autocheckpoint=1000")
        issued, append_times = [], []
        io_before = proc_io()
        ingestion = {k: 0 for k in IO_FIELDS}
        for g, ((a, i, raw), origin) in enumerate(zip(events, origins), 1):
            start = time.perf_counter_ns()
            assert j.append(db, fd, a, raw, origin, policy, quotient=quotient) == (g, i)
            append_times.append((time.perf_counter_ns() - start) / 1000)
            if g in cuts:
                span = difference(io_before, proc_io())
                for k, v in span.items():
                    ingestion[k] += v
                db.execute("BEGIN")
                m2, roots, _ = bv.prefix_set(db, [g])
                issued.extend(fr.issue(db, fd, p, o, g, m2, roots[g], mode) for p, o in qs[::4])
                db.rollback()
                io_before = proc_io()
        db.execute("BEGIN")
        assert j.audit(db, fd, quotient) == len(events)
        h.assert_origin(db, manifest)
        end = tp.state(db, fd)
        db.rollback()
        wal_bytes = Path(str(path) + "-wal").stat().st_size
        before = proc_io()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("VACUUM")
        db.close()
        os.close(fd)
        finalization = difference(before, proc_io())
        side = tp.side(path)
        total = path.stat().st_size + side.stat().st_size
        if reference is None:
            reference = issued
        else:
            assert issued == reference
        reg = regions(path)
        assert reg["dbstat_ok"], (name, reg)
        with sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True) as probe:
            for table in ("versions", "revisions", "origin", "rank_ledger"):
                probe.execute("SELECT COUNT(*) FROM " + table).fetchone()
        with reader(path, ext) as (rdb, rfd):
            assert j.audit(rdb, rfd, quotient) == len(events)
            decoded = rawbytes = activated = 0
            maxd = maxa = 0.0
            for a, i, want in events:
                raw, ab, dd, depth = recover(rdb, rfd, a, i)
                assert raw == want and depth <= 1
                full = len(h.C.compress(want))
                assert 2 * dd <= 5 * len(want) and 2 * ab <= 3 * full
                decoded += dd
                rawbytes += len(raw)
                activated += ab
                if raw:
                    maxd = max(maxd, dd / len(raw))
                maxa = max(maxa, ab / full)
            for (c, p, o), want in expected.items():
                body = fr.rank_body(rdb, rfd, p, o, c, mode)
                h.verify([(v["g"], float.fromhex(v["score_hex"])) for v in body["hits"]], want)
            assert fr.verify_batch(rdb, rfd, issued, mode) == len(events)
        reads, errors = workloads(path, ext, events, expected, issued, mode)
        results[name] = dict(
            total_archive_bytes=total, sqlite_bytes=path.stat().st_size,
            sidecar_bytes=side.stat().st_size, source_payload_bytes=end - tp.HEADER,
            fts_index_bytes=reg["fts_index_bytes"], source_catalog_bytes=reg["source_catalog_bytes"],
            metadata_bytes=reg["metadata_bytes"], free_bytes=reg["free_bytes"],
            wal_bytes_before_checkpoint=wal_bytes,
            append=dict(median_us=sorted(append_times)[len(append_times) // 2],
                        p95_us=sorted(append_times)[int(.95 * (len(append_times) - 1))],
                        samples=len(append_times)),
            peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            ingestion_process_io=ingestion, finalization_process_io=finalization,
            source_checks=len(events), rank_checks=len(expected), receipt_checks=len(issued),
            workloads=reads, advice_errors=errors,
            mean_decode_ratio=decoded / max(1, rawbytes), max_decode_ratio=maxd,
            max_activation_ratio=maxa, activated_source_bytes=activated,
            receipt_commitments_sha256=h.sha(h.canonical([d for _, d in issued])).hex())
        print("ARM_DONE=" + name, flush=True)
    for ref in refs.values():
        ref.close()
    return results, len(qs), h.sha(h.canonical([dict(phrases=p, op=o) for p, o in qs])).hex()


def run(kind, root, folder, ext, do_packs=True):
    spec = CORPORA[kind]
    events, manifest = collect(kind, root)
    n = len(events)
    tree = rh.check_trees(root, kind, h, events, manifest)
    integrated, query_count, plan = measure_integrated(folder, ext, events, manifest)
    external = {}
    if do_packs:
        packs = folder / "packs"
        packs.mkdir(parents=True, exist_ok=True)
        external = pack.experiment(packs, events, manifest, ext)
    return dict(
        round=184, corpus=kind, dataset=dict(repo=spec["repo"], pin=spec["pin"],
                                             pathspec=spec["pathspec"], window=spec["window"],
                                             cohort=spec["cohort"], license=spec["license"]),
        manifest_sha256=h.sha(h.canonical(manifest)).hex(), revisions=n,
        cutoffs=manifest["cutoffs"], query_count=query_count, query_plan_sha256=plan,
        tree_checks=tree, retained_paths=len(manifest["retained_paths"]),
        excluded_deleted_paths=manifest["excluded_deleted"],
        committer_timestamp_regressions=manifest["committer_timestamp_regressions"],
        profile=dataset_profile(events, manifest),
        integrated=integrated, external_packs=external,
        git_version=pack.command(Path(root), "--version").decode().strip(),
        python=platform.python_version(), sqlite=sqlite3.sqlite_version,
        machine=platform.machine(), kernel=platform.release(),
        limitations=[
            "warm cache; process-level IO accounting only, no device-sector or cold-cache claim",
            "logical decoded-byte and activated-frame accounting, not physical page reads",
            "first-parent path-touch ancestry; no deleted/renamed path semantics and no commit-wide atomic ingestion",
            "one runner, one execution per arm; timings are descriptive, not a confidence interval",
            "the pack control is finalized read-only, not append or crash parity, and uses a different schema family",
            "two English technical documentation corpora; no claim of generalisation to other text types",
            "no independent human replication; this is an automated rerun on new data",
        ])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--corpus", choices=sorted(CORPORA), required=True)
    p.add_argument("--extension", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--no-packs", action="store_true")
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = run(a.corpus, a.root, Path(tmp), a.extension.resolve(), not a.no_packs)
    a.out.write_text(json.dumps(result, indent=2) + "\n")
    print("RESULT_JSON=" + json.dumps(result), flush=True)
