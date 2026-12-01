"""R251 Phase B/C/E: exact temporal coordinate transport.

For parent token sequence ``A`` and child token sequence ``B`` the alignment
(``rapidfuzz`` opcodes, the R165/R169 kernel) yields maximal exact matching
intervals ``(a, b, length)``.  A parent occurrence at position ``x`` inside
``[a, a+length)`` maps to the child position ``b + x - a``; occurrences in unmatched
child intervals are stored as *residual* postings.  The result must equal an
independently constructed child posting list exactly, and every archive stores its
coordinate map once per revision rather than once per term.

Three coordinate-map encodings are compared, all decoding to the same interval list:

``raw``          absolute ``(a, b, length)`` varints
``shift-rle``    runs of equal shift (``b - a``): one shift per run, then ``(a, len)``
``windows``      the *edit* windows only (``a_start, a_len, b_start, b_len``); the
                 matching intervals are the complement, so one entry per edit rather
                 than one per match

Designs (Phase E) differ only in what is persisted:

``independent``     zstd source frames + separately stored coordinate map
``shared-compute``  one alignment feeds a token-aligned source script *and* a
                    separately stored coordinate map (computation shared, bytes not)
``shared-persist``  the token-aligned source script is the only persisted
                    transformation; the coordinate map is derived from its copy
                    instructions at read time

A source copy is emitted only when the parent bytes equal the child bytes for that
token cell, so a normalized token match never silently implies byte equality.
"""
import bisect
import collections
import hashlib
import time

import qcodec as Q

MAX_OUT = 1 << 27


# ---------------------------------------------------------------- alignment
def token_opcodes(a, b):
    """Exact token alignment; the R165/R169 kernel, unchanged."""
    from rapidfuzz.distance import Levenshtein
    ids = {}
    out_a = []
    out_b = []
    for t in a:
        i = ids.get(t)
        if i is None:
            i = ids[t] = len(ids)
        out_a.append(i)
    for t in b:
        i = ids.get(t)
        if i is None:
            i = ids[t] = len(ids)
        out_b.append(i)
    return [(tag, i1, i2, j1, j2) for tag, i1, i2, j1, j2
            in Levenshtein.opcodes(out_a, out_b)]


def edit_windows(ops):
    """``(a_start, a_len, b_start, b_len)`` for every non-equal opcode."""
    return [(i1, i2 - i1, j1, j2 - j1) for tag, i1, i2, j1, j2 in ops if tag != "equal"]


def intervals_from_windows(windows, na, nb):
    """Matching intervals = the complement of the edit windows.

    Raises when the windows are not a valid monotone edit script, which is what
    makes the complement sound.
    """
    out = []
    pa = pb = 0
    for a, al, b, bl in windows:
        if a < pa or b < pb:
            raise ValueError("non-monotone edit window")
        if a > pa or b > pb:
            if a - pa != b - pb:
                raise ValueError("unbalanced match segment")
            out.append((pa, pb, a - pa))
        pa, pb = a + al, b + bl
    if na > pa or nb > pb:
        if na - pa != nb - pb:
            raise ValueError("unbalanced tail segment")
        out.append((pa, pb, na - pa))
    return out


def intervals_of(a, b):
    return intervals_from_windows(edit_windows(token_opcodes(a, b)), len(a), len(b))


def translate(positions, intervals):
    """Map parent positions through the intervals; unmapped positions are dropped."""
    if not intervals:
        return []
    starts = [iv[0] for iv in intervals]
    out = []
    for p in positions:
        k = bisect.bisect_right(starts, p) - 1
        if k < 0:
            continue
        a, b, ln = intervals[k]
        if p < a + ln:
            out.append(b + (p - a))
    return out


def covered_starts(intervals):
    return [(iv[0], iv[0] + iv[2]) for iv in intervals]


def in_intervals(pos, starts):
    """``pos`` lies in a matching interval (mapped from a parent position)."""
    k = bisect.bisect_right(starts, pos, key=lambda x: x[0]) - 1
    if k < 0:
        return False
    a, end = starts[k]
    return a <= pos < end


