"""R235: term-sliced historical checkpoints.

R226/R224 (arm P) proved that a stable-segment projection buys ~20% complete-archive
savings against the strongest compact positional control, but it stayed ~2.5x slower.
The R224 profile says why: 21.85 s of a 24.10 s run was `shared.decode_vector`, called
18,360 times = 120 documents x 153 query terms.  Every term query materialised the whole
document-wide checkpoint vector, i.e. 153 unrelated position lists, because the anchor
positions were stored document-major.

This module changes *only* the anchor layout.  Everything else -- the composed interval
map per (doc, revision), the term-major absolute exceptions, the dictionary, the
checkpoint stride -- is byte-identical to R224 arm P, so a difference between `PB` and
`SL` is attributable to the anchor access shape alone.

Layouts
-------
PB  anchor document-major, one zstd frame per (doc, base)          == R224 arm P
    A term query decodes the whole anchor vector: 153 lists to return 1.

SL  anchor term-major, one zstd frame per block of `block` consecutive term ids.
    Block id is arithmetic (`term // block`), so there is no term directory at all: the
    archive pays no per-term offset table, and a term query decodes `block` anchor lists
    instead of the whole vocabulary.  `block=1` is full isolation and pays one frame per
    term; the sweep over `block` measures the isolation/framing trade-off directly.

SC  anchor document-major, *uncompressed*, with an in-blob term directory
    (term -> byte offset, count).  This is the layout that needs no per-frame framing and
    no term-major re-ordering: real random access by byte slice.  It is the honest
    counter-proposal to SL, and it costs the compression of the anchor positions.

Reading rules that the contract depends on
------------------------------------------
* A monolithic zstd frame is not random access, so SL never assumes an offset into one;
  each block is its own frame, and the per-frame cost is charged to the archive.
* SC does slice a blob, so its positions are stored raw (2-byte or 4-byte little endian,
  width recorded in `meta`) and never behind a compressor.
* A query for term t decodes: anchors(t) once, exceptions(t) once, and one map per
  distinct (doc, revision) it needs.  It never decodes another term's list.
"""
import bisect
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
for _sub in reversed(("round-235", "round-224", "round-219", "round-218", "round-217",
                      "round-214", "round-213", "round-212")):
    sys.path.insert(0, str(HERE.parent / _sub))

import archive as A  # noqa: E402
import shared as S  # noqa: E402
import proj as R  # noqa: E402

c = A.c
COMP = zstd.ZstdCompressor(level=6)
DEC = zstd.ZstdDecompressor()
CHECKPOINT = 8
LAYOUTS = ("PB", "SL", "SC")


def u(n):
    return c.uvarint(n)


# ---------------------------------------------------------------- term-major blocks
def enc_block(groups):
    """groups: [(term, [(doc, base, positions)])] ascending -> one uncompressed payload."""
    groups = [(t, sorted(entries, key=lambda e: (e[0], e[1])))
              for t, entries in groups if entries]
    body = bytearray(u(len(groups)))
    last_term = 0
    for term, entries in groups:
        body += u(term - last_term) + u(len(entries))
        last_term = term
        last_doc = 0
        for doc, base, positions in entries:
            if doc < last_doc:
                raise ValueError("term block entries are not doc-ascending")
            body += u(doc - last_doc) + u(base) + u(len(positions))
            last_doc = doc
            prev = 0
            for p in positions:
                body += u(p - prev)
                prev = p
    return bytes(body)


def dec_block(blob):
    """-> {term: {doc: {base: [positions]}}}; validates every structural invariant."""
    body = R.unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, last_term = {}, 0
    for _ in range(n):
        dt, i = c.read_uvarint(body, i)
        last_term += dt
        k, i = c.read_uvarint(body, i)
        if k == 0:
            raise ValueError("empty term group in a term block")
        per, last_doc, last_base = {}, -1, -1
        for _ in range(k):
            dd, i = c.read_uvarint(body, i)
            doc = last_doc + dd if last_doc >= 0 else dd
            base, i = c.read_uvarint(body, i)
            if doc == last_doc:
                if base <= last_base:
                    raise ValueError("anchor entries are not (doc, base)-ascending")
            elif doc < last_doc:
                raise ValueError("anchor entries are not doc-ascending")
            last_doc, last_base = doc, base
            m, i = c.read_uvarint(body, i)
            if m == 0:
                raise ValueError("empty anchor list in a term block")
            positions, prev = [], 0
            for _ in range(m):
                v, i = c.read_uvarint(body, i)
                if positions and v == 0:
                    raise ValueError("anchor positions are not strictly ascending")
                prev += v
                positions.append(prev)
            per.setdefault(last_doc, {})[base] = positions
        out[last_term] = per
    if i != len(body):
        raise ValueError("trailing or truncated term block")
    return out


