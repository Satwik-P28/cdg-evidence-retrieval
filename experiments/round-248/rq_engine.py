"""R248-R250 retrieval engine: CDG certificate archives, exact controls, accounting.

Every archive exposes one contract::

    run_phrase(q, active) -> (dict(cid -> exact_occurrence_count), work)

``work`` carries ``cert_bytes`` (posting payload bytes parsed), ``blocks`` (posting
blocks parsed), ``source_bytes`` (serialized source bytes consumed) and
``decompressed`` (actual decompressor output bytes).  A configuration is usable only
if its counts equal the oracle counts exactly for every query.
"""
import bisect
import collections
import hashlib
import sqlite3
import time
from pathlib import Path

import rq_core as C

TOKEN_BYTES = C._TOKEN_BYTES


def make_selection(rule, mods, budget=None):
    """Representation decision from available term frequencies only."""
    if not mods:
        return lambda tf: C.EXACT
    if rule == "bytes":
        def sel(tf):
            return C.EXACT if max(1, 2 * tf) <= C.mask_bytes(mods) else C.RESIDUE
        return sel
    k = 8 if budget is None else budget
    if rule == "exact-if-tf<=K":
        return lambda tf: C.EXACT if tf <= k else C.RESIDUE
    if rule == "none":
        return lambda tf: C.RESIDUE
    raise ValueError("unknown selection rule " + rule)


def phrase_count_tokens(toks, q):
    k = len(q)
    n = 0
    for s in range(len(toks) - k + 1):
        if tuple(toks[s:s + k]) == q:
            n += 1
    return n


def _active_candidates(docset, terms, active):
    cands = None
    for t in dict.fromkeys(terms):
        if t not in docset:
            return set()
        s = docset[t]
        cands = set(s) if cands is None else (cands & s)
    if cands is not None and active is not None:
        cands &= active
    return cands or set()


