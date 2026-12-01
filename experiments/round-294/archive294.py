"""R294: the campaign's archives and the strong native FTS5 baseline.

``ContainerArchive``
    exact temporal archive over containers A-F, one container per
    ``(term, document)``, candidates from the *historical* DF index (never a
    head-only statistic), and pluggable intersection strategy.  Every byte it
    keeps is charged, including the shared directory and the manifest.

``Fts5Native``
    three ways to ask SQLite the same question, so the comparison cannot hide a
    harness difference:

    ``aux``        native auxiliary functions (xInstCount / xInst /
                   xPhraseFirst+xPhraseNext) on a `detail=full` table;
    ``offset``     the R251 approach: read every instance offset from
                   ``fts5vocab(...,'instance')`` and count in Python;
    ``highlight``  the earlier control: count markup insertions in
                   ``highlight()`` output (contentful table only).

``brute_counts`` is an independent scanner over token lists, sharing no code with
any of the above.  It is the only definition of "correct" used here.
"""
from __future__ import annotations

import collections
import hashlib
import json
import sqlite3
import time
from pathlib import Path

import qcodec as Q

import containers as C
import native

CONTRACTS = ("all_history", "active_set")


def brute_counts(docs, q):
    """Independent destination scan over ``docs``: cid -> overlapping count."""
    q = list(q)
    k = len(q)
    out = {}
    for cid, toks in docs.items():
        if k == 1:
            n = sum(1 for t in toks if t == q[0])
        else:
            n = sum(1 for p in range(len(toks) - k + 1) if toks[p:p + k] == q)
        if n:
            out[cid] = n
    return out


