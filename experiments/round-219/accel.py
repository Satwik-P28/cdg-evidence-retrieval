"""R220: exact phrase acceleration on top of the positional frontier.

Mechanism A  temporal adjacency postings.  For every adjacent token pair the count per
            revision is stored either as independent postings or as temporal runs.  A
            two-token phrase is answered exactly from the bigram; a longer phrase uses
            consecutive bigrams only as a *filter* and then verifies the source, because a
            set of present bigrams is necessary but not sufficient for a phrase.
Mechanism B  selective positional coverage.  Only selected terms get positions (the
            per-term checkpointed chain of arm J).  A phrase is answered from positions
            only when *every* one of its terms is covered; otherwise it falls back to the
            source.  A partial position set never produces a count.
Mechanism C  frequency header.  `+tf` archives carry a per-revision (term, tf) vector, so a
            unigram reads a frequency without decoding positions; measured against the
            same archive without a header and against separate TF postings.
Mechanism D  query-directed access.  Arm I stores positions in blocks of revisions; only
            blocks that contain a candidate are read, and blocks/bytes are counted.
Mechanism E  planner.  Per phrase it picks TF, bigram, positions or source, and records
            the path actually taken and its measured cost.
"""
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import positions as P  # noqa: E402
import shared as S  # noqa: E402
c = A.c

COMP = zstd.ZstdCompressor(level=6)
DEC = zstd.ZstdDecompressor()
CHECKPOINT = 8


def u(n):
    return c.uvarint(n)


def z(raw):
    return COMP.compress(bytes(raw))


def unz(raw):
    return DEC.decompress(bytes(raw))



def active_snapshot(ar, cutoff):
    """Fresh active rows, so snapshot preparation is measured rather than memoised."""
    return ar.con.execute(
        "SELECT r.doc, r.seq, r.ntok FROM rev r JOIN doc d ON d.doc=r.doc "
        "WHERE r.seq = (CASE WHEN d.last_seq < ? THEN d.last_seq ELSE ? END) "
        "ORDER BY r.doc", (cutoff, cutoff)).fetchall()

# ---------------------------------------------------------------- bigrams
def bigram_rows(docs):
    """[(a, b)] ids per revision, then {bigram: [(doc, seq, count)]}."""
    ids, token_of, term_of = S.token_ids(docs)
    per_term = defaultdict(list)
    for (doc, seq), row in sorted(ids.items()):
        # non-overlapping occurrences: a two-token phrase consumed left to right, so the
        # stored count is exactly `count_phrase(row, pair)` and not merely an upper bound
        # count_phrase counts *overlapping* occurrences, so every adjacent pair counts:
        # "the the the" is two occurrences of the bigram and two of the phrase
        counts = Counter(zip(row, row[1:]))
        for pair, n in counts.items():
            per_term[pair].append((doc, seq, n))
    return per_term, token_of, term_of


def enc_bigram_independent(rows):
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, count in rows:
        body += u(doc - last_doc) + u(seq) + u(count)
        last_doc = doc
    return z(body)


def enc_bigram_runs(rows):
    runs = []
    for doc, seq, count in rows:
        if runs and runs[-1][0] == doc and runs[-1][1] + runs[-1][2] == seq \
                and runs[-1][3] == count:
            runs[-1][2] += 1
        else:
            runs.append([doc, seq, 1, count])
    body = bytearray(u(len(runs)))
    last_doc = 0
    for doc, start, length, count in runs:
        body += u(doc - last_doc) + u(start) + u(length) + u(count)
        last_doc = doc
    return z(body)


def dec_bigram(blob, runs):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, doc = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        start, i = c.read_uvarint(body, i)
        if runs:
            k, i = c.read_uvarint(body, i)
            count, i = c.read_uvarint(body, i)
            for s in range(start, start + k):
                out.append((doc, s, count))
        else:
            # independent framing is (doc delta, seq, count): one record, three fields
            count, i = c.read_uvarint(body, i)
            out.append((doc, start, count))
    return out


def build_bigrams(corpus, out_path, kind="temporal", checkpoint=CHECKPOINT):
    out_path = Path(out_path)
    docs = A.load_corpus(corpus)
    per_term, token_of, term_of = bigram_rows(docs)
    if out_path.exists():
        out_path.unlink()
    con = A.create(out_path, dict(format="cdg-r220-bigram-v1", kind=kind,
                                  source=str(corpus), tokenizer=c.TOKENIZER))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(a INTEGER, b INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(a,b))")
    con.execute("CREATE TABLE vocab(term INTEGER PRIMARY KEY, token BLOB NOT NULL)")
    con.executemany("INSERT INTO vocab VALUES (?,?)",
                    [(t, token_of[t]) for t in range(len(term_of))])
    rows = []
    temporal = kind == "temporal"
    for (a, b), entries in sorted(per_term.items()):
        blob = enc_bigram_runs(entries) if temporal else enc_bigram_independent(entries)
        rows.append((a, b, blob))
    con.executemany("INSERT INTO dict VALUES (?,?,?)", rows)
    con.commit()
    A.finalize(con)
    return dict(kind=kind, path=str(out_path), bytes=A.archive_bytes(out_path),
                bigrams=len(per_term), revisions=len(docs))