# ---------------------------------------------------------------- map codecs
SCHEMES = ("raw", "shift-rle", "windows")


def encode_map(intervals, scheme, na=None, nb=None):
    out = bytearray()
    if scheme == "raw":
        Q.put_varint(out, len(intervals))
        for a, b, ln in intervals:
            Q.put_varint(out, a)
            Q.put_varint(out, b)
            Q.put_varint(out, ln)
        return bytes(out)
    if scheme == "shift-rle":
        runs = []
        for a, b, ln in intervals:
            d = b - a
            if runs and runs[-1][0] == d:
                runs[-1][1].append((a, ln))
            else:
                runs.append((d, [(a, ln)]))
        Q.put_varint(out, len(runs))
        for d, items in runs:
            Q.put_varint(out, (d << 1) if d >= 0 else ((-d << 1) | 1))
            Q.put_varint(out, len(items))
            prev = 0
            for a, ln in items:
                Q.put_varint(out, a - prev)
                Q.put_varint(out, ln)
                prev = a + ln
        return bytes(out)
    if scheme == "windows":
        wins = _windows_from_intervals(intervals, na, nb)
        Q.put_varint(out, na)
        Q.put_varint(out, nb)
        Q.put_varint(out, len(wins))
        pa = pb = 0
        for a, al, b, bl in wins:
            Q.put_varint(out, a - pa)
            Q.put_varint(out, al)
            Q.put_varint(out, b - pb)
            Q.put_varint(out, bl)
            pa, pb = a + al, b + bl
        return bytes(out)
    raise ValueError(scheme)


def _windows_from_intervals(intervals, na, nb):
    wins = []
    pa = pb = 0
    for a, b, ln in intervals:
        if a > pa or b > pb:
            wins.append((pa, a - pa, pb, b - pb))
        pa, pb = a + ln, b + ln
    if na is not None and (na > pa or nb > pb):
        wins.append((pa, na - pa, pb, nb - pb))
    return wins


def decode_map(blob, scheme):
    if scheme == "raw":
        n, i = Q.get_varint(blob, 0)
        out = []
        for _ in range(n):
            a, i = Q.get_varint(blob, i)
            b, i = Q.get_varint(blob, i)
            ln, i = Q.get_varint(blob, i)
            out.append((a, b, ln))
        if i != len(blob):
            raise ValueError("map length mismatch")
        return out
    if scheme == "shift-rle":
        n, i = Q.get_varint(blob, 0)
        out = []
        for _ in range(n):
            raw, i = Q.get_varint(blob, i)
            d = raw >> 1 if not raw & 1 else -(raw >> 1)
            m, i = Q.get_varint(blob, i)
            prev = 0
            for _ in range(m):
                da, i = Q.get_varint(blob, i)
                ln, i = Q.get_varint(blob, i)
                a = prev + da
                out.append((a, a + d, ln))
                prev = a + ln
        if i != len(blob):
            raise ValueError("map length mismatch")
        return out
    if scheme == "windows":
        na, i = Q.get_varint(blob, 0)
        nb, i = Q.get_varint(blob, i)
        n, i = Q.get_varint(blob, i)
        wins = []
        pa = pb = 0
        for _ in range(n):
            da, i = Q.get_varint(blob, i)
            al, i = Q.get_varint(blob, i)
            db, i = Q.get_varint(blob, i)
            bl, i = Q.get_varint(blob, i)
            a, b = pa + da, pb + db
            wins.append((a, al, b, bl))
            pa, pb = a + al, b + bl
        if i != len(blob):
            raise ValueError("map length mismatch")
        return intervals_from_windows(wins, na, nb)
    raise ValueError(scheme)


# ---------------------------------------------------------------- postings helpers
def gap_encode(ps):
    out = bytearray()
    last = 0
    for p in ps:
        Q.put_varint(out, p - last)
        last = p
    return bytes(out)


