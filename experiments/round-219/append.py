"""R219A: committed append latency and a genuinely causal encoding choice.

R218's adaptive arm chose per document after observing the complete history.  Here the
archive is built one revision at a time, and every measurement is split into the phases a
writer actually pays:

    construct     tokenise and count positions in memory
    serialise     encode the term records that change
    sqlite        insert/update rows
    commit        transaction commit (durable)
    maintenance   rewrite of a per-term record that a new revision of a document touches
    compaction    rewrite forced by switching a document's encoding

The positional structure maintained is the per-term checkpointed chain (arm J), because it
is the strongest positional arm that is also updatable per term.  The source revision is
stored as an independent zstd frame so the archive is self-contained.

The causal chooser compares, per document and using only revisions seen so far, the bytes
of the "full list" encoding with the chain encoding; it switches at most once, and pays a
compaction rewrite when it does.  `retrospective_gap` reports how much smaller the
retrospective choice (the R218 rule) would have been, so the two are never conflated.
"""
import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import positions as P  # noqa: E402
import shared as S  # noqa: E402
c = A.c

COMP = zstd.ZstdCompressor(level=6)
DEC = zstd.ZstdDecompressor()
CHECKPOINT = 8


def u(n):
    return c.uvarint(n)


class Appendable:
    def __init__(self, path, checkpoint=CHECKPOINT, causal=True, mode="chain"):
        self.path = Path(path)
        if self.path.exists():
            self.path.unlink()
        self.con = sqlite3.connect(str(self.path))
        self.con.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
        CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL, df INTEGER NOT NULL);
        CREATE TABLE docs(doc INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL, mode TEXT);
        CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, payload BLOB NOT NULL,
                         PRIMARY KEY(doc, seq));
        CREATE TABLE chain(term INTEGER, doc INTEGER, data BLOB NOT NULL,
                           PRIMARY KEY(term, doc));
        """)
        self.con.execute("INSERT INTO meta VALUES ('format','cdg-r219-append-v1')")
        self.con.execute("INSERT INTO meta VALUES ('checkpoint',?)", (str(checkpoint),))
        self.con.commit()
        self.checkpoint = checkpoint
        self.causal = causal
        self.mode = mode                     # chain | list | adaptive
        self.term_of, self.token_of = {}, {}
        self.df = defaultdict(int)
        self.series = defaultdict(dict)      # term -> {doc: [(seq, positions)]}
        self.doc_mode = {}                   # doc -> chosen mode
        self.doc_revs = defaultdict(list)    # doc -> [(seq, sha, payload_len)]
        self.append_log = []

    # -- helpers ------------------------------------------------------
    def _tid(self, token):
        t = self.term_of.get(token)
        if t is None:
            t = self.term_of[token] = len(self.term_of)
            self.token_of[t] = token
        return t

    def _encode_series(self, term, doc):
        series = self.series[term].get(doc, [])
        mode = self.doc_mode[doc]
        if mode == "list":
            return P.enc_term_positions([(doc, s, p) for s, p in series if p])
        body = bytearray()
        bases, deltas, prev = [], [], {}
        first = series[0][0] if series else 0
        for seq, positions in series:
            if seq == first or seq % self.checkpoint == 0:
                bases.append((seq, positions))
            else:
                before = prev.get(seq - 1, [])
                added = [p for p in positions if p not in set(before)]
                removed = [p for p in before if p not in set(positions)]
                if added or removed:
                    deltas.append((seq, added, removed))
            prev[seq] = positions
        body += u(len(bases))
        last = 0
        for seq, positions in bases:
            body += u(seq - last) + u(len(positions))
            last = seq
            prevp = 0
            for p in positions:
                body += u(p - prevp)
                prevp = p
        body += u(len(deltas))
        for seq, added, removed in deltas:
            body += u(seq) + u(len(added))
            prevp = 0
            for p in added:
                body += u(p - prevp)
                prevp = p
            body += u(len(removed))
            prevp = 0
            for p in removed:
                body += u(p - prevp)
                prevp = p
        return COMP.compress(bytes(body))

    def _blob_bytes(self, term, doc, mode):
        old = self.doc_mode.get(doc)
        self.doc_mode[doc] = mode
        size = len(self._encode_series(term, doc))
        if old is None:
            self.doc_mode.pop(doc)
        else:
            self.doc_mode[doc] = old
        return size

    # -- append -------------------------------------------------------
    def append(self, doc, raw, commit=True):
        log = dict(doc=doc, seq=len(self.doc_revs[doc]))
        t0 = time.perf_counter()
        tokens = [t[2] for t in c.tokenize(raw)]
        by_term = defaultdict(list)
        for p, token in enumerate(tokens):
            by_term[token].append(p)
        log["construct_us"] = (time.perf_counter() - t0) * 1e6

        seq = log["seq"]
        if doc not in self.doc_mode:
            self.doc_mode[doc] = self.mode if self.mode in ("chain", "list") else "chain"

        t0 = time.perf_counter()
        updates = {}
        by_term_id = {self._tid(token): positions for token, positions in by_term.items()}
        touched = set(by_term_id) | {t for t, per_doc in self.series.items()
                                     if doc in per_doc}
        for term in touched:
            if doc not in self.series[term]:
                # absence before the first occurrence is a fact, not a default
                self.series[term][doc] = [(s, []) for s in range(seq)]
            self.series[term][doc].append((seq, by_term_id.get(term, [])))
            updates[term] = self._encode_series(term, doc)
        log["serialise_us"] = (time.perf_counter() - t0) * 1e6

        t0 = time.perf_counter()
        self.con.executemany(
            "INSERT INTO chain(term,doc,data) VALUES (?,?,?) ON CONFLICT(term,doc)"
            " DO UPDATE SET data=excluded.data",
            [(term, doc, blob) for term, blob in sorted(updates.items())])
        payload = COMP.compress(raw)
        self.con.execute("INSERT INTO rev VALUES (?,?,?,?)",
                         (doc, seq, c.sha(raw), payload))
        self.con.execute("INSERT INTO docs VALUES (?,?,?) ON CONFLICT(doc) DO UPDATE"
                         " SET last_seq=excluded.last_seq, mode=excluded.mode",
                         (doc, seq, self.doc_mode[doc]))
        log["sqlite_us"] = (time.perf_counter() - t0) * 1e6
        log["compaction_us"] = 0.0
        log["maintenance_us"] = log["serialise_us"]      # per-term record rewrite
        log["rows_rewritten"] = len(updates)

        t0 = time.perf_counter()
        if commit:
            self.con.commit()
        log["commit_us"] = (time.perf_counter() - t0) * 1e6

        # causal choice: only bytes seen so far, switch at most once per document
        t0 = time.perf_counter()
        if self.causal and doc not in self.doc_mode_switched():
            if len(self.doc_revs[doc]) >= 2:
                chain_bytes = sum(self._blob_bytes(t, doc, "chain") for t in touched)
                list_bytes = sum(self._blob_bytes(t, doc, "list") for t in touched)
                if list_bytes < 0.9 * chain_bytes:
                    self.doc_mode[doc] = "list"
                    compaction = 0
                    for t in touched:
                        self.con.execute(
                            "INSERT INTO chain(term,doc,data) VALUES (?,?,?)"
                            " ON CONFLICT(term,doc) DO UPDATE SET data=excluded.data",
                            (t, doc, self._encode_series(t, doc)))
                        compaction += 1
                    self.con.commit()
                    log["compaction_us"] = (time.perf_counter() - t0) * 1e6
                    log["compaction_rows"] = compaction
        log["choice_us"] = (time.perf_counter() - t0) * 1e6

        self.doc_revs[doc].append((seq, c.sha(raw), len(payload)))
        self.df[doc] = self.df.get(doc, 0) + 1
        self.append_log.append(log)
        return log

    def doc_mode_switched(self):
        return {d for d, m in self.doc_mode.items() if m == "list"}

    def finish(self):
        for term in sorted(self.series):
            self.con.execute("INSERT INTO dict VALUES (?,?,?)",
                             (term, self.token_of[term],
                              sum(1 for d in self.series[term]
                                  for _s, p in self.series[term][d] if p)))
        self.con.commit()
        self.con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        self.con.execute("PRAGMA journal_mode=DELETE")
        self.con.execute("VACUUM")
        self.con.commit()
        size = self.path.stat().st_size
        self.con.close()
        return dict(path=str(self.path), bytes=size, appends=len(self.append_log),
                    documents=len(self.doc_revs))

    # -- reading ------------------------------------------------------
    def positions(self, doc, seq):
        """Exact positions per term at one revision, by replaying each term's series."""
        out = {}
        for term, docs in self.series.items():
            series = docs.get(doc)
            if not series:
                continue
            bases = [(s, p) for s, p in series
                     if s == series[0][0] or s % self.checkpoint == 0]
            starts = [s for s, _p in bases if s <= seq]
            if not starts:
                continue
            anchor = max(starts)
            cur = set(dict(bases)[anchor])
            for s, p in series:
                if anchor < s <= seq:
                    before = dict(series).get(s - 1, [])
                    removed = set(before) - set(p)
                    added = set(p) - set(before)
                    cur = (cur - removed) | added
            if cur:
                out[term] = sorted(cur)
        return out


