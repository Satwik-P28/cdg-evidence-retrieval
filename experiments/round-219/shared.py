"""R219B: one shared document-level edit transformation, reused by every term.

The idea under test: when a revision inserts or deletes tokens, *every* term occurrence
after the edit point moves by the same offset.  Storing that movement once per document
revision, instead of once per term occurrence, should remove most of the positional delta
volume -- provided the exceptions (occurrences inside inserted/replaced regions) stay
small and the records are actually smaller on disk.

A transformation is derived from the token alignment of (previous revision, current
revision):

    equal   (i, j, n)   tokens [i, i+n) in the parent are tokens [j, j+n) in the child
    delete  [i, i+n)    parent tokens with no child image
    insert  [j, j+n)    child tokens with no parent image
    replace [i,i+n)->[j,j+m)

so the child image of a parent position `p` is `j + (p - i)` for the equal block that
contains `p`; a parent position outside every equal block is deleted, and a child position
outside every equal child range is an addition the term must store separately.

Reconstruction from a checkpoint list is therefore

    positions(child) = sorted(image(positions(parent)) + additions)

and it is exact: equal blocks are disjoint and order-preserving, so the image is a set of
distinct child positions, disjoint from the added positions.

Nothing here is trusted: `verify` recomputes the child position lists from the real token
streams and raises on any difference, and the test suite compares against an independent
oracle.
"""
import bisect
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
c = A.c


def alignment(prev_ids, cur_ids):
    """[(parent_start, child_start, length)] for the equal blocks, ascending."""
    ops = c.opcodes(prev_ids, cur_ids)
    blocks, child_len = [], len(cur_ids)
    for tag, i1, i2, j1, _j2 in ops:
        if tag == "equal" and i2 > i1:
            blocks.append((i1, j1, i2 - i1))
    return blocks, child_len


def added_ranges(prev_ids, cur_ids):
    """Child ranges with no parent image, from the same alignment."""
    ops = c.opcodes(prev_ids, cur_ids)
    return [(j1, j2) for tag, _i1, _i2, j1, j2 in ops if tag != "equal"]


def image(blocks, positions):
    """Child positions for the parent positions that survive, ascending."""
    if not blocks:
        return []
    starts = [b[0] for b in blocks]
    out = []
    for p in positions:
        k = bisect.bisect_right(starts, p) - 1
        while k >= 0:
            ps, cs, n = blocks[k]
            if ps <= p < ps + n:
                out.append(cs + (p - ps))
                break
            if p >= ps + n:
                break
            k -= 1
    return out


def derived(blocks, positions):
    """Child positions implied by the parent list (image), before additions."""
    return image(blocks, positions)


def in_ranges(ranges, p):
    for lo, hi in ranges:
        if p < lo:
            return False
        if p < hi:
            return True
    return False


def additions(ranges, positions):
    return [p for p in positions if in_ranges(ranges, p)]


def apply(blocks, parent_positions, added_positions):
    """Exact child list: the mapped parent list plus the occurrences in inserted regions."""
    merged = sorted(set(derived(blocks, parent_positions)).union(added_positions))
    return merged


def verify(blocks, added, parent_positions, child_positions):
    got = apply(blocks, parent_positions, added)
    if got != list(child_positions):
        raise ValueError("shared transformation mismatch")
    if got != sorted(got) or len(got) != len(set(got)):
        raise ValueError("position list is not strictly ascending")


# ---------------------------------------------------------------- encoding
def u(n):
    return c.uvarint(n)


def encode_transform(blocks, child_len):
    """nblocks, child_len, then (parent delta, child delta, length)."""
    body = bytearray(u(len(blocks)) + u(child_len))
    last_p = last_c = 0
    for ps, cs, n in blocks:
        body += u(ps - last_p) + u(cs - last_c) + u(n)
        last_p, last_c = ps, cs
    return bytes(body)


def decode_transform(body):
    n, i = c.read_uvarint(body, 0)
    child_len, i = c.read_uvarint(body, i)
    blocks, last_p, last_c = [], 0, 0
    for _ in range(n):
        dp, i = c.read_uvarint(body, i)
        dc, i = c.read_uvarint(body, i)
        ln, i = c.read_uvarint(body, i)
        last_p += dp
        last_c += dc
        blocks.append((last_p, last_c, ln))
    return blocks, child_len


def encode_vector(pairs):
    """[(term, positions)] ascending by term."""
    body = bytearray(u(len(pairs)))
    last = 0
    for term, positions in pairs:
        body += u(term - last) + u(len(positions))
        last = term
        prev = 0
        for p in positions:
            body += u(p - prev)
            prev = p
    return bytes(body)


def decode_vector(body):
    n, i = c.read_uvarint(body, 0)
    out, last = [], 0
    for _ in range(n):
        d, i = c.read_uvarint(body, i)
        last += d
        k, i = c.read_uvarint(body, i)
        positions, prev = [], 0
        for _ in range(k):
            v, i = c.read_uvarint(body, i)
            prev += v
            positions.append(prev)
        out.append((last, positions))
    return out


def encode_exceptions(items):
    """[(term, added_positions)] for one revision."""
    return encode_vector(items)


def decode_exceptions(body):
    return decode_vector(body)


# ---------------------------------------------------------------- build helpers
def token_ids(docs):
    """{ (doc, seq): [token ids] } and the token/term dictionaries, in one pass."""
    token_of, term_of = {}, {}
    ids = {}
    for doc in sorted(docs):
        for seq, (_sha, raw) in enumerate(docs[doc]):
            row = []
            for token in (t[2] for t in c.tokenize(raw)):
                t = term_of.get(token)
                if t is None:
                    t = term_of[token] = len(term_of)
                    token_of[t] = token
                row.append(t)
            ids[(doc, seq)] = row
    return ids, token_of, term_of


def positions_by_revision(ids):
    """{ (doc, seq): {term: [positions]} } from the token id stream."""
    out = {}
    for key, row in ids.items():
        by_term = {}
        for p, term in enumerate(row):
            by_term.setdefault(term, []).append(p)
        out[key] = by_term
    return out


def build_transforms(ids):
    """{ (doc, seq): (blocks, child_len, added_ranges) } for seq >= 1."""
    out = {}
    for doc in sorted({d for d, _s in ids}):
        last = max(s for d, s in ids if d == doc)
        for seq in range(1, last + 1):
            prev, cur = ids[(doc, seq - 1)], ids[(doc, seq)]
            ops = c.opcodes(prev, cur)
            blocks = [(i1, j1, i2 - i1) for tag, i1, i2, j1, _j2 in ops
                      if tag == "equal" and i2 > i1]
            ranges = [(j1, j2) for tag, _i1, _i2, j1, j2 in ops
                      if tag != "equal" and j2 > j1]
            out[(doc, seq)] = (blocks, len(cur), ranges)
    return out
