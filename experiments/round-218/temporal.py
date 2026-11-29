"""R218: temporal term-frequency postings.

The question is whether the redundancy of a term's frequency across revisions of the same
document can be removed without losing exact lookup at an arbitrary historical cutoff.

Encodings
---------
A  independent compact tf postings          (doc, seq, tf) for every revision
B  temporal runs                            (doc, start, length, tf) for maximal runs of an
                                            identical positive tf in one document
C  change events, prefix reconstruction     per document, the tf changes in seq order;
                                            a query replays from revision 0
D  periodic tf checkpoints + signed deltas  a full vector every CHECKPOINT revisions, else
                                            added/changed/removed terms
E  adaptive                                 per document, whichever of C or D is smaller
F  exact-content sharing                    identical token content is stored once and
                                            revisions map to it (reversions collapse)

Absence vs missing information
------------------------------
Runs and events are only *implicitly* zero: the reader needs to know the observed range of
a document to distinguish "term absent at this revision" from "revision not yet written".
Every arm stores `docs(doc, last_seq)`, written incrementally, so a revision inside the
range that no run covers has tf 0 and a revision beyond it does not exist.  A lookup past
`last_seq` is an error, never a silent zero.

Causality
---------
All six encodings are built in one ascending (doc, seq) pass.  Appending revision k reads
only revisions <= k, so run extension, event append and checkpoint emission never see the
future.  `causal_prefix_check` builds from the first k revisions alone and compares the
decoded postings restricted to seq <= k with those from the full build.
"""
import hashlib
import sys
import time
from collections import defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
c = A.c  # the corrected layer, whichever `core` module an earlier suite left behind

C = zstd.ZstdCompressor(level=6)
D = zstd.ZstdDecompressor()
CHECKPOINT = 4


def u(n):
    return c.uvarint(n)


def z(raw):
    return C.compress(raw)


def unz(raw):
    return D.decompress(raw)


# ---------------------------------------------------------------- encoders
def enc_vector(pairs):
    """[(term, tf)] ascending by term -> bytes."""
    body = bytearray(u(len(pairs)))
    last = 0
    for term, tf in pairs:
        body += u(term - last) + u(tf)
        last = term
    return z(bytes(body))


