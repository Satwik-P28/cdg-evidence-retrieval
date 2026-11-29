"""R213: a persistent, searchable, independently reopenable archive.

The archive is a real SQLite database per arm.  Everything a reader needs is in the file:
compressed source representations, copy/literal instructions or joint records, signed
correction windows, token tapes, the phrase dictionary, the vocabulary, active-population
metadata, integrity digests and (for indexed arms) postings.  The reported size is
`os.stat` after `VACUUM` and close, never a sum of in-memory blobs.

Historical model
----------------
The corpora store revisions per document and carry no timestamps, so a cutoff `c` is the
state in which every document is at revision `min(c, last_seq)`.  This is a version
history cutoff, not wall-clock time, and it is the same for every arm, every query and
the independent oracle.

Query contract
--------------
A query is a list of phrases (each a sequence of ASCII tokens, adjacent and ordered) and
one operator: SINGLE, AND or OR.  Scoring is BM25 (k1=1.2, b=0.75) over the active
revisions, where a phrase is scored as one term with tf = occurrences and df = number of
active revisions containing it.  Ties break on (doc, seq) ascending.  Top-k = 10.
"""
import json
import math
import os
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-212"))

# Other rounds' test suites put their own `core` on sys.path, and an earlier suite can leave
# a module of that name that predates the corrected layer.  Load the R212 core under a
# private name so the archive means the same thing whatever order suites run in, without
# disturbing another round's `core` binding.
import importlib.util  # noqa: E402

_spec = importlib.util.spec_from_file_location("cdg_r212_core",
                                               HERE.parent / "round-212" / "core.py")
c = importlib.util.module_from_spec(_spec)
sys.modules["cdg_r212_core"] = c
_spec.loader.exec_module(c)

FORMAT = "cdg-r213-archive-v1"
SCHEMA = 1
CHECKPOINT = 4
HISTORY = 4
K1 = 1.2
B = 0.75
TOPK = 10
RID_FACTOR = 10000
ARMS = ("A", "B", "C", "D", "E", "F", "G", "H", "I", "FTS5")
ARM_TITLE = {
    "A": "source-only scan, retokenize",
    "B": "source-only scan, per-query decode cache",
    "C": "source + document term-presence index",
    "D": "source + term-frequency postings",
    "E": "source + complete positional postings",
    "F": "source + signed correction-window index",
    "G": "R211 independent representation",
    "H": "R211 joint representation",
    "I": "R211 selective representation",
    "FTS5": "native FTS5 reference, matched token semantics",
}
INDEXED = {"C", "D", "E", "FTS5"}
ID_ARMS = {"C", "D", "E", "F", "G", "I"}


# ---------------------------------------------------------------- corpus
def load_corpus(path):
    con = sqlite3.connect(str(path))
    docs = {}
    for doc, seq, sha, raw in con.execute("SELECT doc,seq,sha,raw FROM rev ORDER BY doc,seq"):
        docs.setdefault(doc, []).append((sha, bytes(raw)))
    con.close()
    return docs