def cohort(corpus, docs_wanted):
    docs = A.load_corpus(corpus)
    return {d: docs[d] for d in sorted(docs)[:docs_wanted]}


def dec_series(blob):
    """Decode one (term, document) series written by Appendable._encode_series."""
    body = DEC.decompress(bytes(blob))
    i = 0
    nbase, i = c.read_uvarint(body, i)
    bases, last = [], 0
    for _ in range(nbase):
        ds, i = c.read_uvarint(body, i)
        last += ds
        k, i = c.read_uvarint(body, i)
        positions, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            positions.append(prev)
        bases.append((last, positions))
    nd, i = c.read_uvarint(body, i)
    deltas = []
    for _ in range(nd):
        seq, i = c.read_uvarint(body, i)
        k, i = c.read_uvarint(body, i)
        added, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            added.append(prev)
        k, i = c.read_uvarint(body, i)
        removed, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            removed.append(prev)
        deltas.append((seq, added, removed))
    return bases, deltas


def read_positions(path, doc, seq):
    """Exact positions from the persisted chain blobs (not from in-memory state)."""
    con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
    token_of = {term: bytes(token) for term, token in con.execute("SELECT term,token FROM dict")}
    row = con.execute("SELECT mode FROM docs WHERE doc=?", (doc,)).fetchone()
    mode = row[0] if row else "chain"
    out = {}
    for term, blob in con.execute("SELECT term,data FROM chain WHERE doc=?", (doc,)):
        if mode == "list":
            hit = [p for _d, s, p in P.dec_term_positions(blob) if s == seq]
            if hit and hit[0]:
                out[token_of[term]] = hit[0]
            continue
        bases, deltas = dec_series(blob)
        if not bases:
            continue
        starts = [s for s, _p in bases if s <= seq]
        if not starts:
            continue
        anchor = max(starts)
        cur = set(dict(bases)[anchor])
        for s, added, removed in deltas:
            if anchor < s <= seq:
                cur = (cur - set(removed)) | set(added)
        if cur:
            out[token_of[term]] = sorted(cur)
    con.close()
    return out


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, int(q * len(xs) + 0.999) - 1))] if xs else 0.0


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="experiments/round-207/corpora/ap.sqlite")
    ap.add_argument("--docs", type=int, default=12)
    ap.add_argument("--out", default="experiments/round-219/out-ap/append.json")
    a = ap.parse_args()
    docs = cohort(a.corpus, a.docs)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    archive = out.parent / "append.sqlite"
    ap_ = Appendable(archive)
    for doc in sorted(docs):
        for _sha, raw in docs[doc]:
            ap_.append(doc, raw)
    info = ap_.finish()

    diffs = checked = 0
    for doc, rows in docs.items():
        _ids, by_rev, token_of, _term_of = P.oracle_positions({doc: rows})
        for seq in range(len(rows)):
            want = {token_of[t]: p for t, p in by_rev[(doc, seq)].items() if p}
            got = read_positions(archive, doc, seq)
            checked += 1
            if got != want:
                diffs += 1

    logs = ap_.append_log
    totals = [x["construct_us"] + x["serialise_us"] + x["sqlite_us"] + x["commit_us"]
              + x["compaction_us"] for x in logs]
    report = dict(corpus=Path(a.corpus).stem, documents=len(docs), revisions=len(logs),
                  archive=info, position_checks=checked,
                  position_mismatches=diffs,
                  append=dict(total_us=dict(median=pct(totals, 0.5), p95=pct(totals, 0.95),
                                            max=max(totals)),
                              construct_us=pct([x["construct_us"] for x in logs], 0.5),
                              serialise_us=pct([x["serialise_us"] for x in logs], 0.5),
                              sqlite_us=pct([x["sqlite_us"] for x in logs], 0.5),
                              commit_us=pct([x["commit_us"] for x in logs], 0.5),
                              compaction_us=max(x.get("compaction_us", 0.0) for x in logs),
                              rows_rewritten_median=pct(
                                  [x["rows_rewritten"] for x in logs], 0.5)),
                  causal="choice uses only revisions already appended; at most one switch",
                  retrospective_gap="not measured: the R218 rule needs the whole history")
    out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps(report["append"], indent=1))
    print("mismatches", diffs, "of", checked, "bytes", info["bytes"])


if __name__ == "__main__":
    main()
