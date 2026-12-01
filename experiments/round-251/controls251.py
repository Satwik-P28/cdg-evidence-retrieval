"""R251 Phase C: strong exact controls over the same historical revisions.

Every arm here answers the identical contract as the transport archive --
``run_phrase(q, active) -> (exact counts, work)`` -- and is charged a complete
archive: postings, directories, lexicon, the head-revision document-frequency index
every arm needs to find candidates, and the same source archive.

Arms:

``gap-comp``    per node, one keyed gap-coded snapshot, uniformly framed
``gap-dedup``   per-term posting records content-addressed across all nodes
``gap-dict``    per node keyed snapshot under one corpus-wide zstd dictionary
``r173``        the R173 block-addressable exact positions, codec ``best``, zstd
``signed``      R165-style one-hop signed corrections: shift runs plus the token
                text of each changed window, residual positions derived by
                tokenizing the window at read time
``fts5``        native positional FTS5 over every historical content id
"""
import bisect
import collections
import hashlib
import sqlite3
import time
from pathlib import Path

import qcodec as Q
import rq_core as C
import transport as T
import blocked_positions as bp

HERE = Path(__file__).resolve().parent
R173_DIR = HERE.parent / "round-173"


def _head_df_blob(corpus, g, lexicon):
    df = collections.defaultdict(list)
    for cid in corpus.ordered(g):
        for t in set(corpus.tokens_of(cid)):
            df[lexicon[t]].append(cid)
    return Q.pack(T.pack_records({tid: sorted(v) for tid, v in df.items()})), df