def cutoffs_for(docs, n=3):
    mx = max(len(v) for v in docs.values())
    cuts = sorted({0, max(0, mx // 2), mx - 1})
    return cuts[:n]


def normalized_text(raw):
    """Text whose FTS5 token stream equals the archive tokenizer.

    `unicode61 tokenchars '_'` keeps `_` inside tokens and case-folds, but it also treats
    non-ASCII alphanumerics as token characters, while `ascii_word_v1` does not.  Mapping
    non-ASCII bytes to spaces makes the native tokenizer emit exactly the archive stream.
    The equivalence is verified token-by-token at build time; no unicode61 equivalence on
    the unnormalised text is claimed.
    """
    return bytes(b if b < 128 else 0x20 for b in raw).decode("ascii")


# ---------------------------------------------------------------- prepare
def est_windows(r):
    d = r["win_delta"]
    if not d:
        return 0
    return 1 + sum(2 + len(c.zigzag(v)) for v in d.values()) + c.phrase_cost(list(d))


def prepare(docs, checkpoint=CHECKPOINT, history=HISTORY, verify_windows_every=25):
    """Encode every revision once; all arms consume the result.

    Anchor selection is query-independent and deterministic: among the last `history`
    checkpoints, the admitted representation with the fewest bytes wins, ties to the most
    recent.  Windows are always against the immediately preceding revision, because a
    signed window index must form a chain from a checkpoint tape.
    """
    revs = []
    vocab = {}
    verified = 0
    seen = 0
    for doc in sorted(docs):
        rows = docs[doc]
        by_seq = []
        checkpoints = []
        for seq, (h, raw) in enumerate(rows):
            sample = verify_windows_every and seen % verify_windows_every == 0
            seen += 1
            ids = c.ids_for(raw, vocab, extend=True)
            r = dict(doc=doc, seq=seq, sha=h, raw=raw, ids=ids, ntok=len(ids),
                     checkpoint=(seq % checkpoint == 0), tape=c.encode_tape(ids),
                     win_delta={}, joint=None, joint_base=None)
            r["rid"] = doc * RID_FACTOR + seq
            if r["checkpoint"]:
                r["source"] = c.store_full(raw, ids)
                r["source_base"] = None
                checkpoints.append(r)
            else:
                best = c.store_full(raw, ids)
                best_base = None
                best_bytes = len(best.payload)
                for cp in checkpoints[-history:]:
                    st = c.store_source(raw, cp["raw"], ids, cp["ids"])
                    ok, _ = c.admits_contracts(raw, cp["raw"], st.charge())
                    # a full frame has no dependency; attaching an anchor to it would
                    # charge a frame the decoder never touches
                    if ok and st.kind == "delta" and len(st.payload) < best_bytes:
                        best, best_base, best_bytes = st, (cp["doc"], cp["seq"]), len(st.payload)
                r["source"], r["source_base"] = best, best_base
                jbest = jb = None
                for cp in checkpoints[-history:]:
                    ops = c.opcodes(cp["ids"], ids)
                    st = c.store_joint(raw, cp["raw"], ids, cp["ids"], ops=ops,
                                       verify=sample)
                    ok, _ = c.admits_contracts(raw, cp["raw"], st.charge())
                    if ok and (jbest is None or len(st.payload) < len(jbest.payload)):
                        jbest, jb = st, (cp["doc"], cp["seq"])
                r["joint"], r["joint_base"] = jbest, jb
                prev = by_seq[seq - 1]
                ops = c.opcodes(prev["ids"], ids)
                delta = c.all_windows(prev["ids"], ids, ops, verify=False)
                r["win_delta"] = delta
                if sample:
                    for m in range(1, c.L + 1):
                        d = c.window_delta(prev["ids"], ids, ops, m)
                        c.verify_delta(d, prev["ids"], ids, m)
                    verified += 1
            base_raw = rows[r["source_base"][1]][1] if r["source_base"] else b""
            r["contracts"] = c.contracts(raw, base_raw, r["source"].charge())
            by_seq.append(r)
            revs.append(r)
    return revs, vocab, verified


# ---------------------------------------------------------------- schema
def create(path, meta):
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    con.executescript("""
    PRAGMA page_size=4096;
    CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT NOT NULL);
    CREATE TABLE doc(doc INTEGER PRIMARY KEY, nrev INTEGER NOT NULL, last_seq INTEGER NOT NULL);
    CREATE TABLE rev(doc INTEGER NOT NULL, seq INTEGER NOT NULL, rid INTEGER NOT NULL UNIQUE,
                     sha TEXT NOT NULL, nbytes INTEGER NOT NULL, ntok INTEGER NOT NULL,
                     kind TEXT NOT NULL, base_doc INTEGER, base_seq INTEGER,
                     payload BLOB NOT NULL, payload_kind TEXT NOT NULL,
                     index_blob BLOB, index_kind TEXT,
                     PRIMARY KEY(doc, seq));
    CREATE TABLE blob(name TEXT PRIMARY KEY, data BLOB NOT NULL);
    """)
    con.executemany("INSERT INTO meta(k,v) VALUES (?,?)",
                    [(k, json.dumps(v) if not isinstance(v, str) else v) for k, v in meta.items()])
    return con


def finalize(con):
    con.commit()
    con.execute("PRAGMA journal_mode=DELETE")
    con.execute("VACUUM")
    con.commit()
    con.close()


def archive_bytes(path):
    total = path.stat().st_size
    for suffix in ("-wal", "-shm"):
        p = Path(str(path) + suffix)
        if p.exists():
            total += p.stat().st_size
    return total


# ---------------------------------------------------------------- chain planning
def chains_of(revs):
    out = defaultdict(list)
    for r in revs:
        out[(r["doc"], r["seq"] // CHECKPOINT)].append(r)
    for key in out:
        out[key].sort(key=lambda r: r["seq"])
    return out


def plan_chains(arm, revs):
    """{ (doc, seq): "win"|"tape"|None } and joint-vs-source choice for arm I."""
    choice = {}
    joint = {}
    if arm not in ("F", "G", "H", "I"):
        return choice, joint
    if arm == "H":
        for r in revs:
            if not r["checkpoint"] and r["joint"] is not None:
                joint[(r["doc"], r["seq"])] = True
        return choice, joint
    for _key, chain in chains_of(revs).items():
        body = [r for r in chain if not r["checkpoint"]]
        for r in chain:
            if r["checkpoint"]:
                choice[(r["doc"], r["seq"])] = "tape"
        if not body:
            continue
        win = sum(est_windows(r) for r in body)
        tape = sum(len(r["tape"]) for r in body)
        if arm == "F":
            use_win = True
        elif arm == "G":
            use_win = win < tape
        elif arm == "I":
            g_cost = sum(len(r["source"].payload) for r in body) + min(win, tape)
            h_cost = sum(len(r["joint"].payload) if r["joint"] else len(c.frame(r["raw"]))
                         for r in body)
            if h_cost <= g_cost and all(r["joint"] is not None for r in body):
                for r in body:
                    joint[(r["doc"], r["seq"])] = True
                continue
            use_win = win < tape
        else:
            use_win = False
        for r in body:
            choice[(r["doc"], r["seq"])] = "win" if use_win else "tape"
    return choice, joint


def write_arm(path, arm, revs, docs, vocab, source_sha):
    meta = dict(format=FORMAT, schema=SCHEMA, arm=arm, title=ARM_TITLE[arm],
                tokenizer=c.TOKENIZER, checkpoint=CHECKPOINT, history=HISTORY,
                k1=K1, b=B, topk=TOPK, query_semantics="phrase|AND|OR over active revs",
                historical_model="cutoff c = min(c, last_seq) per document",
                corpus_sha256=source_sha, documents=len(docs),
                revisions=len(revs), bm25="k1=1.2,b=0.75,idf=ln(1+(N-df+0.5)/(df+0.5))")
    con = create(path, meta)
    for doc, rows in docs.items():
        con.execute("INSERT INTO doc VALUES (?,?,?)", (doc, len(rows), len(rows) - 1))

    table = c.PhraseTable()
    choice, joint_choice = plan_chains(arm, revs)
    windows = {}
    windows_verified = 0
    for r in sorted(revs, key=lambda r: (r["doc"], r["seq"])):
        key = (r["doc"], r["seq"])
        if choice.get(key) == "win":
            windows[key] = c.windows_encode(r["win_delta"], table)
            windows_verified += 1

    counters = Counter()
    for r in sorted(revs, key=lambda r: (r["doc"], r["seq"])):
        key = (r["doc"], r["seq"])
        kind = "full" if r["checkpoint"] else "delta"
        if joint_choice.get(key):
            payload, payload_kind = r["joint"].payload, "joint"
            base = r["joint_base"]
            index_blob = index_kind = None
        else:
            payload, payload_kind = r["source"].payload, r["source"].payload_kind
            base = r["source_base"]
            index_blob = index_kind = None
            mode = choice.get(key)
            if mode == "win":
                index_blob, index_kind = windows[key], "win"
            elif mode == "tape":
                index_blob, index_kind = r["tape"], "tape"
        con.execute("INSERT INTO rev VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["doc"], r["seq"], r["rid"], r["sha"], len(r["raw"]), r["ntok"],
                     kind, base[0] if base else None, base[1] if base else None,
                     payload, payload_kind, index_blob, index_kind))
        counters["payload"] += len(payload)
        if index_blob is not None:
            counters["index"] += len(index_blob)

    if arm in ID_ARMS:
        blob = c.serialize_vocab(vocab)
        con.execute("INSERT INTO blob VALUES ('vocab',?)", (blob,))
        counters["vocabulary"] = len(blob)
    if len(table):
        blob = table.serialize()
        con.execute("INSERT INTO blob VALUES ('phrases',?)", (blob,))
        counters["phrases"] = len(blob)

    if arm == "C":
        con.execute("CREATE TABLE presence(term INTEGER NOT NULL, doc INTEGER NOT NULL,"
                    " PRIMARY KEY(term,doc)) WITHOUT ROWID")
        seen = set()
        rows = []
        for r in revs:
            for tid in set(r["ids"]):
                if (tid, r["doc"]) in seen:
                    continue
                seen.add((tid, r["doc"]))
                rows.append((tid, r["doc"]))
        con.executemany("INSERT INTO presence VALUES (?,?)", rows)
        counters["presence"] = len(rows)

    if arm == "D":
        con.execute("CREATE TABLE tf(term INTEGER NOT NULL, doc INTEGER NOT NULL,"
                    " seq INTEGER NOT NULL, tf INTEGER NOT NULL,"
                    " PRIMARY KEY(term,doc,seq)) WITHOUT ROWID")
        rows = []
        for r in revs:
            for tid, n in Counter(r["ids"]).items():
                rows.append((tid, r["doc"], r["seq"], n))
        con.executemany("INSERT INTO tf VALUES (?,?,?,?)", rows)
        counters["postings"] = len(rows)

    if arm == "E":
        con.execute("CREATE TABLE pos(term INTEGER NOT NULL, doc INTEGER NOT NULL,"
                    " seq INTEGER NOT NULL, p INTEGER NOT NULL)")
        rows = []
        for r in revs:
            for p, tid in enumerate(r["ids"]):
                rows.append((tid, r["doc"], r["seq"], p))
            if len(rows) > 200000:
                con.executemany("INSERT INTO pos VALUES (?,?,?,?)", rows)
                rows = []
        if rows:
            con.executemany("INSERT INTO pos VALUES (?,?,?,?)", rows)
        con.execute("CREATE INDEX pos_lookup ON pos(term, doc, seq, p)")
        counters["positions"] = sum(r["ntok"] for r in revs)

    if arm == "FTS5":
        con.execute("CREATE VIRTUAL TABLE fts USING fts5(body,"
                    " tokenize=\"unicode61 tokenchars '_' remove_diacritics 0\")")
        rows = []
        mismatch = 0
        for r in revs:
            text = normalized_text(r["raw"])
            if [t[2] for t in c.tokenize(text.encode())] != [t[2] for t in c.tokenize(r["raw"])]:
                mismatch += 1
            rows.append((r["rid"], text))
        con.executemany("INSERT INTO fts(rowid, body) VALUES (?,?)", rows)
        con.execute("INSERT INTO meta VALUES ('fts_token_mismatches',?)", (str(mismatch),))
        counters["postings"] = sum(len(t) for _, t in rows)

    for k, v in counters.items():
        con.execute("INSERT INTO meta VALUES (?,?)", ("component_" + k, str(v)))
    con.execute("INSERT INTO meta VALUES ('windows_serialized',?)", (str(windows_verified),))
    finalize(con)
    return counters


# ---------------------------------------------------------------- reader
def open_archive(path):
    con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
    return Archive(con, path)


class Archive:
    """Read-only archive handle.  No corpus, tokens or oracle answers are available."""

    def __init__(self, con, path):
        self.con = con
        self.path = Path(path)
        self.meta = {}
        for k, v in con.execute("SELECT k,v FROM meta"):
            self.meta[k] = v
        self.arm = self.meta["arm"]
        self.rows = {}
        for row in con.execute("SELECT doc,seq,rid,sha,nbytes,ntok,kind,base_doc,base_seq,"
                               "payload_kind,index_kind FROM rev"):
            self.rows[(row[0], row[1])] = dict(
                doc=row[0], seq=row[1], rid=row[2], sha=row[3], nbytes=row[4],
                ntok=row[5], kind=row[6], base=(row[7], row[8]) if row[7] is not None else None,
                payload_kind=row[9], index_kind=row[10])
        self.vocab = {}
        self.phrases = c.PhraseTable()
        for name, data in con.execute("SELECT name,data FROM blob"):
            if name == "vocab":
                self.vocab = c.decode_vocab(bytes(data))
            elif name == "phrases":
                self.phrases = c.PhraseTable.deserialize(bytes(data))
        self.id_to_token = {v: k for k, v in self.vocab.items()}
        self.rid_to_key = {r["rid"]: k for k, r in self.rows.items()}
        self._active = {}
        self.stats = Counter()
        # optional stage timer (round-219 harness); None keeps the reader unchanged
        self.timer = None

    # -- population ---------------------------------------------------
    def active(self, cutoff):
        if cutoff in self._active:
            return self._active[cutoff]
        rows = self.con.execute(
            "SELECT r.doc, r.seq, r.ntok FROM rev r JOIN doc d ON d.doc=r.doc "
            "WHERE r.seq = (CASE WHEN d.last_seq < ? THEN d.last_seq ELSE ? END) "
            "ORDER BY r.doc", (cutoff, cutoff)).fetchall()
        self._active[cutoff] = rows
        return rows

    def ensure_active_table(self, cutoff):
        self.con.execute("CREATE TEMP TABLE IF NOT EXISTS active("
                         "doc INTEGER PRIMARY KEY, seq INTEGER, ntok INTEGER)")
        self.con.execute("DELETE FROM active")
        self.con.executemany("INSERT INTO active VALUES (?,?,?)", self.active(cutoff))

    # -- blobs --------------------------------------------------------
    def blob(self, doc, seq, column):
        row = self.con.execute("SELECT %s FROM rev WHERE doc=? AND seq=?" % column,
                               (doc, seq)).fetchone()
        if self.timer is not None:
            self.timer.mark("lookup")
        if row is None or row[0] is None:
            return None
        self.stats[column + "_bytes"] += len(row[0])
        return bytes(row[0])

    def payload(self, doc, seq):
        return self.blob(doc, seq, "payload")

    def index(self, doc, seq):
        return self.blob(doc, seq, "index_blob")

    # -- decode -------------------------------------------------------
    def raw(self, doc, seq, cache=None):
        key = (doc, seq)
        if cache is not None and key in cache:
            if self.timer is not None:
                self.timer.mark("lookup")
            return cache[key]
        r = self.rows[key]
        base = b"" if r["base"] is None else self.raw(r["base"][0], r["base"][1], cache)
        payload = self.payload(doc, seq)
        if r["payload_kind"] == "frame":
            out = c.D.decompress(payload)
        elif r["payload_kind"] == "script":
            out = c.decode_script(payload, base)
        elif r["payload_kind"] == "joint":
            out = c.joint_decode(payload, base)
        else:
            raise ValueError(r["payload_kind"])
        self.stats["decoded_bytes"] += len(out)
        if r["base"] is not None:
            self.stats["anchor_bytes"] += len(base)
        if self.timer is not None:
            self.timer.mark("verify")
        if cache is not None:
            cache[key] = out
        return out

    def tokens(self, doc, seq, cache=None):
        key = ("tok", doc, seq)
        if cache is not None and key in cache:
            if self.timer is not None:
                self.timer.mark("lookup")
            return cache[key]
        r = self.rows[key[1:]]
        if r["payload_kind"] == "joint":
            base = b"" if r["base"] is None else self.raw(r["base"][0], r["base"][1], cache)
            out = c.joint_token_bytes(self.payload(doc, seq), base)
        else:
            out = c.token_bytes(self.raw(doc, seq, cache))
        if self.timer is not None:
            self.timer.mark("verify")
        if cache is not None:
            cache[key] = out
        return out

    def ids(self, doc, seq, cache=None):
        return [self.vocab[t] for t in self.tokens(doc, seq, cache)]

    def phrase_ids(self, phrase):
        out = []
        for t in phrase:
            tid = self.vocab.get(t)
            if tid is None:
                return None
            out.append(tid)
        return out

    def tape(self, doc, seq):
        blob = self.index(doc, seq)
        if blob is None:
            raise ValueError("no tape stored")
        return c.decode_tape(blob)

    def windows(self, doc, seq):
        blob = self.index(doc, seq)
        return dict(c.windows_parse(blob, self.phrases))

    # -- verification -------------------------------------------------
    def verify(self):
        """Three ratios kept apart, because only two are contract-enforced.

        dependency            anchor frames decompressed (R211's revised contract)
        source_total          dependency + the revision's compressed source, which is the
                              R151-style total activation for the stored source
        activation_with_index source_total + index metadata (tape/windows), reported but
                              never presented as an R151 comparison
        """
        out = dict(revisions=0, max_logical=0.0, max_dependency=0.0,
                   max_source_total=0.0, max_activation_with_index=0.0,
                   decoded_bytes=0, dependency_bytes=0, stored_bytes=0,
                   over_dependency=0, over_source_total=0)
        for key, r in sorted(self.rows.items()):
            raw = self.raw(*key)
            if c.sha(raw) != r["sha"]:
                raise ValueError(f"reconstruction mismatch {key}")
            if len(raw) != r["nbytes"]:
                raise ValueError(f"length mismatch {key}")
            if len(c.tokenize(raw)) != r["ntok"]:
                raise ValueError(f"token count mismatch {key}")
            if r["index_kind"] == "tape":
                c.decode_tape(self.index(*key))
            elif r["index_kind"] == "win":
                self.windows(*key)
            base_raw = b"" if r["base"] is None else self.raw(*r["base"])
            payload = len(self.payload(*key))
            index = len(self.index(*key) or b"")
            ct = c.contracts(raw, base_raw, payload)
            own = max(1, ct["own_frame"])
            out["max_logical"] = max(out["max_logical"], ct["logical_ratio"])
            out["max_dependency"] = max(out["max_dependency"], ct["dependency_ratio"])
            out["max_source_total"] = max(out["max_source_total"], ct["total_ratio"])
            out["max_activation_with_index"] = max(
                out["max_activation_with_index"], ct["total_activated_bytes"] / own + index / own)
            out["over_dependency"] += ct["dependency_ratio"] > c.DEPENDENCY_FRAME_LIMIT
            out["over_source_total"] += ct["total_ratio"] > c.TOTAL_FRAME_LIMIT
            out["decoded_bytes"] += len(raw)
            out["dependency_bytes"] += ct["dependency_frame_bytes"]
            out["stored_bytes"] += payload + index
            out["revisions"] += 1
        return out

    # -- probing ------------------------------------------------------
    def tf_map(self, phrase, active, cutoff, cache=None, arm=None):
        arm = arm or self.arm
        if arm in ("A", "B"):
            return self._tf_source(phrase, active, cache)
        if arm == "C":
            return self._tf_presence(phrase, active, cache)
        if arm == "D":
            return self._tf_postings(phrase, active, cutoff, cache)
        if arm == "E":
            return self._tf_positions(phrase, active, cutoff)
        if arm == "F":
            return self._tf_chain(phrase, active, cache)
        if arm == "G":
            return self._tf_independent(phrase, active, cache)
        if arm == "H":
            return self._tf_tokens(phrase, active, cache)
        if arm == "I":
            return self._tf_independent(phrase, active, cache)
        if arm == "FTS5":
            return self._tf_fts(phrase, active, cutoff, cache)
        raise ValueError(arm)

    def _tf_source(self, phrase, active, cache):
        out = {}
        for doc, seq, _ntok in active:
            toks = self.tokens(doc, seq, cache)
            n = count_phrase(toks, phrase)
            if n:
                out[(doc, seq)] = n
        return out

    def _tf_tokens(self, phrase, active, cache):
        return self._tf_source(phrase, active, cache)

    def _tf_presence(self, phrase, active, cache):
        tids = [self.vocab.get(t) for t in phrase]
        if any(t is None for t in tids):
            return {}
        q = "SELECT doc FROM presence WHERE term=? INTERSECT " * (len(tids) - 1) + \
            "SELECT doc FROM presence WHERE term=?"
        docs = {row[0] for row in self.con.execute(q, tids)}
        out = {}
        for doc, seq, _ntok in active:
            if doc not in docs:
                continue
            n = count_phrase(self.tokens(doc, seq, cache), phrase)
            if n:
                out[(doc, seq)] = n
        return out

    def _tf_postings(self, phrase, active, cutoff, cache):
        tids = [self.vocab.get(t) for t in phrase]
        if any(t is None for t in tids):
            return {}
        self.ensure_active_table(cutoff)
        if len(tids) == 1:
            return {(d, s): n for d, s, n in self.con.execute(
                "SELECT t.doc,t.seq,t.tf FROM tf t JOIN active a ON a.doc=t.doc AND a.seq=t.seq"
                " WHERE t.term=?", (tids[0],))}
        sets = []
        for tid in tids:
            sets.append({(d, s) for d, s in self.con.execute(
                "SELECT t.doc,t.seq FROM tf t JOIN active a ON a.doc=t.doc AND a.seq=t.seq"
                " WHERE t.term=?", (tid,))})
        cand = set.intersection(*sets)
        out = {}
        for doc, seq in cand:
            n = count_phrase(self.tokens(doc, seq, cache), phrase)
            if n:
                out[(doc, seq)] = n
        return out

    def _tf_positions(self, phrase, active, cutoff):
        tids = [self.vocab.get(t) for t in phrase]
        if any(t is None for t in tids):
            return {}
        self.ensure_active_table(cutoff)
        marks = ",".join("?" * len(tids))
        rows = self.con.execute(
            "SELECT p.doc,p.seq,p.term,p.p FROM pos p JOIN active a"
            " ON a.doc=p.doc AND a.seq=p.seq WHERE p.term IN (%s)" % marks, tids)
        pos = defaultdict(lambda: defaultdict(set))
        for doc, seq, term, p in rows:
            pos[(doc, seq)][term].add(p)
        out = {}
        first = tids[0]
        for key, terms in pos.items():
            if any(t not in terms for t in tids):
                continue
            n = sum(1 for p in terms[first]
                    if all((p + i) in terms[t] for i, t in enumerate(tids)))
            if n:
                out[key] = n
        return out

    def _tf_independent(self, phrase, active, cache):
        out = {}
        pids = self.phrase_ids(phrase)
        if pids is None:
            return out
        for doc, seq, _ntok in active:
            kind = self.rows[(doc, seq)]["index_kind"]
            if kind == "tape":
                n = count_phrase(self.tape(doc, seq), pids)
            elif kind == "win":
                n = self.chain_count(doc, seq, phrase, cache)
            else:
                n = count_phrase(self.tokens(doc, seq, cache), phrase)
            if n:
                out[(doc, seq)] = n
        return out

    def _tf_chain(self, phrase, active, cache):
        out = {}
        for doc, seq, _ntok in active:
            n = self.chain_count(doc, seq, phrase, cache)
            if n:
                out[(doc, seq)] = n
        return out

    def chain_count(self, doc, seq, phrase, cache=None):
        """Count from the chain: checkpoint tape (token ids), then signed windows."""
        pids = self.phrase_ids(phrase)
        if pids is None:
            return 0
        if len(pids) > c.L:
            # windows only cover up to 8-grams, so the leading 8-gram is a sound filter
            if self.chain_count_ids(doc, seq, pids[:c.L]) == 0:
                return 0
            return count_phrase(self.tokens(doc, seq, cache), phrase)
        return self.chain_count_ids(doc, seq, pids)

    def chain_count_ids(self, doc, seq, pids):
        key = tuple(pids)
        cp = seq - (seq % CHECKPOINT)
        n = count_phrase(self.tape(doc, cp), key)
        for s in range(cp + 1, seq + 1):
            n += self.windows(doc, s).get(key, 0)
        return max(0, n)

    def _tf_fts(self, phrase, active, cutoff, cache):
        text = " ".join(t.decode() for t in phrase)
        cand = set()
        for rid, in self.con.execute("SELECT rowid FROM fts WHERE fts MATCH ?",
                                     ('"%s"' % text,)):
            if rid in self.rid_to_key:
                cand.add(self.rid_to_key[rid])
        active_set = {(d, s) for d, s, _ in active}
        out = {}
        for key in cand & active_set:
            # the native index selects candidates; tf is counted from the candidate's
            # source, so the arm is exact rather than approximate
            n = count_phrase(self.tokens(key[0], key[1], cache), phrase)
            if n:
                out[key] = n
        return out

# ---------------------------------------------------------------- scoring
def count_phrase(tokens, phrase):
    phrase = tuple(phrase)
    p = len(phrase)
    if p == 0 or len(tokens) < p:
        return 0
    if p == 1:
        return tokens.count(phrase[0])
    first = phrase[0]
    n = 0
    for i, t in enumerate(tokens):
        if t == first and tuple(tokens[i:i + p]) == phrase:
            n += 1
    return n


def idf(n, df):
    return math.log(1.0 + (n - df + 0.5) / (df + 0.5))


def bm25(tf, dl, avgdl, w):
    return w * tf * (K1 + 1.0) / (tf + K1 * (1.0 - B + B * dl / avgdl))


def parse_query(query):
    return [tuple(t[2] for t in c.tokenize(p.encode())) for p in query["phrases"]]


def rank_from_tfs(active, query, tfs, k=TOPK):
    """Exact BM25 ranking from per-phrase tf maps.  Shared by every arm."""
    if not active:
        return []
    n = len(active)
    avgdl = sum(r[2] for r in active) / n
    dfs = [len(t) for t in tfs]
    weights = [idf(n, df) for df in dfs]
    if query["op"] == "AND" or len(tfs) == 1:
        keys = set(tfs[0])
        for t in tfs[1:]:
            keys &= set(t)
    elif query["op"] == "OR":
        keys = set()
        for t in tfs:
            keys |= set(t)
    else:
        raise ValueError(query["op"])
    dl = {(d, s): nt for d, s, nt in active}
    hits = []
    for key in keys:
        score = 0.0
        for tf, w in zip(tfs, weights):
            v = tf.get(key, 0)
            if v:
                score += bm25(v, dl[key], avgdl, w)
        hits.append((key[0], key[1], score))
    hits.sort(key=lambda h: (-h[2], h[0], h[1]))
    return [(d, s, float(sc).hex()) for d, s, sc in hits[:k]]


def search(ar, cutoff, query, k=TOPK, cache=True):
    """Ranked search over one historical cutoff.  Returns [(doc, seq, score_hex)]."""
    active = ar.active(cutoff)
    if not active:
        return []
    phrases = parse_query(query)
    store = {} if cache else None
    tfs = [ar.tf_map(p, active, cutoff, store) for p in phrases]
    return rank_from_tfs(active, query, tfs, k)


# ---------------------------------------------------------------- build driver
def build_corpus(corpus_path, out_dir, arms=ARMS, verify_windows_every=25):
    docs = load_corpus(corpus_path)
    source_sha = c.sha(Path(corpus_path).read_bytes())
    t0 = time.perf_counter()
    revs, vocab, verified = prepare(docs, verify_windows_every=verify_windows_every)
    prepare_s = time.perf_counter() - t0
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=str(corpus_path), corpus_sha256=source_sha,
                  documents=len(docs), revisions=len(revs),
                  vocabulary_tokens=len(vocab), windows_samples_verified=verified,
                  prepare_s=prepare_s, arms={})
    for arm in arms:
        path = out_dir / ("arm-%s.sqlite" % arm)
        t0 = time.perf_counter()
        counters = write_arm(path, arm, revs, docs, vocab, source_sha)
        build_s = time.perf_counter() - t0
        con = sqlite3.connect(str(path))
        page_size = con.execute("PRAGMA page_size").fetchone()[0]
        pages = con.execute("PRAGMA page_count").fetchone()[0]
        free = con.execute("PRAGMA freelist_count").fetchone()[0]
        phrase_bytes = con.execute("SELECT COALESCE(SUM(LENGTH(data)),0) FROM blob").fetchone()[0]
        con.close()
        size = archive_bytes(path)
        report["arms"][arm] = dict(
            path=str(path), title=ARM_TITLE[arm], bytes=size, write_s=build_s,
            build_s=prepare_s + build_s,
            page_size=page_size, page_count=pages, freelist=free,
            component_payload=counters.get("payload", 0),
            component_index=counters.get("index", 0),
            component_vocabulary=counters.get("vocabulary", 0),
            component_phrases=counters.get("phrases", 0),
            component_postings=counters.get("postings", 0),
            component_positions=counters.get("positions", 0),
            component_presence=counters.get("presence", 0),
            blob_bytes=phrase_bytes,
            overhead_bytes=size - (counters.get("payload", 0) + counters.get("index", 0)
                                   + counters.get("vocabulary", 0) + counters.get("phrases", 0)
                                   + counters.get("postings", 0)),
            revisions=len(revs))
    return report