def gap_decode(blob):
    out = []
    i = 0
    cur = 0
    while i < len(blob):
        d, i = Q.get_varint(blob, i)
        cur += d
        out.append(cur)
    return out


def pack_records(recs):
    """``{tid: positions}`` -> keyed snapshot bytes (term ids ascending)."""
    out = bytearray()
    Q.put_varint(out, len(recs))
    ids = sorted(recs)
    prev = 0
    for tid in ids:
        Q.put_varint(out, tid - prev)
        prev = tid
        Q.put_varint(out, len(recs[tid]))
    for tid in ids:
        out += gap_encode(recs[tid])
    return bytes(out)


def unpack_records(blob):
    n, i = Q.get_varint(blob, 0)
    ids = []
    counts = []
    prev = 0
    for _ in range(n):
        d, i = Q.get_varint(blob, i)
        prev += d
        ids.append(prev)
        c, i = Q.get_varint(blob, i)
        counts.append(c)
    recs = {}
    for tid, c in zip(ids, counts):
        ps = []
        cur = 0
        for _ in range(c):
            d, i = Q.get_varint(blob, i)
            cur += d
            ps.append(cur)
        recs[tid] = ps
    if i != len(blob):
        raise ValueError("record blob length mismatch")
    return recs


# ---------------------------------------------------------------- source scripts
class Script:
    """Token-aligned copy/literal script, byte-verified at build time.

    One instruction per contiguous run, carrying *both* token advances:

    ``(0, parent_byte_off, n_bytes, n_parent_tokens, n_child_tokens)``  copy
    ``(1, literal_bytes, n_parent_tokens, n_child_tokens)``             literal

    A copy is emitted only after the parent and child byte ranges of every token
    cell in the run are compared equal, so a normalized token match never implies
    byte equality.  Parent tokens with no child counterpart (deletions) advance
    ``n_parent_tokens`` inside a literal run with empty bytes, which keeps the
    coordinate map derivable from the copy instructions alone.
    """

    __slots__ = ("instr", "n_bytes", "n_tokens")

    def __init__(self, instr, n_bytes, n_tokens):
        self.instr = instr
        self.n_bytes = n_bytes
        self.n_tokens = n_tokens

    def serialized(self):
        out = bytearray()
        Q.put_varint(out, self.n_bytes)
        Q.put_varint(out, self.n_tokens)
        Q.put_varint(out, len(self.instr))
        for ins in self.instr:
            if ins[0] == 0:
                out.append(0)
                Q.put_varint(out, ins[1])
                Q.put_varint(out, ins[2])
                Q.put_varint(out, ins[3])
                Q.put_varint(out, ins[4])
            elif ins[0] == 1:
                out.append(1)
                Q.put_varint(out, len(ins[1]))
                out += ins[1]
                Q.put_varint(out, ins[2])
                Q.put_varint(out, ins[3])
            else:
                raise ValueError("unknown instruction")
        return bytes(out)

    @classmethod
    def parse(cls, blob):
        nb, i = Q.get_varint(blob, 0)
        nt, i = Q.get_varint(blob, i)
        n, i = Q.get_varint(blob, i)
        instr = []
        for _ in range(n):
            if i >= len(blob):
                raise ValueError("truncated script")
            kind = blob[i]
            i += 1
            if kind == 0:
                off, i = Q.get_varint(blob, i)
                ln, i = Q.get_varint(blob, i)
                npar, i = Q.get_varint(blob, i)
                nch, i = Q.get_varint(blob, i)
                instr.append((0, off, ln, npar, nch))
            elif kind == 1:
                ln, i = Q.get_varint(blob, i)
                if i + ln > len(blob):
                    raise ValueError("literal overruns script")
                data = blob[i:i + ln]
                i += ln
                npar, i = Q.get_varint(blob, i)
                nch, i = Q.get_varint(blob, i)
                instr.append((1, data, npar, nch))
            else:
                raise ValueError("unknown instruction")
        if i != len(blob):
            raise ValueError("script length mismatch")
        return cls(instr, nb, nt)

    def intervals(self):
        """Coordinate intervals implied by the copy instructions."""
        out = []
        a = b = 0
        for ins in self.instr:
            if ins[0] == 0:
                out.append((a, b, ins[4]))
                a += ins[3]
                b += ins[4]
            else:
                a += ins[2]
                b += ins[3]
        return out

    def counts(self):
        a = b = 0
        for ins in self.instr:
            if ins[0] == 0:
                a += ins[3]
                b += ins[4]
            else:
                a += ins[2]
                b += ins[3]
        return a, b