# ---------------------------------------------------------------- CDG archive
class CdgArchive:
    def __init__(self, name, mods, mode, block_size, selection,
                 source_codec="raw", projection=False):
        self.name = name
        self.mods = mods
        self.mode = mode
        self.block_size = block_size
        self.selection = selection
        self.codec = C.SourceCodec(source_codec)
        self.projection = projection
        self.terms = {}
        self.df = {}
        self.tf = {}
        self.docset = {}
        self.lengths = {}
        self.source = {}
        self.parents = {}
        self.token_maps = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self._text_cache = {}

    def build(self, corpus, g):
        start = time.perf_counter()
        active = corpus.ordered(g)
        postings = collections.defaultdict(list)
        for cid in active:
            toks = corpus.tokens_of(cid)
            self.lengths[cid] = len(toks)
            pos = collections.defaultdict(list)
            for p, t in enumerate(toks):
                pos[t].append(p)
            for t, ps in pos.items():
                postings[t].append((cid, ps))
                self.docset.setdefault(t, set()).add(cid)
        for t in sorted(postings):
            pp = postings[t]
            meta = C.encode_term(pp, self.mods, self.mode, self.block_size, self.selection)
            self.terms[t] = C.TermBlocks(self.mods, self.mode, meta)
            self.df[t] = len(pp)
            self.tf[t] = sum(len(p) for _, p in pp)
            self.bytes["position_payload"] += len(meta["body"])
            self.bytes["position_directory"] += len(meta["directory"])
            self.bytes["term_header"] += 2 + len(C.ENCODE_UINT(meta["npostings"])) + \
                len(C.ENCODE_UINT(meta["nblocks"]))
        self.bytes["lexicon"] = len(("\n".join(sorted(self.terms)) + "\n").encode("utf8"))
        self.bytes["df_index"] = 4 * len(self.terms)
        parent_of = {e["cid"]: e["parent_cid"] for e in corpus.events
                     if e["parent_cid"] is not None}
        for cid in active:
            text = corpus.text[cid]
            p = parent_of.get(cid)
            # Identical content is shared by content id, so a version's parent can be
            # the same content id; such a record must be stored whole, never deltad
            # against itself.
            # A delta record can only reference a parent that this archive stores, so
            # a parent outside the active revision is stored independently.
            usable_parent = p is not None and p != cid and p in self.lengths
            parent_text = corpus.text.get(p) if usable_parent else None
            rec = self.codec.encode(text, parent_text)
            self.source[cid] = rec
            if rec["kind"] == 1 and usable_parent:
                self.parents[cid] = p
            tmap = C.TokenMap(text.encode("utf8"))
            self.token_maps[cid] = tmap
            self.bytes["source_payload"] += len(rec["body"])
            self.bytes["source_header"] += 16
            self.bytes["token_map"] += len(tmap.serialized())
        self.bytes["archive_total"] = sum(
            self.bytes[k] for k in ("position_payload", "position_directory",
                                    "term_header", "lexicon", "df_index",
                                    "source_payload", "source_header", "token_map"))
        self.build_seconds = time.perf_counter() - start
        return self

    def text_of(self, cid):
        """Iterative chain reconstruction; never recurses on a parent pointer."""
        v = self._text_cache.get(cid)
        if v is not None:
            return v
        chain = []
        cur = cid
        seen = set()
        while cur is not None and cur not in self._text_cache:
            if cur in seen:
                raise ValueError("cyclic source chain")
            seen.add(cur)
            chain.append(cur)
            cur = self.parents.get(cur)
        base = self._text_cache.get(cur) if cur is not None else None
        for node in reversed(chain):
            data, _, _ = self.codec.decode(self.source[node], lambda: base)
            base = data
            self._text_cache[node] = data
        return base

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        cands = _active_candidates(self.docset, q, active)
        if not cands or any(t not in self.terms for t in q):
            return {}, work
        work["candidates"] = len(cands)
        out = {}
        src = {}
        for cid in sorted(cands):
            entries = []
            ok = True
            for i, t in enumerate(q):
                tb = self.terms[t]
                got = tb.entry(cid)
                if got is None:
                    ok = False
                    break
                kind, rec, _block = got
                work["cert_bytes"] += len(rec)
                if kind == C.EXACT:
                    ps, _ = C.decode_exact(rec)
                    entries.append((i, ps, True))
                else:
                    entries.append((i, C.expand(int.from_bytes(rec, "little"), self.mods,
                                                self.lengths[cid]), False))
            if not ok:
                continue
            work["blocks"] = sum(len(self.terms[t]._cache) for t in dict.fromkeys(q))
            upper, exact = C.certificate_upper(entries, self.lengths[cid], len(q))
            work["upper_sum"] += upper
            if upper == 0:
                work["rejections"] += 1
                continue
            if exact:
                work["exact_positives"] += 1
                out[cid] = upper
                continue
            work["fallbacks"] += 1
            if cid not in src:
                src[cid] = self._reconstruct(cid, entries, work)
            n = phrase_count_tokens(src[cid], q)
            if n:
                out[cid] = n
                work["source_positives"] += 1
        return out, work

    def _reconstruct(self, cid, entries, work):
        rec = self.source[cid]
        parent = self.text_of(self.parents[cid]) if cid in self.parents else None
        if self.projection and rec["kind"] == 1 and rec.get("groups"):
            dl = self.lengths[cid]
            sup = [p for _, ps, e in entries if not e for p in ps]
            lo, hi = (min(sup), min(dl - 1, max(sup))) if sup else (0, dl - 1)
            data, rb, dec = self.codec.decode_window(rec, lambda: parent, lo, hi,
                                                     self.token_maps[cid])
            work["projections"] += 1
        else:
            data, rb, dec = self.codec.decode(rec, lambda: parent)
        work["source_bytes"] += rb
        work["decompressed"] += dec
        work["source_records"] += 1
        if isinstance(data, bytes):
            data = data.decode("utf8", "replace")
        return C.tokenize_text(data)