def dec_vector(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    last = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        tf, i = c.read_uvarint(body, i)
        last += d
        out.append((last, tf))
    return out


def enc_postings(rows):
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, tf in rows:
        body += u(doc - last_doc) + u(seq) + u(tf)
        last_doc = doc
    return z(bytes(body))


def dec_postings(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    doc = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        tf, i = c.read_uvarint(body, i)
        out.append((doc, seq, tf))
    return out


def enc_runs(rows):
    """[(doc, start, length, tf)] sorted by (doc, start)."""
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, start, length, tf in rows:
        body += u(doc - last_doc) + u(start) + u(length) + u(tf)
        last_doc = doc
    return z(bytes(body))


def dec_runs(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    doc = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        start, i = c.read_uvarint(body, i)
        length, i = c.read_uvarint(body, i)
        tf, i = c.read_uvarint(body, i)
        out.append((doc, start, length, tf))
    return out


def enc_events(events):
    """[(seq, removed_terms, added_pairs)] for one document."""
    body = bytearray(u(len(events)))
    last_seq = 0
    for seq, removed, added in events:
        body += u(seq - last_seq)
        last_seq = seq
        body += u(len(removed))
        last = 0
        for term in sorted(removed):
            body += u(term - last)
            last = term
        body += u(len(added))
        last = 0
        for term, tf in sorted(added):
            body += u(term - last) + u(tf)
            last = term
    return z(bytes(body))


def dec_events(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    events = []
    seq = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        seq += d
        nr, i = c.read_uvarint(body, i)
        removed, last = [], 0
        for _ in range(nr):
            v, i = c.read_uvarint(body, i)
            last += v
            removed.append(last)
        na, i = c.read_uvarint(body, i)
        added, last = [], 0
        for _ in range(na):
            v, i = c.read_uvarint(body, i)
            last += v
            tf, i = c.read_uvarint(body, i)
            added.append((last, tf))
        events.append((seq, removed, added))
    return events


def enc_delta(removed, added):
    body = bytearray(u(len(removed)) + u(len(added)))
    last = 0
    for term in sorted(removed):
        body += u(term - last)
        last = term
    last = 0
    for term, tf in sorted(added):
        body += u(term - last) + u(tf)
        last = term
    return z(bytes(body))


def dec_delta(blob):
    body = unz(blob)
    nr, i = c.read_uvarint(body, 0)
    na, i = c.read_uvarint(body, i)
    removed, last = [], 0
    for _ in range(nr):
        v, i = c.read_uvarint(body, i)
        last += v
        removed.append(last)
    added, last = [], 0
    for _ in range(na):
        v, i = c.read_uvarint(body, i)
        last += v
        tf, i = c.read_uvarint(body, i)
        added.append((last, tf))
    return removed, added


# ---------------------------------------------------------------- build
def build(corpus, out_path, kind, checkpoint=CHECKPOINT):
    """Build one temporal arm from the corpus in a single causal ascending pass."""
    docs = A.load_corpus(corpus)
    keys = sorted((doc, seq) for doc, rows in docs.items() for seq in range(len(rows)))
    token_of, term_of = {}, {}
    vectors = {}
    for doc, rows in docs.items():
        for seq, (_sha, raw) in enumerate(rows):
            tokens = [t[2] for t in c.tokenize(raw)]
            ids = []
            for token in tokens:
                t = term_of.get(token)
                if t is None:
                    t = term_of[token] = len(term_of)
                    token_of[t] = token
                ids.append(t)
            vectors[(doc, seq)] = ids

    if out_path.exists():
        out_path.unlink()
    con = A.create(out_path, dict(format="cdg-r218-temporal-v1", kind=kind,
                                  source=str(corpus), tokenizer=c.TOKENIZER,
                                  checkpoint=checkpoint, causal="ascending-append"))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL,"
                " df INTEGER NOT NULL)")
    con.execute("CREATE TABLE docs(doc INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL)")

    post = defaultdict(list)                     # A
    runs = defaultdict(list)                     # B
    events = defaultdict(list)                   # C
    ckpts, deltas, modes = {}, {}, {}            # D, E
    content, revmap = {}, {}                     # F
    df = defaultdict(int)
    prev = {}                                    # doc -> {term: tf} from the previous seq
    append_us = defaultdict(list)
    opened = {}                                  # (doc, term) -> [start, length, tf]
    last_seq = {}

    for doc, seq in keys:
        t0 = time.perf_counter()
        ids = vectors[(doc, seq)]
        tf = defaultdict(int)
        for t in ids:
            tf[t] += 1
        cur = dict(tf)
        old = prev.get(doc, {})

        # A: one posting per (doc, seq, term) with positive tf
        for term in sorted(cur):
            post[term].append((doc, seq, cur[term]))

        # B: extend or close runs; only the previous revision is consulted
        for term in sorted(set(old) | set(cur)):
            now = cur.get(term)
            key = (doc, term)
            run = opened.get(key)
            if run is not None and run[2] == now:
                run[1] += 1
                continue
            if run is not None:
                runs[term].append((doc, run[0], run[1], run[2]))
                del opened[key]
            if now:
                opened[key] = [seq, 1, now]

        # C: a change event, only when this revision differs from the previous one
        if seq == 0 or old != cur:
            removed = sorted(set(old) - set(cur))
            added = sorted((t, n) for t, n in cur.items() if old.get(t) != n)
            events[doc].append((seq, removed, added))

        # D: checkpoint every `checkpoint` revisions, else a signed delta
        if seq % checkpoint == 0:
            ckpts[(doc, seq)] = sorted(cur.items())
        else:
            base = sorted(cur.items())
            removed = sorted(set(old) - set(cur))
            added = sorted((t, n) for t, n in base if old.get(t) != n)
            deltas[(doc, seq)] = (removed, added)

        # F: exact content sharing
        sig = hashlib.sha256(",".join(map(str, ids)).encode()).digest()
        if sig not in content:
            content[sig] = sorted(cur.items())
        revmap[(doc, seq)] = sig

        for term in cur:
            df[term] += 1
        prev[doc] = cur
        last_seq[doc] = seq
        append_us[kind].append((time.perf_counter() - t0) * 1e6)

    # close runs still open at the last revision of each document
    for (doc, term), run in opened.items():
        runs[term].append((doc, run[0], run[1], run[2]))

    con.executemany("INSERT INTO docs VALUES (?,?)", sorted(last_seq.items()))
    con.executemany("INSERT INTO dict VALUES (?,?,?)",
                    [(t, token_of[t], df[t]) for t in range(len(term_of))])

    if kind == "independent":
        con.execute("CREATE TABLE postings(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        con.executemany("INSERT INTO postings VALUES (?,?)",
                        [(t, enc_postings(sorted(rows))) for t, rows in post.items()])
    elif kind == "runs":
        con.execute("CREATE TABLE runs(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        con.executemany("INSERT INTO runs VALUES (?,?)",
                        [(t, enc_runs(sorted(rows))) for t, rows in runs.items()])
    elif kind in ("events", "checkpoints", "adaptive", "shared"):
        modes = {}
        if kind == "adaptive":
            # choose per document by encoded size, then store only the chosen encoding;
            # keeping both tables would make "adaptive" the union of two arms
            ev_size = {doc: len(enc_events(evs)) for doc, evs in events.items()}
            ck_size = defaultdict(int)
            for (doc, _seq), v in ckpts.items():
                ck_size[doc] += len(enc_vector(v))
            for (doc, _seq), (r, a) in deltas.items():
                ck_size[doc] += len(enc_delta(r, a))
            modes = {doc: ("events" if ev_size[doc] <= ck_size[doc] else "checkpoints")
                     for doc in sorted(last_seq)}
        if kind in ("events", "adaptive"):
            con.execute("CREATE TABLE events(doc INTEGER PRIMARY KEY, data BLOB NOT NULL)")
            rows = [(doc, enc_events(evs)) for doc, evs in events.items()
                    if kind != "adaptive" or modes[doc] == "events"]
            con.executemany("INSERT INTO events VALUES (?,?)", rows)
        if kind in ("checkpoints", "adaptive"):
            keep = (None if kind == "checkpoints"
                    else {d for d, m in modes.items() if m == "checkpoints"})
            con.execute("CREATE TABLE ckpt(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                        " PRIMARY KEY(doc,seq))")
            con.executemany("INSERT INTO ckpt VALUES (?,?,?)",
                            [(d, s, enc_vector(v)) for (d, s), v in ckpts.items()
                             if keep is None or d in keep])
            con.execute("CREATE TABLE tdelta(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                        " PRIMARY KEY(doc,seq))")
            con.executemany("INSERT INTO tdelta VALUES (?,?,?)",
                            [(d, s, enc_delta(r, a)) for (d, s), (r, a) in deltas.items()
                             if keep is None or d in keep])
        if kind == "adaptive":
            con.execute("CREATE TABLE mode(doc INTEGER PRIMARY KEY, mode TEXT NOT NULL)")
            con.executemany("INSERT INTO mode VALUES (?,?)", sorted(modes.items()))
        if kind == "shared":
            con.execute("CREATE TABLE content(hash BLOB PRIMARY KEY, data BLOB NOT NULL)")
            con.executemany("INSERT INTO content VALUES (?,?)",
                            [(h, enc_vector(v)) for h, v in content.items()])
            con.execute("CREATE TABLE revmap(doc INTEGER, seq INTEGER, hash BLOB NOT NULL,"
                        " PRIMARY KEY(doc,seq))")
            con.executemany("INSERT INTO revmap VALUES (?,?,?)",
                            [(d, s, h) for (d, s), h in revmap.items()])
    else:
        raise ValueError(kind)

    con.commit()
    A.finalize(con)
    stats = dict(kind=kind, path=str(out_path), bytes=A.archive_bytes(out_path),
                 terms=len(term_of), revisions=len(keys),
                 postings=sum(len(v) for v in post.values()),
                 runs=sum(len(v) for v in runs.values()),
                 events=sum(len(v) for v in events.values()),
                 unique_content=len(content),
                 append_us_median=float(sorted(append_us[kind])[len(append_us[kind]) // 2]))
    if stats["postings"]:
        lengths = [r[2] for rs in runs.values() for r in rs]
        stats["run_length_mean"] = sum(lengths) / len(lengths)
        stats["run_length_p50"] = sorted(lengths)[len(lengths) // 2]
        stats["run_length_max"] = max(lengths)
        stats["runs_per_posting"] = stats["runs"] / stats["postings"]
        stats["content_share"] = stats["unique_content"] / stats["revisions"]
    return stats


# ---------------------------------------------------------------- reader
class Temporal:
    """Exact tf lookup at an arbitrary cutoff for one temporal arm."""

    def __init__(self, path):
        import sqlite3
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        self.kind = self.meta["kind"]
        self.checkpoint = int(self.meta["checkpoint"])
        self.term_of, self.token_of = {}, {}
        for term, token, _df in self.con.execute("SELECT term,token,df FROM dict"):
            self.term_of[bytes(token)] = term
            self.token_of[term] = bytes(token)
        self.last_seq = dict(self.con.execute("SELECT doc,last_seq FROM docs"))
        self._runs = {}
        self._events = {}
        self._vec = {}
        self._post = {}
        self._hash = {}
        self._content = {}
        self._mode = dict(self.con.execute("SELECT doc,mode FROM mode")) if self.kind == "adaptive" else {}
        self.stats = dict(index_blobs=0, index_bytes=0, blocks=0, candidates=0,
                          replay_steps=0)

    def close(self):
        self.con.close()

    # -- per-revision tf vector ---------------------------------------
    def vector(self, doc, seq):
        if seq > self.last_seq.get(doc, -1):
            raise KeyError("revision %d of document %d was never written" % (seq, doc))
        key = (doc, seq)
        if key in self._vec:
            return self._vec[key]
        kind = self.kind
        if kind == "adaptive":
            kind = self._mode[doc]
        if kind == "independent":
            raise RuntimeError("independent postings are queried per term, not per revision")
        if kind == "runs":
            raise RuntimeError("runs are queried per term, not per revision")
        if kind == "events":
            if doc not in self._events:
                row = self.con.execute("SELECT data FROM events WHERE doc=?", (doc,)).fetchone()
                self._events[doc] = dec_events(bytes(row[0])) if row else []
                self.stats["index_blobs"] += 1
                self.stats["index_bytes"] += len(row[0]) if row else 0
            state = {}
            for ev_seq, removed, added in self._events[doc]:
                if ev_seq > seq:
                    break
                for term in removed:
                    state.pop(term, None)
                for term, tf in added:
                    state[term] = tf
                self.stats["replay_steps"] += 1
            self._vec[key] = state
            return state
        if kind == "checkpoints":
            base = seq - (seq % self.checkpoint)
            row = self.con.execute("SELECT data FROM ckpt WHERE doc=? AND seq=?",
                                   (doc, base)).fetchone()
            state = dict(dec_vector(bytes(row[0]))) if row else {}
            self.stats["index_blobs"] += 1
            self.stats["blocks"] += 1
            for s in range(base + 1, seq + 1):
                row = self.con.execute("SELECT data FROM tdelta WHERE doc=? AND seq=?",
                                       (doc, s)).fetchone()
                if row is None:
                    continue
                removed, added = dec_delta(bytes(row[0]))
                for term in removed:
                    state.pop(term, None)
                for term, tf in added:
                    state[term] = tf
                self.stats["index_blobs"] += 1
                self.stats["blocks"] += 1
            self._vec[key] = state
            return state
        if kind == "shared":
            row = self.con.execute("SELECT hash FROM revmap WHERE doc=? AND seq=?",
                                   (doc, seq)).fetchone()
            if row is None:
                self._vec[key] = {}
                return {}
            sig = bytes(row[0])
            if sig not in self._content:
                blob = self.con.execute("SELECT data FROM content WHERE hash=?",
                                        (sig,)).fetchone()[0]
                self._content[sig] = dict(dec_vector(bytes(blob)))
                self.stats["index_blobs"] += 1
                self.stats["index_bytes"] += len(blob)
            self.stats["blocks"] += 1
            self._vec[key] = self._content[sig]
            return self._content[sig]
        raise ValueError(kind)

    def snapshot(self, doc, seq):
        """{term: tf} for every stored term of one revision, whatever the encoding."""
        if self.kind in ("independent", "runs"):
            out = {}
            for term in self.token_of:
                tf = self.term_hits(term, {(doc, seq)}).get((doc, seq), 0)
                if tf:
                    out[term] = tf
            return out
        return dict(self.vector(doc, seq))

    def run_lookup(self, term, doc, seq):
        """Binary search the runs of one term for the run covering (doc, seq)."""
        if term not in self._runs:
            row = self.con.execute("SELECT data FROM runs WHERE term=?", (term,)).fetchone()
            self._runs[term] = dec_runs(bytes(row[0])) if row else []
            self.stats["index_blobs"] += 1
            self.stats["index_bytes"] += len(row[0]) if row else 0
        rows = self._runs[term]
        lo, hi = 0, len(rows) - 1
        while lo <= hi:
            mid = (lo + hi) // 2
            d, start, length, tf = rows[mid]
            if (d, start) <= (doc, seq) <= (d, start + length - 1):
                return tf
            if (d, start) > (doc, seq):
                hi = mid - 1
            else:
                lo = mid + 1
        return 0

    # -- posting list for one term, filtered to an active revision set ---
    def term_hits(self, term, active):
        """{(doc,seq): tf} restricted to the active set, for one term."""
        if self.kind == "independent":
            if term not in self._post:
                row = self.con.execute("SELECT data FROM postings WHERE term=?",
                                       (term,)).fetchone()
                self._post[term] = dec_postings(bytes(row[0])) if row else []
                self.stats["index_blobs"] += 1
                self.stats["index_bytes"] += len(row[0]) if row else 0
            return {(d, s): tf for d, s, tf in self._post[term] if (d, s) in active}
        if self.kind == "runs":
            if term not in self._runs:
                row = self.con.execute("SELECT data FROM runs WHERE term=?", (term,)).fetchone()
                self._runs[term] = dec_runs(bytes(row[0])) if row else []
                self.stats["index_blobs"] += 1
                self.stats["index_bytes"] += len(row[0]) if row else 0
            out = {}
            for doc, seq in active:
                tf = self.run_lookup(term, doc, seq)
                if tf:
                    out[(doc, seq)] = tf
            return out
        out = {}
        for doc, seq in active:
            tf = self.vector(doc, seq).get(term, 0)
            if tf:
                out[(doc, seq)] = tf
        return out

    def tf_map(self, phrase, active, archive, cache=None):
        tids = []
        for token in phrase:
            t = self.term_of.get(token)
            if t is None:
                return {}
            tids.append(t)
        active_set = {(d, s) for d, s, _n in active}
        maps = [self.term_hits(t, active_set) for t in tids]
        if len(tids) == 1:
            # a unigram's tf is exact from the posting list; no source verification
            self.stats["candidates"] += len(maps[0])
            return maps[0]
        keys = set(maps[0])
        for m in maps[1:]:
            keys &= set(m)
        self.stats["candidates"] += len(keys)
        out = {}
        for key in keys:
            n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
            if n:
                out[key] = n
        return out


# ---------------------------------------------------------------- checks
def causal_prefix_check(corpus, tmpdir, kind, upto=12, checkpoint=CHECKPOINT):
    """Build from the first `upto` revisions only and compare with the full build.

    If any encoding used future revisions, the short build's lookup for seq < upto would
    differ from the full build's lookup for the same revision.
    """
    import json
    docs = A.load_corpus(corpus)
    keys = sorted((doc, seq) for doc, rows in docs.items() for seq in range(len(rows)))
    keep = set(keys[:upto])
    docids = sorted({d for d, _s in keep})
    rows = {}
    for doc in docids:
        n = max(s for d, s in keep if d == doc) + 1
        rows[doc] = docs[doc][:n]
    tmp = Path(tmpdir)
    tmp.mkdir(parents=True, exist_ok=True)
    short_corpus = tmp / "short.sqlite"
    import sqlite3
    if short_corpus.exists():
        short_corpus.unlink()
    con = sqlite3.connect(short_corpus)
    con.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
                " PRIMARY KEY(doc,seq))")
    for doc, rs in rows.items():
        for seq, (sha, raw) in enumerate(rs):
            con.execute("INSERT INTO rev VALUES (?,?,?,?)", (doc, seq, sha, raw))
    con.commit()
    con.close()
    full_path, short_path = tmp / ("full-%s.sqlite" % kind), tmp / ("short-%s.sqlite" % kind)
    build(corpus, full_path, kind, checkpoint)
    build(short_corpus, short_path, kind, checkpoint)
    full, short = Temporal(full_path), Temporal(short_path)
    diffs = 0
    checked = 0
    for doc, seq in sorted(keep):
        a, b = full.snapshot(doc, seq), short.snapshot(doc, seq)
        checked += 1
        if a != b:
            diffs += 1
    full.close()
    short.close()
    return dict(kind=kind, checked=checked, diffs=diffs,
                ok=diffs == 0, revisions_used=upto)


def main():
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=Path(a.corpus).stem, arms={})
    for kind in ("independent", "runs", "events", "checkpoints", "adaptive", "shared"):
        report["arms"][kind] = build(a.corpus, out / ("temporal-%s.sqlite" % kind), kind)
        print(kind, report["arms"][kind]["bytes"], flush=True)
    (out / ("temporal-%s.json" % report["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