class BigramIndex:
    def __init__(self, path, cache=None):
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        self.kind = self.meta["kind"]
        self.cache = cache
        self.timer = None
        self.stats = dict(blobs=0, decoded_bytes=0, blocks=0, replay_steps=0,
                          max_replay=0, cache_hits=0, cache_misses=0)

    def close(self):
        self.con.close()

    def mark(self, stage):
        if self.timer is not None:
            self.timer.mark(stage)

    def counts(self, pair):
        key = ("bigram", pair)
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        row = self.con.execute("SELECT data FROM dict WHERE a=? AND b=?", pair).fetchone()
        self.mark("lookup")
        out = dec_bigram(bytes(row[0]), self.kind == "temporal") if row else []
        self.stats["blobs"] += 1
        self.stats["decoded_bytes"] += len(row[0]) if row else 0
        self.mark("decompress")
        if self.cache is not None:
            self.cache.put(key, out, K.charge_postings(out, {
                "blob_bytes": len(row[0]) if row else 0, "rows": len(out)}))
        return out


# ---------------------------------------------------------------- selective positions
def build_selective(corpus, out_path, terms, checkpoint=CHECKPOINT):
    return P.build(corpus, out_path, "J", checkpoint=checkpoint, tf_header=False,
                   only_terms=set(terms))


class SelectiveArm:
    """Positions for a selected term set; exact source fallback for everything else."""

    def __init__(self, path, name="selective"):
        self.index = P.PosIndex(path)
        self.name = name
        self.index_bytes = Path(path).stat().st_size
        self.stats_ = dict(blobs=0, decoded_bytes=0, blocks=0, max_replay=0,
                           candidates=0, verified=0, cache_hits=0, cache_misses=0)

    def begin(self, ar, inst):
        self.index.begin_query()

    def snapshot(self, ar, cutoff):
        return active_snapshot(ar, cutoff)

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer = timer
        self.index.cache = cache
        ids = [self.index.term_of.get(t) for t in phrase]
        if all(i is not None for i in ids):
            keys = {(d, s) for d, s, _n in active}
            out = self.index.count_phrase(ids, keys)
            self.index.stats["candidates"] += len(out)
            return out
        # a term is not covered: positions cannot answer at all, so verify the source
        out = {}
        for doc, seq, _n in active:
            n = A.count_phrase(ar.tokens(doc, seq, None), phrase)
            self.index.stats["verified"] += 1
            if n:
                out[(doc, seq)] = n
        return out

    def stats(self):
        return dict(self.index.stats)

    def close(self):
        self.index.close()


