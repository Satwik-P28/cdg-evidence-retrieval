"""R219B: exact temporal positional index.

Every arm answers the same question exactly: for a document revision and a term, the
sorted list of absolute token positions of that term.  Phrase counts are computed from
those lists by offset intersection, so an arm with complete positions needs no source
verification and can never return a partial count.

Arms
----
A  independent compact positions        one blob per term: (doc, seq, positions)
B  exact position-list deduplication    identical lists of a term stored once, revisions map to them
C  temporal intervals                   B plus runs of consecutive revisions sharing a list
D  signed position deltas               one full vector per document, signed add/remove per revision
E  shared edit transformation           one alignment record per revision + per-term exceptions
F  edit-aligned relative positions      per occurrence (equal-block id, offset in block)
G  checkpointed corrections             D with a checkpoint every `checkpoint` revisions
H  adaptive                             per (doc, term) whichever of list/runs/chain is smallest
I  blocked independent positions        A chunked by (doc, block of revisions) for query-directed reads

`+tf` variants add a per-revision `(term, tf)` vector so a unigram query can read a
frequency header without decoding any positions (the co-design question).

Nothing is trusted: `verify_all` compares every arm against an independently computed
position oracle and `verify_fields` checks sorting, distinctness, multiplicity and that
equal term frequency was never used to infer equal position lists.
"""
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

import zstandard as zstd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import shared as S  # noqa: E402
c = A.c

COMP = zstd.ZstdCompressor(level=6)
DEC = zstd.ZstdDecompressor()
CHECKPOINT = 8
BLOCK = 8
ARMS = ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J")


def u(n):
    return c.uvarint(n)


def z(raw):
    return COMP.compress(bytes(raw))


def unz(raw):
    return DEC.decompress(bytes(raw))


# ---------------------------------------------------------------- encoders
def enc_term_positions(rows):
    """[(doc, seq, [positions])] ascending."""
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, seq, positions in rows:
        body += u(doc - last_doc) + u(seq) + u(len(positions))
        last_doc = doc
        prev = 0
        for p in positions:
            body += u(p - prev)
            prev = p
    return z(body)