class GapHistory:
    kind_names = ("gap-comp", "gap-dedup", "gap-dict", "signed")

    def __init__(self, kind, dictionary=None):
        if kind not in self.kind_names:
            raise ValueError(kind)
        self.kind = kind
        self.dictionary = dictionary
        self.codec = Q.DictCodec(dictionary) if kind == "gap-dict" else Q
        self.nodes = {}
        self.lexicon = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.work = collections.Counter()
        self._cache = {}
        self.stats = collections.Counter()

    def build(self, corpus, g):
        start = time.perf_counter()
        cids = corpus.cids(g)
        self._parents = T.acyclic_parent(corpus.parent_of())
        terms = sorted({t for cid in cids for t in set(corpus.tokens_of(cid))})
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        store = []
        seen = {}
        for cid in cids:
            recs = {}
            for p, t in enumerate(corpus.tokens_of(cid)):
                recs.setdefault(self.lexicon[t], []).append(p)
            if self.kind == "signed":
                self._store_signed(cid, corpus, recs)
                continue
            if self.kind == "gap-dedup":
                dirs = []
                for tid in sorted(recs):
                    blob = T.gap_encode(recs[tid])
                    key = hashlib.blake2b(blob, digest_size=8).digest()
                    idx = seen.get(key)
                    if idx is None:
                        idx = len(store)
                        seen[key] = idx
                        store.append((key, blob))
                    dirs.append((tid, idx))
                out = bytearray()
                Q.put_varint(out, len(dirs))
                prev = 0
                for tid, idx in dirs:
                    Q.put_varint(out, tid - prev)
                    prev = tid
                    Q.put_varint(out, idx)
                self.nodes[cid] = dict(body=bytes(out), dirs=dict(dirs))
                self.bytes["position_payload"] += len(out)
            else:
                body = self.codec.pack(T.pack_records(recs))
                self.nodes[cid] = dict(body=body)
                self.bytes["position_payload"] += len(body)
            self.bytes["node_header"] += 16
        if self.kind == "gap-dedup":
            self._store = store
            self.bytes["record_store"] = sum(len(k) + len(b) for k, b in store)
            self.bytes["record_directory"] = 0
        if self.kind == "gap-dict":
            self.bytes["dictionary"] = self.codec.bytes
        if self.kind == "signed":
            self.bytes["window_text"] = self.stats["window_text"]
            self.bytes["shift_runs"] = self.stats["shift_runs"]
        blob, _ = _head_df_blob(corpus, g, self.lexicon)
        self.bytes["head_df"] = len(blob)
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        self.bytes["archive_total"] = sum(self.bytes[k] for k in
                                          ("position_payload", "record_store",
                                           "record_directory", "dictionary",
                                           "window_text", "shift_runs", "node_header",
                                           "head_df", "lexicon"))
        self.build_seconds = time.perf_counter() - start
        return self

    # -- R165-style signed corrections ------------------------------------
    def _store_signed(self, cid, corpus, recs):
        """Store shift runs plus the token text of each changed window.

        The base of a chain stores exact postings.  A correction stores the edit
        windows (which give the monotone piecewise shift) and the *text* of the new
        tokens in those windows, so residual positions are recovered by tokenizing
        the window rather than by storing postings for it.
        """
        parent = self._parents.get(cid)
        b = corpus.tokens_of(cid)
        if parent is None or parent not in corpus.raw:
            body = Q.pack(T.pack_records(recs))
            self.nodes[cid] = dict(kind="base", body=body, ntok=len(b))
            self.bytes["position_payload"] += len(body)
            return
        a = corpus.tokens_of(parent)
        wins = T.edit_windows(T.token_opcodes(a, b))
        enc = bytearray()
        Q.put_varint(enc, len(a))
        Q.put_varint(enc, len(b))
        Q.put_varint(enc, len(wins))
        pa = pb = 0
        parts = []
        for a0, al, b0, bl in wins:
            Q.put_varint(enc, a0 - pa)
            Q.put_varint(enc, al)
            Q.put_varint(enc, b0 - pb)
            Q.put_varint(enc, bl)
            pa, pb = a0 + al, b0 + bl
            parts.append("\x01".join(b[b0:b0 + bl]))
        text = ("\x00".join(parts)).encode("utf8")
        self.nodes[cid] = dict(kind="signed", parent=parent, body=bytes(enc),
                               text=text, ntok=len(b), na=len(a))
        self.stats["shift_runs"] += len(enc)
        self.stats["window_text"] += len(text)

    # -- read path --------------------------------------------------------
    def _records(self, cid):
        r = self._cache.get(cid)
        if r is not None:
            return r
        node = self.nodes[cid]
        if self.kind == "signed":
            if node["kind"] == "base":
                body, dec = Q.unpack(node["body"])
                self.work["decompressed"] += dec
                self.work["posting_bytes"] += len(node["body"])
                recs = T.unpack_records(body)
            else:
                parent = self._records(node["parent"])
                wins, parts = _parse_signed_frame(node["body"], node["text"])
                intervals = T.intervals_from_windows(wins, node["na"], node["ntok"])
                recs = {}
                for tid, ps in parent.items():
                    m = T.translate(ps, intervals)
                    if m:
                        recs[tid] = m
                for (a0, al, b0, bl), toks in zip(wins, parts):
                    if len(toks) != bl:
                        raise ValueError("window token count mismatch")
                    for k, tok in enumerate(toks):
                        recs.setdefault(self.lexicon[tok], []).append(b0 + k)
                for tid in list(recs):
                    recs[tid] = sorted(recs[tid])
                self.work["window_text_bytes"] += len(node["text"])
                self.work["shift_frame_bytes"] += len(node["body"])
                self.work["tokens_recovered"] += node["ntok"]
            self._cache[cid] = recs
            return recs
        if self.kind == "gap-dedup":
            recs = {}
            for tid, idx in node["dirs"].items():
                recs[tid] = T.gap_decode(self._store[idx][1])
                self.work["record_bytes"] += len(self._store[idx][1]) + 8
            self._cache[cid] = recs
            return recs
        body, dec = self.codec.unpack(node["body"])
        self.work["decompressed"] += dec
        self.work["posting_bytes"] += len(node["body"])
        recs = T.unpack_records(body)
        self._cache[cid] = recs
        return recs

    def positions(self, cid, tid):
        return self._records(cid).get(tid, [])

    def _dl(self, cid):
        node = self.nodes[cid]
        if self.kind == "signed":
            return node["ntok"]
        return max((max(v) + 1 for v in self._records(cid).values()), default=0)

    def clear_cache(self):
        self._cache.clear()

    def run_phrase(self, q, active):
        work = collections.Counter()
        before = collections.Counter(self.work)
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
            lists = [self.positions(cid, tid) for tid in tids]
            n = T._count_lists(lists, self._dl(cid), len(q))
            if n:
                out[cid] = n
            work["position_paths"] += 1
        for k, v in self.work.items():
            work[k] = v - before.get(k, 0)
        return out, work

    def finalize(self, corpus, g):
        blob, df = _head_df_blob(corpus, g, self.lexicon)
        self._head_index = {tid: set(v) for tid, v in df.items()}
        self.bytes["head_df"] = len(blob)
        if not hasattr(self, "_store"):
            self._store = []
        return self