def block_charge(value):
    npos = nlists = 0
    for per in value.values():
        for bases in per.values():
            for positions in bases.values():
                npos += len(positions)
                nlists += 1
    return 64 + 8 * npos + 72 * nlists


# ---------------------------------------------------------------- sliced document anchors
def enc_doc_anchor(by_term, width):
    """Header (count, then term/offset/count) followed by raw little-endian positions."""
    terms = sorted(by_term)
    entries, body, off = [], bytearray(), 0
    for term in terms:
        positions = by_term[term]
        entries.append((term, off, len(positions)))
        for p in positions:
            if p >= (1 << (8 * width)):
                raise ValueError("position does not fit the recorded width")
            body += int(p).to_bytes(width, "little")
        off += width * len(positions)
    head = bytearray(u(len(entries)))
    for term, o, k in entries:
        head += u(term) + u(o) + u(k)
    return bytes(head) + bytes(body)


def dec_doc_anchor(raw, width):
    """Full document vector (used to verify and to answer one term from a cached row)."""
    header = doc_anchor_header(raw, width)
    return read_doc_anchor(raw, header, width)


def doc_anchor_header(raw, width):
    n, i = c.read_uvarint(raw, 0)
    terms = []
    for _ in range(n):
        term, i = c.read_uvarint(raw, i)
        off, i = c.read_uvarint(raw, i)
        k, i = c.read_uvarint(raw, i)
        terms.append((term, off, k))
    body_start = i
    last = -1
    end = 0
    for term, off, k in terms:
        if term <= last:
            raise ValueError("document anchor terms are not ascending")
        if off != end:
            raise ValueError("document anchor offsets are not contiguous")
        last = term
        end = off + width * k
    if body_start + end != len(raw):
        raise ValueError("document anchor body length does not match its header")
    return (body_start, terms)


def read_doc_anchor(raw, header, width):
    body_start, terms = header
    out = {}
    for term, off, k in terms:
        b0 = body_start + off
        out[term] = [int.from_bytes(raw[b0 + j * width:b0 + (j + 1) * width], "little")
                     for j in range(k)]
    return out