def build_script(parent_raw, parent_spans, child_raw, child_spans, ops):
    """Byte-verified script from a token alignment."""
    instr = []
    na = len(parent_spans)
    nb = len(child_spans)

    def a_off(i):
        return parent_spans[i][0] if i < na else len(parent_raw)

    def b_off(i):
        return child_spans[i][0] if i < nb else len(child_raw)

    def emit_copy(poff, nbytes, npar, nch):
        if nch <= 0 and nbytes <= 0:
            return
        if instr and instr[-1][0] == 0 and instr[-1][1] + instr[-1][2] == poff:
            last = instr[-1]
            instr[-1] = (0, last[1], last[2] + nbytes, last[3] + npar, last[4] + nch)
        else:
            instr.append((0, poff, nbytes, npar, nch))

    def emit_lit(data, npar, nch):
        if not data and npar <= 0 and nch <= 0:
            return
        if instr and instr[-1][0] == 1:
            last = instr[-1]
            instr[-1] = (1, last[1] + data, last[2] + npar, last[3] + nch)
        else:
            instr.append((1, data, npar, nch))

    # leading bytes before the first token are covered explicitly
    if na and nb:
        pa, pb = parent_spans[0][0], child_spans[0][0]
    else:
        pa, pb = len(parent_raw), len(child_raw)
    if pa or pb:
        if pa == pb and parent_raw[:pa] == child_raw[:pb]:
            emit_copy(0, pa, 0, 0)
        else:
            emit_lit(child_raw[:pb], 0, 0)
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            if i2 - i1 != j2 - j1:
                raise ValueError("unbalanced equal opcode")
            for x, y in zip(range(i1, i2), range(j1, j2)):
                p0, p1 = a_off(x), a_off(x + 1)
                c0, c1 = b_off(y), b_off(y + 1)
                if p1 - p0 == c1 - c0 and parent_raw[p0:p1] == child_raw[c0:c1]:
                    emit_copy(p0, p1 - p0, 1, 1)
                else:
                    emit_lit(child_raw[c0:c1], 1, 1)
        else:
            emit_lit(child_raw[b_off(j1):b_off(j2)], i2 - i1, j2 - j1)
    total_a, total_b = Script(instr, len(child_raw), nb).counts()
    if total_a != na or total_b != nb:
        raise ValueError(f"script token coverage {total_a}/{na} {total_b}/{nb}")
    return Script(instr, len(child_raw), nb)


def apply_script(parent_raw, instr):
    out = bytearray()
    for ins in instr:
        if ins[0] == 0:
            end = ins[1] + ins[2]
            if end > len(parent_raw):
                raise ValueError("copy outside parent")
            out += parent_raw[ins[1]:end]
        else:
            out += ins[1]
    return bytes(out)