class ContainerArchive:
    """Adaptive exact temporal containers with historical candidate generation."""

    def __init__(self, name="cont-adaptive", kind="adaptive", compiled_ops=None):
        self.name = name
        self.kind = kind
        self.ops = compiled_ops
        self.lexicon = {}
        self.blocks = {}
        self._dirs = {}
        self._cache = {}
        self._docs = {}
        self.bytes = collections.Counter()
        self.work = collections.Counter()
        self.build_seconds = 0.0
        self.container_picks = collections.Counter()
        self._manifest_bytes = b""
        self.vocab = None
        self._hist = {}

    # ---------------------------------------------------------------- build
    def build(self, corpus, g, vocab):
        t0 = time.perf_counter()
        self.vocab = vocab
        self._hist = vocab.hist_index()
        cids = corpus.cids(g)
        postings = collections.defaultdict(lambda: collections.defaultdict(list))
        for cid in cids:
            for p, t in enumerate(corpus.tokens_of(cid)):
                postings[t][cid].append(p)
        terms = sorted(postings)
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        allowed = (("singleton", "packed", "bitmap", "run", "gapvar", "eliasfano")
                   if self.kind == "adaptive" else (self.kind,))
        for term in terms:
            items = []
            for cid in sorted(postings[term]):
                ps = postings[term][cid]
                kind = (C.choose(ps, corpus.lengths[cid], allowed)
                        if self.kind == "adaptive" else self.kind)
                if kind is None:
                    kind = "gapvar"
                buf = C.ENCODERS[kind](ps, corpus.lengths[cid])
                items.append((cid, kind, buf))
                self.container_picks[kind] += 1
            payload, dirc = C.encode_block(items)
            tid = self.lexicon[term]
            self.blocks[tid] = (payload, dirc)
            self.bytes["posting_bytes"] += len(payload)
            self.bytes["directory"] += len(dirc)
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        self.bytes["hist_df"] = vocab.bytes["hist_df"]
        manifest = json.dumps(dict(arm=self.name, kernel="temporal-containers",
                                   kind=self.kind, terms=len(terms), revision=g,
                                   corpus=corpus.manifest.get("corpus"),
                                   content_sha=corpus.content_sha()[:16]),
                              sort_keys=True, separators=(",", ":"))
        self._manifest_bytes = manifest.encode()
        self.bytes["manifest"] = len(self._manifest_bytes)
        self.bytes["archive_total"] = sum(
            self.bytes[k] for k in ("posting_bytes", "directory", "lexicon",
                                    "hist_df", "manifest"))
        self.build_seconds = time.perf_counter() - t0
        return self

    # ---------------------------------------------------------------- read
    def _dir(self, tid):
        got = self._dirs.get(tid)
        if got is None:
            got = self._dirs[tid] = C.read_block(*self.blocks[tid])
        return got

    def _positions(self, tid, cid):
        key = (tid, cid)
        got = self._cache.get(key)
        if got is not None:
            return got
        raw = self._dir(tid).get(cid)
        if raw is None:
            return ()
        _kind, ps = C.decode(raw)
        self.work["decoded_bytes"] += len(raw)
        self.work["decoded_positions"] += len(ps)
        self._cache[key] = ps
        return ps

    def clear_cache(self):
        self._cache.clear()

    def run_phrase(self, q, active, strategy="adaptive"):
        work = collections.Counter()
        before = collections.Counter(self.work)
        q = tuple(q)
        if any(t not in self.lexicon for t in q):
            return {}, work
        tids = [self.lexicon[t] for t in q]
        cands = None
        for tid in tids:
            s = self._hist.get(tid)
            if not s:
                return {}, work
            cands = set(s) if cands is None else (cands & s)
            if not cands:
                break
        if active is not None:
            cands = (cands or set()) & active
        out = {}
        from positional import count_python
        for cid in sorted(cands or ()):
            lists = [self._positions(tid, cid) for tid in tids]
            if any(not l for l in lists):
                continue
            if self.ops is not None and strategy.startswith("c_"):
                n = self.ops.count([list(l) for l in lists], strategy[2:])
            else:
                n = count_python(lists, strategy[2:] if strategy.startswith("c_")
                                 else strategy)
            if n:
                out[cid] = n
            work["position_paths"] += 1
        for k, v in self.work.items():
            work[k] = v - before.get(k, 0)
        return out, work

    def serialise(self, path):
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        (path / "postings.bin").write_bytes(
            b"".join(self.blocks[t][0] for t in sorted(self.blocks)))
        (path / "directory.bin").write_bytes(
            b"".join(self.blocks[t][1] for t in sorted(self.blocks)))
        (path / "lexicon.txt").write_text("\n".join(sorted(self.lexicon)) + "\n")
        (path / "hist_df.bin").write_bytes(self.vocab.hist_df_blob())
        (path / "manifest.json").write_bytes(self._manifest_bytes)
        return sum(f.stat().st_size for f in path.iterdir() if f.is_file())

    def digest(self):
        h = hashlib.sha256()
        for tid in sorted(self.blocks):
            h.update(self.blocks[tid][0])
            h.update(self.blocks[tid][1])
        h.update(self._manifest_bytes)
        return h.hexdigest()