# ---------------------------------------------------------------- planner
class PlannerArm:
    """Pick, per phrase, the cheapest structure that is still exact."""

    def __init__(self, name, tf_path, bigram_path, pos_path, prefer_positions=True):
        self.name = name
        self.tf = P.PosIndex(tf_path)               # +tf archive: header for unigrams
        self.bigrams = BigramIndex(bigram_path)
        self.positions = P.PosIndex(pos_path)       # full positional coverage
        self.prefer_positions = prefer_positions
        self.index_bytes = sum(Path(p).stat().st_size
                               for p in (tf_path, bigram_path, pos_path))
        self.stats_ = dict(blobs=0, decoded_bytes=0, blocks=0, max_replay=0,
                           candidates=0, verified=0, cache_hits=0, cache_misses=0,
                           plan_tf=0, plan_bigram=0, plan_positions=0, plan_source=0)

    def begin(self, ar, inst):
        for idx in (self.tf, self.positions):
            idx.begin_query()

    def snapshot(self, ar, cutoff):
        return active_snapshot(ar, cutoff)

    def _pick(self, phrase):
        if len(phrase) == 1 and self.tf.tf_header and \
                self.tf.term_of.get(phrase[0]) is not None:
            return "tf"
        if len(phrase) == 1:
            return "source"
        if len(phrase) == 2:
            a = self.tf.term_of.get(phrase[0])
            b = self.tf.term_of.get(phrase[1])
            if a is not None and b is not None:
                return "bigram"
        if all(self.positions.term_of.get(t) is not None for t in phrase):
            return "positions"
        if len(phrase) > 2:
            pairs = [(self.tf.term_of.get(phrase[i]),
                      self.tf.term_of.get(phrase[i + 1])) for i in range(len(phrase) - 1)]
            if all(a is not None and b is not None for a, b in pairs):
                return "bigram_filter"
        return "source"

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        plan = self._pick(phrase)
        self.stats_["plan_" + ("bigram" if plan.startswith("bigram") else plan)] += 1
        keys = {(d, s) for d, s, _n in active}
        if plan == "tf":
            self.tf.timer, self.tf.cache = timer, cache
            return self.tf.tf_header_map(self.tf.term_of[phrase[0]], keys)
        if plan == "bigram":
            self.bigrams.timer, self.bigrams.cache = timer, cache
            a, b = self.tf.term_of[phrase[0]], self.tf.term_of[phrase[1]]
            return {(d, s): n for d, s, n in self.bigrams.counts((a, b)) if (d, s) in keys}
        if plan == "positions":
            self.positions.timer, self.positions.cache = timer, cache
            return self.positions.count_phrase([self.positions.term_of[t] for t in phrase],
                                               keys)
        if plan == "bigram_filter":
            self.bigrams.timer, self.bigrams.cache = timer, cache
            pairs = [(self.tf.term_of[phrase[i]], self.tf.term_of[phrase[i + 1]])
                     for i in range(len(phrase) - 1)]
            cand = None
            for pair in pairs:
                here = {(d, s) for d, s, _n in self.bigrams.counts(pair)}
                cand = here if cand is None else cand & here
            cand = (cand or set()) & keys
            out = {}
            for key in cand:
                n = A.count_phrase(ar.tokens(*key, None), phrase)
                self.stats_["verified"] += 1
                if n:
                    out[key] = n
            return out
        out = {}
        for doc, seq, _n in active:
            n = A.count_phrase(ar.tokens(doc, seq, None), phrase)
            self.stats_["verified"] += 1
            if n:
                out[(doc, seq)] = n
        return out

    def stats(self):
        merged = dict(self.stats_)
        for idx, prefix in ((self.positions, "pos"), (self.tf, "tf"),
                            (self.bigrams, "big")):
            merged["decoded_bytes"] += idx.stats.get("decoded_bytes", 0)
            merged["blobs"] += idx.stats.get("blobs", 0)
            merged["max_replay"] = max(merged["max_replay"],
                                       idx.stats.get("max_replay", 0))
        return merged

    def close(self):
        for idx in (self.tf, self.positions, self.bigrams):
            idx.close()


def build(name, a):
    """Factory used by the R219 harness."""
    if name == "accel-bigram-temporal":
        return _BigramArm(a.pos_dir, "accel-bigram-temporal", "temporal", a)
    if name == "accel-bigram-independent":
        return _BigramArm(a.pos_dir, "accel-bigram-independent", "independent", a)
    if name.startswith("accel-selective-"):
        return SelectiveArm(Path(a.pos_dir) / (name + ".sqlite"), name)
    if name == "accel-planner":
        return PlannerArm(name, Path(a.pos_dir) / "pos-J8.sqlite",
                          Path(a.pos_dir) / "bigram-temporal.sqlite",
                          Path(a.pos_dir) / "pos-J8.sqlite")
    raise SystemExit("unknown accel arm %s" % name)


class _BigramArm:
    def __init__(self, pos_dir, name, kind, a):
        path = Path(pos_dir) / ("bigram-%s.sqlite" % kind)
        self.index = BigramIndex(path)
        self.name = name
        self.kind = kind
        self.term_of = {bytes(t): term for term, t in
                        self.index.con.execute("SELECT term,token FROM vocab")}
        self.index_bytes = path.stat().st_size

    def begin(self, ar, inst):
        pass

    def snapshot(self, ar, cutoff):
        return active_snapshot(ar, cutoff)

    def lookup(self, phrase, active, cutoff, cache, timer, ar):
        self.index.timer, self.index.cache = timer, cache
        keys = {(d, s) for d, s, _n in active}
        ids = [self.term_of.get(t) for t in phrase]
        if any(t is None for t in ids):
            return {}
        if len(ids) == 1:
            # a unigram is not a bigram: it is answered by the TF path in the planner and
            # falls back to source here so the arm stays exact on every phrase shape
            out = {}
            for key in keys:
                n = A.count_phrase(ar.tokens(*key, None), phrase)
                if n:
                    out[key] = n
            return out
        if len(ids) == 2:
            # a two-token phrase count *is* the bigram count: exact, no verification
            return {(d, s): n for d, s, n in self.index.counts(tuple(ids))
                    if (d, s) in keys}
        # longer phrase: consecutive bigrams are a necessary filter, never a count
        cand = None
        for i in range(len(ids) - 1):
            here = {(d, s) for d, s, _n in self.index.counts((ids[i], ids[i + 1]))}
            cand = here if cand is None else cand & here
        out = {}
        for key in (cand or set()) & keys:
            n = A.count_phrase(ar.tokens(*key, None), phrase)
            if n:
                out[key] = n
        return out

    def stats(self):
        return dict(self.index.stats)

    def close(self):
        self.index.close()