# ---------------------------------------------------------------- transport archive
class TransportArchive:
    """Temporal positional archive built on serialized coordinate transport."""

    def __init__(self, name, design="independent", scheme="windows",
                 checkpoint=4, max_depth=8, compress_map=True):
        self.name = name
        self.design = design
        self.scheme = scheme
        self.checkpoint = checkpoint
        self.max_depth = max_depth
        self.compress_map = compress_map
        self.nodes = {}
        self.lexicon = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.head_df = {}
        self._pos_cache = {}
        self._present_cache = {}
        self._src_cache = {}
        self.work = collections.Counter()
        self.stats = collections.Counter()

    # -- build ------------------------------------------------------------
    def build(self, corpus, g, oracle_index=None):
        start = time.perf_counter()
        cids = corpus.cids(g)
        cidset = set(cids)
        parent = acyclic_parent({c: p for c, p in corpus.parent_of().items()
                                 if c in cidset and p in cidset and p != c})
        terms = sorted({t for cid in cids for t in set(corpus.tokens_of(cid))})
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        depth = {}
        for cid in cids:
            path = []
            cur = cid
            while cur not in depth and cur in parent:
                if len(path) > 100_000:
                    raise ValueError("parent chain too long")
                path.append(cur)
                cur = parent[cur]
            d = depth.get(cur, 0)
            for node in reversed(path):
                d += 1
                depth[node] = d
            depth.setdefault(cid, d)
        # Bounded checkpoint policy: a node at chain depth divisible by the
        # checkpoint interval is stored whole, so no chain is longer than the
        # interval and a one-hop policy is simply checkpoint=1.
        base_of = {cid: (depth[cid] % self.checkpoint == 0 or cid not in parent)
                   for cid in cids}
        for cid in sorted(cids, key=lambda c: (depth[c], c)):
            toks = corpus.tokens_of(cid)
            recs = {}
            for p, t in enumerate(toks):
                recs.setdefault(self.lexicon[t], []).append(p)
            p = parent.get(cid)
            usable = (not base_of[cid]) and p is not None and p in self.nodes \
                and p != cid
            if not usable:
                body = Q.pack(pack_records(recs))
                self.nodes[cid] = dict(kind="base", parent=None, payload=body,
                                       nterms=len(recs), depth=0)
                self.bytes["base_payload"] += len(body)
                self.bytes["node_header"] += 16
                self._store_source(cid, corpus, None, None)
                continue
            prz = corpus.tokens_of(p)
            ops = token_opcodes(prz, toks)
            intervals = intervals_from_windows(edit_windows(ops), len(prz), len(toks))
            # Residual coverage is the matched region in *child* coordinates: a
            # child position inside [b, b+len) already has a parent preimage, so it
            # must never also be stored as residual.
            covered = [(b, b + ln) for _a, b, ln in intervals]
            residual = {}
            for tid, ps in recs.items():
                keep = [x for x in ps if not in_intervals(x, covered)]
                if keep:
                    residual[tid] = keep
            if self.design == "shared-persist":
                map_blob = b""
            else:
                mb = encode_map(intervals, self.scheme, len(prz), len(toks))
                map_blob = Q.pack(mb) if self.compress_map else Q.pack_raw(mb)
            rbody = Q.pack(pack_records(residual)) if residual else b""
            prev_recs = None
            self.nodes[cid] = dict(kind="delta", parent=p, payload=map_blob,
                                   residual=rbody, nterms=len(residual),
                                   depth=self.nodes[p]["depth"] + 1 if self.nodes[p]["kind"] != "base" else 1,
                                   intervals=intervals, npair=(len(prz), len(toks)))
            self.bytes["map_payload"] += len(map_blob)
            self.bytes["residual_payload"] += len(rbody)
            self.bytes["node_header"] += 16
            self.stats["delta_nodes"] += 1
            self.stats["translated_positions"] += sum(
                len(translate(ps, intervals)) for ps in recs.values())
            self.stats["residual_positions"] += sum(len(v) for v in residual.values())
            self._store_source(cid, corpus, p, ops)
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        self._build_head_df(corpus, g)
        self.bytes["archive_total"] = sum(
            self.bytes[k] for k in ("base_payload", "map_payload", "residual_payload",
                                    "node_header", "source_payload", "source_header",
                                    "lexicon", "head_df"))
        self.build_seconds = time.perf_counter() - start
        self.stats["base_nodes"] = sum(1 for n in self.nodes.values() if n["kind"] == "base")
        self.stats["max_depth"] = max((n["depth"] for n in self.nodes.values()), default=0)
        return self

    def _store_source(self, cid, corpus, parent_cid, ops):
        raw = corpus.raw[cid]
        if parent_cid is None or self.design == "independent":
            body = Q.pack(raw)
            self.nodes[cid]["source"] = dict(kind="frame", body=body)
            self.bytes["source_payload"] += len(body)
            self.bytes["source_header"] += 16
            return
        script = build_script(corpus.raw[parent_cid], corpus.spans(parent_cid),
                              raw, corpus.spans(cid), ops)
        blob = script.serialized()
        body = Q.pack(blob)
        self.nodes[cid]["source"] = dict(kind="script", body=body)
        self.bytes["source_payload"] += len(body)
        self.bytes["source_header"] += 16
        self.stats["script_bytes"] += len(blob)
        self.stats["copy_instr"] += sum(1 for i in script.instr if i[0] == 0)
        self.stats["literal_instr"] += sum(1 for i in script.instr if i[0] == 1)

    def _build_head_df(self, corpus, g):
        active = corpus.ordered(g)
        df = collections.defaultdict(list)
        for cid in active:
            for t in set(corpus.tokens_of(cid)):
                df[self.lexicon[t]].append(cid)
        blob = pack_records({tid: sorted(v) for tid, v in df.items()})
        packed = Q.pack(blob)
        self.head_df = df
        self.bytes["head_df"] = len(packed)
        self._head_index = {tid: set(v) for tid, v in df.items()}

    # -- read path --------------------------------------------------------
    def _intervals(self, cid):
        node = self.nodes[cid]
        if node["kind"] == "base":
            return None
        if node.get("intervals") is not None:
            return node["intervals"]
        if self.design == "shared-persist":
            blob, dec = Q.unpack(node["source"]["body"])
            self.work["decompressed"] += dec
            self.work["map_bytes"] += len(node["source"]["body"])
            script = Script.parse(blob)
            node["intervals"] = script.intervals()
        else:
            body, dec = Q.unpack(node["payload"])
            self.work["decompressed"] += dec
            self.work["map_bytes"] += len(node["payload"])
            na, nb = node["npair"]
            node["intervals"] = decode_map(body, self.scheme)
        return node["intervals"]

    def _records(self, cid):
        """Full ``{tid: positions}`` for one node, reconstructed through the chain."""
        cached = self._pos_cache.get(cid)
        if cached is not None:
            return cached
        node = self.nodes[cid]
        if node["kind"] == "base":
            body, dec = Q.unpack(node["payload"])
            self.work["decompressed"] += dec
            self.work["posting_bytes"] += len(node["payload"])
            recs = unpack_records(body)
            self.work["nodes_read"] += 1
            self._pos_cache[cid] = recs
            return recs
        parent = self._records(node["parent"])
        self.work["nodes_read"] += 1
        intervals = self._intervals(cid)
        out = {}
        for tid, ps in parent.items():
            m = translate(ps, intervals)
            if m:
                out[tid] = m
        if node["residual"]:
            rbody, dec = Q.unpack(node["residual"])
            self.work["decompressed"] += dec
            self.work["residual_bytes"] += len(node["residual"])
            for tid, ps in unpack_records(rbody).items():
                cur = out.get(tid)
                if cur:
                    merged = sorted(cur + ps)
                    if any(b <= a for a, b in zip(merged, merged[1:])):
                        raise ValueError("duplicate position after merge")
                    out[tid] = merged
                else:
                    out[tid] = ps
        self._pos_cache[cid] = out
        return out

    def positions(self, cid, tid):
        return self._records(cid).get(tid, [])

    def source(self, cid):
        got = self._src_cache.get(cid)
        if got is not None:
            return got
        node = self.nodes[cid]
        body, dec = Q.unpack(node["source"]["body"])
        self.work["decompressed"] += dec
        self.work["source_bytes"] += len(node["source"]["body"])
        self.work["source_records"] += 1
        if node["source"]["kind"] == "frame":
            self._src_cache[cid] = body
            return body
        parent = self.source(node["parent"])
        script = Script.parse(body)
        out = apply_script(parent, script.instr)
        self._src_cache[cid] = out
        return out

    def clear_cache(self):
        self._pos_cache.clear()
        self._src_cache.clear()

    # -- query ------------------------------------------------------------
    def run_phrase(self, q, active):
        work = collections.Counter()
        before = collections.Counter(self.work)
        q = tuple(q)
        if not self.lexicon or any(t not in self.lexicon for t in q):
            return {}, work
        tids = [self.lexicon[t] for t in q]
        sets = []
        for tid in tids:
            s = self._head_index.get(tid)
            if not s:
                return {}, work
            sets.append(s)
        cands = set(sets[0])
        for s in sets[1:]:
            cands &= s
            if not cands:
                break
        if active is not None:
            cands &= active
        out = {}
        for cid in sorted(cands):
            lists = [self.positions(cid, tid) for tid in tids]
            n = _count_lists(lists, self._dl(cid), len(q))
            if n:
                out[cid] = n
            work["position_paths"] += 1
            if self.nodes[cid]["kind"] == "delta":
                work["transport_engaged"] += 1
        for k, v in self.work.items():
            work[k] = v - before.get(k, 0)
        return out, work

    def _dl(self, cid):
        node = self.nodes[cid]
        if node["kind"] == "delta":
            return node["npair"][1]
        return max((max(v) + 1 for v in self._records(cid).values()), default=0)

    # -- verification -----------------------------------------------------
    def verify_positions(self, corpus, cids=None):
        """Reconstruct every node's postings and compare with independent postings."""
        bad = []
        cids = cids or sorted(self.nodes)
        for cid in cids:
            want = {}
            for p, t in enumerate(corpus.tokens_of(cid)):
                want.setdefault(self.lexicon[t], []).append(p)
            got = self._records(cid)
            if got != want:
                missing = {k: want[k] for k in want if got.get(k) != want[k]}
                bad.append(dict(cid=cid, kind=self.nodes[cid]["kind"],
                                n_terms_got=len(got), n_terms_want=len(want),
                                sample=list(missing.items())[:2]))
                if len(bad) >= 5:
                    break
        return dict(ok=not bad, checked=len(cids), failures=bad)

    def verify_sources(self, corpus, cids=None):
        bad = []
        cids = cids or sorted(self.nodes)
        for cid in cids:
            got = self.source(cid)
            if got != corpus.raw[cid]:
                bad.append(dict(cid=cid, got=len(got), want=len(corpus.raw[cid])))
                if len(bad) >= 5:
                    break
        return dict(ok=not bad, checked=len(cids), failures=bad)


def acyclic_parent(parent):
    """Drop parent edges that close a cycle.

    Revisions are content-addressed, so an article that reverts to an earlier text
    can make two content ids each other's parent.  A cycle has no base to transport
    from, so the edge that closes it is removed and the node becomes a base.
    """
    parent = dict(parent)
    state = {}
    for start in list(parent):
        if state.get(start) == 2:
            continue
        trail = []
        idx = {}
        cur = start
        while cur is not None:
            if state.get(cur) == 2:
                break
            if cur in idx:
                parent.pop(cur, None)
                break
            idx[cur] = len(trail)
            trail.append(cur)
            cur = parent.get(cur)
        for n in trail:
            state[n] = 2
    return parent


def _count_lists(lists, dl, length):
    if not lists or any(not x for x in lists):
        return 0
    i, sup = min(((i, lists[i]) for i in range(len(lists))), key=lambda e: len(e[1]))
    limit = dl - length
    starts = {p - i for p in sup if 0 <= p - i <= limit}
    for j in range(len(lists)):
        if j == i or not starts:
            continue
        starts.intersection_update(p - j for p in lists[j])
    return len(starts)