class Fts5Native:
    """Native FTS5 over the same content ids; three count paths."""

    def __init__(self, path, detail="full", content=True):
        self.path = Path(path)
        self.detail = detail
        self.content = content
        self.db = None
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.work = collections.Counter()
        self.lengths = {}
        self._aux_ok = False

    def build(self, corpus, g, so=None):
        rows = []
        for cid in corpus.cids(g):
            text = corpus.raw[cid].decode("utf8")
            toks = corpus.tokens_of(cid)
            self.lengths[cid] = len(toks)
            rows.append((cid, " ".join(toks)))
        return self._create(rows, so=so)

    def build_tokens(self, docs, so=None):
        """``docs``: list of (rowid, token list) for the edge-case suite."""
        rows = []
        for cid, toks in docs:
            self.lengths[cid] = len(toks)
            rows.append((cid, " ".join(toks)))
        return self._create(rows, so=so)

    def _create(self, rows, so=None):
        t0 = time.perf_counter()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.path.unlink()
        db = sqlite3.connect(str(self.path))
        db.execute("PRAGMA page_size=4096")
        coldef = "body" if self.content else "body, content=''"
        db.execute(f"CREATE VIRTUAL TABLE docs USING fts5({coldef}, "
                   f"detail={self.detail}, tokenize=\"unicode61 tokenchars '_'\")")
        db.executemany("INSERT INTO docs(rowid, body) VALUES(?,?)", rows)
        db.commit()
        if not self.content:
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS vocab "
                       "USING fts5vocab(docs,'instance')")
            db.commit()
        db.execute("VACUUM")
        db.commit()
        self.db = db
        if so is not None:
            try:
                native.load_fts5(db, so)
                # cdg_row_length needs no phrase instances, so it is a clean
                # registration probe on any table.
            except sqlite3.Error:
                self._aux_ok = False
            else:
                self._aux_ok = True
        page_size = db.execute("PRAGMA page_size").fetchone()[0]
        page_count = db.execute("PRAGMA page_count").fetchone()[0]
        free = db.execute("PRAGMA freelist_count").fetchone()[0]
        self.bytes["archive_total"] = self.path.stat().st_size
        self.bytes["pages"] = page_size * page_count
        self.bytes["freelist"] = page_size * free
        self.build_seconds = time.perf_counter() - t0
        return self

    # ---------------------------------------------------------------- queries
    @staticmethod
    def match_expr(q):
        return '"' + " ".join(q) + '"'

    def count_aux(self, q):
        """Native instance count per row, via xInstCount."""
        out = {}
        sql = ("SELECT rowid, cdg_xinstcount(docs) FROM docs "
               "WHERE docs MATCH ? ORDER BY rowid")
        for rowid, n in self.db.execute(sql, (self.match_expr(q),)):
            out[rowid] = n
            self.work["rows"] += 1
        return out

    def count_aux_variants(self, q):
        """Return counts from all three native enumerations for cross-checking."""
        expr = self.match_expr(q)
        sql = ("SELECT rowid, cdg_xinstcount(docs), cdg_xinst(docs), "
               "cdg_xphrasenext(docs) FROM docs WHERE docs MATCH ? ORDER BY rowid")
        a, b, c, offs = {}, {}, {}, {}
        for rowid, n1, n2, n3 in self.db.execute(sql, (expr,)):
            a[rowid], b[rowid], c[rowid] = n1, n2, n3
        osql = ("SELECT rowid, cdg_offsets(docs) FROM docs "
                "WHERE docs MATCH ? ORDER BY rowid")
        for rowid, blob in self.db.execute(osql, (expr,)):
            offs[rowid] = [int.from_bytes(blob[i:i + 4], "big")
                           for i in range(0, len(blob), 4)]
        return a, b, c, offs

    def count_offset(self, q):
        """Instance offsets from fts5vocab, counted in Python (R251 path)."""
        out = collections.Counter()
        per_term = []
        for term in q:
            rows = self.db.execute(
                "SELECT doc, offset FROM vocab WHERE term=? ORDER BY doc, offset",
                (term,)).fetchall()
            per_term.append(rows)
        if not per_term or any(not r for r in per_term):
            return {}
        maps = [collections.defaultdict(set) for _ in per_term]
        for m, rows in zip(maps, per_term):
            for doc, off in rows:
                m[doc].add(off)
                self.work["offsets_read"] += 1
        cands = set(maps[0])
        for m in maps[1:]:
            cands &= set(m)
        k = len(q)
        for doc in cands:
            n = 0
            for off in maps[0][doc]:
                if all((off + j) in maps[j][doc] for j in range(1, k)):
                    n += 1
            if n:
                out[doc] = n
        return dict(out)

    def count_highlight(self, q):
        """Count markup insertions in highlight() output (contentful only)."""
        if not self.content:
            raise ValueError("highlight needs a contentful table")
        out = {}
        sql = ("SELECT rowid, highlight(docs, 0, ?, ?) FROM docs "
               "WHERE docs MATCH ? ORDER BY rowid")
        for rowid, text in self.db.execute(sql, ("\x01", "\x02",
                                                 self.match_expr(q))):
            n = (text or "").count("\x01")
            if n:
                out[rowid] = n
            self.work["highlight_chars"] += len(text or "")
        return out

    def count_presence(self, q):
        return {rowid: 1 for (rowid,) in self.db.execute(
            "SELECT rowid FROM docs WHERE docs MATCH ? ORDER BY rowid",
            (self.match_expr(q),))}

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None

    def limit_mb(self):
        return round(self.bytes["archive_total"] / 1e6, 3)
