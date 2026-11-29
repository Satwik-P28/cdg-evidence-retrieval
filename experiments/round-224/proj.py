"""R226/R227: stable-segment occurrence projection.

R219's shared-transform arm (E) compresses the archive well and answers queries badly.
The measurement that exposes why is in `research/rounds/round-219/report.md`: for each
*term* of each query it walks a per-document chain, decoding a document checkpoint, then
one alignment and one exception blob per replayed revision, for every active document.
The alignment is shared; the *access shape* is not.

This module keeps the shared alignment and changes the access shape, in two variants:

P   anchor-composed projection, depth 1
    One composed monotone interval map per (doc, revision) describes every token that
    survives from the revision's checkpoint anchor.  A term's occurrences are projected
    through that one map: `child = anchor + (p - a_lo)` for the interval containing `p`,
    and anchor positions outside every interval are deleted.  Child positions that no
    anchor token projects onto are stored as exceptions, absolute, term-major.
    A term query therefore decodes: one document checkpoint (shared by every term of the
    query and cacheable), one interval map, one exception blob.  No replay.

P2  per-step replay, term-major exceptions, depth <= checkpoint-1
    Exactly R219-E's stored objects (one step transform and one exception blob per
    revision) with the exceptions re-partitioned term-major instead of revision-major, so
    one blob answers a term for the whole history.  Storage is therefore E's storage; the
    depth is not 1.  This is the depth-bounded alternative to P's byte-bounded read.

Correctness contract (both variants)
------------------------------------
For a document whose token alignment between consecutive revisions is monotone and
consists of equal blocks, for term t and revision s:

    positions(t, s) = image(map(anchor(s), s), positions(t, anchor(s)))
                      union exceptions(t, s)

where anchor(s) = checkpoint-anchor of s and `image` drops anchor positions that lie in
no equal block.  P computes `map` by composing the step maps anchor..s, so the image is
identical to replaying P2's step maps; `verify_all` checks both against an independent
token-stream oracle, never against each other.

The alignment itself is `difflib.SequenceMatcher` on token ids (as in R219): monotone and
order-preserving.  Non-monotone reuse (a fragment copied to two child locations) is *not*
representable and is treated as an insertion, i.e. as an exception.  That is exact -- the
image simply does not contain it -- and the tests include a reordering case.
"""
import bisect
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
for _sub in reversed(("round-224", "round-219", "round-218", "round-217",
                      "round-214", "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / _sub))

import archive as A  # noqa: E402
import shared as S  # noqa: E402
import positions as POS  # noqa: E402

c = A.c
COMP = zstd.ZstdCompressor(level=6)
DEC = zstd.ZstdDecompressor()
CHECKPOINT = 8
ARMS = ("P", "P2")


def u(n):
    return c.uvarint(n)


def z(raw):
    return COMP.compress(bytes(raw))


def unz(raw):
    try:
        return DEC.decompress(bytes(raw))
    except zstd.ZstdError as exc:
        raise ValueError("corrupt or truncated compressed block: %s" % exc) from exc


# ---------------------------------------------------------------- interval maps
def identity(n):
    return [(0, n, 0)] if n else []


def enc_map(intervals, child_len):
    """n, child_len, then (a delta, b delta, length) per interval."""
    body = bytearray(u(len(intervals)) + u(child_len))
    last_a = last_b = 0
    for a, n, b in intervals:
        body += u(a - last_a) + u(b - last_b) + u(n)
        last_a, last_b = a, b
    return bytes(body)


def dec_map(body, strict=True):
    n, i = c.read_uvarint(body, 0)
    child_len, i = c.read_uvarint(body, i)
    out, last_a, last_b = [], 0, 0
    for _ in range(n):
        da, i = c.read_uvarint(body, i)
        db, i = c.read_uvarint(body, i)
        ln, i = c.read_uvarint(body, i)
        if ln <= 0:
            raise ValueError("empty interval")
        last_a += da
        last_b += db
        if out and last_a < out[-1][0] + out[-1][1]:
            raise ValueError("interval map is not strictly monotone")
        out.append((last_a, ln, last_b))
    if any(b + ln > child_len for _a, ln, b in out):
        raise ValueError("interval past the child length")
    if strict and i != len(body):
        raise ValueError("trailing or truncated interval map")
    return out, child_len


def _starts(intervals):
    return [iv[0] for iv in intervals]


def image(intervals, positions):
    """Child positions of the anchor positions that survive, ascending."""
    if not intervals or not positions:
        return []
    starts = _starts(intervals)
    out = []
    for p in positions:
        k = bisect.bisect_right(starts, p) - 1
        if k < 0:
            continue
        a, n, b = intervals[k]
        if a <= p < a + n:
            out.append(b + (p - a))
    return out


def covered(intervals):
    """Child ranges covered by the map, sorted and merged."""
    out = []
    for _a, n, b in intervals:
        if out and out[-1][0] + out[-1][1] == b:
            out[-1] = (out[-1][0], out[-1][1] + n)
        else:
            out.append((b, n))
    return out


def in_cover(cover, p):
    starts = [cc[0] for cc in cover]
    k = bisect.bisect_right(starts, p) - 1
    if k < 0:
        return False
    lo, ln = cover[k]
    return lo <= p < lo + ln


def uncovered(cover, positions):
    return [p for p in positions if not in_cover(cover, p)]


def compose(m1, m2):
    """(anchor -> mid) then (mid -> child) as one anchor -> child interval map.

    Both maps are monotone.  Where m2 deletes a run of mid positions, the corresponding
    anchor positions are deleted from the composition; interval boundaries are split only
    where m2 has a boundary.
    """
    out = []
    for a, n, b in m1:
        pos = 0
        while pos < n:
            mid = b + pos
            j = _index_of(m2, mid)
            if j is None:
                nxt = _next_start(m2, mid)
                skip = (nxt - mid) if nxt is not None else (n - pos)
                pos += max(1, min(skip, n - pos))
                continue
            m_a, m_n, m_b = m2[j]
            take = min(n - pos, m_a + m_n - mid)
            _push(out, a + pos, take, m_b + (mid - m_a))
            pos += take
    return out


def _index_of(m2, p):
    starts = _starts(m2)
    k = bisect.bisect_right(starts, p) - 1
    if k < 0:
        return None
    a, n, _b = m2[k]
    return k if a <= p < a + n else None


def _next_start(m2, p):
    for a, _n, _b in m2:
        if a > p:
            return a
    return None


def _steps(parent_ids, child_ids):
    """The step map from one revision's token ids to the next."""
    ops = c.opcodes(parent_ids, child_ids)
    return [(i1, i2 - i1, j1) for tag, i1, i2, j1, _j2 in ops
            if tag == "equal" and i2 > i1]


def _push(out, a, n, b):
    if out and out[-1][0] + out[-1][1] == a and out[-1][2] + out[-1][1] == b:
        out[-1] = (out[-1][0], out[-1][1] + n, out[-1][2])
    else:
        out.append((a, n, b))


# ---------------------------------------------------------------- exception encoding
def enc_exc(per_doc):
    """{doc: {seq: [positions]}} -> one blob per term."""
    body = bytearray(u(len(per_doc)))
    last_doc = 0
    for doc, seqs in sorted(per_doc.items()):
        body += u(doc - last_doc)
        last_doc = doc
        body += u(len(seqs))
        last_seq = 0
        for seq, positions in sorted(seqs.items()):
            body += u(seq - last_seq) + u(len(positions))
            last_seq = seq
            prev = 0
            for p in positions:
                body += u(p - prev)
                prev = p
    return z(body)


def dec_exc(blob, strict=True):
    body = unz(blob)
    ndoc, i = c.read_uvarint(body, 0)
    out, doc = {}, 0
    for _ in range(ndoc):
        dd, i = c.read_uvarint(body, i)
        doc += dd
        nseq, i = c.read_uvarint(body, i)
        seqs, last_seq = {}, 0
        for _ in range(nseq):
            ds, i = c.read_uvarint(body, i)
            last_seq += ds
            k, i = c.read_uvarint(body, i)
            positions, prev = [], 0
            for _ in range(k):
                v, i = c.read_uvarint(body, i)
                if positions and v == 0:
                    raise ValueError("exception positions are not strictly ascending")
                prev += v
                positions.append(prev)
            seqs[last_seq] = positions
        out[doc] = seqs
    if strict and i != len(body):
        raise ValueError("trailing or truncated exception record")
    return out


# ---------------------------------------------------------------- build
def build(corpus, out_path, arm="P", checkpoint=CHECKPOINT, tf_header=False):
    if arm not in ARMS:
        raise ValueError(arm)
    docs = A.load_corpus(corpus)
    ids, token_of, term_of = S.token_ids(docs)
    by_rev = S.positions_by_revision(ids)
    transforms = S.build_transforms(ids)
    last_seq = {doc: len(rows) - 1 for doc, rows in docs.items()}
    df = defaultdict(int)
    for key, row in ids.items():
        for term in set(row):
            df[term] += 1

    if Path(out_path).exists():
        Path(out_path).unlink()
    con = A.create(out_path, dict(
        format="cdg-r224-projection-v1", arm=arm, source=str(corpus),
        tokenizer=c.TOKENIZER, checkpoint=checkpoint, block=0,
        tf_header=bool(tf_header),
        alignment="difflib monotone equal blocks; non-monotone reuse becomes an exception",
        causal="ascending (doc, seq)"))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL,"
                " df INTEGER NOT NULL)")
    con.execute("CREATE TABLE docs(doc INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL)")
    con.executemany("INSERT INTO docs VALUES (?,?)", sorted(last_seq.items()))
    con.executemany("INSERT INTO dict VALUES (?,?,?)",
                    [(t, token_of[t], df[t]) for t in range(len(term_of))])
    con.execute("CREATE TABLE ckpt(doc INTEGER, base INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,base))")
    con.execute("CREATE TABLE xmap(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    con.execute("CREATE TABLE pexc(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")

    ckrows, xrows = [], []
    exc_by_term = defaultdict(dict)          # term -> {doc: {seq: [positions]}}
    per_doc = defaultdict(list)
    for doc, seq in sorted(ids):
        per_doc[doc].append(seq)

    for doc, seqs in sorted(per_doc.items()):
        if seqs != list(range(len(seqs))):
            raise ValueError("document %r has non-contiguous revisions: %r" % (doc, seqs))
        composed = None
        for seq in seqs:
            base = seq - (seq % checkpoint)
            if seq == base:
                anchor = seq
                composed = identity(len(ids[(doc, seq)]))
                ckrows.append((doc, seq, z(S.encode_vector(
                    sorted(by_rev[(doc, seq)].items())))))
                continue
            blocks, child_len, ranges = transforms[(doc, seq)]
            step = [(b[0], b[2], b[1]) for b in blocks]
            if arm == "P":
                composed = compose(composed, step)
                cover = covered(composed)
                xrows.append((doc, seq, z(enc_map(composed, child_len))))
            else:
                cover = [(lo, hi - lo) for lo, hi in ranges]
                xrows.append((doc, seq, z(S.encode_transform(blocks, child_len))))
            for term, positions in by_rev[(doc, seq)].items():
                add = uncovered(cover, positions) if arm == "P" else \
                    S.additions(ranges, positions)
                if add:
                    exc_by_term[term].setdefault(doc, {})[seq] = add

    con.executemany("INSERT INTO ckpt VALUES (?,?,?)", ckrows)
    con.executemany("INSERT INTO xmap VALUES (?,?,?)", xrows)
    con.executemany("INSERT INTO pexc VALUES (?,?)",
                    [(term, enc_exc(per_doc_exc))
                     for term, per_doc_exc in sorted(exc_by_term.items())])

    if tf_header:
        con.execute("CREATE TABLE tfvec(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                    " PRIMARY KEY(doc,seq))")
        con.executemany("INSERT INTO tfvec VALUES (?,?,?)", [
            (doc, seq, POS.enc_tfvec(sorted((t, len(p)) for t, p in
                                            by_rev[(doc, seq)].items())))
            for doc, seq in sorted(ids)])

    con.commit()
    A.finalize(con)
    n_exc = sum(len(s) for d in exc_by_term.values() for s in d.values())
    return dict(arm=arm, path=str(out_path), bytes=A.archive_bytes(out_path),
                tf_header=bool(tf_header), checkpoint=checkpoint,
                terms=len(term_of), revisions=len(ids),
                positions=sum(len(v) for rev in by_rev.values() for v in rev.values()),
                exception_lists=n_exc,
                exception_positions=sum(len(p)
                                        for d in exc_by_term.values()
                                        for s in d.values() for p in s.values()))


# ---------------------------------------------------------------- reader
class ProjIndex:
    """Exact projection reader.  `cache` is the shared R219 ByteCache."""

    def __init__(self, path, cache=None):
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        self.arm = self.meta["arm"]
        self.checkpoint = int(self.meta["checkpoint"])
        self.tf_header = self.meta.get("tf_header") in ("1", "true", "True")
        self.term_of, self.token_of, self.df = {}, {}, {}
        for term, token, df in self.con.execute("SELECT term,token,df FROM dict"):
            self.term_of[bytes(token)] = term
            self.token_of[term] = bytes(token)
            self.df[term] = df
        self.last_seq = dict(self.con.execute("SELECT doc,last_seq FROM docs"))
        self.cache = cache
        self.timer = None
        self.stats = dict(blobs=0, decoded_bytes=0, blocks=0, replay_steps=0,
                          max_replay=0, cache_hits=0, cache_misses=0, corrections=0,
                          candidates=0, verified=0, workspace_bytes=0,
                          max_activated_bytes=0, max_decoded_bytes_per_term=0,
                          term_calls=0, dependency_depth=0)
        self._calls = 0

    def begin_query(self):
        self.stats["workspace_bytes"] = 0

    def close(self):
        self.con.close()

    def mark(self, stage):
        if self.timer is not None:
            self.timer.mark(stage)

    # -- blob access -------------------------------------------------
    def _blob(self, sql, args, decoder, kind, charge, empty):
        key = (kind,) + tuple(args)
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        row = self.con.execute(sql, args).fetchone()
        self.mark("lookup")
        raw = bytes(row[0]) if row else None
        val = decoder(raw) if raw is not None else empty
        self.stats["blobs"] += 1
        self.stats["decoded_bytes"] += len(raw) if raw else 0
        self._call_bytes = getattr(self, "_call_bytes", 0) + (len(raw) if raw else 0)
        self.mark("decompress")
        if self.cache is not None:
            self.stats["cache_misses"] += 1
            self.cache.put(key, val, charge(val, raw))
        return val

    def _ckpt(self, doc, base):
        return self._blob("SELECT data FROM ckpt WHERE doc=? AND base=?", (doc, base),
                          lambda raw: dict(S.decode_vector(unz(raw))), "pckpt",
                          lambda v, raw: K_charge_vector(v, raw), {})

    def _map(self, doc, seq):
        return self._blob("SELECT data FROM xmap WHERE doc=? AND seq=?", (doc, seq),
                          lambda raw: dec_map(unz(raw))[0], "pmap",
                          lambda v, raw: 64 + 16 * len(v), [])

    def _step(self, doc, seq):
        return self._blob("SELECT data FROM xmap WHERE doc=? AND seq=?", (doc, seq),
                          lambda raw: S.decode_transform(unz(raw))[0], "pmap",
                          lambda v, raw: 64 + 16 * len(v), [])

    def _exc(self, tid):
        return self._blob("SELECT data FROM pexc WHERE term=?", (tid,),
                          dec_exc, "pexc",
                          lambda v, raw: 64 + 8 * sum(
                              len(p) for s in v.values() for p in s.values()), {})

    # -- queries ------------------------------------------------------
    def positions(self, term, keys):
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        self._call_bytes = 0
        self.stats["term_calls"] += 1
        exc = self._exc(tid)
        by_doc = defaultdict(set)
        for doc, seq in keys:
            by_doc[doc].add(seq)
        out = {}
        for doc, seqs in by_doc.items():
            exd = exc.get(doc, {})
            for seq in sorted(seqs):
                base = seq - (seq % self.checkpoint)
                pos = list(self._ckpt(doc, base).get(tid, []))
                if seq != base and self.arm == "P":
                    pos = image(self._map(doc, seq), pos)
                    self.stats["replay_steps"] += 1
                    self.stats["max_replay"] = max(self.stats["max_replay"], 1)
                    self.stats["dependency_depth"] = max(
                        self.stats["dependency_depth"], 2)
                    add = exd.get(seq)
                    if add:
                        pos = sorted(set(pos).union(add))
                        self.stats["corrections"] += 1
                elif seq != base:
                    for s in range(base + 1, seq + 1):
                        pos = S.derived(self._step(doc, s), pos)
                        add = exd.get(s)
                        if add:
                            pos = sorted(set(pos).union(add))
                            self.stats["corrections"] += 1
                        self.stats["replay_steps"] += 1
                    self.stats["max_replay"] = max(self.stats["max_replay"],
                                                   seq - base)
                    self.stats["dependency_depth"] = max(
                        self.stats["dependency_depth"], 1 + seq - base)
                if pos:
                    out[(doc, seq)] = pos
        self.stats["max_activated_bytes"] = max(self.stats["max_activated_bytes"],
                                                self._call_bytes)
        decoded_now = sum(len(p) for p in out.values())
        self.stats["max_decoded_bytes_per_term"] = max(
            self.stats["max_decoded_bytes_per_term"], 8 * decoded_now)
        return out

    def count_phrase(self, phrase_ids, keys):
        """Exact overlapping phrase counts from projected positions."""
        lists = [self.positions(t, keys) for t in phrase_ids]
        out = {}
        if not lists or not lists[0]:
            return out
        for key, first in lists[0].items():
            others = []
            missing = False
            for m in lists[1:]:
                v = m.get(key)
                if v is None:
                    missing = True
                    break
                others.append(set(v))
            if missing:
                continue
            n = 0
            for p in first:
                if all((p + i + 1) in others[i] for i in range(len(others))):
                    n += 1
            if n:
                out[key] = n
        self.stats["candidates"] += len(out)
        return out


def K_charge_vector(value, raw):
    """A decoded revision vector: dict entries plus the positions it holds."""
    npos = sum(len(v) for v in value.values())
    return 64 + 72 * len(value) + 8 * npos + (len(raw) if raw else 0)


# ---------------------------------------------------------------- verification
def oracle(docs):
    ids, token_of, term_of = S.token_ids(docs)
    return ids, S.positions_by_revision(ids), token_of, term_of


def verify_all(corpus, index_path, keys=None, cache=None):
    """Every position list the projection can return must equal the oracle's."""
    docs = A.load_corpus(corpus)
    ids, by_rev, _token_of, _term_of = oracle(docs)
    if cache is None:
        import cache as K
        cache = K.ByteCache(None)
    idx = ProjIndex(index_path, cache=cache)
    keys = sorted(keys or by_rev)
    allkeys = set(keys)
    diffs = checked = bad_sort = 0
    for term in sorted(idx.token_of):
        got = idx.positions(term, allkeys)
        for key in keys:
            want = by_rev[key].get(term, [])
            have = got.get(key, [])
            checked += 1
            if have != want:
                diffs += 1
            if have != sorted(have) or len(have) != len(set(have)):
                bad_sort += 1
    stats = dict(idx.stats)
    idx.close()
    return dict(checked=checked, diffs=diffs, unsorted=bad_sort,
                ok=diffs == 0 and bad_sort == 0, stats=stats)


def verify_phrases(corpus, index_path, phrases, cutoffs):
    docs = A.load_corpus(corpus)
    ids, by_rev, _token_of, term_of = oracle(docs)
    idx = ProjIndex(index_path)
    last = {doc: len(rows) - 1 for doc, rows in docs.items()}
    out = []
    for phrase in phrases:
        pids = [term_of.get(t) for t in phrase]
        for cutoff in cutoffs:
            active = {(doc, min(cutoff, last[doc])) for doc in docs}
            got = idx.count_phrase(pids, active) if all(p is not None for p in pids) else {}
            want = {}
            for key in active:
                lists = [set(by_rev[key].get(term_of[t], [])) for t in phrase]
                if not all(lists):
                    continue
                n = sum(1 for p in lists[0]
                        if all((p + i + 1) in lists[i + 1] for i in range(len(lists) - 1)))
                if n:
                    want[key] = n
            out.append(dict(phrase="/".join(t.decode() for t in phrase), cutoff=cutoff,
                            match=(got == want), got=len(got), want=len(want),
                            occurrences=sum(got.values())))
    idx.close()
    return out


def main():
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--arms", default="P,P2")
    ap.add_argument("--checkpoint", type=int, default=CHECKPOINT)
    ap.add_argument("--verify", action="store_true")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=Path(a.corpus).stem, arms={})
    for arm in a.arms.split(","):
        path = out / ("proj-%s.sqlite" % arm)
        stats = build(a.corpus, path, arm, checkpoint=a.checkpoint)
        stats["components"] = POS.component_bytes(path)
        if a.verify:
            stats["verify"] = verify_all(a.corpus, path)["ok"]
        report["arms"]["%s-k%d" % (arm, a.checkpoint)] = stats
        print(arm, a.checkpoint, stats["bytes"],
              stats.get("verify", ""), flush=True)
    (out / ("projection-%s-k%d.json" % (report["corpus"], a.checkpoint))).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
