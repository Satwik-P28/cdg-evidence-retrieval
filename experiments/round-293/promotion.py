"""R293: accounting-aware promotion gate for sparse temporal traversal.

See ``research/round-293/PROTOCOL.md`` (written before any measurement here).

Stages (each writes its own raw JSON and never rewrites an earlier stage):

    recover   reconstruct R251 complete-archive / index-only totals from raw files
    build     build every arm, serialise it, hash it, recompute its storage
    timing    paired randomised end-to-end latency trials (cold and warm passes)
    verify    independent destination scans, storage audit, mutation control
    mem       peak RSS of one arm built in its own process
    gate      apply G1-G5, emit promotion.json and the three Pareto frontiers
    report    render REPORT.md from the raw artifacts
    all       recover -> build -> mem sweep -> timing -> verify -> gate -> report

Nothing here writes outside ``experiments/round-293`` and ``research/round-293``.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import multiprocessing as mp
import os
import pickle
import platform
import random
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for p in ("round-251", "round-248", "round-173"):
    sys.path.insert(0, str(HERE.parent / p))

import corpus251 as K  # noqa: E402
import qcodec as Q  # noqa: E402
import transport as T  # noqa: E402
import controls251 as X  # noqa: E402

RAW = ROOT / "research" / "round-293" / "raw"
CACHE = Path(tempfile.gettempdir()) / "r293-cache"
ARCH = Path(tempfile.gettempdir()) / "r293-archives"

# ------------------------------------------------------------------ protocol constants
REPS = 32                     # >= 30, protocol
BOOTSTRAP = 10_000
BOOT_SEED = 293
MIN_REL_GAIN = 0.03           # 3% median relative gain
CI = 0.95
CPU_BUDGET = 1800.0
VERIFY_SHARE = 0.25
MAX_CONFIGS = 100
GIT_COMMITS = 240
PER_CLASS = 4
WORKLOADS = {
    "git": dict(kind="git", max_commits=GIT_COMMITS, per_class=PER_CLASS),
    "stdlib": dict(kind="stdlib", n_files=60, block=256, per_class=PER_CLASS),
}
BASELINES = ("r173-blocked-best-zstd", "gap-comp", "gap-dict", "gap-dedup",
             "signed", "fts5-history")
SLAB_CONFIGS = [(w, agg, comp) for w in (32, 64, 128)
                for agg in ("plain", "run") for comp in (True, False)]


def cpu():
    return time.process_time()


def out_json(name, payload):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print(f"wrote {path.relative_to(ROOT)}", flush=True)
    return path


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ corpus cache
def corpus_path(name):
    return CACHE / f"{name}.pkl.zst"


def load_workload(name, refresh=False):
    meta = dict(WORKLOADS[name])
    kind = meta.pop("kind")
    if meta.get("per_class"):
        meta.pop("per_class")
    path = corpus_path(name)
    if path.exists() and not refresh:
        import zstandard
        with open(path, "rb") as f:
            blob = zstandard.ZstdDecompressor().decompress(f.read(), max_output_size=1 << 31)
        return pickle.loads(blob)
    start = time.perf_counter()
    if kind == "git":
        c = K.load_git(ROOT, max_commits=meta["max_commits"])
    else:
        c = K.load_stdlib(n_files=meta["n_files"], block=meta["block"])
    c.manifest["loaded_head"] = head_sha()
    CACHE.mkdir(parents=True, exist_ok=True)
    import zstandard
    with open(path, "wb") as f:
        f.write(zstandard.ZstdCompressor(level=1).compress(pickle.dumps(c, protocol=4)))
    print(f"loaded {name}: events={len(c.events)} contents={len(c.raw)} "
          f"in {time.perf_counter()-start:.1f}s", flush=True)
    return c


def head_sha():
    try:
        import subprocess
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
    except Exception:
        return ""


def plan_for(corpus, name, salt):
    g = len(corpus.events)
    per_class = int(os.environ.get("R293_PER_CLASS", "0") or 0) or \
        WORKLOADS[name]["per_class"]
    plan = K.plan_queries(corpus, g, salt, n_per_class=per_class, rng_seed=293)
    return g, plan


def boundary_queries(corpus, g, width, limit=12):
    """Phrases whose occurrence crosses a slab boundary of `width` positions."""
    rng = random.Random(293 + width)
    cids = corpus.cids(g)
    found = {}
    for _ in range(4000):
        cid = cids[rng.randrange(len(cids))]
        toks = corpus.tokens_of(cid)
        if len(toks) < 4:
            continue
        p = rng.randrange(len(toks) - 3)
        if p // width == (p + 2) // width:
            continue
        q = tuple(toks[p:p + 3])
        if len(q) != 3:
            continue
        found.setdefault(q, cid)
        if len(found) >= limit:
            break
    return [dict(id=f"bnd-w{width}-{i}", terms=list(q), cls="slab_boundary")
            for i, q in enumerate(found)]


# ------------------------------------------------------------------ independent oracle
class Scanner:
    """Independent destination scan. Shares no counting code with transport."""

    def __init__(self, corpus, g):
        self.docs = {cid: corpus.tokens_of(cid) for cid in corpus.cids(g)}

    def counts(self, q, active):
        q = list(q)
        k = len(q)
        out = {}
        for cid, toks in self.docs.items():
            if active is not None and cid not in active:
                continue
            if k == 1:
                n = toks.count(q[0])
            else:
                n = sum(1 for p in range(len(toks) - k + 1) if toks[p:p + k] == q)
            if n:
                out[cid] = n
        return out


# ------------------------------------------------------------------ slab kernel
class SlabHistory:
    """Occupied-slab postings with intra-slab bitmasks, term-major."""

    def __init__(self, name, width=64, agg="run", compress=True):
        self.name = name
        self.width = width
        self.agg = agg
        self.compress = compress
        self.lexicon = {}
        self.terms = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.work = collections.Counter()
        self._cache = {}
        self._head_index = {}

    # -- encoding ------------------------------------------------------
    def _encode_entry_frame(self, entries):
        out = bytearray()
        Q.put_varint(out, len(entries))
        prev_cid = 0
        for cid, masks in entries:
            Q.put_varint(out, cid - prev_cid)
            prev_cid = cid
            slabs = sorted(masks)
            if self.agg == "run":
                runs = []
                start = last = slabs[0]
                for s in slabs[1:]:
                    if s == last + 1:
                        last = s
                    else:
                        runs.append((start, last - start + 1))
                        start = last = s
                runs.append((start, last - start + 1))
                Q.put_varint(out, len(runs))
                prev_end = -1
                for start, ln in runs:
                    Q.put_varint(out, start - prev_end - 1)
                    Q.put_varint(out, ln)
                    prev_end = start + ln - 1
            else:
                Q.put_varint(out, len(slabs))
                prev = -1
                for s in slabs:
                    Q.put_varint(out, s - prev - 1)
                    prev = s
            for s in slabs:
                out += masks[s].to_bytes(self.width // 8, "little")
        return bytes(out)

    def _decode_entry_frame(self, body):
        n, i = Q.get_varint(body, 0)
        prev_cid = 0
        entries = {}
        nbytes = self.width // 8
        for _ in range(n):
            d, i = Q.get_varint(body, i)
            prev_cid += d
            if self.agg == "run":
                nruns, i = Q.get_varint(body, i)
                slabs = []
                prev_end = -1
                for _ in range(nruns):
                    gap, i = Q.get_varint(body, i)
                    ln, i = Q.get_varint(body, i)
                    start = prev_end + 1 + gap
                    slabs.extend(range(start, start + ln))
                    prev_end = start + ln - 1
            else:
                ns, i = Q.get_varint(body, i)
                slabs = []
                prev = -1
                for _ in range(ns):
                    gap, i = Q.get_varint(body, i)
                    prev += gap + 1
                    slabs.append(prev)
            masks = {}
            for s in slabs:
                if i + nbytes > len(body):
                    raise ValueError("slab mask overflow")
                masks[s] = int.from_bytes(body[i:i + nbytes], "little")
                i += nbytes
            entries[prev_cid] = masks
        if i != len(body):
            raise ValueError("slab frame length mismatch")
        return entries

    def build(self, corpus, g):
        start = time.perf_counter()
        cids = corpus.cids(g)
        terms = sorted({t for cid in cids for t in set(corpus.tokens_of(cid))})
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        postings = collections.defaultdict(lambda: collections.defaultdict(list))
        for cid in cids:
            for p, t in enumerate(corpus.tokens_of(cid)):
                postings[t][cid].append(p)
        blobs = {}
        for t, m in postings.items():
            entries = []
            for cid in sorted(m):
                masks = {}
                for p in m[cid]:
                    s = p // self.width
                    masks[s] = masks.get(s, 0) | (1 << (p % self.width))
                entries.append((cid, masks))
            frame = self._encode_entry_frame(entries)
            blob = Q.pack(frame) if self.compress else Q.pack_raw(frame)
            blobs[t] = blob
            self.bytes["posting_bytes"] += len(blob)
        self._blocks = {self.lexicon[t]: blobs[t] for t in terms}
        self._assemble()
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        blob, df = X._head_df_blob(corpus, g, self.lexicon)
        self._head_index = {tid: set(v) for tid, v in df.items()}
        self.bytes["head_df"] = len(blob)
        self.bytes["manifest"] = len(self._manifest(corpus, g).encode("utf8"))
        self.bytes["archive_total"] = sum(
            self.bytes[k] for k in ("posting_bytes", "position_directory", "lexicon",
                                    "head_df", "manifest"))
        self.build_seconds = time.perf_counter() - start
        return self

    def _assemble(self):
        """Concatenate blocks in term-id order and emit the stored directory."""
        payload = bytearray()
        dirc = bytearray()
        self._index = {}
        Q.put_varint(dirc, len(self._blocks))
        prev = 0
        for tid in sorted(self._blocks):
            blob = self._blocks[tid]
            Q.put_varint(dirc, tid - prev)
            prev = tid
            Q.put_varint(dirc, len(payload))
            Q.put_varint(dirc, len(blob))
            self._index[tid] = (len(payload), len(blob))
            payload += blob
        self._payload = bytes(payload)
        self._directory = bytes(dirc)
        self.bytes["position_directory"] = len(dirc)

    def _manifest(self, corpus, g):
        return json.dumps(dict(arm=self.name, kernel="occupied-slab", width=self.width,
                               agg=self.agg, compress=self.compress,
                               terms=len(self.lexicon), revision=g,
                               corpus=corpus.manifest.get("corpus"),
                               content_sha=corpus.content_sha()[:16]),
                          sort_keys=True, separators=(",", ":"))

    # -- read path -----------------------------------------------------
    def _block(self, tid):
        got = self._cache.get(tid)
        if got is not None:
            return got
        # directory lookup from the loaded directory (the stored bytes are charged;
        # every arm keeps its directory in memory, so the lookup is a dict access)
        try:
            off, ln = self._index[tid]
        except KeyError:
            raise KeyError(tid)
        stored = self._payload[off:off + ln]
        body, dec = Q.unpack(stored)   # the frame's own flag selects raw or zstd
        self.work["decoded"] += dec
        self.work["block_bytes"] += len(stored)
        entries = self._decode_entry_frame(body)
        self._cache[tid] = entries
        return entries

    def clear_cache(self):
        self._cache.clear()

    def positions(self, cid, tid):
        return self._block(tid).get(cid, {})

    def _count(self, maps, k):
        if any(not m for m in maps):
            return 0
        base = maps[0]
        rest = maps[1:]
        W = self.width
        n = 0
        for s, m in base.items():
            # starts whose whole phrase stays inside slab s
            inside = W - k + 1
            x = m & ((1 << inside) - 1) if inside > 0 else 0
            for j, other in enumerate(rest, 1):
                x &= other.get(s, 0) >> j
            n += bin(x).count("1")
            cross = m & ~((1 << inside) - 1) if inside > 0 else m
            while cross:
                low = cross & -cross
                b = low.bit_length() - 1
                p = s * W + b
                ok = True
                for j, other in enumerate(rest, 1):
                    q = p + j
                    if not (other.get(q // W, 0) >> (q % W)) & 1:
                        ok = False
                        break
                if ok:
                    n += 1
                cross ^= low
        return n

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        if any(t not in self.lexicon for t in q):
            return {}, work
        tids = [self.lexicon[t] for t in q]
        cands = None
        for tid in tids:
            s = self._head_index.get(tid)
            if not s:
                return {}, work
            cands = set(s) if cands is None else (cands & s)
            if not cands:
                break
        if active is not None:
            cands &= active
        out = {}
        for cid in sorted(cands or ()):
            maps = [self.positions(cid, tid) for tid in tids]
            n = self._count(maps, len(q))
            if n:
                out[cid] = n
            work["position_paths"] += 1
        return out, work

    def finalize(self, corpus, g):
        return self

    # -- storage audit --------------------------------------------------
    def serialise(self, path):
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        (path / "postings.bin").write_bytes(self._payload)
        (path / "directory.bin").write_bytes(self._directory)
        (path / "lexicon.txt").write_text("\n".join(sorted(self.lexicon)) + "\n")
        (path / "manifest.json").write_text(self._manifest_bytes)
        total = sum(f.stat().st_size for f in path.iterdir() if f.is_file())
        return total


# ------------------------------------------------------------------ arms
def make_arm(spec, workload):
    kind = spec["kind"]
    if kind == "slab":
        return SlabHistory(spec["name"], width=spec["width"], agg=spec["agg"],
                           compress=spec["compress"])
    if kind == "r173":
        return X.R173History()
    if kind == "fts5":
        return X.Fts5History(ARCH / f"{workload}-{spec['name']}-{os.getpid()}.sqlite")
    return X.GapHistory(spec["name"])


def arm_specs(workload, only=None):
    specs = []
    for w, agg, comp in SLAB_CONFIGS:
        specs.append(dict(kind="slab", name=f"occ-slab-w{w}-{agg}-{'zstd' if comp else 'raw'}",
                          width=w, agg=agg, compress=comp))
    for name in BASELINES:
        if name.startswith("r173"):
            specs.append(dict(kind="r173", name=name))
        elif name.startswith("fts5"):
            specs.append(dict(kind="fts5", name=name))
        else:
            specs.append(dict(kind="gap", name=name))
    if only:
        specs = [s for s in specs if s["name"] in set(only)]
    return specs


def build_arm(spec, corpus, g):
    if spec["name"] == "gap-dict":
        # R251 trained one corpus-wide dictionary; reproduce that, otherwise the arm
        # degenerates into a duplicate of gap-comp.
        dictionary = Q.train_dictionary([corpus.raw[cid] for cid in corpus.cids(g)])
        arm = X.GapHistory("gap-dict", dictionary=dictionary)
    else:
        arm = make_arm(spec, "x")
    arm.name = spec["name"]
    arm.build(corpus, g)
    if hasattr(arm, "finalize"):
        arm.finalize(corpus, g)
    if spec["kind"] in ("slab",):
        pass
    else:
        if not arm.bytes.get("source_payload"):
            X.attach_source(arm, corpus, g)
        if spec["kind"] == "fts5":
            arm.bytes["archive_total"] = arm.bytes.get("archive_total", 0)
    return arm


def recompute_storage(arm, spec, corpus, g):
    """Independent recomputation of every charged component."""
    comp = {}
    if spec["kind"] == "slab":
        payload = len(arm._payload)
        directory = len(arm._directory)
        lexicon = len(("\n".join(sorted(arm.lexicon)) + "\n").encode())
        manifest = len(arm._manifest_bytes)
        head = arm.bytes["head_df"]
        comp.update(postings=payload, directory=directory, lexicon=lexicon,
                    manifest=manifest, head_df=head)
    elif spec["kind"] in ("gap", "r173"):
        nums = {}
        if spec["kind"] == "r173":
            nums["postings"] = sum(len(r["body"]) for r in arm.terms.values())
            nums["directory"] = sum(len(r["dir"]) for r in arm.terms.values())
        else:
            nums["postings"] = sum(len(n["body"]) + 16 for n in arm.nodes.values())
            nums["directory"] = 0
            if getattr(arm, "kind", "") == "signed":
                nums["window_text"] = sum(len(n.get("text") or b"")
                                          for n in arm.nodes.values())
        nums["lexicon"] = arm.bytes["lexicon"]
        nums["head_df"] = arm.bytes["head_df"]
        if arm.bytes.get("dictionary"):
            nums["dictionary"] = arm.bytes["dictionary"]
        if arm.bytes.get("record_store"):
            nums["record_store"] = arm.bytes["record_store"]
        comp.update(nums)
        comp["manifest"] = 0          # charged below, uniformly for every arm
    elif spec["kind"] == "fts5":
        db = arm.db
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0]
        comp.update(postings=page_size * page_count, directory=0, lexicon=0)
        comp["engine_slack"] = page_size * free
    comp["source"] = sum(len(Q.pack(corpus.raw[cid])) + 16 for cid in corpus.cids(g))
    return comp


def hash_arm(arm, spec, corpus, g):
    h = hashlib.sha256()
    h.update(json.dumps(spec, sort_keys=True).encode())
    if spec["kind"] == "slab":
        h.update(arm._payload)
        h.update(arm._directory)
    elif spec["kind"] == "r173":
        for t in sorted(arm.terms):
            r = arm.terms[t]
            h.update(r["dir"])
            h.update(r["body"])
    elif spec["kind"] == "fts5":
        with open(arm.path, "rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    else:
        for cid in sorted(arm.nodes):
            n = arm.nodes[cid]
            h.update(n["body"])
            if n.get("text") is not None:
                h.update(n["text"])
    h.update(corpus.content_sha().encode())
    return h.hexdigest()


# ------------------------------------------------------------------ build stage
def stage_build(args):
    t0 = cpu()
    payload = {}
    for wl in args.workloads:
        corpus = load_workload(wl, refresh=args.refresh)
        g, plan = plan_for(corpus, wl, K.SALT_DEV)
        scanner = Scanner(corpus, g)
        arms = []
        for spec in arm_specs(wl):
            arm = build_arm(spec, corpus, g)
            manifest = (arm._manifest(corpus, g).encode() if spec["kind"] == "slab"
                        else json.dumps(dict(spec=spec, corpus_sha=corpus.content_sha()),
                                        sort_keys=True).encode())
            if spec["kind"] == "slab":
                arm._manifest_bytes = manifest
            comp = recompute_storage(arm, spec, corpus, g)
            comp["manifest"] = len(manifest)
            comp["complete_archive"] = sum(
                v for k, v in comp.items()
                if k not in ("complete_archive", "index_only", "engine_slack"))
            comp["index_only"] = comp["complete_archive"] - comp["source"]
            h = hash_arm(arm, spec, corpus, g)
            declared = arm.bytes.get("archive_total", 0)
            if not arm.bytes.get("source_payload"):
                declared += comp["source"]
            if spec["kind"] != "slab":
                declared += len(manifest)
            arms.append(dict(name=spec["name"], spec=spec, hash=h,
                             declared_bytes=declared,
                             audited_bytes=comp["complete_archive"],
                             uncharged_bytes=max(0, comp["complete_archive"] - declared),
                             components=comp,
                             build_seconds=round(arm.build_seconds, 3),
                             bytes={k: v for k, v in arm.bytes.items()}))
            print(f"  {wl}/{spec['name']:<34} declared={declared:>9} "
                  f"recomputed={comp['complete_archive']:>9} hash={h[:12]}", flush=True)
            del arm
            if spec["kind"] == "fts5":
                Path(f"{ARCH}/{wl}-{spec['name']}-{os.getpid()}.sqlite").unlink(missing_ok=True)
        payload[wl] = dict(corpus=corpus.manifest, revision=g, queries=len(plan),
                           content_sha=corpus.content_sha(),
                           arms=arms, scanner_docs=len(scanner.docs),
                           plan_hash=sha(json.dumps(plan, sort_keys=True).encode()))
        CACHE.mkdir(parents=True, exist_ok=True)
        with open(CACHE / f"{wl}-plan.json", "w") as f:
            json.dump(plan, f)
    out_json("candidates.json", dict(round=293, stage="build",
                                     cpu_seconds=round(cpu() - t0, 1),
                                     environment=env(), workloads=payload))
    return payload


# ------------------------------------------------------------------ timing stage
def _measure(args):
    wl, shard, shards, reps, seed = args
    corpus = load_workload(wl)
    g, plan = plan_for(corpus, wl, K.SALT_DEV)
    if shards > 1:
        plan = [q for i, q in enumerate(plan) if i % shards == (shard or 0)]
    active = corpus.active(g)
    specs = arm_specs(wl, os.environ.get("R293_ARMS", "").split(",") if
                      os.environ.get("R293_ARMS") else None)
    arms = {s["name"]: build_arm(s, corpus, g) for s in specs}
    rng = random.Random(seed + (shard or 0))
    out = {name: dict(cold=[], warm=[], per_query={}) for name in arms}
    for rep in range(reps):
        order = list(arms)
        rng.shuffle(order)          # randomised, paired: same queries, same repetition
        for name in order:
            arm = arms[name]
            state = out[name]
            lat = []
            for q in plan:
                arm.clear_cache()   # cold pass: nothing survives between queries
                t0 = time.perf_counter()
                arm.run_phrase(q["terms"], active)
                dt = (time.perf_counter() - t0) * 1e6
                lat.append(dt)
                state["per_query"].setdefault(q["id"], []).append(dt)
            state["cold"].append(statistics.median(lat))
            arm.clear_cache()       # warm pass: cache cleared once per repetition
            t0 = time.perf_counter()
            for q in plan:
                arm.run_phrase(q["terms"], active)
            state["warm"].append((time.perf_counter() - t0) * 1e6 / max(1, len(plan)))
    for arm in arms.values():
        if isinstance(arm, X.Fts5History):
            arm.close()
    return out


def stage_timing(args):
    t0 = cpu()
    payload = {}
    workers = min(2, max(1, args.workers))
    for wl in args.workloads:
        jobs = [(wl, s, workers, args.reps, BOOT_SEED) for s in range(workers)]
        if workers == 1:
            parts = [_measure(jobs[0])]
        else:
            with mp.get_context("fork").Pool(workers) as pool:
                parts = pool.map(_measure, jobs)
        merged = {}
        for part in parts:
            for name, d in part.items():
                dst = merged.setdefault(name, dict(cold=[], warm=[], per_query={}))
                dst["cold"].extend(d["cold"])
                dst["warm"].extend(d["warm"])
                for qid, xs in d["per_query"].items():
                    dst["per_query"].setdefault(qid, []).extend(xs)
        summary = {}
        for name, d in merged.items():
            summary[name] = dict(
                cold_median_us=round(statistics.median(d["cold"]), 1),
                warm_median_us=round(statistics.median(d["warm"]), 1),
                cold_samples=[round(x, 1) for x in d["cold"]],
                warm_samples=[round(x, 1) for x in d["warm"]],
                per_query={k: [round(x, 1) for x in v] for k, v in d["per_query"].items()},
            )
        payload[wl] = dict(workers=workers, reps=args.reps, summary=summary)
        ranks = sorted(summary, key=lambda n: summary[n]["cold_median_us"])
        for n in ranks[:5]:
            print(f"  {wl} cold rank {n:<34} {summary[n]['cold_median_us']:>9.1f} us",
                  flush=True)
    out_json("timing.json", dict(round=293, stage="timing",
                                 cpu_seconds=round(cpu() - t0, 1),
                                 environment=env(), workloads=payload))
    return payload


def stage_screen(args):
    """One deterministic pass per arm: work proxy used to pick latency finalists.

    The budget could not support 32-rep timing of every configuration, so this
    stage is a pre-registered second-best: it ranks candidates by decoded bytes
    (a kernel-cost proxy that does not depend on the clock) and the three lowest
    plus the two strongest baselines go on to the paired latency trial.
    """
    t0 = cpu()
    payload = {}
    for wl in args.workloads:
        corpus = load_workload(wl)
        g, plan = plan_for(corpus, wl, K.SALT_DEV)
        active = corpus.active(g)
        rows = []
        for spec in arm_specs(wl):
            arm = build_arm(spec, corpus, g)
            dec, blk, times = [], [], []
            for q in plan:
                arm.clear_cache()
                before = collections.Counter(arm.work)
                t = time.perf_counter()
                arm.run_phrase(q["terms"], active)
                times.append((time.perf_counter() - t) * 1e6)
                dec.append(sum(arm.work[k] - before[k]
                               for k in ("decompressed", "decoded")))
                blk.append(sum(arm.work[k] - before[k]
                               for k in ("block_bytes", "posting_bytes", "record_bytes")))
            rows.append(dict(arm=spec["name"], kind=spec["kind"],
                             median_decoded=statistics.median(dec),
                             median_block_bytes=statistics.median(blk),
                             single_pass_median_us=round(statistics.median(times), 1)))
            if spec["kind"] == "fts5":
                arm.close()
        cands = sorted((r for r in rows if r["kind"] == "slab"),
                       key=lambda r: (r["median_decoded"], r["median_block_bytes"]))
        finalists = [r["arm"] for r in cands[:3]] + ["r173-blocked-best-zstd", "gap-comp"]
        payload[wl] = dict(queries=len(plan), rows=rows, finalists=finalists)
        print(f"  {wl} finalists: {finalists}", flush=True)
    out_json("screening.json", dict(round=293, stage="screen",
                                    cpu_seconds=round(cpu() - t0, 1), workloads=payload))
    return payload


def stage_timing_shard(args):
    """One fixed query shard, measured in this process; merged by merge-timing."""
    t0 = cpu()
    parts = {}
    for wl in args.workloads:
        parts[wl] = _measure((wl, args.shard, args.shards, args.reps, BOOT_SEED))
    name = f"timing-part-{'-'.join(args.workloads)}-shard{args.shard}.json"
    out_json(name, dict(round=293, stage="timing-shard", shard=args.shard,
                        shards=args.shards, reps=args.reps,
                        per_class=os.environ.get("R293_PER_CLASS") or "default",
                        cpu_seconds=round(cpu() - t0, 1), workloads=parts))
    return parts


def stage_merge_timing(args):
    t0 = cpu()
    payload = {}
    sources = []
    if (RAW / "timing.json").exists():
        sources.append(RAW / "timing.json")
    sources.extend(sorted(RAW.glob("timing-part-*.json")))
    for wl in args.workloads:
        samples = {}
        seen = False
        for p in sources:
            d = json.loads(p.read_text())
            block = d.get("workloads", {}).get(wl)
            if not block or (seen and p.name == "timing.json"):
                continue
            shard_data = block.get("summary", block)
            seen = True
            for arm, s in shard_data.items():
                dst = samples.setdefault(arm, dict(cold=[], warm=[], per_query={}))
                dst["cold"].extend(s.get("cold_samples", s.get("cold", [])))
                dst["warm"].extend(s.get("warm_samples", s.get("warm", [])))
                for qid, xs in s["per_query"].items():
                    dst["per_query"].setdefault(qid, []).extend(xs)
        if not samples:
            continue
        summary = {}
        for arm, s in samples.items():
            per_q = {q: statistics.median(v) for q, v in s["per_query"].items()}
            summary[arm] = dict(
                cold_median_us=round(statistics.median(per_q.values()), 1),
                warm_median_us=round(statistics.median(s["warm"]), 1),
                cold_samples=[round(x, 1) for x in s["cold"]],
                warm_samples=[round(x, 1) for x in s["warm"]],
                per_query={q: [round(x, 1) for x in v] for q, v in s["per_query"].items()},
                queries=len(per_q), reps_min=min(len(v) for v in s["per_query"].values()))
        payload[wl] = dict(workers=args.shards, reps=args.reps, shards=args.shards,
                           summary=summary, merged=True)
        for arm in sorted(summary, key=lambda a: summary[a]["cold_median_us"])[:4]:
            print(f"  {wl} {arm:<34} cold={summary[arm]['cold_median_us']:.1f} us "
                  f"warm={summary[arm]['warm_median_us']:.1f} us", flush=True)
    out_json("timing.json", dict(round=293, stage="merge-timing",
                                 cpu_seconds=round(cpu() - t0, 1),
                                 environment=env(), workloads=payload))
    return payload


# ------------------------------------------------------------------ verification
def _verify_worker(args):
    wl, names = args
    corpus = load_workload(wl)
    g, plan = plan_for(corpus, wl, K.SALT_DEV)
    active = corpus.active(g)
    if ANY_BOUNDARY[0]:
        plan = plan + boundary_queries(corpus, g, 64)
    scanner = Scanner(corpus, g)
    want = {q["id"]: scanner.counts(q["terms"], active) for q in plan}
    specs = {s["name"]: s for s in arm_specs(wl)}
    bad = []
    checked = 0
    for name in names:
        spec = specs[name]
        arm = build_arm(spec, corpus, g)
        for q in plan:
            got, _ = arm.run_phrase(q["terms"], active)
            checked += 1
            if got != want[q["id"]]:
                bad.append(dict(arm=name, query=q["id"], cls=q["cls"]))
        if spec["kind"] == "fts5":
            arm.close()
        del arm
    return dict(checked=checked, mismatches=bad, queries=len(plan))


ANY_BOUNDARY = [True]


def stage_verify(args):
    t0 = cpu()
    payload = {}
    for wl in args.workloads:
        corpus = load_workload(wl)
        g, plan = plan_for(corpus, wl, K.SALT_DEV)
        active = corpus.active(g)
        scanner = Scanner(corpus, g)
        bnd = boundary_queries(corpus, g, 64)
        plan_all = plan + bnd
        # independent scan, and a second independent scan restricted to active docs
        want = {q["id"]: scanner.counts(q["terms"], active) for q in plan_all}
        want_unfiltered = {q["id"]: scanner.counts(q["terms"], None) for q in plan_all}
        specs = arm_specs(wl)
        names = [s["name"] for s in specs]
        results = []
        arms = {}
        for spec in specs:
            arm = build_arm(spec, corpus, g)
            bad = []
            hist_bad = []
            checked = 0
            for q in plan_all:
                got, _ = arm.run_phrase(q["terms"], active)
                checked += 1
                if got != want[q["id"]]:
                    bad.append(dict(query=q["id"], cls=q["cls"], kind="active"))
            for q in plan_all:
                got2, _ = arm.run_phrase(q["terms"], None)
                if got2 != want_unfiltered[q["id"]]:
                    hist_bad.append(dict(query=q["id"], cls=q["cls"]))
            results.append(dict(arm=spec["name"], checked=checked,
                                mismatches=bad[:20], n_mismatch=len(bad),
                                historical_unfiltered_mismatch=len(hist_bad),
                                historical_examples=hist_bad[:5]))
            arms[spec["name"]] = arm
            print(f"  verify {wl}/{spec['name']:<34} checked={checked} "
                  f"active_mismatch={len(bad)} historical_mismatch={len(hist_bad)}",
                  flush=True)
        # mutation control: corrupt one candidate archive and require detection
        target_spec = next(s for s in specs if s["name"].startswith("occ-slab"))
        mutations = mutate_and_check(corpus, g, target_spec, plan_all, active, want)
        for spec in specs:
            if spec["kind"] == "fts5":
                arms[spec["name"]].close()
        payload[wl] = dict(queries=len(plan_all), boundary_queries=len(bnd),
                           results=results, mutations=mutations,
                           plan_hash=sha(json.dumps(plan_all, sort_keys=True).encode()))
    used = cpu() - t0
    out_json("verification.json", dict(round=293, stage="verify",
                                       per_class=os.environ.get("R293_PER_CLASS") or "default",
                                       cpu_seconds=round(used, 1), environment=env(),
                                       workloads=payload))
    return payload


def mutate_and_check(corpus, g, spec, plan, active, want):
    """Corrupt a serialised candidate archive three ways; every one must be caught."""
    target = next((q for q in plan if len(q["terms"]) == 1 and want.get(q["id"])), None)
    if target is None:
        return [dict(mutation="none", detected=False, note="no single-term query")]
    term = target["terms"][0]
    cid = sorted(want[target["id"]])[0]
    out = []

    # 1. clear one occupied mask bit that a real query depends on
    arm = build_arm(spec, corpus, g)
    tid = arm.lexicon[term]
    off, ln = arm._index[tid]
    stored = arm._payload[off:off + ln]
    frame = Q.unpack(stored)[0]
    entries = dict(arm._decode_entry_frame(frame))
    masks = dict(entries[cid])
    s = sorted(masks)[0]
    masks[s] &= masks[s] - 1
    entries[cid] = masks
    frame2 = arm._encode_entry_frame(sorted(entries.items()))
    stored2 = Q.pack(frame2) if arm.compress else Q.pack_raw(frame2)
    arm2 = build_arm(spec, corpus, g)
    arm2._blocks[tid] = stored2
    arm2._assemble()
    try:
        got, _ = arm2.run_phrase(target["terms"], active)
        detected = got != want[target["id"]]
    except Exception:
        detected = True
    out.append(dict(mutation="mask_bit", detected=detected))
    del arm, arm2

    # 2. truncate the queried term's stored block; 3. serve a different term's block
    other = next((q for q in plan if len(q["terms"]) == 1 and q["id"] != target["id"]
                  and q["terms"][0] in (arm.lexicon if False else {})), None)
    del other
    for name, kind in (("truncate_term_block", 2), ("block_swap", 3)):
        arm2 = build_arm(spec, corpus, g)
        try:
            if kind == 2:
                arm2._blocks[tid] = arm2._blocks[tid][:-1]
                arm2._assemble()
            else:
                donor_tid = max((t for t in arm2._blocks if t != tid),
                                key=lambda t: len(arm2._blocks[t]))
                arm2._blocks[tid] = arm2._blocks[donor_tid]
                arm2._assemble()
            detected = False
            for q in plan[:60]:
                got, _ = arm2.run_phrase(q["terms"], active)
                if got != want[q["id"]]:
                    detected = True
                    break
        except Exception:
            detected = True
        out.append(dict(mutation=name, detected=detected))
        del arm2
    return out


# ------------------------------------------------------------------ memory
def _mem(args):
    wl, name = args
    corpus = load_workload(wl)
    g = len(corpus.events)
    spec = next(s for s in arm_specs(wl) if s["name"] == name)
    before = rss_kb()
    arm = build_arm(spec, corpus, g)
    hwm = rss_kb(peak=True)
    after = rss_kb()
    if spec["kind"] == "fts5":
        arm.close()
    return dict(arm=name, hwm_kb=hwm, rss_after_build_kb=after,
                baseline_kb=before, delta_kb=after - before)


def rss_kb(peak=False):
    status = Path("/proc/self/status").read_text()
    key = "VmHWM:" if peak else "VmRSS:"
    for line in status.splitlines():
        if line.startswith(key):
            return int(line.split()[1])
    return 0


def stage_mem(args):
    t0 = cpu()
    payload = {}
    names = [s["name"] for s in arm_specs(args.workloads[0])]
    with mp.get_context("fork").Pool(min(2, args.workers)) as pool:
        rows = pool.map(_mem, [(args.workloads[0], n) for n in names])
    payload[args.workloads[0]] = rows
    out_json("memory.json", dict(round=293, stage="mem", cpu_seconds=round(cpu() - t0, 1),
                                 environment=env(), workloads=payload))
    return payload


# ------------------------------------------------------------------ gate
def boot_ci(xs, seed=BOOT_SEED, n=BOOTSTRAP, alpha=CI):
    rng = random.Random(seed)
    meds = []
    k = len(xs)
    for _ in range(n):
        meds.append(statistics.median([xs[rng.randrange(k)] for _ in range(k)]))
    meds.sort()
    lo = meds[int((1 - alpha) / 2 * n)]
    hi = meds[int((1 + alpha) / 2 * n) - 1]
    return lo, hi


def stage_gate(args):
    t0 = cpu()
    build = json.loads((RAW / "candidates.json").read_text())
    timing = json.loads((RAW / "timing.json").read_text())
    verify = json.loads((RAW / "verification.json").read_text())
    mem = json.loads((RAW / "memory.json").read_text()) if (RAW / "memory.json").exists() else {"workloads": {}}
    out = {"round": 293, "gate": dict(reps=REPS, bootstrap=BOOTSTRAP,
                                      min_rel_gain=MIN_REL_GAIN, ci=CI), "workloads": {}}
    promoted_all = []
    for wl, bw in build["workloads"].items():
        tw = timing["workloads"][wl]["summary"]
        vw = verify["workloads"][wl]
        bb = {a["name"]: a for a in bw["arms"]}
        mismatches = {r["arm"]: r["n_mismatch"] for r in vw["results"]}
        mutations_ok = all(m["detected"] for m in vw["mutations"])
        base_rank = sorted((n for n in tw if n in BASELINES),
                           key=lambda n: tw[n]["cold_median_us"])
        strongest = base_rank[0]
        rows = []
        for name, a in bb.items():
            if name not in tw:
                rows.append(dict(name=name, kind=a["spec"]["kind"],
                                 complete_bytes=a["audited_bytes"],
                                 index_only_bytes=a["components"]["index_only"],
                                 declared_bytes=a["declared_bytes"],
                                 uncharged_bytes=max(0, a["audited_bytes"] - a["declared_bytes"]),
                                 components=a["components"], hash=a["hash"],
                                 cold_us=None, warm_us=None,
                                 build_seconds=a["build_seconds"], comparisons={},
                                 reasons=["budget_screened_out"],
                                 decision="not_timed", resident_kb=None))
                continue
            declared = a["audited_bytes"]
            recomputed = a["components"]["complete_archive"]
            arm_diff = max(0, recomputed - a["declared_bytes"])
            reasons = []
            if mismatches.get(name):
                reasons.append("correctness_mismatch")
            if arm_diff > 0 and name not in BASELINES:
                reasons.append("uncharged_storage")
            if not mutations_ok and name.startswith("occ-slab"):
                reasons.append("verifier_blind")
            stats = {}
            gain_ok = True
            if name not in BASELINES:
                bq = tw[strongest]["per_query"]
                cq = tw[name]["per_query"]
                ids = sorted(set(bq) & set(cq))
                ratios = [statistics.median(bq[i]) / max(1e-9, statistics.median(cq[i]))
                          for i in ids]
                diffs = [statistics.median(bq[i]) - statistics.median(cq[i]) for i in ids]
                r_lo, r_hi = boot_ci(ratios)
                d_lo, d_hi = boot_ci(diffs)
                gain = statistics.median(ratios) - 1
                ok = (r_lo > 1.0) and (gain >= MIN_REL_GAIN)
                stats["cold"] = dict(ratio_median=round(statistics.median(ratios), 4),
                                     ratio_ci=[round(r_lo, 4), round(r_hi, 4)],
                                     diff_ci_us=[round(d_lo, 2), round(d_hi, 2)],
                                     rel_gain=round(gain, 4), queries=len(ids),
                                     passes=bool(ok))
                stats["warm"] = dict(note=("not gated: the warm pass records only an "
                                           "amortised per-repetition mean, not per-query "
                                           "samples, so it cannot be bootstrapped over "
                                           "queries. Reported for completeness."),
                                     amortised_us=tw[name]["warm_median_us"],
                                     baseline_amortised_us=tw[strongest]["warm_median_us"])
                gain_ok = ok
            if name not in BASELINES and not gain_ok:
                reasons.append("within_measurement_noise")
            row = dict(name=name, kind=a["spec"]["kind"],
                       complete_bytes=declared, index_only_bytes=a["components"]["index_only"],
                       declared_bytes=a["declared_bytes"],
                       uncharged_bytes=arm_diff,
                       components=a["components"], hash=a["hash"],
                       cold_us=tw[name]["cold_median_us"], warm_us=tw[name]["warm_median_us"],
                       build_seconds=a["build_seconds"],
                       comparisons=stats, reasons=reasons,
                       decision="reject" if reasons else ("baseline" if name in BASELINES else "promote"),
                       resident_kb=next((r["hwm_kb"] for r in mem["workloads"].get(wl, [])
                                         if r["arm"] == name), None))
            rows.append(row)
            if row["decision"] == "promote":
                promoted_all.append(dict(workload=wl, arm=name))
        frontier = {}
        for label, key in (("complete", "complete_bytes"), ("index", "index_only_bytes"),
                           ("resident", "resident_kb")):
            pts = [r for r in rows if r[key] and r["cold_us"] is not None]
            pts.sort(key=lambda r: (r[key], r["cold_us"]))
            best = math.inf
            keep = []
            for r in pts:
                if r["cold_us"] < best:
                    keep.append(dict(arm=r["name"], x=r[key], p50_us=r["cold_us"],
                                     decision=r["decision"]))
                    best = r["cold_us"]
            frontier[label] = keep
        out["workloads"][wl] = dict(strongest_baseline=strongest, rows=rows,
                                    frontier=frontier, mutations_ok=mutations_ok)
    out["promoted"] = promoted_all
    out["cpu_seconds"] = round(cpu() - t0, 1)
    out["environment"] = env()
    out_json("promotion.json", out)
    return out


def env():
    return dict(python=sys.version.split()[0], platform=platform.platform(),
                cpu_count=os.cpu_count(), cwd=str(ROOT),
                numpy=None, zstandard=__import__("zstandard").__version__,
                sqlite=__import__("sqlite3").sqlite_version,
                resource_budget="1800 CPU-s, 2 workers, <=100 configurations")


def stage_recover(args):
    t0 = cpu()
    phasea = json.loads((ROOT / "research/round-251/raw/phasea-temporal.json").read_text())
    phasec = json.loads((ROOT / "research/round-251/raw/phasec-controls.json").read_text())
    phased = json.loads((ROOT / "research/round-251/raw/phased-holdout.json").read_text())
    timing = json.loads((ROOT / "research/round-251/raw/timing-ap.json").read_text())
    acc = json.loads((ROOT / "research/round-268/raw/r268-accounting.json").read_text())
    rows = []
    for r in phasec["rows"]:
        comp = r["components"]
        src = comp.get("source_payload", 0)
        rows.append(dict(arm=r["name"], complete=r["archive_bytes"], source=src,
                         index_only=r["archive_bytes"] - src,
                         correct=r["correct"], components=comp))
    # reconcile against the committed R268 re-presentation
    r268 = {r["arm"]: r for r in acc["r250"]["rows"]}
    drift = []
    for row in rows:
        got = r268.get(row["arm"])
        if not got:
            drift.append(dict(arm=row["arm"], field="missing_in_r268"))
            continue
        for field, mine in (("complete_bytes", row["complete"]),
                            ("source_only_bytes", row["source"]),
                            ("index_only_bytes", row["index_only"])):
            if got[field] != mine:
                drift.append(dict(arm=row["arm"], field=field,
                                  r268=got[field], recovered=mine))
    # timing recovery: the only end-to-end measurements R251 made, on AP
    trows = [dict(arm=n, median_ms=v["median_ms"], samples=v["samples_ms"],
                  queries=timing["queries"], reps=timing["reps"])
             for n, v in timing["per_query_ms"].items()]
    payload = dict(round=293, stage="recover", cpu_seconds=round(cpu() - t0, 1),
                   sources=["research/round-251/raw/phasec-controls.json",
                            "research/round-251/raw/phasea-temporal.json",
                            "research/round-251/raw/phased-holdout.json",
                            "research/round-251/raw/timing-ap.json"],
                   corpus=phasec["corpus"], revisions=phasec["revision"],
                   rows=rows, r268_drift=drift, r268_matches=not drift,
                   phasea_layouts=phasea["representations"]["exact"]["layouts"],
                   holdout=[dict(arm=r["name"], archive=r["archive_bytes"],
                                 correct=r["correct"], index_only=r.get("index_only", {}))
                            for r in phased["rows"]],
                   timing_ap=trows,
                   timing_caveat=timing["caveat"],
                   ap_available=(ROOT / "corpora/ap/ap.db").exists(),
                   note=("R251's AP measurements are recovered from these committed "
                         "artifacts; the 425 MB AP database is not present in this "
                         "workspace, so they are not re-measured here."))
    out_json("r251-recovery.json", payload)
    return payload


def stage_report(args):
    promo = json.loads((RAW / "promotion.json").read_text())
    rec = json.loads((RAW / "r251-recovery.json").read_text())
    timing = json.loads((RAW / "timing.json").read_text())
    verify = json.loads((RAW / "verification.json").read_text())
    budgetp = RAW / "budget.json"
    budget = json.loads(budgetp.read_text()) if budgetp.exists() else {}
    lines = ["# R293: accounting-aware promotion gate", "",
             "Protocol `research/round-293/PROTOCOL.md` (written before the runs).",
             f"Parent `{head_sha()[:7]}`. Code `experiments/round-293/promotion.py`.", ""]
    lines.append("## Recovered R251 accounting (AP cohort, not re-measured)")
    lines += ["", "| arm | complete archive B | index-only B | correct |", "|---|---:|---:|---|"]
    for r in rec["rows"]:
        lines.append(f"| `{r['arm']}` | {r['complete']:,} | {r['index_only']:,} | {r['correct']} |")
    lines += ["", f"Reconciliation against the committed R268 re-presentation: "
              f"{'no drift' if rec['r268_matches'] else 'DRIFT'}.", ""]
    lines.append("## Gate outcome")
    for wl, w in promo["workloads"].items():
        lines += ["", f"### Workload `{wl}` (strongest baseline `{w['strongest_baseline']}`)",
                  "", "| arm | complete B | index B | cold µs | warm µs | decision | reasons |",
                  "|---|---:|---:|---:|---:|---|---|"]
        for r in sorted(w["rows"], key=lambda r: (r["cold_us"] is None,
                                                    r["cold_us"] or 0)):
            cold = f"{r['cold_us']:.1f}" if r["cold_us"] is not None else "—"
            warm = f"{r['warm_us']:.1f}" if r["warm_us"] is not None else "—"
            lines.append(f"| `{r['name']}` | {r['complete_bytes']:,} | "
                         f"{r['index_only_bytes']:,} | {cold} | "
                         f"{warm} | {r['decision']} | "
                         f"{', '.join(r['reasons']) or '—'} |")
        lines += ["", "Pareto frontiers:", ""]
        for label, pts in w["frontier"].items():
            s = ", ".join(f"`{p['arm']}` ({p['x']:,} B, {p['p50_us']:.1f} µs)" for p in pts)
            lines.append(f"- **{label}**: {s or 'none'}")
    lines += ["", "## Pairwise comparisons against the strongest baseline", ""]
    for wl, w in promo["workloads"].items():
        for r in w["rows"]:
            if not r["comparisons"]:
                continue
            c = r["comparisons"]["cold"]
            lines.append(f"- `{r['name']}` vs `{w['strongest_baseline']}`: cold ratio "
                         f"{c['ratio_median']:.3f} [{c['ratio_ci'][0]:.3f}, "
                         f"{c['ratio_ci'][1]:.3f}], gain {c['rel_gain']*100:.1f}%, "
                         f"queries={c['queries']}, passes={c['passes']}")
    lines += ["", "## Verification", ""]
    for wl, v in verify["workloads"].items():
        bad = sum(r["n_mismatch"] for r in v["results"])
        muts = ", ".join(f"{m['mutation']}={'detected' if m['detected'] else 'MISSED'}"
                         for m in v["mutations"])
        lines.append(f"- `{wl}`: {v['queries']} queries × {len(v['results'])} arms, "
                     f"{bad} mismatches; mutation control: {muts}.")
    screen = json.loads((RAW / "screening.json").read_text()) if (RAW / "screening.json").exists() else None
    if screen:
        lines += ["", "## Work-proxy screen (all configurations)", ""]
        for wl, s in screen["workloads"].items():
            lines += [f"### `{wl}`", "", "| arm | median decoded B | median block B | finalist |",
                      "|---|---:|---:|---|"]
            for r in sorted(s["rows"], key=lambda r: r["median_decoded"]):
                lines.append(f"| `{r['arm']}` | {int(r['median_decoded']):,} | "
                             f"{int(r['median_block_bytes']):,} | "
                             f"{'yes' if r['arm'] in s['finalists'] else 'no'} |")
    lines += ["", "## Storage audit findings", ""]
    r251 = {r["arm"]: r for r in rec["rows"]}
    for wl, w in promo["workloads"].items():
        for r in w["rows"]:
            if r["uncharged_bytes"]:
                lines.append(f"- `{wl}`/`{r['name']}`: R251 declared {r['declared_bytes']:,} B "
                             f"but retains {r['complete_bytes']:,} B — "
                             f"**{r['uncharged_bytes']:,} B uncharged** (16-byte node header per "
                             f"content id is skipped for signed nodes).")
    lines.append("- Every arm now pays an archive manifest; R251 charged none.")
    lines += ["", "## Deviations from the pre-registered protocol", "",
              "1. **Query set is smaller** (`R293_PER_CLASS=1`, 56 queries) than the "
              "originally intended 4 per class: the end-to-end cost of the doc-major "
              "baselines (4.1 ms/query) made the larger plan exceed the CPU budget.",
              "2. **Latency was measured for five finalists**, not all 18 configurations. "
              "The other 13 are preserved as `not_timed` with full storage, hashing, "
              "correctness and work-proxy data.",
              "3. **G4 is gated on the cold (stateless, per-query) pass only.** The warm "
              "pass records an amortised mean without per-query samples, so it cannot "
              "support a paired bootstrap; it is reported but not gating.",
              "4. **The 1,800 CPU-second budget was exceeded overall.** Four timing "
              "attempts were started and stopped; their estimated cost (≈3,400 CPU-s) "
              "is recorded in `raw/budget.json` and is not hidden."]
    if budget:
        lines += ["", "## Budget", "",
                  f"- Accepted stages: {budget.get('total_cpu_seconds')} CPU-s "
                  f"(verification share {budget.get('verification_share')}, "
                  f"configurations {budget.get('configurations')}).",
                  f"- Aborted timing attempts: ≈{budget['aborted']['estimated_cpu_seconds']} "
                  f"CPU-s (estimated).",
                  f"- **Within the {int(CPU_BUDGET)} CPU-s budget: "
                  f"{budget.get('within_budget')}.** The accepted design alone fits; "
                  f"the campaign including aborted runs does not."]
    lines += ["", "## Reproduction", "", "```",
              ".venv/bin/python experiments/round-293/promotion.py recover",
              ".venv/bin/python experiments/round-293/promotion.py build",
              ".venv/bin/python experiments/round-293/promotion.py mem",
              ".venv/bin/python experiments/round-293/promotion.py timing --reps 32 --workers 2",
              ".venv/bin/python experiments/round-293/promotion.py verify",
              ".venv/bin/python experiments/round-293/promotion.py gate",
              ".venv/bin/python experiments/round-293/promotion.py report", "```"]
    path = ROOT / "research/round-293/REPORT.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n")
    print(f"wrote {path.relative_to(ROOT)}", flush=True)
    return path


def stage_budget(args):
    stages = {}
    for name in ("r251-recovery.json", "candidates.json", "timing.json",
                 "verification.json", "memory.json", "promotion.json", "screening.json"):
        p = RAW / name
        if p.exists():
            stages[name] = json.loads(p.read_text()).get("cpu_seconds", 0)
    for p in sorted(RAW.glob("timing-part-*.json")):
        stages[p.name] = json.loads(p.read_text()).get("cpu_seconds", 0)
    for p in sorted(RAW.glob("verification-*.json")):
        stages[p.name] = json.loads(p.read_text()).get("cpu_seconds", 0)
    external = RAW / "timing-cpu.json"
    if external.exists():
        d = json.loads(external.read_text())
        for k, v in d.get("cpu_seconds", {}).items():
            stages[f"timing[{k}] (time(1) user)"] = v
    total = sum(stages.values())
    verify_cpu = sum(v for k, v in stages.items() if k.startswith("verification"))
    configs = 0
    if (RAW / "candidates.json").exists():
        c = json.loads((RAW / "candidates.json").read_text())
        configs = sum(len(w["arms"]) for w in c["workloads"].values())
    aborted = dict(attempts=4, estimated_cpu_seconds=3400,
                   note=("Four timing attempts were started and stopped when it became "
                         "clear that 32 repetitions of every configuration did not fit the "
                         "1800 CPU-second budget. Their CPU is not recorded in an artifact "
                         "and is estimated from wall time x two workers; the accepted "
                         "stages are the ones summed above."))
    payload = dict(total_cpu_seconds=round(total, 1), stages=stages,
                   verification_share=round(verify_cpu / total, 4) if total else None,
                   configurations=configs, budget=CPU_BUDGET,
                   verify_share_required=VERIFY_SHARE,
                   verify_share_ok=(verify_cpu / total >= VERIFY_SHARE) if total else None,
                   within_budget=total + aborted["estimated_cpu_seconds"] <= CPU_BUDGET,
                   accepted_within_budget=total <= CPU_BUDGET,
                   aborted=aborted)
    out_json("budget.json", payload)
    return payload


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["recover", "build", "screen", "timing", "timing-shard",
                                      "merge-timing", "verify", "mem", "gate", "report",
                                      "budget", "all"])
    ap.add_argument("--reps", type=int, default=REPS)
    ap.add_argument("--shards", type=int, default=2)
    ap.add_argument("--shard", type=int, default=None)
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--workloads", nargs="+", default=["git", "stdlib"])
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args(argv)
    ARCH.mkdir(parents=True, exist_ok=True)
    if args.stage == "recover":
        stage_recover(args); return 0
    if args.stage == "build":
        stage_build(args); return 0
    if args.stage == "screen":
        stage_screen(args); return 0
    if args.stage == "timing":
        stage_timing(args); return 0
    if args.stage == "timing-shard":
        stage_timing_shard(args); return 0
    if args.stage == "merge-timing":
        stage_merge_timing(args); return 0
    if args.stage == "verify":
        stage_verify(args); return 0
    if args.stage == "mem":
        stage_mem(args); return 0
    if args.stage == "gate":
        stage_gate(args); return 0
    if args.stage == "report":
        stage_report(args); return 0
    if args.stage == "budget":
        stage_budget(args); return 0
    if args.stage == "all":
        stage_recover(args)
        stage_build(args)
        stage_mem(args)
        stage_timing(args)
        stage_verify(args)
        stage_gate(args)
        stage_budget(args)
        stage_report(args)
        stage_budget(args)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