def dec_term_positions(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, doc = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        k, i = c.read_uvarint(body, i)
        positions, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            positions.append(prev)
        out.append((doc, seq, positions))
    return out


def enc_dedup(rows):
    """Per term: unique lists once, then (doc, seq, list_id) per revision."""
    seen, lists, revs = {}, [], []
    for doc, seq, positions in rows:
        key = tuple(positions)
        lid = seen.get(key)
        if lid is None:
            lid = seen[key] = len(lists)
            lists.append(positions)
        revs.append((doc, seq, lid))
    body = bytearray(u(len(lists)))
    for positions in lists:
        body += u(len(positions))
        prev = 0
        for p in positions:
            body += u(p - prev)
            prev = p
    body += u(len(revs))
    last_doc = 0
    for doc, seq, lid in revs:
        body += u(doc - last_doc) + u(seq) + u(lid)
        last_doc = doc
    return z(body)


def dec_dedup(blob):
    body = unz(blob)
    nlists, i = c.read_uvarint(body, 0)
    lists = []
    for _ in range(nlists):
        k, i = c.read_uvarint(body, i)
        positions, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            positions.append(prev)
        lists.append(positions)
    nrev, i = c.read_uvarint(body, i)
    revs, doc = [], 0
    for _ in range(nrev):
        d, i = c.read_uvarint(body, i)
        doc += d
        seq, i = c.read_uvarint(body, i)
        lid, i = c.read_uvarint(body, i)
        revs.append((doc, seq, lid))
    return lists, revs


def enc_run_inline(rows):
    """Per term: maximal runs of (doc, consecutive seq) sharing a position list."""
    runs = []
    for doc, seq, positions in rows:
        if runs and runs[-1][0] == doc and runs[-1][1] + runs[-1][2] == seq \
                and runs[-1][3] == positions:
            runs[-1][2] += 1
        else:
            runs.append([doc, seq, 1, positions])
    body = bytearray(u(len(runs)))
    last_doc = 0
    for doc, start, length, positions in runs:
        body += u(doc - last_doc) + u(start) + u(length) + u(len(positions))
        last_doc = doc
        prev = 0
        for p in positions:
            body += u(p - prev)
            prev = p
    return z(body)


def dec_run_inline(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, doc = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        start, i = c.read_uvarint(body, i)
        length, i = c.read_uvarint(body, i)
        k, i = c.read_uvarint(body, i)
        positions, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            positions.append(prev)
        out.append((doc, start, length, positions))
    return out


def enc_list(positions):
    body = bytearray(u(len(positions)))
    prev = 0
    for p in positions:
        body += u(p - prev)
        prev = p
    return bytes(body)


def dec_list(body):
    n, i = c.read_uvarint(body, 0)
    out, prev = [], 0
    for _ in range(n):
        v, i = c.read_uvarint(body, i)
        prev += v
        out.append(prev)
    return out


def enc_runs(rows, list_ids):
    """[(doc, start, length, list_id)] ascending by doc/start."""
    body = bytearray(u(len(rows)))
    last_doc = 0
    for doc, start, length, lid in rows:
        body += u(doc - last_doc) + u(start) + u(length) + u(lid)
        last_doc = doc
    return z(body)


def dec_runs(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, doc = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        doc += d
        start, i = c.read_uvarint(body, i)
        length, i = c.read_uvarint(body, i)
        lid, i = c.read_uvarint(body, i)
        out.append((doc, start, length, lid))
    return out


def enc_delta(items):
    """[(term, added_positions, removed_positions)] for one revision."""
    body = bytearray(u(len(items)))
    last = 0
    for term, added, removed in items:
        body += u(term - last) + u(len(added))
        last = term
        prev = 0
        for p in added:
            body += u(p - prev)
            prev = p
        body += u(len(removed))
        prev = 0
        for p in removed:
            body += u(p - prev)
            prev = p
    return z(body)


def dec_delta(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, last = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        last += d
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
        out.append((last, added, removed))
    return out


def enc_rel(blocks, by_term):
    """Per revision: header of equal blocks, then per term (block id, offset) pairs.

    Positions that lie in an inserted region use the sentinel block id `len(blocks)` and
    store the absolute position as the offset.
    """
    body = bytearray(u(len(blocks)) + u(len(by_term)))
    last_p = last_c = 0
    for ps, cs, n in blocks:
        body += u(ps - last_p) + u(cs - last_c) + u(n)
        last_p, last_c = ps, cs
    last = 0
    sentinel = len(blocks)
    # positions are *child* positions, so they are made relative to the child start of
    # the equal block that contains them (not the parent start, which is a different
    # coordinate system as soon as anything before the block moved)
    starts = [cs for _ps, cs, _n in blocks]
    for term, positions in by_term:
        body += u(term - last) + u(len(positions))
        last = term
        for p in positions:
            k = -1
            for idx, (_ps, cs, n) in enumerate(blocks):
                if cs <= p < cs + n:
                    k = idx
                    break
            if k >= 0:
                body += u(k) + u(p - starts[k])
            else:
                body += u(sentinel) + u(p)
    return z(body)


def dec_rel(blob):
    body = unz(blob)
    nb, i = c.read_uvarint(body, 0)
    nterms, i = c.read_uvarint(body, i)
    blocks, last_p, last_c = [], 0, 0
    for _ in range(nb):
        dp, i = c.read_uvarint(body, i)
        dc, i = c.read_uvarint(body, i)
        n, i = c.read_uvarint(body, i)
        last_p += dp
        last_c += dc
        blocks.append((last_p, last_c, n))
    out, last = [], 0
    for _ in range(nterms):
        d, i = c.read_uvarint(body, i)
        last += d
        k, i = c.read_uvarint(body, i)
        positions = []
        for _ in range(k):
            b, i = c.read_uvarint(body, i)
            off, i = c.read_uvarint(body, i)
            positions.append(blocks[b][1] + off if b < len(blocks) else off)
        out.append((last, sorted(positions)))
    return out


def enc_tfvec(pairs):
    body = bytearray(u(len(pairs)))
    last = 0
    for term, tf in pairs:
        body += u(term - last) + u(tf)
        last = term
    return z(body)


def dec_tfvec(blob):
    body = unz(blob)
    n, i = c.read_uvarint(body, 0)
    out, last = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        tf, i = c.read_uvarint(body, i)
        last += d
        out.append((last, tf))
    return out


# ---------------------------------------------------------------- oracle
def oracle_positions(docs):
    """Independent ground truth: { (doc, seq): (ids, {term: [positions]}) }."""
    ids, token_of, term_of = S.token_ids(docs)
    by_rev = S.positions_by_revision(ids)
    return ids, by_rev, token_of, term_of


# ---------------------------------------------------------------- build
def build(corpus, out_path, arm, checkpoint=CHECKPOINT, block=BLOCK, tf_header=False,
          only_terms=None):
    if arm not in ARMS:
        raise ValueError(arm)
    docs = A.load_corpus(corpus)
    ids, token_of, term_of = S.token_ids(docs)
    by_rev = S.positions_by_revision(ids)
    last_seq = {doc: len(rows) - 1 for doc, rows in docs.items()}
    df = defaultdict(int)
    for key, row in ids.items():
        for term in set(row):
            df[term] += 1
    allow = None if only_terms is None else set(only_terms)
    if allow is not None:
        # selective coverage: term ids keep their global assignment, only the records of
        # the selected terms are written, and an unselected term is simply absent
        by_rev = {key: {t: p for t, p in rev.items() if t in allow}
                  for key, rev in by_rev.items()}
        df = {t: n for t, n in df.items() if t in allow}

    if out_path.exists():
        out_path.unlink()
    con = A.create(out_path, dict(format="cdg-r219-positions-v1", arm=arm,
                                  source=str(corpus), tokenizer=c.TOKENIZER,
                                  checkpoint=checkpoint, block=block,
                                  tf_header=bool(tf_header),
                                  causal="ascending (doc, seq)"))
    con.execute("DROP TABLE IF EXISTS blob")
    con.execute("CREATE TABLE dict(term INTEGER PRIMARY KEY, token BLOB NOT NULL,"
                " df INTEGER NOT NULL)")
    con.execute("CREATE TABLE docs(doc INTEGER PRIMARY KEY, last_seq INTEGER NOT NULL)")
    con.executemany("INSERT INTO docs VALUES (?,?)", sorted(last_seq.items()))
    kept_terms = [t for t in range(len(term_of)) if allow is None or t in allow]
    con.executemany("INSERT INTO dict VALUES (?,?,?)",
                    [(t, token_of[t], df[t]) for t in kept_terms])

    keys = sorted(ids)
    transforms = S.build_transforms(ids) if arm in ("E", "F", "I") else {}

    if arm == "A":
        _build_per_term(con, keys, by_rev)
    elif arm in ("B", "C"):
        _build_dedup(con, keys, by_rev, runs=(arm == "C"))
    elif arm in ("D", "G"):
        _build_checkpoint_chain(con, keys, by_rev, checkpoint if arm == "G" else 1 << 40)
    elif arm == "E":
        _build_shared(con, keys, by_rev, transforms, checkpoint)
    elif arm == "F":
        _build_relative(con, keys, by_rev, transforms)
    elif arm == "H":
        _build_adaptive(con, keys, by_rev, checkpoint)
    elif arm == "I":
        _build_blocked(con, keys, by_rev, block)
    elif arm == "J":
        _build_term_chain(con, keys, by_rev, checkpoint)

    if tf_header:
        con.execute("CREATE TABLE tfvec(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                    " PRIMARY KEY(doc,seq))")
        con.executemany(
            "INSERT INTO tfvec VALUES (?,?,?)",
            [(doc, seq, enc_tfvec(sorted((t, len(p)) for t, p in
                                         by_rev[(doc, seq)].items())))
             for doc, seq in keys])

    con.commit()
    A.finalize(con)
    return dict(arm=arm, path=str(out_path), bytes=A.archive_bytes(out_path),
                tf_header=bool(tf_header), checkpoint=checkpoint, block=block,
                terms=len(term_of), revisions=len(keys),
                positions=sum(len(v) for rev in by_rev.values() for v in rev.values()))


def _term_rows(keys, by_rev):
    """{term: [(doc, seq, positions)]} from the oracle, in ascending key order."""
    out = defaultdict(list)
    for key in keys:
        for term, positions in sorted(by_rev[key].items()):
            out[term].append((key[0], key[1], positions))
    return out


def _build_per_term(con, keys, by_rev):
    con.execute("CREATE TABLE postings(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
    rows = [(term, enc_term_positions(rows))
            for term, rows in sorted(_term_rows(keys, by_rev).items())]
    con.executemany("INSERT INTO postings VALUES (?,?)", rows)


def _build_dedup(con, keys, by_rev, runs):
    """One compressed blob per term: deduplicated lists with a revision map (B), or
    maximal equal-list runs with the list inline (C)."""
    if runs:
        con.execute("CREATE TABLE runs(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        con.executemany("INSERT INTO runs VALUES (?,?)", [
            (term, enc_run_inline(rows))
            for term, rows in sorted(_term_rows(keys, by_rev).items())])
    else:
        con.execute("CREATE TABLE dedup(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
        con.executemany("INSERT INTO dedup VALUES (?,?)", [
            (term, enc_dedup(rows))
            for term, rows in sorted(_term_rows(keys, by_rev).items())])


def _build_checkpoint_chain(con, keys, by_rev, checkpoint):
    con.execute("CREATE TABLE ckpt(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    con.execute("CREATE TABLE delta(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    ckrows, drows = [], []
    per_doc = defaultdict(list)
    for doc, seq in keys:
        per_doc[doc].append(seq)
    for doc, seqs in sorted(per_doc.items()):
        prev = {}
        for seq in seqs:
            cur = by_rev[(doc, seq)]
            if seq == seqs[0] or seq % checkpoint == 0:
                # `seq == seqs[0]` is always revision 0 for a corpus with no gaps; the
                # reader's chain always starts at a checkpoint it can find by index
                ckrows.append((doc, seq, z(S.encode_vector(sorted(cur.items())))))
            else:
                items = []
                for term in sorted(set(prev) | set(cur)):
                    a, b = prev.get(term, []), cur.get(term, [])
                    if a == b:
                        continue
                    removed = [p for p in a if p not in set(b)]
                    added = [p for p in b if p not in set(a)]
                    items.append((term, added, removed))
                if items:
                    drows.append((doc, seq, enc_delta(items)))
            prev = cur
    con.executemany("INSERT INTO ckpt VALUES (?,?,?)", ckrows)
    con.executemany("INSERT INTO delta VALUES (?,?,?)", drows)


def _build_shared(con, keys, by_rev, transforms, checkpoint):
    con.execute("CREATE TABLE xform(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    con.execute("CREATE TABLE ckpt(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    con.execute("CREATE TABLE exc(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    xrows, ckrows, erows = [], [], []
    per_doc = defaultdict(list)
    for doc, seq in keys:
        per_doc[doc].append(seq)
    for doc, seqs in sorted(per_doc.items()):
        for seq in seqs:
            cur = by_rev[(doc, seq)]
            if seq % checkpoint == 0 or seq == 0:
                ckrows.append((doc, seq, z(S.encode_vector(sorted(cur.items())))))
                continue
            blocks, _child_len, ranges = transforms[(doc, seq)]
            xrows.append((doc, seq, z(S.encode_transform(blocks, _child_len))))
            items = []
            for term, positions in sorted(cur.items()):
                add = S.additions(ranges, positions)
                if add:
                    items.append((term, add))
            if items:
                erows.append((doc, seq, z(S.encode_exceptions(items))))
    con.executemany("INSERT INTO xform VALUES (?,?,?)", xrows)
    con.executemany("INSERT INTO ckpt VALUES (?,?,?)", ckrows)
    con.executemany("INSERT INTO exc VALUES (?,?,?)", erows)


def _build_relative(con, keys, by_rev, transforms):
    con.execute("CREATE TABLE rel(doc INTEGER, seq INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,seq))")
    rows = []
    for doc, seq in keys:
        blocks = transforms[(doc, seq)][0] if seq else []
        rows.append((doc, seq, enc_rel(blocks, sorted(by_rev[(doc, seq)].items()))))
    con.executemany("INSERT INTO rel VALUES (?,?,?)", rows)


def _build_adaptive(con, keys, by_rev, checkpoint):
    """Per (doc, term) choose list / runs / chain by encoded bytes, then store only that.

    The decision is *retrospective*: it sees the whole document history.  R219 reports it
    as such; `append.py` contains the causal alternative.
    """
    con.execute("CREATE TABLE mode(doc INTEGER, term INTEGER, mode TEXT NOT NULL,"
                " PRIMARY KEY(doc,term))")
    con.execute("CREATE TABLE hlist(term INTEGER, doc INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(term,doc))")
    con.execute("CREATE TABLE hrun(term INTEGER, doc INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(term,doc))")
    con.execute("CREATE TABLE hchain(term INTEGER, doc INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(term,doc))")
    per_doc = defaultdict(list)
    for doc, seq in keys:
        per_doc[doc].append(seq)
    modes, lists, runs, chains = [], [], [], []
    for doc, seqs in sorted(per_doc.items()):
        terms = sorted({t for s in seqs for t in by_rev[(doc, s)]})
        for term in terms:
            series = [(s, by_rev[(doc, s)].get(term, [])) for s in seqs]
            list_body = enc_term_positions([(doc, s, p) for s, p in series if p])
            run_rows = []
            for s, p in series:
                if not p:
                    continue
                if run_rows and run_rows[-1][1] == p \
                        and run_rows[-1][0] + run_rows[-1][2] == s:
                    run_rows[-1][2] += 1
                else:
                    run_rows.append([s, p, 1])
            rbody = bytearray(u(len(run_rows)))
            last = 0
            for s, p, length in run_rows:
                rbody += u(s - last) + u(length) + u(len(p))
                last = s
                prev = 0
                for x in p:
                    rbody += u(x - prev)
                    prev = x
            run_body = z(rbody)
            ck, dl, prev_p = [], [], {}
            for s, p in series:
                if s % checkpoint == 0 or s == seqs[0]:
                    ck.append((s, p))
                else:
                    before = prev_p.get(term, [])
                    added = [x for x in p if x not in set(before)]
                    removed = [x for x in before if x not in set(p)]
                    if added or removed:
                        dl.append((s, added, removed))
                prev_p = by_rev[(doc, s)]
            cbody = bytearray(S.encode_vector([(s, p) for s, p in ck]))
            cbody += u(len(dl))
            for s, added, removed in dl:
                cbody += u(s) + u(len(added))
                prev = 0
                for x in added:
                    cbody += u(x - prev)
                    prev = x
                cbody += u(len(removed))
                prev = 0
                for x in removed:
                    cbody += u(x - prev)
                    prev = x
            chain_body = z(cbody)
            sizes = {"list": len(list_body), "runs": len(run_body),
                     "chain": len(chain_body)}
            mode = min(sizes, key=lambda k: (sizes[k], k))
            modes.append((doc, term, mode))
            if mode == "list":
                lists.append((term, doc, list_body))
            elif mode == "runs":
                runs.append((term, doc, run_body))
            else:
                chains.append((term, doc, chain_body))
    con.executemany("INSERT INTO mode VALUES (?,?,?)", modes)
    con.executemany("INSERT INTO hlist VALUES (?,?,?)", lists)
    con.executemany("INSERT INTO hrun VALUES (?,?,?)", runs)
    con.executemany("INSERT INTO hchain VALUES (?,?,?)", chains)


def _build_term_chain(con, keys, by_rev, checkpoint):
    """One blob per term: per document, checkpoints every `checkpoint` revisions and
    signed position deltas in between.  This is the 'independently stored positional deltas
    per term' control for the shared transformation, with per-term locality so that a
    unigram query never decodes another term's positions."""
    con.execute("CREATE TABLE chain(term INTEGER PRIMARY KEY, data BLOB NOT NULL)")
    rows = []
    last_of = defaultdict(int)
    for doc, seq in keys:
        last_of[doc] = max(last_of[doc], seq)
    for term, entries in sorted(_term_rows(keys, by_rev).items()):
        by_doc = defaultdict(list)
        for doc, seq, positions in entries:
            by_doc[doc].append((seq, positions))
        # a term's absence is a fact that must be stored: iterating only the revisions
        # where the term occurs would let a query at an absent revision return the
        # previous list, which is exactly the "equal tf implies equal positions" trap
        for doc in by_doc:
            present = {s: p for s, p in by_doc[doc]}
            by_doc[doc] = [(s, present.get(s, [])) for s in range(last_of[doc] + 1)]
        body = bytearray(u(len(by_doc)))
        last_doc = 0
        for doc, series in sorted(by_doc.items()):
            bases, deltas, prev = [], [], {}
            first = series[0][0]
            for seq, positions in series:
                if seq == first or seq % checkpoint == 0:
                    bases.append((seq, positions))
                else:
                    before = prev.get(seq - 1, [])
                    added = [p for p in positions if p not in set(before)]
                    removed = [p for p in before if p not in set(positions)]
                    if added or removed:
                        deltas.append((seq, added, removed))
                prev[seq] = positions
            body += u(doc - last_doc) + u(len(bases))
            last_doc = doc
            last_seq = 0
            for seq, positions in bases:
                body += u(seq - last_seq) + u(len(positions))
                last_seq = seq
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
        rows.append((term, z(body)))
    con.executemany("INSERT INTO chain VALUES (?,?)", rows)


def _build_blocked(con, keys, by_rev, block):
    con.execute("CREATE TABLE blk(doc INTEGER, blk INTEGER, data BLOB NOT NULL,"
                " PRIMARY KEY(doc,blk))")
    rows = []
    groups = defaultdict(list)
    for doc, seq in keys:
        groups[(doc, seq // block)].append(seq)
    for (doc, b), seqs in sorted(groups.items()):
        body = bytearray(u(len(seqs)))
        for seq in sorted(seqs):
            items = sorted(by_rev[(doc, seq)].items())
            body += u(seq) + u(len(items))
            last = 0
            for term, positions in items:
                body += u(term - last) + u(len(positions))
                last = term
                prev = 0
                for p in positions:
                    body += u(p - prev)
                    prev = p
        rows.append((doc, b, z(body)))
    con.executemany("INSERT INTO blk VALUES (?,?,?)", rows)


# ---------------------------------------------------------------- reader
class PosIndex:
    """Exact positional reader.  `cache` is a ByteCache shared across queries."""

    def __init__(self, path, cache=None, arm_key="arm"):
        self.con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
        self.meta = dict(self.con.execute("SELECT k,v FROM meta"))
        # an integrated archive holds two readers over one file; `arm_key` lets the
        # positional reader read its own arm tag without disturbing the source reader
        self.arm = self.meta[arm_key]
        self.checkpoint = int(self.meta["checkpoint"])
        self.block = int(self.meta["block"])
        self.tf_header = self.meta.get("tf_header") in ("1", "true", "True")
        self.term_of, self.token_of, self.df = {}, {}, {}
        for term, token, df in self.con.execute("SELECT term,token,df FROM dict"):
            self.term_of[bytes(token)] = term
            self.token_of[term] = bytes(token)
            self.df[term] = df
        self.last_seq = dict(self.con.execute("SELECT doc,last_seq FROM docs"))
        self.cache = cache
        self.timer = None
        self._local = {}
        self.stats = dict(blobs=0, decoded_bytes=0, blocks=0, replay_steps=0,
                          max_replay=0, cache_hits=0, cache_misses=0, corrections=0,
                          candidates=0, verified=0, workspace_bytes=0)

    def begin_query(self):
        """Clear the intra-query workspace.  Reuse inside one query is not a cross-query
        cache: it is not retained between queries and is reported separately."""
        self._local = {}
        self.stats["workspace_bytes"] = 0

    def close(self):
        self.con.close()

    def mark(self, stage):
        if self.timer is not None:
            self.timer.mark(stage)

    # -- blob access with cache -------------------------------
    def _blob(self, sql, args, decoder, charge_info, key):
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        row = self.con.execute(sql, args).fetchone()
        self.mark("lookup")
        if row is None:
            val = decoder(None)
        else:
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0])
            val = decoder(bytes(row[0]))
        self.mark("decompress")
        if self.cache is not None:
            self.stats["cache_misses"] += 1
            from cache import charge_positions, charge_postings, charge_vector
            ch = {"vector": charge_vector, "postings": charge_postings,
                  "positions": charge_positions}[charge_info[0]]
            self.cache.put(key, val, ch(val, charge_info[1]))
        return val

    # -- public ------------------------------------------------------
    def positions(self, term, keys):
        """{key: [positions]} for the requested keys only."""
        arm = self.arm
        if arm == "J":
            return self._term_chain(term, keys)
        if arm in ("D", "E", "F", "G"):
            return self._vectors(term, keys)
        if arm == "I":
            return self._blocked(term, keys)
        if arm in ("D", "E", "F", "G"):
            return self._vectors(term, keys)
        if arm == "H":
            return self._adaptive(term, keys)
        return self._postings(term, keys)

    def _postings(self, term, keys):
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        if self.arm == "A":
            rows = self._blob("SELECT data FROM postings WHERE term=?", (tid,),
                              lambda b: dec_term_positions(b) if b else [],
                              ("postings", {"rows": 0}), ("A", tid))
            out = {}
            for doc, seq, positions in rows:
                k = (doc, seq)
                if k in keys:
                    out[k] = positions
            return out
        if self.arm == "B":
            lists, revs = self._blob("SELECT data FROM dedup WHERE term=?", (tid,),
                                     lambda b: dec_dedup(b) if b else ([], []),
                                     ("positions", {"positions": 0}), ("B", tid))
            out = {}
            for doc, seq, lid in revs:
                k = (doc, seq)
                if k in keys:
                    out[k] = lists[lid]
            return out
        if self.arm == "C":
            runs = self._blob("SELECT data FROM runs WHERE term=?", (tid,),
                              lambda b: dec_run_inline(b) if b else [],
                              ("positions", {"positions": 0}), ("C", tid))
            out = {}
            for doc, start, length, positions in runs:
                for seq in range(start, start + length):
                    k = (doc, seq)
                    if k in keys:
                        out[k] = positions
            return out
        raise ValueError(self.arm)

    # -- per-revision vectors (D/E/F/G) ------------------------------
    def _vectors(self, term, keys):
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        out = {}
        if tid is None:
            return out
        for doc, seq in keys:
            positions = self.term_vector(tid, doc, seq)
            if positions:
                out[(doc, seq)] = positions
        return out

    def term_vector(self, term, doc, seq):
        """Reconstruct one term's list only: the checkpoint vector is decoded anyway,
        but the transform chain is applied to this term's positions, not to every term."""
        key = ("termvec", term, doc, seq)
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        if self.arm == "F":
            row = self.con.execute("SELECT data FROM rel WHERE doc=? AND seq=?",
                                   (doc, seq)).fetchone()
            self.mark("lookup")
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            vec = dict(dec_rel(bytes(row[0]))) if row else {}
            self.mark("decompress")
            positions = vec.get(term, [])
        elif self.arm in ("D", "G"):
            cp = 0 if self.arm == "D" else seq - (seq % self.checkpoint)
            row = self.con.execute("SELECT data FROM ckpt WHERE doc=? AND seq=?",
                                   (doc, cp)).fetchone()
            self.mark("lookup")
            vec = dict(S.decode_vector(unz(bytes(row[0])))) if row else {}
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            self.mark("decompress")
            positions = list(vec.get(term, []))
            ck = ("dl", doc, cp, seq)
            chain = self._local.get(ck)
            if chain is None:
                chain = dict(self.con.execute(
                    "SELECT seq,data FROM delta WHERE doc=? AND seq>? AND seq<=?",
                    (doc, cp, seq)).fetchall())
                self._local[ck] = chain
            self.mark("lookup")
            for s in range(cp + 1, seq + 1):
                blob = chain.get(s)
                items = dec_delta(bytes(blob)) if blob else []
                self.stats["replay_steps"] += 1
                self.stats["decoded_bytes"] += len(blob) if blob else 0
                for t, added, removed in items:
                    if t == term:
                        positions = sorted((set(positions) - set(removed)) | set(added))
            self.mark("decompress")
            self.stats["blobs"] += len(chain)
            self.stats["max_replay"] = max(self.stats["max_replay"], seq - cp)
        elif self.arm == "E":
            cp = seq - (seq % self.checkpoint)
            row = self.con.execute("SELECT data FROM ckpt WHERE doc=? AND seq=?",
                                   (doc, cp)).fetchone()
            self.mark("lookup")
            vec = dict(S.decode_vector(unz(bytes(row[0])))) if row else {}
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            self.mark("decompress")
            positions = list(vec.get(term, []))
            # one round trip per record type for the whole chain, not one per revision:
            # with a zero cache the SQLite round trips, not the decoding, dominate
            ck = ("xs", doc, cp, seq)
            xs = self._local.get(ck)
            if xs is None:
                xs = dict(self.con.execute(
                    "SELECT seq,data FROM xform WHERE doc=? AND seq>? AND seq<=?",
                    (doc, cp, seq)).fetchall())
                es = dict(self.con.execute(
                    "SELECT seq,data FROM exc WHERE doc=? AND seq>? AND seq<=?",
                    (doc, cp, seq)).fetchall())
                self._local[ck] = xs
                self._local[("es", doc, cp, seq)] = es
            else:
                es = self._local[("es", doc, cp, seq)]
            self.mark("lookup")
            for s in range(cp + 1, seq + 1):
                xb = xs.get(s)
                blocks = S.decode_transform(unz(bytes(xb)))[0] if xb else []
                eb = es.get(s)
                add = dict(S.decode_exceptions(unz(bytes(eb)))).get(term, []) if eb else []
                self.stats["replay_steps"] += 1
                self.stats["decoded_bytes"] += ((len(xb) if xb else 0)
                                                + (len(eb) if eb else 0))
                moved = S.derived(blocks, positions)
                if add:
                    moved = sorted(set(moved).union(add))
                positions = moved
            self.mark("decompress")
            self.stats["blobs"] += len(xs) + len(es)
            self.stats["blocks"] += 2 * max(1, len(xs))
            self.stats["max_replay"] = max(self.stats["max_replay"], seq - cp)
        else:
            raise ValueError(self.arm)
        if self.cache is not None:
            from cache import charge_positions
            self.stats["cache_misses"] += 1
            self.cache.put(key, positions, charge_positions(
                positions, {"positions": len(positions), "lists": 1}))
        return positions

    def vector(self, doc, seq):
        key = ("vec", doc, seq)
        if self.cache is not None:
            got = self.cache.get(key)
            if got is not None:
                self.stats["cache_hits"] += 1
                self.mark("lookup")
                return got
        if self.arm == "F":
            row = self.con.execute("SELECT data FROM rel WHERE doc=? AND seq=?",
                                   (doc, seq)).fetchone()
            self.mark("lookup")
            vec = dict(dec_rel(bytes(row[0]))) if row else {}
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            self.mark("decompress")
        elif self.arm in ("D", "G"):
            cp = 0 if self.arm == "D" else seq - (seq % self.checkpoint)
            row = self.con.execute("SELECT data FROM ckpt WHERE doc=? AND seq=?",
                                   (doc, cp)).fetchone()
            self.mark("lookup")
            vec = dict(S.decode_vector(unz(bytes(row[0])))) if row else {}
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            self.mark("decompress")
            for s in range(cp + 1, seq + 1):
                row = self.con.execute("SELECT data FROM delta WHERE doc=? AND seq=?",
                                       (doc, s)).fetchone()
                self.mark("lookup")
                items = dec_delta(bytes(row[0])) if row else []
                self.stats["replay_steps"] += 1
                self.stats["max_replay"] = max(self.stats["max_replay"],
                                               seq - cp)
                self.mark("decompress")
                for term, added, removed in items:
                    cur = set(vec.get(term, []))
                    cur.difference_update(removed)
                    cur.update(added)
                    vec[term] = sorted(cur)
        elif self.arm == "E":
            cp = seq - (seq % self.checkpoint)
            row = self.con.execute("SELECT data FROM ckpt WHERE doc=? AND seq=?",
                                   (doc, cp)).fetchone()
            self.mark("lookup")
            vec = dict(S.decode_vector(unz(bytes(row[0])))) if row else {}
            self.stats["blobs"] += 1
            self.stats["decoded_bytes"] += len(row[0]) if row else 0
            self.stats["blocks"] += 1
            self.mark("decompress")
            for s in range(cp + 1, seq + 1):
                xrow = self.con.execute("SELECT data FROM xform WHERE doc=? AND seq=?",
                                        (doc, s)).fetchone()
                self.mark("lookup")
                blocks = S.decode_transform(unz(bytes(xrow[0])))[0] if xrow else []
                self.stats["replay_steps"] += 1
                self.stats["max_replay"] = max(self.stats["max_replay"], seq - cp)
                erow = self.con.execute("SELECT data FROM exc WHERE doc=? AND seq=?",
                                        (doc, s)).fetchone()
                adds = dict(S.decode_exceptions(unz(bytes(erow[0])))) if erow else {}
                self.stats["corrections"] += len(adds)
                self.stats["decoded_bytes"] += ((len(xrow[0]) if xrow else 0)
                                                + (len(erow[0]) if erow else 0))
                self.stats["blocks"] += 2
                self.mark("decompress")
                nxt = {}
                for term, positions in vec.items():
                    moved = S.derived(blocks, positions)
                    extra = adds.get(term)
                    if extra:
                        moved = sorted(set(moved).union(extra))
                    if moved:
                        nxt[term] = moved
                for term, extra in adds.items():
                    if term not in nxt:
                        nxt[term] = sorted(set(extra))
                vec = nxt
        else:
            raise ValueError(self.arm)
        if self.cache is not None:
            from cache import charge_vector
            self.stats["cache_misses"] += 1
            npos = sum(len(v) for v in vec.values())
            self.cache.put(key, vec, charge_vector(vec, {"terms": len(vec)})
                           + 8 * npos)
        return vec

    def _adaptive(self, term, keys):
        out = {}
        by_doc = defaultdict(set)
        for doc, seq in keys:
            by_doc[doc].add(seq)
        for doc, seqs in by_doc.items():
            mode = self.mode(doc, term)
            if mode is None:
                continue
            cached = None
            if self.cache is not None:
                cached = self.cache.get(("H", term, doc))
            if cached is None:
                if mode == "list":
                    blob = self.con.execute(
                        "SELECT data FROM hlist WHERE term=? AND doc=?",
                        (term, doc)).fetchone()
                    self.mark("lookup")
                    series = dec_term_positions(bytes(blob[0])) if blob else []
                    self.stats["blobs"] += 1
                    self.stats["decoded_bytes"] += len(blob[0]) if blob else 0
                    self.mark("decompress")
                    cached = {s: p for _d, s, p in series}
                elif mode == "runs":
                    blob = self.con.execute(
                        "SELECT data FROM hrun WHERE term=? AND doc=?",
                        (term, doc)).fetchone()
                    self.mark("lookup")
                    body = unz(bytes(blob[0])) if blob else b""
                    self.stats["blobs"] += 1
                    self.stats["decoded_bytes"] += len(blob[0]) if blob else 0
                    n, i = c.read_uvarint(body, 0)
                    runs, last = [], 0
                    for _ in range(n):
                        ds, i = c.read_uvarint(body, i)
                        length, i = c.read_uvarint(body, i)
                        k, i = c.read_uvarint(body, i)
                        positions, prevp = [], 0
                        for _ in range(k):
                            v, i = c.read_uvarint(body, i)
                            prevp += v
                            positions.append(prevp)
                        last += ds
                        runs.append((last, length, positions))
                    self.mark("decompress")
                    cached = {}
                    for start, length, positions in runs:
                        for s in range(start, start + length):
                            cached[s] = positions
                else:
                    blob = self.con.execute(
                        "SELECT data FROM hchain WHERE term=? AND doc=?",
                        (term, doc)).fetchone()
                    self.mark("lookup")
                    body = unz(bytes(blob[0])) if blob else b""
                    self.stats["blobs"] += 1
                    self.stats["decoded_bytes"] += len(blob[0]) if blob else 0
                    base, i = [], 0
                    nvec, i = c.read_uvarint(body, i)
                    for _ in range(nvec):
                        s, i = c.read_uvarint(body, i)
                        k, i = c.read_uvarint(body, i)
                        positions, prevp = [], 0
                        for _ in range(k):
                            v, i = c.read_uvarint(body, i)
                            prevp += v
                            positions.append(prevp)
                        base.append((s, positions))
                    nd, i = c.read_uvarint(body, i)
                    deltas = []
                    for _ in range(nd):
                        s, i = c.read_uvarint(body, i)
                        k, i = c.read_uvarint(body, i)
                        added, prevp = [], 0
                        for _ in range(k):
                            v, i = c.read_uvarint(body, i)
                            prevp += v
                            added.append(prevp)
                        k, i = c.read_uvarint(body, i)
                        removed, prevp = [], 0
                        for _ in range(k):
                            v, i = c.read_uvarint(body, i)
                            prevp += v
                            removed.append(prevp)
                        deltas.append((s, added, removed))
                    self.mark("decompress")
                    # a delta chain is not a per-revision map: only checkpoints and changed
                    # revisions exist, so each requested revision is replayed from the
                    # nearest checkpoint at or before it
                    cached = {"base": dict(base), "deltas": deltas}
                if isinstance(cached, dict) and "base" in cached:
                    bases, deltas = cached["base"], cached["deltas"]
                    for seq in seqs:
                        starts = [b for b in bases if b <= seq]
                        if not starts:
                            continue
                        anchor = max(starts)
                        cur = set(bases[anchor])
                        for s, added, removed in deltas:
                            if anchor < s <= seq:
                                cur = (cur - set(removed)) | set(added)
                        self.stats["replay_steps"] += sum(1 for s, _a, _r in deltas
                                                          if anchor < s <= seq)
                        self.stats["max_replay"] = max(self.stats["max_replay"],
                                                       seq - anchor)
                        if cur:
                            out[(doc, seq)] = sorted(cur)
                if self.cache is not None:
                    from cache import charge_positions
                    self.stats["cache_misses"] += 1
                    if isinstance(cached, dict) and "base" in cached:
                        cost = charge_positions(cached, {
                            "positions": sum(len(v) for v in cached["base"].values()),
                            "lists": len(cached["base"])})
                    else:
                        cost = charge_positions(cached, {
                            "positions": sum(len(v) for v in cached.values()),
                            "lists": len(cached)})
                    self.cache.put(("H", term, doc), cached, cost)
            if mode in ("list", "runs"):
                for seq in seqs:
                    if seq in cached:
                        out[(doc, seq)] = cached[seq]
        return out

    def _term_chain(self, term, keys):
        """Per-term checkpointed chain (arm J): decode only this term's history."""
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        series = self._blob("SELECT data FROM chain WHERE term=?", (tid,),
                            lambda b: dec_term_chain(b) if b else {},
                            ("positions", {"positions": 0}), ("J", tid))
        out = {}
        for doc, seq in keys:
            per_doc = series.get(doc)
            if not per_doc:
                continue
            bases, deltas = per_doc
            starts = [s for s, _p in bases if s <= seq]
            if not starts:
                continue
            anchor = max(starts)
            cur = set(bases[starts.index(anchor)][1])
            for s, added, removed in deltas:
                if anchor < s <= seq:
                    cur = (cur - set(removed)) | set(added)
                    self.stats["replay_steps"] += 1
            self.stats["max_replay"] = max(self.stats["max_replay"], seq - anchor)
            if cur:
                out[(doc, seq)] = sorted(cur)
        return out

    def mode(self, doc, term):
        key = ("mode", doc, term)
        got = self.cache.get(key) if self.cache is not None else None
        if got is not None:
            return got
        row = self.con.execute("SELECT mode FROM mode WHERE doc=? AND term=?",
                               (doc, term)).fetchone()
        self.mark("lookup")
        val = row[0] if row else None
        if self.cache is not None:
            self.cache.put(key, val, 160)
        return val

    def _blocked(self, term, keys):
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        by_block = defaultdict(set)
        for doc, seq in keys:
            by_block[(doc, seq // self.block)].add(seq)
        out = {}
        for (doc, b), seqs in by_block.items():
            key = ("blk", doc, b)
            if self.cache is not None:
                got = self.cache.get(key)
                if got is not None:
                    self.stats["cache_hits"] += 1
                    self.mark("lookup")
                    vecs = got
                else:
                    vecs = None
            else:
                vecs = None
            if vecs is None:
                row = self.con.execute("SELECT data FROM blk WHERE doc=? AND blk=?",
                                       (doc, b)).fetchone()
                self.mark("lookup")
                body = unz(bytes(row[0])) if row else b""
                self.stats["blobs"] += 1
                self.stats["decoded_bytes"] += len(row[0]) if row else 0
                self.stats["blocks"] += 1
                vecs, i = {}, 0
                n, i = c.read_uvarint(body, i)
                for _ in range(n):
                    seq, i = c.read_uvarint(body, i)
                    k, i = c.read_uvarint(body, i)
                    terms, last = {}, 0
                    for _ in range(k):
                        d, i = c.read_uvarint(body, i)
                        last += d
                        np, i = c.read_uvarint(body, i)
                        positions, prev = [], 0
                        for _ in range(np):
                            v, i = c.read_uvarint(body, i)
                            prev += v
                            positions.append(prev)
                        terms[last] = positions
                    vecs[seq] = terms
                self.mark("decompress")
                if self.cache is not None:
                    from cache import charge_vector
                    self.stats["cache_misses"] += 1
                    self.cache.put(key, vecs, charge_vector(vecs, {"terms": len(vecs)}) + 8)
            for seq in seqs:
                vec = vecs.get(seq) or {}
                if tid in vec:
                    out[(doc, seq)] = vec[tid]
        return out

    # -- tf / phrase -------------------------------------------------
    def tf_header_map(self, term, keys):
        """Exact tf from the per-revision frequency header, without decoding positions."""
        tid = self.term_of.get(term) if isinstance(term, bytes) else term
        if tid is None:
            return {}
        out = {}
        by_doc = defaultdict(list)
        for doc, seq in keys:
            by_doc[doc].append(seq)
        for doc, seqs in by_doc.items():
            for seq in seqs:
                key = ("tf", doc, seq)
                got = self.cache.get(key) if self.cache is not None else None
                if got is None:
                    row = self.con.execute("SELECT data FROM tfvec WHERE doc=? AND seq=?",
                                           (doc, seq)).fetchone()
                    self.mark("lookup")
                    got = dict(dec_tfvec(bytes(row[0]))) if row else {}
                    self.stats["blobs"] += 1
                    self.stats["decoded_bytes"] += len(row[0]) if row else 0
                    self.mark("decompress")
                    if self.cache is not None:
                        from cache import charge_vector
                        self.cache.put(key, got, charge_vector(got, {"terms": len(got)}))
                if tid in got:
                    out[(doc, seq)] = got[tid]
        return out

    def count_phrase(self, phrase_ids, keys):
        """Exact phrase counts from positions; no source verification by construction."""
        lists = [self.positions(t, keys) for t in phrase_ids]
        out = {}
        if not lists or not lists[0]:
            return out
        for key, first in lists[0].items():
            others = []
            missing = False
            for m in lists[1:]:
                v = m.get(key)
                if v is None:
                    missing = True
                    break
                others.append(set(v))
            if missing:
                continue
            n = 0
            for p in first:
                if all((p + i + 1) in others[i] for i in range(len(others))):
                    n += 1
            if n:
                out[key] = n
        return out


# ---------------------------------------------------------------- verification
def verify_all(corpus, index_path, keys=None):
    """Every position list the index can return must equal the independent oracle.

    Per-revision-vector arms are verified through `vector`, which is the exact path their
    query uses; term-list arms are verified term by term across all revisions.
    """
    docs = A.load_corpus(corpus)
    _ids, oracle, _token_of, _term_of = oracle_positions(docs)
    idx = PosIndex(index_path)
    keys = sorted(keys or oracle)
    diffs = checked = bad_sort = 0

    def check(key, term, have):
        nonlocal diffs, checked, bad_sort
        want = oracle[key].get(term, [])
        checked += 1
        if have != want:
            diffs += 1
        if have != sorted(have) or len(have) != len(set(have)):
            bad_sort += 1

    if idx.arm in ("D", "E", "F", "G"):
        for key in keys:
            vec = idx.vector(*key)
            got = {t: p for t, p in vec.items() if p}
            want = {t: p for t, p in oracle[key].items() if p}
            checked += 1
            if got != want:
                diffs += 1
    elif idx.arm == "H":
        for doc in sorted({d for d, _s in keys}):
            dkeys = {k for k in keys if k[0] == doc}
            terms = set().union(*[set(oracle[k]) for k in dkeys]) if dkeys else set()
            for term in sorted(terms):
                got = idx.positions(term, dkeys)
                for key in sorted(dkeys):
                    check(key, term, got.get(key, []))
    else:
        allkeys = set(keys)
        for term in sorted(idx.token_of):
            got = idx.positions(term, allkeys)
            for key in keys:
                check(key, term, got.get(key, []))
    idx.close()
    return dict(arm=None, checked=checked, diffs=diffs, unsorted=bad_sort,
                ok=diffs == 0 and bad_sort == 0)


def verify_phrases(corpus, index_path, phrases, cutoffs):
    """Exact overlapping phrase counts from positions vs counts from the oracle lists."""
    docs = A.load_corpus(corpus)
    ids, by_rev, token_of, term_of = oracle_positions(docs)
    idx = PosIndex(index_path)
    last = {doc: len(rows) - 1 for doc, rows in docs.items()}
    out = []
    for phrase in phrases:
        pids = [term_of.get(t) for t in phrase]
        for cutoff in cutoffs:
            active = {(doc, min(cutoff, last[doc])) for doc in docs}
            got = idx.count_phrase(pids, active) if all(
                p is not None for p in pids) else {}
            want = {}
            for key in active:
                lists = [set(by_rev[key].get(term_of[t], [])) for t in phrase]
                if not all(lists):
                    continue
                n = sum(1 for p in lists[0]
                        if all((p + i + 1) in lists[i + 1]
                               for i in range(len(lists) - 1)))
                if n:
                    want[key] = n
            out.append(dict(phrase="/".join(t.decode() for t in phrase),
                            cutoff=cutoff, match=(got == want), got=len(got),
                            want=len(want), occurrences=sum(got.values())))
    idx.close()
    return out


def dec_term_chain(blob):
    """{doc: ([(seq, positions)], [(seq, added, removed)])}."""
    body = unz(blob)
    ndocs, i = c.read_uvarint(body, 0)
    out, doc = {}, 0
    for _ in range(ndocs):
        d, i = c.read_uvarint(body, i)
        doc += d
        nbase, i = c.read_uvarint(body, i)
        bases, last_seq = [], 0
        for _ in range(nbase):
            ds, i = c.read_uvarint(body, i)
            last_seq += ds
            k, i = c.read_uvarint(body, i)
            positions, prev = [], 0
            for _ in range(k):
                v, i = c.read_uvarint(body, i)
                prev += v
                positions.append(prev)
            bases.append((last_seq, positions))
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
        out[doc] = (bases, deltas)
    return out


def component_bytes(path):
    """Payload bytes per table, for the storage ledger."""
    con = sqlite3.connect("file:%s?mode=ro" % Path(path).resolve(), uri=True)
    out = {}
    for name, in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        cols = [r[1] for r in con.execute('PRAGMA table_info("%s")' % name)]
        blob = [c for c in cols if c in ("data", "token")]
        total = 0
        for col in blob:
            total += con.execute('SELECT COALESCE(SUM(LENGTH("%s")),0) FROM "%s"'
                                 % (col, name)).fetchone()[0] or 0
        out[name] = total
    con.close()
    return out


def main():
    import argparse
    import json
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--tf-header", action="store_true")
    a = ap.parse_args()
    out = Path(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    report = dict(corpus=Path(a.corpus).stem, arms={})
    for arm in a.arms.split(","):
        stats = build(a.corpus, out / ("pos-%s.sqlite" % arm), arm,
                      tf_header=a.tf_header)
        stats["components"] = component_bytes(out / ("pos-%s.sqlite" % arm))
        report["arms"][arm] = stats
        print(arm, stats["bytes"], flush=True)
    (out / ("positions-%s.json" % report["corpus"])).write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