def _parse_signed_frame(frame, text):
    """Return ``(windows, per-window token lists)`` for a signed correction."""
    na, i = Q.get_varint(frame, 0)
    nb, i = Q.get_varint(frame, i)
    n, i = Q.get_varint(frame, i)
    wins = []
    pa = pb = 0
    for _ in range(n):
        da, i = Q.get_varint(frame, i)
        al, i = Q.get_varint(frame, i)
        db, i = Q.get_varint(frame, i)
        bl, i = Q.get_varint(frame, i)
        a0, b0 = pa + da, pb + db
        wins.append((a0, al, b0, bl))
        pa, pb = a0 + al, b0 + bl
    if i != len(frame):
        raise ValueError("signed frame length mismatch")
    raw = text.decode("utf8")
    # A window that only deletes has empty text, so the frame still carries n
    # separators; splitting must yield exactly n parts even when every part is empty.
    parts = [C.tokenize_text(p) for p in raw.split("\x00")]
    if len(parts) != n:
        raise ValueError(f"window text count mismatch {len(parts)} != {n}")
    return wins, parts


class R173History:
    """R173 block-addressable exact positions over every historical content id."""

    def __init__(self, block=128, codec="best", compress=True):
        self.block = block
        self.codec = codec
        self.compress = compress
        self.terms = {}
        self.lexicon = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.work = collections.Counter()
        self._cache = {}

    def build(self, corpus, g):
        start = time.perf_counter()
        cids = corpus.cids(g)
        terms = sorted({t for cid in cids for t in set(corpus.tokens_of(cid))})
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        postings = collections.defaultdict(dict)
        for cid in cids:
            for p, t in enumerate(corpus.tokens_of(cid)):
                postings[t].setdefault(cid, []).append(p)
        for t, m in postings.items():
            docs = [(c, m[c]) for c in sorted(m)]
            enc = bp.encode_term(docs, self.block, self.codec, self.compress)
            self.terms[t] = dict(dir=enc["dir"], body=enc["body"],
                                 firsts=enc["first_cids"], offsets=enc["offsets"],
                                 lengths=enc["lengths"])
            self.bytes["position_payload"] += len(enc["body"])
            self.bytes["position_directory"] += len(enc["dir"])
        blob, df = _head_df_blob(corpus, g, self.lexicon)
        self._head_index = {tid: set(v) for tid, v in df.items()}
        self.bytes["head_df"] = len(blob)
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        self.bytes["archive_total"] = sum(self.bytes[k] for k in
                                          ("position_payload", "position_directory",
                                           "head_df", "lexicon"))
        self.build_seconds = time.perf_counter() - start
        return self

    def _postings(self, t):
        got = self._cache.get(t)
        if got is not None:
            return got
        rec = self.terms[t]
        out = {}
        for k, (off, ln) in enumerate(zip(rec["offsets"], rec["lengths"])):
            stored = rec["body"][off:off + ln]
            parsed = bp.parse_block(stored, rec["firsts"][k], True)
            self.work["block_bytes"] += parsed["activated"]
            self.work["decompressed"] += parsed["decoded"]
            self.work["blocks"] += 1
            # R173's parser returns positions keyed by content id, not a flat list.
            for cid, ps in parsed["positions"].items():
                out[cid] = ps
        self._cache[t] = out
        return out

    def positions(self, t, cid):
        return self._postings(t).get(cid, [])

    def clear_cache(self):
        self._cache.clear()

    def run_phrase(self, q, active):
        work = collections.Counter()
        before = collections.Counter(self.work)
        q = tuple(q)
        if any(t not in self.terms for t in q):
            return {}, work
        maps = [self._postings(t) for t in q]
        cands = None
        for m in maps:
            cands = set(m) if cands is None else (cands & set(m))
            if not cands:
                break
        if active is not None:
            cands &= active
        out = {}
        for cid in sorted(cands or ()):
            lists = [m[cid] for m in maps]
            dl = max(max(x) + 1 for x in lists if x) if any(lists) else 0
            n = T._count_lists(lists, dl, len(q))
            if n:
                out[cid] = n
            work["position_paths"] += 1
        for k, v in self.work.items():
            work[k] = v - before.get(k, 0)
        return out, work