# ---------------------------------------------------------------- build
def build(corpus, out_path, layout="SL", block=16, checkpoint=CHECKPOINT):
    """Write one archive.  Only the anchor representation depends on `layout`."""
    if layout not in LAYOUTS:
        raise ValueError("unknown layout %r" % (layout,))
    if layout == "SL" and int(block) < 1:
        raise ValueError("block must be >= 1")
    docs = A.load_corpus(corpus)
    ids, token_of, term_of = S.token_ids(docs)
    by_rev = S.positions_by_revision(ids)
    transforms = S.build_transforms(ids)
    last_seq = {doc: len(rows) - 1 for doc, rows in docs.items()}
    df = defaultdict(int)
    for row in ids.values():
        for term in set(row):
            df[term] += 1
    longest = max((len(r) for r in ids.values()), default=1)
    width = 2 if longest < (1 << 16) else 4

    if Path(out_path).exists():
        Path(out_path).unlink()
    con = A.create(out_path, dict(
        format="cdg-r235-slice-v1", layout=layout, arm="P", tf_header=0,
        source=str(corpus),
        tokenizer=c.TOKENIZER, checkpoint=checkpoint,
        block=(int(block) if layout == "SL" else 0), width=width,
        alignment="difflib monotone equal blocks; non-monotone reuse becomes an exception",
        causal="ascending (doc, seq)"))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL,"
                " df INTEGER NOT NULL)")
    con.execute("CREATE TABLE docs(doc INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL)")
    con.executemany("INSERT INTO docs VALUES (?,?)", sorted(last_seq.items()))
    con.executemany("INSERT INTO dict VALUES (?,?,?)",
                    [(t, token_of[t], df[t]) for t in range(len(term_of))])
    con.execute("CREATE TABLE xmap(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    con.execute("CREATE TABLE pexc(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
    if layout == "PB":
        con.execute("CREATE TABLE ckpt(doc INTEGER, base INTEGER, data BLOB NOT NULL,"
                    " PRIMARY KEY(doc,base))")
    elif layout == "SL":
        con.execute("CREATE TABLE anc(blk INTEGER PRIMARY KEY, data BLOB NOT NULL)")
    else:
        con.execute("CREATE TABLE canchor(doc INTEGER, base INTEGER, data BLOB NOT NULL,"
                    " PRIMARY KEY(doc,base))")

    per_doc = defaultdict(list)
    for doc, seq in sorted(ids):
        per_doc[doc].append(seq)

    xrows, exc_by_term, anchors = [], defaultdict(dict), []
    for doc, seqs in sorted(per_doc.items()):
        if seqs != list(range(len(seqs))):
            raise ValueError("document %r has non-contiguous revisions: %r" % (doc, seqs))
        composed = None
        for seq in seqs:
            base = seq - (seq % checkpoint)
            if seq == base:
                composed = R.identity(len(ids[(doc, seq)]))
                anchors.append((doc, seq))
                continue
            blocks, child_len, _ranges = transforms[(doc, seq)]
            step = [(b[0], b[2], b[1]) for b in blocks]
            composed = R.compose(composed, step)
            cover = R.covered(composed)
            xrows.append((doc, seq, R.z(R.enc_map(composed, child_len))))
            for term, positions in by_rev[(doc, seq)].items():
                add = R.uncovered(cover, positions)
                if add:
                    exc_by_term[term].setdefault(doc, {})[seq] = add

    con.executemany("INSERT INTO xmap VALUES (?,?,?)", xrows)
    con.executemany("INSERT INTO pexc VALUES (?,?)",
                    [(term, R.enc_exc(v)) for term, v in sorted(exc_by_term.items())])

    payload = frames = 0
    if layout == "PB":
        rows = []
        for doc, base in anchors:
            raw = S.encode_vector(sorted(by_rev[(doc, base)].items()))
            payload += len(raw)
            rows.append((doc, base, R.z(raw)))
        con.executemany("INSERT INTO ckpt VALUES (?,?,?)", rows)
        frames = len(rows)
    elif layout == "SL":
        by_term = defaultdict(list)
        for doc, base in anchors:
            for term, positions in by_rev[(doc, base)].items():
                by_term[term].append((doc, base, positions))
        rows = []
        nb = (len(term_of) + int(block) - 1) // int(block)
        for blk in range(nb):
            lo, hi = blk * int(block), min(len(term_of), (blk + 1) * int(block))
            groups = [(t, by_term[t]) for t in range(lo, hi) if by_term[t]]
            if not groups:
                continue
            raw = enc_block(groups)
            payload += len(raw)
            rows.append((blk, R.z(raw)))
        con.executemany("INSERT INTO anc VALUES (?,?)", rows)
        frames = len(rows)
    else:
        rows = []
        for doc, base in anchors:
            raw = enc_doc_anchor(by_rev[(doc, base)], width)
            payload += len(raw)
            rows.append((doc, base, raw))
        con.executemany("INSERT INTO canchor VALUES (?,?,?)", rows)
        frames = len(rows)

    con.commit()
    A.finalize(con)

    dup = len(set(tuple(ids[(doc, base)]) for doc, base in anchors))
    npos_anchor = sum(len(v) for doc, base in anchors
                      for v in by_rev[(doc, base)].values())
    return dict(layout=layout, block=int(block) if layout == "SL" else 0,
                path=str(out_path), bytes=A.archive_bytes(out_path),
                checkpoint=checkpoint, width=width, frames=frames,
                anchor_payload_bytes=payload, anchors=len(anchors),
                anchor_positions=npos_anchor,
                distinct_anchor_contents=dup,
                duplicate_anchor_contents=len(anchors) - dup,
                terms=len(term_of), revisions=len(ids),
                positions=sum(len(v) for rev in by_rev.values() for v in rev.values()),
                exception_lists=sum(len(s) for d in exc_by_term.values() for s in d.values()),
                exception_positions=sum(len(p) for d in exc_by_term.values()
                                        for s in d.values() for p in s.values()))


# ---------------------------------------------------------------- reader
def merge_sorted(a, b):
    """Union of two ascending, internally distinct position lists (no set, no sort)."""
    if not a:
        return list(b)
    if not b:
        return list(a)
    out = []
    i = j = 0
    na, nb = len(a), len(b)
    while i < na and j < nb:
        x, y = a[i], b[j]
        if x < y:
            out.append(x)
            i += 1
        elif y < x:
            out.append(y)
            j += 1
        else:
            out.append(x)
            i += 1
            j += 1
    if i < na:
        out.extend(a[i:])
    if j < nb:
        out.extend(b[j:])
    return out


def image2(starts, intervals, positions):
    """Child positions of the anchor positions that survive (precomputed starts)."""
    out = []
    for p in positions:
        k = bisect.bisect_right(starts, p) - 1
        if k < 0:
            continue
        a, n, b = intervals[k]
        if a <= p < a + n:
            out.append(b + (p - a))
    return out


class SliceIndex(R.ProjIndex):
    """Exact reader for PB/SL/SC.  Shares the R224 exception and map decoders."""

    def __init__(self, path, cache=None):
        super().__init__(path, cache)
        self.layout = self.meta["layout"]
        self.block = int(self.meta.get("block") or 1)
        self.width = int(self.meta.get("width") or 2)
        self.stats.update(anchor_blobs=0, anchor_positions_activated=0,
                          term_blocks_decoded=0)

    # -- storage ------------------------------------------------------
    def _map2(self, doc, seq):
        """(intervals, starts) so the starts are not rebuilt per (term, doc)."""
        return self._blob(
            "SELECT data FROM xmap WHERE doc=? AND seq=?", (doc, seq),
            lambda raw: _with_starts(R.dec_map(R.unz(raw))[0]), "pmap",
            lambda v, raw: 64 + 16 * len(v[0]), ([], []))

    def _block(self, blk):
        got = self._blob("SELECT data FROM anc WHERE blk=?", (blk,),
                         dec_block, "sblk", lambda v, raw: block_charge(v), {})
        self.stats["term_blocks_decoded"] += 1
        return got

    def _docrow(self, doc, base):
        """Raw row plus parsed header; positions are sliced, never materialised."""
        key = ("scanch", doc, base)
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        row = self.con.execute("SELECT data FROM canchor WHERE doc=? AND base=?",
                               (doc, base)).fetchone()
        self.mark("lookup")
        raw = bytes(row[0]) if row else b""
        header = doc_anchor_header(raw, self.width) if raw else (0, [])
        self.stats["blobs"] += 1
        self.stats["decoded_bytes"] += len(raw)
        self._call_bytes = getattr(self, "_call_bytes", 0) + len(raw)
        self.mark("decompress")
        if self.cache is not None:
            self.stats["cache_misses"] += 1
            self.cache.put(key, (raw, header), 64 + len(raw))
        return (raw, header)

    # -- one term's anchor list --------------------------------------
    def anchor_positions(self, tid, doc, base, memo=None):
        """Anchor positions of one term.  `memo` holds per-call decoded blocks so that a
        term query reads its block once, whether or not an application cache exists."""
        self.stats["anchor_blobs"] += 1
        if self.layout == "PB":
            got = self._ckpt(doc, base).get(tid, ())
        elif self.layout == "SL":
            blk = tid // self.block
            per = memo.get(blk) if memo is not None else None
            if per is None:
                per = self._block(blk)
                if memo is not None:
                    memo[blk] = per
            per = per.get(tid)
            got = per.get(doc, {}).get(base, ()) if per else ()
        else:
            raw, header = self._docrow(doc, base)
            got = ()
            for term, off, k in header[1]:
                if term == tid:
                    b0 = header[0] + off
                    got = [int.from_bytes(raw[b0 + j * self.width:b0 + (j + 1) * self.width],
                                          "little") for j in range(k)]
                    break
        self.stats["anchor_positions_activated"] += len(got)
        return got

    # -- queries ------------------------------------------------------
    def positions(self, term, keys):
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        self._call_bytes = 0
        self.stats["term_calls"] += 1
        exc = self._exc(tid)
        out = {}
        k_ = self.checkpoint
        memo = {}
        for doc, seq in keys:
            base = seq - (seq % k_)
            start = self.anchor_positions(tid, doc, base, memo)
            if seq == base:
                pos = list(start)
            else:
                if start:
                    intervals, starts = self._map2(doc, seq)
                    pos = image2(starts, intervals, start)
                else:
                    # an empty anchor list can only project onto an empty list, so the
                    # map is not read; this is available to every projection reader
                    pos = []
                self.stats["replay_steps"] += 1
                self.stats["max_replay"] = max(self.stats["max_replay"], 1)
                self.stats["dependency_depth"] = max(self.stats["dependency_depth"], 2)
                add = exc.get(doc, {}).get(seq)
                if add:
                    pos = merge_sorted(pos, add)
                    self.stats["corrections"] += 1
            if pos:
                out[(doc, seq)] = pos
        self.stats["max_activated_bytes"] = max(self.stats["max_activated_bytes"],
                                                self._call_bytes)
        decoded_now = sum(len(p) for p in out.values())
        self.stats["max_decoded_bytes_per_term"] = max(
            self.stats["max_decoded_bytes_per_term"], 8 * decoded_now)
        return out


def _with_starts(intervals):
    return (intervals, [iv[0] for iv in intervals])


# ---------------------------------------------------------------- verification
def verify_all(corpus, index_path, keys=None, cache=None):
    docs = A.load_corpus(corpus)
    ids, by_rev, _token_of, _term_of = R.oracle(docs)
    if cache is None:
        import cache as K
        cache = K.ByteCache(None)
    idx = SliceIndex(index_path, cache=cache)
    wanted = sorted(keys or by_rev)
    allkeys = set(wanted)
    diffs = checked = bad_sort = 0
    for term in sorted(idx.token_of):
        got = idx.positions(term, allkeys)
        for key in wanted:
            want = by_rev[key].get(term, [])
            have = got.get(key, [])
            checked += 1
            if have != want:
                diffs += 1
            if have != sorted(have) or len(have) != len(set(have)):
                bad_sort += 1
    stats = dict(idx.stats)
    idx.close()
    return dict(checked=checked, diffs=diffs, unsorted=bad_sort,
                ok=diffs == 0 and bad_sort == 0, stats=stats)


def verify_phrases(corpus, index_path, phrases, cutoffs):
    docs = A.load_corpus(corpus)
    _ids, by_rev, _token_of, term_of = R.oracle(docs)
    idx = SliceIndex(index_path)
    last = {doc: len(rows) - 1 for doc, rows in docs.items()}
    out = []
    for phrase in phrases:
        pids = [term_of.get(t) for t in phrase]
        for cutoff in cutoffs:
            active = {(doc, min(cutoff, last[doc])) for doc in docs}
            got = idx.count_phrase(pids, active) if all(p is not None for p in pids) else {}
            want = {}
            for key in active:
                lists = [set(by_rev[key].get(term_of[t], [])) for t in phrase]
                if not all(lists):
                    continue
                n = sum(1 for p in lists[0]
                        if all((p + i + 1) in lists[i + 1] for i in range(len(lists) - 1)))
                if n:
                    want[key] = n
            out.append(dict(phrase="/".join(t.decode() for t in phrase), cutoff=cutoff,
                            match=(got == want), got=len(got), want=len(want),
                            occurrences=sum(got.values())))
    idx.close()
    return out


def main():
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--layouts", default="PB,SL4,SL16,SL64,SC")
    ap.add_argument("--checkpoint", type=int, default=CHECKPOINT)
    ap.add_argument("--verify", default="",
                    help="comma-separated layout names to verify, or 'all'")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    import positions as POS
    report = dict(corpus=Path(a.corpus).stem, layouts={})
    for spec in a.layouts.split(","):
        spec = spec.strip()
        if not spec:
            continue
        layout, block = (spec[:2], int(spec[2:])) if spec[:2] == "SL" else (spec, 0)
        name = spec
        path = out / ("slice-%s.sqlite" % name)
        stats = build(a.corpus, path, layout, block=block or 1,
                      checkpoint=a.checkpoint)
        stats["components"] = POS.component_bytes(path)
        if a.verify and (a.verify == "all" or name in a.verify.split(",")):
            got = verify_all(a.corpus, path)
            stats["verify"] = dict(checked=got["checked"], diffs=got["diffs"],
                                   unsorted=got["unsorted"], ok=got["ok"])
        report["layouts"][name] = stats
        print(name, stats["bytes"], stats.get("verify", ""), flush=True)
    (out / ("slices-%s.json" % report["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
