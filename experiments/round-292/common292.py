"""R292 shared utilities: frozen histories, independent exact oracles, encodings,
measurement.

Nothing in this module reuses the project's counting kernels for ground truth.
Three independent exact oracles are provided, each with a different failure mode:

``Oracle``          Python; candidate starts for the first token intersected with
                    bisected positions of the remaining tokens (no slice compare,
                    no dependence on ``run290.VersionIndex``).
``NativePositions`` SQLite; a ``tok(rid, pos, t)`` table counted by a positional
                    self-join.  Exact for overlapping matches.
``brute_counts``    Python; a plain double loop, used only to check the two fast
                    oracles on small inputs.

The FTS5 controls in ``baseline292.py`` are checked against all three.
"""

from __future__ import annotations

import bisect
import json
import re
import resource
import sqlite3
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for _p in (HERE, HERE.parent / "round-290", HERE.parent / "round-268",
           HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import qcodec as Q  # noqa: E402
import run290 as R  # noqa: E402

TOKENIZER = R.TOKENIZER
TOKEN_RE = R.L.TOKEN_RE
RAW = ROOT / "research" / "round-292" / "raw"
RAW290 = ROOT / "research" / "round-290" / "raw"
BUCKETS = R.BUCKETS


# ------------------------------------------------------------------ histories
def load(key="tz-64", only=None, window=0):
    """Load a frozen R290 manifest; hashes are verified by ``longchain``."""
    return R.load_histories(key, only=only, window=window)


def tokenize(text):
    return [m.group().lower() for m in TOKEN_RE.finditer(text)]


def ref_occ(tokens, phrase):
    """Reference starts where ``phrase`` occurs (used to drive every plan)."""
    return R.A.OccIndex(tokens, len(phrase)).occ(phrase)


# ------------------------------------------------------------------ oracles
def brute_counts(docs, phrase):
    """Plain double loop: O(total tokens * m)."""
    m = len(phrase)
    out = []
    for toks in docs:
        c = 0
        for i in range(len(toks) - m + 1):
            if all(toks[i + j] == phrase[j] for j in range(m)):
                c += 1
        out.append(c)
    return out


class Oracle:
    """Fast independent exact counts: bisected positions, no slicing."""

    def __init__(self, docs):
        self.docs = docs
        self.pos = []
        for toks in docs:
            d = {}
            for i, t in enumerate(toks):
                d.setdefault(t, []).append(i)
            self.pos.append(d)
        self.n = len(docs)

    def counts(self, phrase):
        m = len(phrase)
        out = [0] * self.n
        for k, d in enumerate(self.pos):
            lists = [d.get(t) for t in phrase]
            if any(l is None for l in lists):
                continue
            base = lists[0]
            rest = lists[1:]
            c = 0
            for i in base:
                ok = True
                for j, l in enumerate(rest, 1):
                    p = bisect.bisect_left(l, i + j)
                    if p == len(l) or l[p] != i + j:
                        ok = False
                        break
                if ok:
                    c += 1
            out[k] = c
        return out

    def presence(self, phrase):
        return [k for k, c in enumerate(self.counts(phrase)) if c]


class NativePositions:
    """SQLite positional table; exact counts by self-join, plus stored bytes.

    Also the source of the compressed gap-postings baseline: ``dump()`` writes the
    same postings as gap-varint lists, which is what that baseline retains.
    """

    def __init__(self, docs, table="tok"):
        self.con = sqlite3.connect(":memory:")
        self.table = table
        self.docs = docs
        self.con.execute(f"CREATE TABLE {table}(rid INTEGER, pos INTEGER, t TEXT)")
        rows = []
        for rid, toks in enumerate(docs, 1):
            rows.extend((rid, i, t) for i, t in enumerate(toks))
        self.con.executemany(f"INSERT INTO {table} VALUES (?,?,?)", rows)
        self.positions = len(rows)

    def counts(self, phrase):
        m = len(phrase)
        tbl = self.table
        joins = " ".join(
            f"JOIN {tbl} t{j} ON t{j}.rid=t0.rid AND t{j}.pos=t0.pos+{j} "
            f"AND t{j}.t=?" for j in range(1, m))
        sql = (f"SELECT t0.rid, count(*) FROM {tbl} t0 {joins} "
               f"WHERE t0.t=? GROUP BY t0.rid")
        got = dict(self.con.execute(sql, list(phrase[1:]) + [phrase[0]]).fetchall())
        return [got.get(rid, 0) for rid in range(1, len(self.docs) + 1)]

    def gap_postings(self):
        """``[(token, [(rid, [gaps])])]`` - one gap-encoded list per document."""
        out = {}
        rows = self.con.execute(
            f"SELECT t, rid, pos FROM {self.table} ORDER BY t, rid, pos")
        for t, rid, pos in rows:
            per = out.setdefault(t, {})
            per.setdefault(rid, []).append(pos)
        packed = []
        for t in sorted(out):
            lists = []
            for rid in sorted(out[t]):
                prev = -1
                gaps = bytearray()
                for p in out[t][rid]:
                    Q.put_varint(gaps, p - prev - 1)
                    prev = p
                lists.append((rid, bytes(gaps)))
            packed.append((t, lists))
        body = bytearray()
        Q.put_varint(body, len(packed))
        for t, lists in packed:
            b = t.encode()
            Q.put_varint(body, len(b))
            body += b
            Q.put_varint(body, len(lists))
            for rid, gaps in lists:
                Q.put_varint(body, rid)
                Q.put_varint(body, len(gaps))
                body += gaps
        return bytes(body)

    def close(self):
        self.con.close()


# ------------------------------------------------------------------ encodings
ALPHA36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def _b36(n):
    out = []
    while True:
        out.append(ALPHA36[n % 36])
        n //= 36
        if not n:
            return "".join(reversed(out))


def base36(n, width):
    s = _b36(n)
    if len(s) > width:
        raise ValueError("token id does not fit the fixed width")
    return "0" * (width - len(s)) + s


class TokenIds:
    """Collision-free fixed-width ASCII token-id encoding plus its dictionary.

    ``dictionary_bytes`` is the serialized ``token -> id`` table (front-coded
    tokens, varint ids) and is charged whenever this encoding is used.
    ``translate`` is the per-query translation cost: phrase tokens to codes.
    """

    def __init__(self, vocab):
        self.tokens = sorted(vocab)
        self.ids = {t: i for i, t in enumerate(self.tokens)}
        self.width = max(2, len(_b36(max(0, len(self.tokens) - 1))))
        body = bytearray()
        Q.put_varint(body, len(self.tokens))
        prev = ""
        for i, t in enumerate(self.tokens):
            shared = 0
            limit = min(len(prev), len(t))
            while shared < limit and prev[shared] == t[shared]:
                shared += 1
            Q.put_varint(body, shared)
            Q.put_varint(body, len(t) - shared)
            body += t[shared:].encode()
            Q.put_varint(body, i)
            prev = t
        self.dictionary_bytes = len(Q.pack(bytes(body)))

    def encode_doc(self, tokens):
        return " ".join(base36(self.ids[t], self.width) for t in tokens)

    def encode_phrase(self, phrase):
        return [base36(self.ids[t], self.width) for t in phrase]


# ------------------------------------------------------------------ queries
def query_set(hist, m, per_bucket=3, extras=True):
    """Deterministic query plan plus labelled hard cases.

    Labels: ``plan`` (frequency-bucketed real windows, including absent
    phrases), ``overlap`` (self-overlapping phrase), ``repeat`` (a token
    repeated ``m`` times), ``child_only`` (absent from the reference, present in
    a child revision).
    """
    buckets = R.query_plan(hist["reference_tokens"], m, per_bucket=per_bucket)
    seen = set()
    out = []
    for q, b, f in R.flat_queries(buckets):
        if q in seen:
            continue
        seen.add(q)
        out.append({"phrase": list(q), "bucket": b, "ref_freq": f,
                    "label": "plan"})
    if not extras:
        return out
    ref = hist["reference_tokens"]
    docs = [v["tokens"] for v in hist["versions"]]
    occ_ref = Oracle([ref])

    def add(phrase, label):
        key = tuple(phrase)
        if key in seen or len(phrase) != m:
            return
        seen.add(key)
        out.append({"phrase": list(key), "bucket": R.bucket_of(
            occ_ref.counts(key)[0]), "ref_freq": occ_ref.counts(key)[0],
            "label": label})

    # self-overlapping: phrase[i] == phrase[i+step] for some step >= 1
    for s in range(len(ref) - m + 1):
        w = ref[s:s + m]
        if any(w[i] == w[i + 1] for i in range(m - 1)):
            add(w, "overlap")
            break
    # repeated token
    for t in dict.fromkeys(ref[:5000]):
        if ref.count(t) >= m:
            add([t] * m, "repeat")
            break
    # child-only: absent from the reference, present in some child
    if docs:
        child = docs[-1]
        for s in range(len(child) - m + 1):
            w = child[s:s + m]
            if occ_ref.counts(w)[0] == 0:
                add(w, "child_only")
                break
    return out


# ------------------------------------------------------------------ measuring
def rss_mb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def qstats(times):
    if not times:
        return {"n": 0}
    s = sorted(times)

    def pct(p):
        return s[min(len(s) - 1, max(0, int(round(p * (len(s) - 1)))))]

    return {"n": len(s), "median": statistics.median(s), "mean": statistics.fmean(s),
            "p95": pct(0.95), "p99": pct(0.99), "max": s[-1], "min": s[0]}


def counterbalanced(fns, items, reps=5):
    """Paired, counterbalanced timing: ``fns`` is ``{name: callable}``.

    Forward order on even repetitions and reversed on odd ones, and on odd
    repetitions the *callable order is reversed too*, so no callable is always
    first.  Returns ``{name: [per-call seconds]}`` with ``reps * len(items)``
    samples each - every requested repetition actually executes.
    """
    names = list(fns)
    out = {n: [] for n in names}
    for rep in range(reps):
        seq = items if rep % 2 == 0 else list(reversed(items))
        order = names if rep % 2 == 0 else list(reversed(names))
        for item in seq:
            for name in order:
                t0 = time.perf_counter()
                fns[name](item)
                out[name].append(time.perf_counter() - t0)
    return out


def batches(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def write_json(name, obj):
    RAW.mkdir(parents=True, exist_ok=True)
    path = RAW / name
    path.write_text(json.dumps(obj, indent=1) + "\n")
    return path
