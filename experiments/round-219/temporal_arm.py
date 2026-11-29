"""R219A: the R218 temporal arms behind a byte-bounded cache and a stage timer.

`round-218/temporal.py` keeps decoded runs, events, vectors and content in unbounded
per-object dictionaries.  That is fine for a correctness study but not for a memory
comparison, so this reader reuses the R218 *formats and decoders* and puts every decoded
object through one `ByteCache` with an explicit charge.  With `cache=None` it memoises
nothing at all: a zero-byte budget really is zero.

The lookup semantics are unchanged: absence is implicit in `docs(doc, last_seq)` and a
revision past `last_seq` is an error, never a silent zero.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-218"))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import temporal as T  # noqa: E402


class TemporalArm:
    def __init__(self, path, cache=None):
        import sqlite3
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        self.kind = self.meta["kind"]
        self.checkpoint = int(self.meta["checkpoint"])
        self.term_of, self.token_of, self.df = {}, {}, {}
        for term, token, df in self.con.execute("SELECT term,token,df FROM dict"):
            self.term_of[bytes(token)] = term
            self.token_of[term] = bytes(token)
            self.df[term] = df
        self.last_seq = dict(self.con.execute("SELECT doc,last_seq FROM docs"))
        self.mode = (dict(self.con.execute("SELECT doc,mode FROM mode"))
                     if self.kind == "adaptive" else {})
        self.cache = cache
        self.timer = None
        self.stats = dict(blobs=0, decoded_bytes=0, blocks=0, replay_steps=0,
                          max_replay=0, cache_hits=0, cache_misses=0, candidates=0,
                          verified=0)

    def close(self):
        self.con.close()

    def mark(self, stage):
        if self.timer is not None:
            self.timer.mark(stage)

    def _fetch(self, kind, key, sql, args, decode, charge):
        ck = (kind, key)
        if self.cache is not None:
            got = self.cache.get(ck)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        row = self.con.execute(sql, args).fetchone()
        self.mark("lookup")
        raw = bytes(row[0]) if row else None
        val = decode(raw)
        self.stats["blobs"] += 1
        self.stats["decoded_bytes"] += len(raw) if raw else 0
        self.mark("decompress")
        if self.cache is not None:
            self.stats["cache_misses"] += 1
            self.cache.put(ck, val, charge(val, {"blob_bytes": len(raw or b""),
                                                 "rows": len(val) if hasattr(val, "__len__")
                                                 else 0,
                                                 "terms": len(val) if isinstance(val, dict)
                                                 else 0, "positions": 0}))
        return val

    # ---------------------------------------------------------- per revision
    def vector(self, doc, seq):
        if seq > self.last_seq.get(doc, -1):
            raise KeyError("revision %d of document %d was never written" % (seq, doc))
        kind = self.kind
        if kind == "adaptive":
            kind = self.mode[doc]
        if kind == "events":
            events = self._fetch("events", doc, "SELECT data FROM events WHERE doc=?",
                                 (doc,),
                                 lambda b: T.dec_events(b) if b else [],
                                 K.charge_postings)
            state = {}
            for ev_seq, removed, added in events:
                if ev_seq > seq:
                    break
                for term in removed:
                    state.pop(term, None)
                for term, tf in added:
                    state[term] = tf
                self.stats["replay_steps"] += 1
                self.stats["max_replay"] = max(self.stats["max_replay"], seq)
            return state
        if kind == "checkpoints":
            base = seq - (seq % self.checkpoint)
            val = self._fetch(
                "ckpt", (doc, base), "SELECT data FROM ckpt WHERE doc=? AND seq=?",
                (doc, base), lambda b: dict(T.dec_vector(b)) if b else {},
                K.charge_vector)
            state = dict(val)
            self.stats["blocks"] += 1
            for s in range(base + 1, seq + 1):
                row = self.con.execute("SELECT data FROM tdelta WHERE doc=? AND seq=?",
                                       (doc, s)).fetchone()
                self.mark("lookup")
                if row is None:
                    continue
                removed, added = T.dec_delta(bytes(row[0]))
                self.stats["blobs"] += 1
                self.stats["decoded_bytes"] += len(row[0])
                self.stats["blocks"] += 1
                self.stats["replay_steps"] += 1
                self.mark("decompress")
                for term in removed:
                    state.pop(term, None)
                for term, tf in added:
                    state[term] = tf
            self.stats["max_replay"] = max(self.stats["max_replay"], seq - base)
            return state
        if kind == "shared":
            sig = self._fetch("revmap", (doc, seq),
                              "SELECT hash FROM revmap WHERE doc=? AND seq=?",
                              (doc, seq), lambda b: b, K.charge_postings)
            if sig is None:
                return {}
            self.stats["blocks"] += 1
            return self._fetch("content", sig, "SELECT data FROM content WHERE hash=?",
                               (sig,), lambda b: dict(T.dec_vector(b)) if b else {},
                               K.charge_vector)
        raise RuntimeError("kind %s is queried per term" % kind)

    # ---------------------------------------------------------- per term
    def term_hits(self, term, active):
        if self.kind == "independent":
            rows = self._fetch("post", term, "SELECT data FROM postings WHERE term=?",
                               (term,), lambda b: T.dec_postings(b) if b else [],
                               K.charge_postings)
            return {(d, s): tf for d, s, tf in rows if (d, s) in active}
        if self.kind == "runs":
            rows = self._fetch("runs", term, "SELECT data FROM runs WHERE term=?",
                               (term,), lambda b: T.dec_runs(b) if b else [],
                               K.charge_postings)
            out = {}
            for doc, start, length, tf in rows:
                for s in range(start, start + length):
                    if (doc, s) in active:
                        out[(doc, s)] = tf
            return out
        out = {}
        for doc, seq in active:
            tf = self.vector(doc, seq).get(term, 0)
            if tf:
                out[(doc, seq)] = tf
        return out

    def tf_map(self, phrase, active, archive, cache=None):
        """Exact per-revision counts.  Phrase arms fall back to the source."""
        tids = []
        for token in phrase:
            t = self.term_of.get(token)
            if t is None:
                return {}
            tids.append(t)
        active_set = {(d, s) for d, s, _n in active}
        maps = [self.term_hits(t, active_set) for t in tids]
        if len(tids) == 1:
            self.stats["candidates"] += len(maps[0])
            return maps[0]
        keys = set(maps[0])
        for m in maps[1:]:
            keys &= set(m)
        self.stats["candidates"] += len(keys)
        out = {}
        for key in keys:
            n = A.count_phrase(self._source_tokens(archive, key, cache), phrase)
            self.stats["verified"] += 1
            if n:
                out[key] = n
        return out

    def _source_tokens(self, archive, key, cache):
        """Source verification goes through the same byte budget as index decoding."""
        if cache is None:
            return archive.tokens(*key, None)
        ck = ("tok",) + tuple(key)
        got = cache.get(ck)
        if got is not None:
            self.mark("lookup")
            return got
        toks = archive.tokens(*key, None)
        cache.put(ck, toks, K.charge_tokens(toks, {
            "ntok": len(toks), "raw_bytes": sum(len(t) for t in toks)}))
        return toks
