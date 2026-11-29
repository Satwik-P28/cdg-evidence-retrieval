"""R214: minimal sufficient indexing mechanisms, built beside a source-only archive.

Each mechanism answers one question: how little can be stored so that a candidate can be
rejected without reconstructing its source?  Every structure is conservative — a phrase
is only ruled out when the stored summary proves it absent — so no mechanism can produce
a false negative.  Whenever a summary cannot decide, the candidate is verified against the
source, which keeps every arm exactly equivalent to the oracle.

Kinds
-----
presence_rev   exact revision-level term presence postings (compact blobs)
tf_compact     compact term-frequency postings (the minimal sufficient upper bound)
bloom_rev      per-revision Bloom filter over distinct terms (probabilistic rejection)
anchor_delta   exact anchor-relative membership: full set at checkpoints, signed
               added/removed deltas elsewhere
presence_frag  term presence per 32-token fragment, plus fragment head/tail tokens for
               query-directed phrase verification
pos_compact    compact positional postings (exact phrase counts without reconstruction)
hybrid         tf postings for the highest-df terms and presence for the rest; `top_terms`
               selects the split, which is how the storage budget is swept in R215
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
c = A.c  # the corrected layer, whichever `core` module an earlier suite left behind

C = zstd.ZstdCompressor(level=6)
D = zstd.ZstdDecompressor()
CHECKPOINT = A.CHECKPOINT
FRAGMENT = 32
EDGE = 7                       # head/tail tokens kept per fragment for phrase checks


def u(n):
    return c.uvarint(n)


def z(raw):
    return C.compress(raw)


def unz(raw):
    return D.decompress(raw)


# ---------------------------------------------------------------- encoders
def enc_postings(rows, with_tf=True):
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, tf in rows:
        body += u(doc - last_doc)
        last_doc = doc
        body += u(seq)
        if with_tf:
            body += u(tf)
    return z(bytes(body))


def dec_postings(blob, with_tf=True):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    doc = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        tf = 1
        if with_tf:
            tf, i = c.read_uvarint(body, i)
        out.append((doc, seq, tf))
    return out


def enc_positions(rows):
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, positions in rows:
        body += u(doc - last_doc)
        last_doc = doc
        body += u(seq) + u(len(positions))
        last = 0
        for p in positions:
            body += u(p - last)
            last = p
    return z(bytes(body))


def dec_positions(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    doc = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        k, i = c.read_uvarint(body, i)
        positions = []
        last = 0
        for _ in range(k):
            delta, i = c.read_uvarint(body, i)
            last += delta
            positions.append(last)
        out.append((doc, seq, positions))
    return out


def enc_fragpost(rows):
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, f in rows:
        body += u(doc - last_doc)
        last_doc = doc
        body += u(seq) + u(f)
    return z(bytes(body))


def dec_fragpost(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    doc = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        f, i = c.read_uvarint(body, i)
        out.append((doc, seq, f))
    return out


def enc_fragmeta(frags):
    """Absolute ids in document order: head/tail are used for adjacency, not as sets."""
    body = bytearray(u(len(frags)))
    for ntok, head, tail in frags:
        body += u(ntok) + u(len(head))
        for v in head:
            body += u(v)
        body += u(len(tail))
        for v in tail:
            body += u(v)
    return z(bytes(body))


def dec_fragmeta(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    for _ in range(n):
        ntok, i = c.read_uvarint(body, i)
        lists = []
        for _ in range(2):
            k, i = c.read_uvarint(body, i)
            ids = []
            for _ in range(k):
                v, i = c.read_uvarint(body, i)
                ids.append(v)
            lists.append(ids)
        out.append((ntok, lists[0], lists[1]))
    return out


def enc_ids(ids):
    body = bytearray(u(len(ids)))
    last = 0
    for v in ids:
        body += u(v - last)
        last = v
    return z(bytes(body))


def dec_ids(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out = []
    last = 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        last += d
        out.append(last)
    return out


def enc_delta(added, removed):
    out = bytearray(u(len(added)) + u(len(removed)))
    for ids in (added, removed):
        last = 0
        for v in ids:
            out += u(v - last)
            last = v
    return z(bytes(out))


def dec_delta(blob):
    body = unz(blob)
    na, i = c.read_uvarint(body, 0)
    nr, i = c.read_uvarint(body, i)
    lists = []
    for n in (na, nr):
        ids = []
        last = 0
        for _ in range(n):
            d, i = c.read_uvarint(body, i)
            last += d
            ids.append(last)
        lists.append(ids)
    return lists[0], lists[1]


# ---------------------------------------------------------------- build
def build_index(source_path, out_path, kind, top_terms=0, budget_bytes=None):
    """Build one mechanism beside an existing source archive.

    Decoding happens once, at build time.  A query-time reader never sees the corpus.
    """
    ar = A.open_archive(source_path)
    keys = sorted(ar.rows)
    token_of, term_of = {}, {}

    def tid(token):
        t = term_of.get(token)
        if t is None:
            t = term_of[token] = len(term_of)
            token_of[t] = token
        return t

    entries = []
    for key in keys:
        tokens = ar.tokens(*key)
        entries.append((key, tokens, [tid(t) for t in tokens]))
    df = Counter()
    for _key, _tokens, ids in entries:
        df.update(set(ids))
    has_tf = set()
    rare_terms = None
    if kind == "tf_compact":
        has_tf = set(term_of.values())
    elif kind == "hybrid":
        ranked = sorted(df, key=lambda t: (-df[t], t))
        has_tf = set(ranked[:top_terms])
    if kind == "rare_presence":
        # terms with the smallest document frequency prune the most per byte
        ordered = sorted(df, key=lambda t: (df[t], t))
        rare_terms, used = [], 0
        for term in ordered:
            if budget_bytes is not None and used >= budget_bytes:
                break
            n_post = df[term]
            cost = 4 + n_post * 3           # encoded posting entry plus its dict row
            if budget_bytes is not None and used + cost > budget_bytes:
                continue
            rare_terms.append(term)
            used += cost
        rare_terms = set(rare_terms)
    ar.con.close()

    if out_path.exists():
        out_path.unlink()
    con = A.create(out_path, dict(format="cdg-r214-index-v1", kind=kind,
                                  source=str(source_path), top_terms=top_terms,
                                  fragment_tokens=FRAGMENT, edge_tokens=EDGE,
                                  tokenizer=c.TOKENIZER))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL,"
                " df INTEGER NOT NULL, mode TEXT NOT NULL)")

    by_term = defaultdict(list)
    if kind in ("presence_rev", "tf_compact", "hybrid", "rare_presence"):
        per_rev = [Counter(ids) for _k, _t, ids in entries]
        for idx, (key, _tokens, _ids) in enumerate(entries):
            for term, n in per_rev[idx].items():
                if rare_terms is not None and term not in rare_terms:
                    continue
                by_term[term].append((key[0], key[1], n))
        con.execute("CREATE TABLE postings(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        rows = []
        for term, postings in by_term.items():
            with_tf = term in has_tf
            rows.append((term, enc_postings(sorted(postings), with_tf=with_tf)))
        con.executemany("INSERT INTO postings VALUES (?,?)", rows)
        kept = [t for t in range(len(term_of)) if t in by_term]
        con.executemany("INSERT INTO dict VALUES (?,?,?,?)",
                        [(t, token_of[t], df[t], "tf" if t in has_tf else "presence")
                         for t in kept])

    elif kind == "pos_compact":
        con.execute("CREATE TABLE postings(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        per_term = defaultdict(lambda: defaultdict(list))
        for key, _tokens, ids in entries:
            for p, term in enumerate(ids):
                per_term[term][key].append(p)
        rows = []
        for term in range(len(term_of)):
            postings = [(d, s, positions) for (d, s), positions in per_term[term].items()]
            rows.append((term, enc_positions(sorted(postings))))
        con.executemany("INSERT INTO postings VALUES (?,?)", rows)
        con.executemany("INSERT INTO dict VALUES (?,?,?,?)",
                        [(t, token_of[t], df[t], "pos") for t in range(len(term_of))])

    elif kind == "bloom_rev":
        con.execute("CREATE TABLE bloom(doc INTEGER, seq INTEGER, bits BLOB NOT NULL,"
                    " PRIMARY KEY(doc,seq))")
        rows = []
        for key, _tokens, ids in entries:
            distinct = sorted(set(ids))
            bits = max(64, 8 * len(distinct))
            buf = bytearray((bits + 7) // 8)
            for term in distinct:
                for salt in (1, 3):
                    h = (term * 2654435761 * salt) % bits
                    buf[h >> 3] |= 1 << (h & 7)
            rows.append((key[0], key[1], bytes(buf)))
        con.executemany("INSERT INTO bloom VALUES (?,?,?)", rows)
        con.executemany("INSERT INTO dict VALUES (?,?,?,?)",
                        [(t, token_of[t], df[t], "bloom") for t in range(len(term_of))])

    elif kind == "anchor_delta":
        con.execute("CREATE TABLE membership(doc INTEGER, seq INTEGER, mode TEXT NOT NULL,"
                    " data BLOB NOT NULL, PRIMARY KEY(doc,seq))")
        rows = []
        by_key = {key: ids for key, _tokens, ids in entries}
        for key, _tokens, ids in entries:
            doc, seq = key
            full = sorted(set(ids))
            if seq % CHECKPOINT == 0:
                rows.append((doc, seq, "full", enc_ids(full)))
                continue
            prev_ids = sorted(set(by_key[(doc, seq - 1)]))
            added = sorted(set(full) - set(prev_ids))
            removed = sorted(set(prev_ids) - set(full))
            rows.append((doc, seq, "delta", enc_delta(added, removed)))
        con.executemany("INSERT INTO membership VALUES (?,?,?,?)", rows)
        con.executemany("INSERT INTO dict VALUES (?,?,?,?)",
                        [(t, token_of[t], df[t], "membership") for t in range(len(term_of))])

    elif kind == "presence_frag":
        con.execute("CREATE TABLE fragpost(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        con.execute("CREATE TABLE fragmeta(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                    " PRIMARY KEY(doc,seq))")
        by_term = defaultdict(list)
        meta_rows = []
        for key, _tokens, ids in entries:
            doc, seq = key
            chunks = []
            for f, start in enumerate(range(0, len(ids), FRAGMENT)):
                chunk = ids[start:start + FRAGMENT]
                if not chunk:
                    continue
                chunks.append((len(chunk), chunk[:EDGE], chunk[-EDGE:]))
                for term in set(chunk):
                    by_term[term].append((doc, seq, f))
            meta_rows.append((doc, seq, enc_fragmeta(chunks)))
        con.executemany("INSERT INTO fragpost VALUES (?,?)",
                        [(t, enc_fragpost(sorted(rows))) for t, rows in by_term.items()])
        con.executemany("INSERT INTO dict VALUES (?,?,?,?)",
                        [(t, token_of[t], df[t], "frag") for t in range(len(term_of))])
        con.executemany("INSERT INTO fragmeta VALUES (?,?,?)", meta_rows)

    else:
        raise ValueError(kind)

    con.commit()
    A.finalize(con)
    return dict(kind=kind, path=str(out_path), bytes=A.archive_bytes(out_path),
                top_terms=top_terms, terms=len(term_of))


# ---------------------------------------------------------------- reader
class Index:
    """Read-only mechanism index.  Term ids are local to this index."""

    def __init__(self, path):
        import sqlite3
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        self.term_of, self.token_of, self.mode = {}, {}, {}
        for term, token, _df, mode in self.con.execute("SELECT term,token,df,mode FROM dict"):
            self.term_of[bytes(token)] = term
            self.token_of[term] = bytes(token)
            self.mode[term] = mode
        self.kind = self.meta["kind"]
        self._full = {}
        self._delta = {}
        # optional stage timer (round-219 harness); None keeps the reader unchanged
        self.timer = None

    def close(self):
        self.con.close()

    def ids(self, phrase):
        out = []
        for token in phrase:
            t = self.term_of.get(token)
            if t is None:
                return None
            out.append(t)
        return out

    def postings(self, term):
        row = self.con.execute("SELECT data FROM postings WHERE term=?", (term,)).fetchone()
        if self.timer is not None:
            self.timer.mark("lookup")
        if row is None:
            return []
        mode = self.mode.get(term, "presence")
        out = dec_postings(bytes(row[0]), with_tf=(mode == "tf"))
        if self.timer is not None:
            self.timer.mark("decompress")
        return out

    def positions(self, term):
        row = self.con.execute("SELECT data FROM postings WHERE term=?", (term,)).fetchone()
        if self.timer is not None:
            self.timer.mark("lookup")
        out = dec_positions(bytes(row[0])) if row else []
        if self.timer is not None:
            self.timer.mark("decompress")
        return out

    # -- membership ---------------------------------------------------
    def full_set(self, doc, seq):
        key = (doc, seq)
        if key not in self._full:
            row = self.con.execute("SELECT data FROM membership WHERE doc=? AND seq=?",
                                   (doc, seq)).fetchone()
            self._full[key] = set(dec_ids(bytes(row[0]))) if row else set()
        return self._full[key]

    def delta(self, doc, seq):
        key = (doc, seq)
        if key not in self._delta:
            row = self.con.execute("SELECT data FROM membership WHERE doc=? AND seq=?",
                                   (doc, seq)).fetchone()
            self._delta[key] = dec_delta(bytes(row[0])) if row else ([], [])
        return self._delta[key]

    def has(self, doc, seq, term):
        cp = seq - (seq % CHECKPOINT)
        present = term in self.full_set(doc, cp)
        for s in range(cp + 1, seq + 1):
            added, removed = self.delta(doc, s)
            if term in added:
                present = True
            if term in removed:
                present = False
        return present

    def bloom_has(self, doc, seq, term):
        row = self.con.execute("SELECT bits FROM bloom WHERE doc=? AND seq=?",
                               (doc, seq)).fetchone()
        if row is None:
            return False
        bits = bytes(row[0])
        size = len(bits) * 8
        return all(bits[((term * 2654435761 * salt) % size) >> 3]
                   & (1 << (((term * 2654435761 * salt) % size) & 7))
                   for salt in (1, 3))

    # -- tf maps ------------------------------------------------------
    def tf_map(self, phrase, active, archive, cache=None):
        kind = self.kind
        pids = self.ids(phrase)
        if pids is None and kind not in ("bloom_rev", "rare_presence"):
            return {}
        active_set = {(d, s) for d, s, _n in active}
        if kind in ("tf_compact", "hybrid"):
            maps = []
            for term in pids:
                maps.append({(d, s): tf for d, s, tf in self.postings(term)
                             if (d, s) in active_set})
            if all(self.mode.get(t) == "tf" for t in pids):
                if len(pids) == 1:
                    return maps[0]
                keys = set(maps[0])
                for m in maps[1:]:
                    keys &= set(m)
                out = {}
                for key in keys:
                    n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
                    if n:
                        out[key] = n
                return out
            cand = set(maps[0])
            for m in maps[1:]:
                cand &= set(m)
            out = {}
            for key in cand:
                n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
                if n:
                    out[key] = n
            return out
        if kind == "rare_presence":
            if pids is None or any(t not in self.mode for t in pids):
                # a term without a posting list cannot be pruned, so nothing is pruned
                return archive._tf_source(phrase, active, cache)
            sets = [{(d, s) for d, s, _tf in self.postings(t)} for t in pids]
            cand = set(sets[0])
            for s in sets[1:]:
                cand &= s
            out = {}
            for key in cand & active_set:
                n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
                if n:
                    out[key] = n
            return out
        if kind == "presence_rev":
            sets = [{(d, s) for d, s, _tf in self.postings(t)} for t in pids]
            cand = set(sets[0])
            for s in sets[1:]:
                cand &= s
            out = {}
            for key in cand & active_set:
                n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
                if n:
                    out[key] = n
            return out
        if kind == "bloom_rev":
            if pids is None:
                return {}
            out = {}
            tokens = phrase
            for doc, seq, _n in active:
                if not all(self.bloom_has(doc, seq, self.term_of[t])
                           for t in tokens if t in self.term_of):
                    continue
                if any(t not in self.term_of for t in tokens):
                    continue
                n = A.count_phrase(archive.tokens(doc, seq, cache=cache), phrase)
                if n:
                    out[(doc, seq)] = n
            return out
        if kind == "anchor_delta":
            out = {}
            for doc, seq, _n in active:
                if not all(self.has(doc, seq, t) for t in pids):
                    continue
                n = A.count_phrase(archive.tokens(doc, seq, cache=cache), phrase)
                if n:
                    out[(doc, seq)] = n
            return out
        if kind == "presence_frag":
            sets = []
            for term in pids:
                row = self.con.execute("SELECT data FROM fragpost WHERE term=?", (term,)).fetchone()
                sets.append({(d, s) for d, s, _f in dec_fragpost(bytes(row[0]))} if row else set())
            cand = set(sets[0])
            for s in sets[1:]:
                cand &= s
            out = {}
            for key in cand & active_set:
                n = A.count_phrase(archive.tokens(*key, cache=cache), phrase)
                if n:
                    out[key] = n
            return out
        if kind == "pos_compact":
            maps = []
            for term in pids:
                maps.append({(d, s): pos for d, s, pos in self.positions(term)
                             if (d, s) in active_set})
            out = {}
            for key, positions in maps[0].items():
                if any(key not in m for m in maps[1:]):
                    continue
                others = [set(m[key]) for m in maps[1:]]
                n = sum(1 for p in positions
                        if all((p + i + 1) in others[i] for i in range(len(others))))
                if n:
                    out[key] = n
            return out
        raise ValueError(kind)
