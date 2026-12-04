"""R300 positional gap cursor, adapted verbatim from the pinned research tree.

Provenance
----------
Source: ``experiments/round-300/cursor_control.py`` at pinned commit
``4e2d49657c86eef2c0b38aaef866523b313f82c7``.  The encoder, reader, validation
and counting logic below are the historical implementation; only the module
header and the ``counts_for`` helper were added.  This is the positional
baseline that does not require construction-time token arrays during queries.

Known feature boundary: the cursor stores no source bytes, no spans and no
revision manifest, so the benchmark arm adds an equivalent source pack and
digest manifest and reports those bytes separately.  Its counts cover
overlapping occurrences exactly.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict


def uvarint(n):
    if not 0 <= n < 2**63:
        raise ValueError("varint out of range")
    out = bytearray()
    while n >= 128:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def encode_body(docs):
    postings = defaultdict(dict)
    for v, doc in enumerate(docs, 1):
        for pos, token in enumerate(doc):
            postings[token].setdefault(v, []).append(pos)
    out = bytearray(uvarint(len(postings)))
    for token, versions in sorted(postings.items()):
        raw = token.encode("utf8")
        out += uvarint(len(raw)) + raw + uvarint(len(versions))
        for v, pos in sorted(versions.items()):
            prev = -1
            gaps = bytearray()
            for p in pos:
                gaps += uvarint(p - prev - 1)
                prev = p
            out += uvarint(v) + uvarint(len(gaps)) + gaps
    return bytes(out)


class Reader:
    def __init__(self, data):
        self.data, self.i = data, 0

    def u(self):
        start = self.i
        n = shift = 0
        while True:
            if self.i >= len(self.data) or shift >= 63:
                raise ValueError("truncated/overflow varint")
            b = self.data[self.i]
            self.i += 1
            n |= (b & 127) << shift
            if b < 128:
                if self.data[start : self.i] != uvarint(n):
                    raise ValueError("noncanonical varint")
                return n
            shift += 7

    def take(self, n):
        if n > len(self.data) - self.i:
            raise ValueError("truncated record")
        out = self.data[self.i : self.i + n]
        self.i += n
        return out


class GapCursor:
    def __init__(self, body, lengths, bitset_threshold=None):
        self.lengths = tuple(lengths)
        self.post = {}
        self.bits = {}
        r = Reader(body)
        prev_token = None
        for _ in range(r.u()):
            token = r.take(r.u()).decode("utf8")
            if prev_token is not None and token <= prev_token:
                raise ValueError("unsorted token")
            prev_token = token
            versions = {}
            prev_v = 0
            for _ in range(r.u()):
                v = r.u()
                if not prev_v < v <= len(self.lengths):
                    raise ValueError("invalid version")
                prev_v = v
                g = Reader(r.take(r.u()))
                pos = []
                p = -1
                while g.i < len(g.data):
                    p += g.u() + 1
                    if p >= self.lengths[v - 1]:
                        raise ValueError("position out of range")
                    pos.append(p)
                if not pos:
                    raise ValueError("empty posting")
                versions[v - 1] = tuple(pos)
                if bitset_threshold is not None and len(pos) >= bitset_threshold:
                    self.bits[token, v - 1] = sum(1 << p for p in pos)
            self.post[token] = versions
        if r.i != len(body):
            raise ValueError("trailing bytes")

    def starts(self, phrase):
        """Exact start positions per version (used for span reconstruction)."""
        out = [[] for _ in self.lengths]
        if not phrase:
            return out
        maps = [self.post.get(t, {}) for t in phrase]
        if any(not m for m in maps):
            return out
        if len(maps) == 1:
            for v, p in maps[0].items():
                out[v] = list(p)
            return out
        for v in min(maps, key=len):
            if any(v not in m for m in maps):
                continue
            lists = [m[v] for m in maps]
            j = min(range(len(lists)), key=lambda k: len(lists[k]))
            rest = [(k - j, p) for k, p in enumerate(lists) if k != j]
            for x in lists[j]:
                for d, p in rest:
                    i = bisect_left(p, x + d)
                    if i == len(p) or p[i] != x + d:
                        break
                else:
                    out[v].append(x - j)
        return out

    def counts(self, phrase):
        out = [0] * len(self.lengths)
        if not phrase:
            return out
        maps = [self.post.get(t, {}) for t in phrase]
        if len(maps) == 1:
            for v, p in maps[0].items():
                out[v] = len(p)
            return out
        for v in min(maps, key=len):
            if any(v not in m for m in maps):
                continue
            if self.bits and all((t, v) in self.bits for t in phrase):
                b = self.bits[phrase[0], v]
                for j, t in enumerate(phrase[1:], 1):
                    b &= self.bits[t, v] >> j
                out[v] = b.bit_count()
                continue
            lists = [m[v] for m in maps]
            j = min(range(len(lists)), key=lambda k: len(lists[k]))
            rest = [(k - j, p) for k, p in enumerate(lists) if k != j]
            for x in lists[j]:
                for d, p in rest:
                    i = bisect_left(p, x + d)
                    if i == len(p) or p[i] != x + d:
                        break
                else:
                    out[v] += 1
        return out


def counts_for(body, lengths, phrase, bitset_threshold=None):
    """Convenience wrapper used by the benchmark arm."""
    return GapCursor(body, lengths, bitset_threshold).counts(phrase)
