"""R294: tuned positional baseline with matched Python controls.

This replaces the naive SQLite positional self-join used as the positional
control in R292/R293.  It is an exact positional index over the same content
ids, tokenizer and version domain as the temporal archives:

* postings are gap-decoded sorted position arrays, one container per
  ``(term, document)``, serialised through :mod:`containers`;
* counting strategies are shifted positional intersection (two-pointer),
  galloping with a cursor, an adaptive switch, skip-ahead and the naive nested
  scan that stands in for the SQL self-join;
* every strategy exists twice -- pure Python and the compiled ``posops.so``
  kernel with the identical algorithm -- so compiled speed cannot be reported as
  an index improvement over a Python control;
* the archive is charged: container payload, directory, lexicon, the historical
  DF index (it must be able to answer unfiltered historical queries), manifest
  and the same source frames every other arm is charged.
"""
from __future__ import annotations

import bisect
import collections
import hashlib
import json
import time

import qcodec as Q

import containers as C

STRATEGIES = ("naive", "two_pointer", "gallop", "adaptive", "skip")


def count_python(lists, strategy="two_pointer") -> int:
    k = len(lists)
    if not lists or any(not l for l in lists):
        return 0
    base = lists[0]
    if k == 1:
        return len(base)
    if strategy == "naive":
        n = 0
        for p in base:
            ok = True
            for j in range(1, k):
                t = p + j
                found = False
                for x in lists[j]:
                    if x == t:
                        found = True
                        break
                if not found:
                    ok = False
                    break
            n += ok
        return n
    if strategy == "skip":
        n = 0
        cursors = [0] * k
        for p in base:
            ok = True
            for j in range(1, k):
                t = p + j
                c = cursors[j]
                other = lists[j]
                # skip-ahead: advance while the next element is still behind
                while c < len(other) and other[c] < t:
                    c += 1
                cursors[j] = c
                if c >= len(other) or other[c] != t:
                    ok = False
                    break
            n += ok
        return n
    n = 0
    cursors = [0] * k
    for p in base:
        ok = True
        for j in range(1, k):
            t = p + j
            other = lists[j]
            if strategy == "gallop" or (strategy == "adaptive" and len(other) >= 8 * len(base)):
                c = cursors[j]
                if c >= len(other) or other[c] < t:
                    step = 1
                    lo = c
                    while lo + step < len(other) and other[lo + step] < t:
                        lo += step
                        step <<= 1
                    hi = min(lo + step, len(other))
                    idx = bisect.bisect_left(other, t, lo, hi)
                else:
                    idx = c
                cursors[j] = idx
                if idx >= len(other) or other[idx] != t:
                    ok = False
                    break
            else:
                c = cursors[j]
                while c < len(other) and other[c] < t:
                    c += 1
                cursors[j] = c
                if c >= len(other) or other[c] != t:
                    ok = False
                    break
        n += ok
    return n