# ---------------------------------------------------------------- exact controls
class ExactFlat:
    """Exact postings decoded whole-term: ``gap``, ``bitpacked``, ``bitmap``.

    Payload bytes are the real serialized byte strings, not estimates.
    """

    def __init__(self, kind):
        self.kind = kind
        self.terms = {}
        self.docset = {}
        self.lengths = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0

    def build(self, corpus, g):
        start = time.perf_counter()
        active = corpus.ordered(g)
        postings = collections.defaultdict(dict)
        for cid in active:
            toks = corpus.tokens_of(cid)
            self.lengths[cid] = len(toks)
            pos = collections.defaultdict(list)
            for p, t in enumerate(toks):
                pos[t].append(p)
            for t, ps in pos.items():
                postings[t][cid] = ps
                self.docset.setdefault(t, set()).add(cid)
        for t, docs in postings.items():
            cids = sorted(docs)
            firsts = [0] + [b - a for a, b in zip(cids, cids[1:])]
            ctag, cbody = C.ENC_STREAM(firsts, "best")
            cid_stream = bytes([ctag]) + cbody
            payloads = []
            for cid in cids:
                ps = docs[cid]
                if self.kind == "gap":
                    last = 0
                    d = []
                    for p in ps:
                        d.append(p - last)
                        last = p
                    payloads.append(C.ENC_STREAM(d, "dv")[1])
                elif self.kind == "bitpacked":
                    w = max(1, max(ps).bit_length()) if ps else 1
                    acc = bits = 0
                    out = bytearray()
                    out += C.ENCODE_UINT(len(ps))
                    out.append(w)
                    for p in ps:
                        acc |= p << bits
                        bits += w
                        while bits >= 8:
                            out.append(acc & 255)
                            acc >>= 8
                            bits -= 8
                    if bits:
                        out.append(acc & 255)
                    payloads.append(bytes(out))
                else:
                    bm = bytearray((self.lengths[cid] + 7) // 8)
                    for p in ps:
                        bm[p >> 3] |= 1 << (p & 7)
                    payloads.append(bytes(bm))
            ltag, lbody = C.ENC_STREAM([len(p) for p in payloads], "best")
            lens = bytes([ltag]) + lbody
            blob = b"".join(payloads)
            self.terms[t] = dict(cids=cids, cid_stream=cid_stream, lens=lens, blob=blob)
            self.bytes["position_payload"] += len(blob)
            self.bytes["position_directory"] += len(cid_stream) + len(lens) + 8
        self.bytes["lexicon"] = len(("\n".join(sorted(self.terms)) + "\n").encode())
        self.bytes["df_index"] = 4 * len(self.terms)
        self.bytes["archive_total"] = sum(self.bytes[k] for k in
                                          ("position_payload", "position_directory",
                                           "lexicon", "df_index"))
        self.build_seconds = time.perf_counter() - start
        return self

    def _payload(self, t, cid):
        rec = self.terms[t]
        i = bisect.bisect_left(rec["cids"], cid)
        if i >= len(rec["cids"]) or rec["cids"][i] != cid:
            return None
        lens = list(C.DEC_STREAM(rec["lens"][0], rec["lens"][1:], len(rec["cids"])))
        off = sum(lens[:i])
        return rec["blob"][off:off + lens[i]]

    def _decode(self, t, cid):
        raw = self._payload(t, cid)
        if raw is None:
            return None
        if self.kind == "gap":
            n = None
            out = []
            cur = 0
            i = 0
            while i < len(raw):
                v = 0
                shift = 0
                while True:
                    b = raw[i]
                    i += 1
                    v |= (b & 127) << shift
                    if b < 128:
                        break
                    shift += 7
                cur += v
                out.append(cur)
            return out
        if self.kind == "bitpacked":
            count, i = C.READ_VARINT(raw, 0)
            w = raw[i]
            i += 1
            out = []
            acc = bits = 0
            mask = (1 << w) - 1
            while len(out) < count:
                while bits < w:
                    acc |= raw[i] << bits
                    i += 1
                    bits += 8
                out.append(acc & mask)
                acc >>= w
                bits -= w
            return out
        return [p for p in range(self.lengths[cid]) if (raw[p >> 3] >> (p & 7)) & 1]

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        cands = _active_candidates(self.docset, q, active)
        if not cands or any(t not in self.terms for t in q):
            return {}, work
        out = {}
        for cid in sorted(cands):
            lists = []
            for t in q:
                lists.append(self._decode(t, cid))
            n = C.exact_count_lists(lists, self.lengths[cid], len(q))
            if n:
                out[cid] = n
            work["cert_bytes"] += 4 * sum(len(x) for x in lists)
        work["blocks"] = len(cands)
        return out, work


class FreqArchive:
    """Frequency postings only, exact source fallback for every candidate."""

    def __init__(self):
        self.terms = {}
        self.docset = {}
        self.lengths = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.texts = {}

    def build(self, corpus, g):
        start = time.perf_counter()
        active = corpus.ordered(g)
        for cid in active:
            toks = corpus.tokens_of(cid)
            self.lengths[cid] = len(toks)
            self.texts[cid] = corpus.text[cid]
            for t, n in collections.Counter(toks).items():
                self.terms.setdefault(t, {})[cid] = n
                self.docset.setdefault(t, set()).add(cid)
        for t, d in self.terms.items():
            self.bytes["position_payload"] += len(C.ENC_STREAM(
                [d[c] for c in sorted(d)], "best")[1]) + 4 * len(d)
        self.bytes["lexicon"] = len(("\n".join(sorted(self.terms)) + "\n").encode())
        self.bytes["df_index"] = 4 * len(self.terms)
        # the source archive is charged at the same codec as the CDG arms
        payload = 0
        for cid in active:
            payload += len(C.ZSTD_COMPRESS(self.texts[cid].encode("utf8")))
        self.bytes["source_payload"] = payload
        self.bytes["source_header"] = 16 * len(active)
        self.bytes["archive_total"] = sum(self.bytes[k] for k in
                                          ("position_payload", "lexicon", "df_index",
                                           "source_payload", "source_header"))
        self.build_seconds = time.perf_counter() - start
        return self

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        cands = _active_candidates(self.docset, q, active)
        if not cands:
            return {}, work
        out = {}
        for cid in sorted(cands):
            data = self.texts[cid]
            raw = data.encode("utf8")
            z = C.ZSTD_COMPRESS(raw)
            back = C.ZSTD_DECOMPRESS(z, max_output_size=1 << 26)
            work["source_bytes"] += len(z)
            work["decompressed"] += len(back)
            work["source_records"] += 1
            n = phrase_count_tokens(back.decode("utf8").split(" "), q)
            if n:
                out[cid] = n
        work["blocks"] = len(cands)
        return out, work


class BiwordArchive:
    """Bigram postings (exact for two-term phrases) plus frequency fallback."""

    def __init__(self):
        self._src = FreqArchive()
        self.bigrams = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0

    def build(self, corpus, g):
        start = time.perf_counter()
        self._src.build(corpus, g)
        active = corpus.ordered(g)
        self.positions = {}
        for cid in active:
            toks = corpus.tokens_of(cid)
            self.positions[cid] = toks
            for i in range(len(toks) - 1):
                self.bigrams.setdefault((toks[i], toks[i + 1]), set()).add(cid)
        self.bytes = collections.Counter(self._src.bytes)
        self.bytes["bigram_index"] = sum(8 + 4 * len(v) for v in self.bigrams.values())
        self.bytes["archive_total"] += self.bytes["bigram_index"]
        self.build_seconds = time.perf_counter() - start
        return self

    def run_phrase(self, q, active):
        if len(q) != 2:
            return self._src.run_phrase(q, active)
        work = collections.Counter()
        docs = self.bigrams.get((q[0], q[1]), set())
        if active is not None:
            docs = docs & active
        out = {}
        for cid in docs:
            toks = self.positions[cid]
            n = phrase_count_tokens(toks, tuple(q))
            if n:
                out[cid] = n
            work["cert_bytes"] += 8
        work["blocks"] = len(docs)
        return out, work


class BloomArchive:
    """Bloom filter over positions per (term, doc).

    Only rejection is sound: a start whose required position has any unset bit is
    impossible.  Survivors are always resolved by exact source fallback, so an
    approximate positive is never reported as exact.
    """

    def __init__(self, bpp=8, hashes=3):
        self.bpp = bpp
        self.h = hashes
        self._src = FreqArchive()
        self.bits = {}
        self.nbits = {}
        self.bytes = collections.Counter()
        self.build_seconds = 0.0

    def _idx(self, t, cid, p, k, nbits):
        d = hashlib.sha1(f"{t}\x00{cid}\x00{p}\x00{k}".encode()).digest()
        return int.from_bytes(d[:8], "little") % nbits

    def build(self, corpus, g):
        start = time.perf_counter()
        self._src.build(corpus, g)
        total = 0
        for cid in self._src.texts:
            toks = self._src.texts[cid].split(" ")
            pos = collections.defaultdict(list)
            for i, t in enumerate(toks):
                pos[t].append(i)
            for t, ps in pos.items():
                nbits = max(16, len(ps) * self.bpp)
                bits = bytearray((nbits + 7) // 8)
                for p in ps:
                    for k in range(self.h):
                        i = self._idx(t, cid, p, k, nbits)
                        bits[i >> 3] |= 1 << (i & 7)
                self.bits[(t, cid)] = bits
                self.nbits[(t, cid)] = nbits
                total += len(bits) + 8
        self.bytes = collections.Counter(self._src.bytes)
        self.bytes["bloom_index"] = total
        self.bytes["archive_total"] += total
        self.build_seconds = time.perf_counter() - start
        return self

    def _may(self, t, cid, p):
        bits = self.bits[(t, cid)]
        n = self.nbits[(t, cid)]
        for k in range(self.h):
            i = self._idx(t, cid, p, k, n)
            if not (bits[i >> 3] >> (i & 7)) & 1:
                return False
        return True

    def run_phrase(self, q, active):
        work = collections.Counter()
        q = tuple(q)
        cands = _active_candidates(self._src.docset, q, active)
        if not cands:
            return {}, work
        out = {}
        k = len(q)
        for cid in sorted(cands):
            dl = self._src.lengths[cid]
            possible = 0
            for s in range(dl - k + 1):
                if all(self._may(q[i], cid, s + i) for i in range(k)):
                    possible += 1
            work["cert_bytes"] += 8
            work["upper_sum"] += possible
            if possible == 0:
                work["rejections"] += 1
                continue
            work["fallbacks"] += 1
            data = self._src.texts[cid]
            raw = data.encode("utf8")
            z = C.ZSTD_COMPRESS(raw)
            back = C.ZSTD_DECOMPRESS(z, max_output_size=1 << 26)
            work["source_bytes"] += len(z)
            work["decompressed"] += len(back)
            work["source_records"] += 1
            n = phrase_count_tokens(back.decode("utf8").split(" "), q)
            if n:
                out[cid] = n
        work["blocks"] = len(cands)
        return out, work


class Fts5Archive:
    """Exact positional FTS5: SQLite's own positional index, charged at file size."""

    def __init__(self, path):
        self.path = Path(path)
        self.db = None
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.lengths = {}
        self._pos = {}

    def build(self, corpus, g):
        start = time.perf_counter()
        if self.path.exists():
            self.path.unlink()
        db = sqlite3.connect(str(self.path))
        db.execute("PRAGMA page_size=4096")
        # The control must tokenize the corpus token stream identically: canonical text
        # is space-joined [a-z0-9_]+ tokens, so unicode61 with '_' as a token character
        # yields exactly one FTS5 token per corpus token.
        db.execute("""CREATE VIRTUAL TABLE docs USING fts5(
                        body, content='', detail=full,
                        tokenize=\"unicode61 tokenchars '_'\")""")
        active = corpus.ordered(g)
        rows = []
        for cid in active:
            text = corpus.text[cid]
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
        if t in self._pos:
            return self._pos[t]
        rows = self.db.execute("SELECT doc, offset FROM vocab WHERE term=? ORDER BY doc, offset",
                               (t,)).fetchall()
        d = collections.defaultdict(list)
        for cid, off in rows:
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
        if active is not None:
            cands &= active
        out = {}
        for cid in sorted(cands or ()):
            lists = [m[cid] for m in maps]
            n = C.exact_count_lists(lists, self.lengths[cid], len(q))
            if n:
                out[cid] = n
            work["cert_bytes"] += 4 * sum(len(x) for x in lists)
            work["blocks"] += 1
        return out, work

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None


# ---------------------------------------------------------------- oracle
class Oracle:
    def __init__(self):
        self.index = C.ExactIndex()

    def build(self, corpus, g):
        for cid in corpus.ordered(g):
            self.index.add(cid, corpus.tokens_of(cid))
        return self

    def counts(self, q, active):
        return self.index.count_phrase(tuple(q), active)