class Fts5History:
    """Native positional FTS5 over every historical content id."""

    def __init__(self, path):
        self.path = Path(path)
        self.db = None
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.work = collections.Counter()
        self.lengths = {}
        self._pos = {}

    def build(self, corpus, g):
        start = time.perf_counter()
        if self.path.exists():
            self.path.unlink()
        db = sqlite3.connect(str(self.path))
        db.execute("PRAGMA page_size=4096")
        db.execute("""CREATE VIRTUAL TABLE docs USING fts5(body, content='',
                        detail=full, tokenize="unicode61 tokenchars '_'")""")
        cids = corpus.cids(g)
        rows = []
        for cid in cids:
            text = corpus.raw[cid].decode("utf8")
            text = " ".join(C.tokenize_text(text))
            self.lengths[cid] = len(text.split(" "))
            rows.append((cid, text))
        db.executemany("INSERT INTO docs(rowid, body) VALUES(?,?)", rows)
        db.commit()
        db.execute("CREATE VIRTUAL TABLE vocab USING fts5vocab(docs,'instance')")
        db.commit()
        db.execute("VACUUM")
        self.bytes["archive_total"] = self.path.stat().st_size
        self.bytes["position_payload"] = self.bytes["archive_total"]
        self.db = db
        self.build_seconds = time.perf_counter() - start
        return self

    def _positions(self, t):
        got = self._pos.get(t)
        if got is not None:
            return got
        d = collections.defaultdict(list)
        for cid, off in self.db.execute(
                "SELECT doc, offset FROM vocab WHERE term=? ORDER BY doc, offset",
                (t,)).fetchall():
            d[cid].append(off)
        self._pos[t] = dict(d)
        return self._pos[t]

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        maps = [self._positions(t) for t in q]
        cands = None
        for m in maps:
            cands = set(m) if cands is None else (cands & set(m))
            if not cands:
                break
        if active is not None and cands is not None:
            cands &= active
        out = {}
        for cid in sorted(cands or ()):
            lists = [m[cid] for m in maps]
            n = T._count_lists(lists, self.lengths[cid], len(q))
            if n:
                out[cid] = n
            work["position_paths"] += 1
        return out, work

    def clear_cache(self):
        self._pos.clear()

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None


def attach_source(arm, corpus, g):
    """Charge the identical source archive to every arm (same codec, all versions)."""
    total = 0
    for cid in corpus.cids(g):
        total += len(Q.pack(corpus.raw[cid])) + 16
    arm.bytes["source_payload"] = total
    arm.bytes["archive_total"] += total
    return arm