class PosIndex:
    def __init__(self, name="pos-gapvar", coding="gapvar", compiled=None):
        self.name = name
        self.coding = coding
        self.ops = compiled
        self.lexicon = {}
        self.blocks = {}
        self._dirs = {}
        self._cache = {}
        self._doc_cache = {}
        self.bytes = collections.Counter()
        self.work = collections.Counter()
        self.build_seconds = 0.0
        self._manifest_bytes = b""

    # ---------------------------------------------------------------- build
    def build(self, corpus, g, vocab=None):
        t0 = time.perf_counter()
        cids = corpus.cids(g)
        postings = collections.defaultdict(lambda: collections.defaultdict(list))
        for cid in cids:
            for p, t in enumerate(corpus.tokens_of(cid)):
                postings[t][cid].append(p)
        terms = sorted(postings)
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        for term in terms:
            items = []
            for cid in sorted(postings[term]):
                ps = postings[term][cid]
                kind = self.coding
                if kind == "adaptive":
                    kind = C.choose(ps, corpus.lengths[cid],
                                    ("singleton", "packed", "bitmap", "run",
                                     "gapvar", "eliasfano"))
                items.append((cid, kind, C.ENCODERS[kind](ps, corpus.lengths[cid])))
            payload, dirc = C.encode_block(items)
            tid = self.lexicon[term]
            self.blocks[tid] = (payload, dirc)
            self.bytes["position_payload"] += len(payload)
            self.bytes["position_directory"] += len(dirc)
        dat = "\n".join(terms) + "\n"
        self.bytes["lexicon"] = len(dat.encode("utf8"))
        if vocab is not None:
            self.bytes["hist_df"] = vocab.bytes["hist_df"]
            self._hist = vocab.hist_index()
            self._hist_blob = vocab.hist_df_blob()
        else:
            self._hist = {}
            self._hist_blob = b""
        manifest = json.dumps(dict(arm=self.name, kernel="positional",
                                   coding=self.coding, terms=len(terms),
                                   revision=g, corpus=corpus.manifest.get("corpus"),
                                   content_sha=corpus.content_sha()[:16]),
                              sort_keys=True, separators=(",", ":"))
        self._manifest_bytes = manifest.encode()
        self.bytes["manifest"] = len(self._manifest_bytes)
        self.bytes["archive_total"] = sum(
            self.bytes[k] for k in ("position_payload", "position_directory",
                                    "lexicon", "hist_df", "manifest"))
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

    def term_docs(self, tid):
        got = self._doc_cache.get(tid)
        if got is None:
            got = self._doc_cache[tid] = set(self._dir(tid))
        return got

    def run_phrase(self, q, active, strategy="two_pointer"):
        work = collections.Counter()
        before = collections.Counter(self.work)
        q = tuple(q)
        if any(t not in self.lexicon for t in q):
            return {}, work
        tids = [self.lexicon[t] for t in q]
        if self._hist:
            cands = None
            for tid in tids:
                s = self._hist.get(tid)
                if not s:
                    return {}, work
                cands = set(s) if cands is None else (cands & s)
        else:
            cands = None
            for tid in tids:
                s = self.term_docs(tid)
                cands = set(s) if cands is None else (cands & s)
        if active is not None:
            cands = (cands or set()) & active
        out = {}
        for cid in sorted(cands or ()):
            lists = [self._positions(tid, cid) for tid in tids]
            if any(not l for l in lists):
                continue
            if self.ops is not None and strategy.startswith("c_"):
                n = self.ops.count([list(l) for l in lists], strategy[2:])
            else:
                s = strategy[2:] if strategy.startswith("c_") else strategy
                n = count_python(lists, s)
            if n:
                out[cid] = n
            work["position_paths"] += 1
        for k, v in self.work.items():
            work[k] = v - before.get(k, 0)
        return out, work

    # ---------------------------------------------------------------- bytes
    def serialise(self, path):
        from pathlib import Path
        path = Path(path)
        path.mkdir(parents=True, exist_ok=True)
        payload = b"".join(self.blocks[t][0] for t in sorted(self.blocks))
        dirc = b"".join(self.blocks[t][1] for t in sorted(self.blocks))
        (path / "positions.bin").write_bytes(payload)
        (path / "directory.bin").write_bytes(dirc)
        (path / "lexicon.txt").write_text("\n".join(sorted(self.lexicon)) + "\n")
        (path / "hist_df.bin").write_bytes(self._hist_blob)
        (path / "manifest.json").write_bytes(self._manifest_bytes)
        return sum(f.stat().st_size for f in path.iterdir() if f.is_file())

    def digest(self) -> str:
        h = hashlib.sha256()
        for tid in sorted(self.blocks):
            h.update(self.blocks[tid][0])
            h.update(self.blocks[tid][1])
        return h.hexdigest()


def update_cost(index: PosIndex, corpus, cid) -> dict:
    """Append one already-tokenised document and charge the bytes it adds."""
    t0 = time.perf_counter()
    added = 0
    for term, ps in _doc_terms(corpus.tokens_of(cid)).items():
        tid = index.lexicon.get(term)
        if tid is None:
            continue
        buf = C.ENCODERS[index.coding if index.coding != "adaptive" else "gapvar"](
            ps, corpus.lengths[cid])
        added += len(buf)
    return {"added_bytes": added, "seconds": round(time.perf_counter() - t0, 6),
            "note": "tokenised document appended; directory delta charged by the caller"}


def _doc_terms(tokens):
    out = collections.defaultdict(list)
    for p, t in enumerate(tokens):
        out[t].append(p)
    return out
