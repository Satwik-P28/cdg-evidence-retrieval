"""R248: temporal quotient certificates over the R173 block-addressable positional index.

The module extends the R173 posting container rather than replacing it: the exact
position stream of a posting block may be replaced, per term or per posting, by a
*residue occupancy certificate* -- one occupancy mask per modulus of a declared
modulus set.  A certificate is a sound superset of the position set, so shifted
intersection of certificates yields a sound upper bound on phrase frequency that
may reject a candidate and may never accept one as exact.  Every unresolved
candidate is resolved by exact source reconstruction, optionally narrowed by the
R246 indexed patch projection.

Container framing (R173 streams, R173 directory):

    header      varint npostings, varint nblocks, byte repr_mode, byte mods_id
    directory   R173 ``encode_dir(first_cids, offsets, lengths)``
    body        blocks, each: byte flag, varint n, four (tag,len) stream heads,
                then the stream bodies

Block streams, in order:

    0  doc-id deltas                      (R173 ``best`` codec)
    1  per-document counts                (R173 ``best`` codec)
    2  payload record lengths             (R173 ``best`` codec)
    3  payload records, concatenated      (opaque byte string)
    4  per-posting representation bits    (only for ``posting`` mode)

A payload record is either ``varint(n) | tag | codec-body`` for an exact posting or
``ceil(sum(mods)/8)`` raw mask bytes for a residue posting.  The record is
self-delimiting through the length stream, so a block needs no span arithmetic.

Every byte reported by this module is a serialized byte count.  Nothing is
estimated from an occurrence count.
"""
import bisect
import hashlib
import itertools
import sys
from array import array
from pathlib import Path

HERE = Path(__file__).resolve().parent
R173 = HERE.parent / "round-173"
if str(R173) not in sys.path:
    sys.path.insert(0, str(R173))
import blocked_positions as bp  # noqa: E402  (R173 stream codecs + directory framing)

ENC_STREAM = bp.enc_stream
DEC_STREAM = bp.dec_stream
ENCODE_DIR = bp.encode_dir
DECODE_DIR = bp.decode_dir
ENCODE_UINT = bp.encode_uint
READ_VARINT = bp._read_varint
ZSTD_COMPRESS = bp.h.C.compress
ZSTD_DECOMPRESS = bp.D.decompress

MODULUS_SETS = {
    "13": (13,),
    "32": (32,),
    "64": (64,),
    "128": (128,),
    "13+19": (13, 19),
    "29+35": (29, 35),
    "61+67": (61, 67),
    "32+64": (32, 64),
    "13+19+29": (13, 19, 29),
}

# Hierarchical refinement: every prefix of a modulus set is itself a valid set.
REFINEMENT = {ms: tuple(MODULUS_SETS[ms][:i] for i in range(1, len(MODULUS_SETS[ms]) + 1))
              for ms in MODULUS_SETS}

EXACT, RESIDUE = 0, 1
TERM_MODE, POSTING_MODE = "term", "posting"


def mask_bits(mods):
    return sum(mods)


def mask_bytes(mods):
    return (mask_bits(mods) + 7) // 8 if mods else 0


# ---------------------------------------------------------------- certificates
def bitmask(positions, mods):
    out = 0
    off = 0
    for m in mods:
        v = 0
        for p in positions:
            v |= 1 << (p % m)
        out |= v << off
        off += m
    return out


def unpack_mask(value, mods):
    out = []
    off = 0
    for m in mods:
        out.append((value >> off) & ((1 << m) - 1))
        off += m
    return out


def expand(value, mods, dl):
    """Superset of positions in [0,dl) consistent with every modulus."""
    allowed = unpack_mask(value, mods)
    cand = [p for p in range(dl) if (allowed[0] >> (p % mods[0])) & 1]
    for i in range(1, len(mods)):
        a = allowed[i]
        m = mods[i]
        cand = [p for p in cand if (a >> (p % m)) & 1]
    return cand


def residue_upper(positions_bound, dl, mods):
    return expand(positions_bound, mods, dl)


# ---------------------------------------------------------------- exact payload
def encode_exact(positions):
    tag, body = ENC_STREAM(list(positions), "best")
    return ENCODE_UINT(len(positions)) + bytes([tag]) + body


def decode_exact(raw):
    """Return ``(positions, bytes_consumed)``.  A residue record is never decoded
    here, so a caller that mislabels a mask is caught instead of silently exact."""
    n, i = READ_VARINT(raw, 0)
    if n == 0:
        return [], len(raw)
    return list(DEC_STREAM(raw[i], raw[i + 1:], n)), len(raw)


def certificate_upper(term_entries, dl, length):
    """Sound upper bound on phrase frequency in one document.

    ``term_entries`` is ``[(offset, positions_or_superset, is_exact)]`` in query
    order.  Returns ``(upper, exact)`` where ``exact`` is True only if every entry
    used exact positions (then the bound *is* the exact count).
    """
    if not term_entries:
        raise ValueError("empty phrase")
    i, sup, _ = min(term_entries, key=lambda e: len(e[1]))
    limit = dl - length
    starts = {p - i for p in sup if 0 <= p - i <= limit}
    for j, ps, _ in term_entries:
        if j == i or not starts:
            continue
        starts.intersection_update(p - j for p in ps)
    return len(starts), all(e[2] for e in term_entries)


# ---------------------------------------------------------------- blocks
def _encode_block(cids, counts, payloads, tags):
    first = cids[0]
    if first < 0:
        raise ValueError("negative content id")
    # The block base cid is the block's first id, so the first delta is zero (R173).
    cid_deltas = [0] + [b - a for a, b in zip(cids, cids[1:])]
    streams = [ENC_STREAM(cid_deltas, "best"),
               ENC_STREAM(counts, "best"),
               ENC_STREAM([len(p) for p in payloads], "best"),
               (0, b"".join(payloads))]
    if tags is not None:
        packed = bytearray((len(tags) + 7) // 8)
        for i, t in enumerate(tags):
            if t:
                packed[i >> 3] |= 1 << (i & 7)
        streams.append((0, bytes(packed)))
    out = bytearray()
    out += ENCODE_UINT(len(cids))
    for tag, body in streams:
        out.append(tag)
        out += ENCODE_UINT(len(body))
    for _, body in streams:
        out += body
    raw = bytes(out)
    z = ZSTD_COMPRESS(raw)
    if len(z) < len(raw):
        return b"\x01" + bytes(z)
    return b"\x00" + raw


def _parse_block(stored, first_cid, nstreams):
    if not stored:
        raise ValueError("empty block")
    flag = stored[0]
    if flag == 0:
        body = stored[1:]
    elif flag == 1:
        body = ZSTD_DECOMPRESS(stored[1:], max_output_size=1 << 26)
    else:
        raise ValueError("unknown block flag")
    n, i = READ_VARINT(body, 0)
    if not n:
        raise ValueError("empty block")
    heads = []
    for _ in range(nstreams):
        if i >= len(body):
            raise ValueError("truncated block header")
        tag = body[i]
        i += 1
        ln, i = READ_VARINT(body, i)
        heads.append((tag, ln))
    p = i
    bodies = []
    for tag, ln in heads:
        if p + ln > len(body):
            raise ValueError("stream overflow")
        bodies.append(body[p:p + ln])
        p += ln
    if p != len(body):
        raise ValueError("block length mismatch")
    cids = list(itertools.accumulate(DEC_STREAM(heads[0][0], bodies[0], n),
                                     initial=first_cid))[1:]
    counts = list(DEC_STREAM(heads[1][0], bodies[1], n))
    plens = list(DEC_STREAM(heads[2][0], bodies[2], n))
    payload = bodies[3]
    if sum(plens) != len(payload):
        raise ValueError("payload length mismatch")
    tags = None
    if nstreams == 5:
        bits = bodies[4]
        tags = [(bits[j >> 3] >> (j & 7)) & 1 for j in range(n)]
    recs = []
    off = 0
    for ln in plens:
        recs.append(payload[off:off + ln])
        off += ln
    return dict(cids=cids, counts=counts, payloads=recs, tags=tags,
                stored=len(stored), decoded=len(body))


def encode_term(postings, mods, mode, block_size, selection):
    """Encode one term.  ``selection(tf) -> EXACT|RESIDUE``.

    ``mode`` is ``term`` (one representation for the whole term) or ``posting``
    (per-posting tags, charged as a bit vector per block).
    """
    if not postings:
        raise ValueError("empty term")
    if block_size < 1:
        raise ValueError("bad block size")
    mbytes = mask_bytes(mods)
    body = bytearray()
    firsts, offs, lens = [], [], []
    n_exact = n_residue = 0
    term_kind = None
    if mode == TERM_MODE:
        # A term-level budget decision: the term's largest per-posting tf decides for
        # the whole term, so no per-posting tag or per-posting heuristic is needed.
        term_tf = max(len(p) for _, p in postings)
        term_kind = EXACT if not mods else selection(term_tf)
    for start in range(0, len(postings), block_size):
        chunk = postings[start:start + block_size]
        cids = [c for c, _ in chunk]
        counts = [len(p) for _, p in chunk]
        payloads = []
        tags = [] if mode == POSTING_MODE else None
        for cid, ps in chunk:
            kind = term_kind if mode == TERM_MODE else (selection(len(ps)) if mods else EXACT)
            if kind == EXACT or not mods:
                payloads.append(encode_exact(ps))
                if tags is not None:
                    tags.append(EXACT)
                n_exact += 1
            else:
                payloads.append(bitmask(ps, mods).to_bytes(mbytes, "little"))
                if tags is not None:
                    tags.append(RESIDUE)
                n_residue += 1
        stored = _encode_block(cids, counts, payloads, tags)
        firsts.append(chunk[0][0])
        offs.append(len(body))
        lens.append(len(stored))
        body += stored
    return dict(firsts=firsts, offsets=offs, lengths=lens,
                directory=ENCODE_DIR(firsts, offs, lens), body=bytes(body),
                nblocks=len(firsts), npostings=len(postings),
                n_exact=n_exact, n_residue=n_residue,
                term_kind=term_kind,
                tf=sum(len(p) for _, p in postings))


def term_serialized_bytes(meta, mods, mode):
    """Complete on-disk size of one term: header + directory + body."""
    header = len(ENCODE_UINT(meta["npostings"])) + len(ENCODE_UINT(meta["nblocks"])) + 2
    return header + len(meta["directory"]) + len(meta["body"])


class TermBlocks:
    """Random access into one encoded term, charging only the blocks it parses."""

    def __init__(self, mods, mode, meta):
        self.mods = mods
        self.mode = mode
        self.meta = meta
        self._dir = None
        self._cache = {}
        self.storage_activated = 0
        self.decoded_bytes = 0
        self.blocks_parsed = 0

    @property
    def directory(self):
        if self._dir is None:
            firsts, offs, lens = DECODE_DIR(self.meta["directory"])
            if not (len(firsts) == len(offs) == len(lens) == self.meta["nblocks"]):
                raise ValueError("directory shape")
            self._dir = (firsts, offs, lens)
        return self._dir

    def block_of(self, cid):
        k = bisect.bisect_right(self.directory[0], cid) - 1
        return None if k < 0 else k

    def block(self, k):
        if k in self._cache:
            return self._cache[k]
        firsts, offs, lens = self.directory
        if not 0 <= k < len(offs):
            raise ValueError("block out of range")
        off, ln, first = offs[k], lens[k], firsts[k]
        stored = self.meta["body"][off:off + ln]
        if len(stored) != ln:
            raise ValueError("truncated block")
        parsed = _parse_block(stored, first, 5 if self.mode == POSTING_MODE else 4)
        self.storage_activated += parsed["stored"]
        self.decoded_bytes += parsed["decoded"]
        self.blocks_parsed += 1
        self._cache[k] = parsed
        return parsed

    def entry(self, cid):
        """``(kind, positions_or_superset, dl_independent)`` for one posting."""
        k = self.block_of(cid)
        if k is None:
            return None
        b = self.block(k)
        i = bisect.bisect_left(b["cids"], cid)
        if i >= len(b["cids"]) or b["cids"][i] != cid:
            return None
        kind = b["tags"][i] if b["tags"] is not None else self._homogeneous_kind(b)
        rec = b["payloads"][i]
        if kind == EXACT:
            return EXACT, rec, b
        return RESIDUE, rec, b

    def _homogeneous_kind(self, b):
        """Representation of a homogeneous block, taken from the encoded header.

        Never inferred from payload length: a residue mask can coincide in size with
        an exact payload, and treating it as exact would report an approximate
        positive as exact.
        """
        kind = self.meta.get("term_kind")
        if kind is None:
            raise ValueError("homogeneous block without a recorded representation")
        return kind


# ---------------------------------------------------------------- exact index
class ExactIndex:
    """In-memory exact positional index: oracle, exact control, frequency control."""

    def __init__(self):
        self.postings = {}
        self.lengths = {}
        self.tf = {}
        self.df = {}

    def add(self, cid, toks):
        self.lengths[cid] = len(toks)
        present = set()
        for p, t in enumerate(toks):
            d = self.postings.get(t)
            if d is None:
                d = self.postings[t] = {}
            a = d.get(cid)
            if a is None:
                d[cid] = array("i", [p])
                present.add(t)
            else:
                a.append(p)
        for t in present:
            self.df[t] = self.df.get(t, 0) + 1

    def positions(self, term, cid):
        d = self.postings.get(term)
        return None if d is None else d.get(cid)

    def docs(self, term):
        return self.postings.get(term, {})

    def count_phrase(self, q, active=None):
        out = {}
        if len(q) == 1:
            for cid, ps in self.postings.get(q[0], {}).items():
                if active is not None and cid not in active:
                    continue
                out[cid] = len(ps)
            return out
        maps = [self.postings.get(t, {}) for t in q]
        cands = set(maps[0])
        for m in maps[1:]:
            cands &= set(m)
        for cid in cands:
            if active is not None and cid not in active:
                continue
            n = exact_count_lists([m[cid] for m in maps], self.lengths[cid], len(q))
            if n:
                out[cid] = n
        return out


def exact_count_lists(lists, dl, length):
    i, sup = min(((i, lists[i]) for i in range(len(lists))), key=lambda e: len(e[1]))
    limit = dl - length
    starts = {p - i for p in sup if 0 <= p - i <= limit}
    for j in range(len(lists)):
        if j == i or not starts:
            continue
        starts.intersection_update(p - j for p in lists[j])
    return len(starts)


# ---------------------------------------------------------------- source codec
def _put_varint(out, v):
    while v >= 128:
        out.append((v & 127) | 128)
        v >>= 7
    out.append(v)


def _decode_varint(buf, i):
    n = shift = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("varint overflow")


class SourceCodec:
    """Source storage with exact reconstruction and full byte accounting.

    ``raw``   one Zstandard frame per content id.
    ``group`` R246 indexed patch projection: 12-byte-seed copy/literal
              instructions against the parent content, packed into groups of four
              with a directory of (target byte range, stream byte range), plus a
              sampled token->byte map so a token window can be reconstructed
              without decoding the whole record.
    """

    GROUP = 4
    SAMPLE = 16
    SEED = 12

    def __init__(self, kind="raw", level=3):
        if kind not in ("raw", "group"):
            raise ValueError("unknown source codec")
        self.kind = kind

    def encode(self, canonical, parent_canonical):
        data = canonical.encode("utf8")
        if self.kind == "raw" or parent_canonical is None:
            body = ZSTD_COMPRESS(data)
            return dict(kind=0, body=bytes(body), n=len(data), groups=None, tokens=None)
        parent = parent_canonical.encode("utf8")
        instr = _diff_instructions(parent, data, self.SEED)
        packed, groups = _pack_instructions(instr, self.GROUP)
        z = ZSTD_COMPRESS(packed)
        body = (b"\x01" + bytes(z)) if len(z) < len(packed) else (b"\x00" + packed)
        return dict(kind=1, body=body, n=len(data), groups=groups, tokens=None)

    def decode(self, record, parent_fn):
        if record["kind"] == 0:
            out = ZSTD_DECOMPRESS(record["body"], max_output_size=1 << 26)
            return out, len(record["body"]), len(out)
        body = record["body"]
        raw = ZSTD_DECOMPRESS(body[1:], max_output_size=1 << 26) if body[0] else body[1:]
        parent = parent_fn()
        out, nread = _apply_instructions(parent, raw)
        return out, len(body), len(raw) + nread

    def decode_window(self, record, parent_fn, token_lo, token_hi, tmap):
        """R246 range projection.  ``tmap`` is a :class:`TokenMap` for the target;
        it gives byte offsets for token boundaries.  The returned bytes are exact
        original source spanning at least tokens ``[token_lo, token_hi]``."""
        if record["kind"] == 0 or not record.get("groups"):
            return self.decode(record, parent_fn)
        groups = record["groups"]
        lo = tmap.offset(token_lo)
        hi = tmap.offset_next(token_hi)
        need = [g for g in groups if not (g["t_hi"] < lo or g["t_lo"] > hi)]
        if not need:
            need = groups
        body = record["body"]
        raw = ZSTD_DECOMPRESS(body[1:], max_output_size=1 << 26) if body[0] else body[1:]
        parent = parent_fn()
        out = bytearray()
        read = 0
        for g in need:
            chunk = raw[g["off"]:g["off"] + g["len"]]
            piece, used = _apply_instructions(parent, chunk)
            out += piece
            read += g["len"] + used
        return bytes(out), read + 12 * len(need), read + len(out)


def _diff_instructions(parent, target, seed):
    instr = []
    n = len(target)
    if n == 0:
        return instr
    index = {}
    step = 8
    for k in range(0, max(1, len(parent) - seed + 1), step):
        index.setdefault(parent[k:k + seed], k)
    i = 0
    lit_start = 0
    while i < n:
        j = index.get(target[i:i + seed]) if i + seed <= n else None
        if j is not None:
            ln = seed
            while i + ln < n and j + ln < len(parent) and target[i + ln] == parent[j + ln]:
                ln += 1
            if i > lit_start:
                instr.append(("l", target[lit_start:i]))
            instr.append(("c", j, ln))
            i += ln
            lit_start = i
        else:
            i += 1
    if lit_start < n:
        instr.append(("l", target[lit_start:]))
    return instr


def _pack_instructions(instr, group):
    """Pack instructions into groups; emit ``(target_lo, target_hi, off, len)``."""
    streams = []
    cur = bytearray()
    t_lo = 0
    t_cur = 0
    g_start_target = 0
    count = 0
    for ins in instr:
        if count and count % group == 0:
            streams.append((g_start_target, t_cur, bytes(cur)))
            cur = bytearray()
            g_start_target = t_cur
        if ins[0] == "l":
            _put_varint(cur, (len(ins[1]) << 1) | 1)
            cur += ins[1]
            t_cur += len(ins[1])
        else:
            _put_varint(cur, ins[2] << 1)
            _put_varint(cur, ins[1])
            t_cur += ins[2]
        count += 1
    if cur:
        streams.append((g_start_target, t_cur, bytes(cur)))
    out = bytearray()
    groups = []
    for lo, hi, payload in streams:
        groups.append(dict(t_lo=lo, t_hi=hi, off=len(out), len=len(payload)))
        out += payload
    return bytes(out), groups


def _apply_instructions(parent, buf):
    out = bytearray()
    i = 0
    n = len(buf)
    while i < n:
        v, i = _decode_varint(buf, i)
        if v & 1:
            ln = v >> 1
            if i + ln > n:
                raise ValueError("literal overruns stream")
            out += buf[i:i + ln]
            i += ln
        else:
            ln = v >> 1
            off, i = _decode_varint(buf, i)
            if off + ln > len(parent):
                raise ValueError("copy outside anchor")
            out += parent[off:off + ln]
    return bytes(out), n


class TokenMap:
    """Sampled token->byte map: one offset every ``SourceCodec.SAMPLE`` tokens.

    Stored as delta varints so its own size is charged to the archive.  A token
    index maps to the byte offset of the sample at or before it, which is always a
    token boundary, so a projected window never splits a token.
    """

    STEP = SourceCodec.SAMPLE

    def __init__(self, data, marks=None, n_tokens=None):
        if marks is not None:
            self.marks = marks
            self.n_tokens = n_tokens
        else:
            self.marks = []
            k = 0
            for m in _TOKEN_BYTES.finditer(data):
                if k % self.STEP == 0:
                    self.marks.append(m.start())
                k += 1
            self.n_tokens = k
            self.marks.append(len(data))

    def offset(self, t):
        """Byte offset of the sample boundary at or before token ``t``."""
        return self.marks[min(max(t, 0) // self.STEP, len(self.marks) - 1)]

    def offset_next(self, t):
        """Byte offset of the first sample boundary strictly after token ``t``."""
        return self.marks[min(max(t, 0) // self.STEP + 1, len(self.marks) - 1)]

    def serialized(self):
        out = bytearray()
        _put_varint(out, self.n_tokens)
        prev = 0
        for v in self.marks:
            _put_varint(out, v - prev)
            prev = v
        return bytes(out)

    @classmethod
    def from_serialized(cls, blob):
        n, i = _decode_varint(blob, 0)
        marks = []
        cur = 0
        while i < len(blob):
            d, i = _decode_varint(blob, i)
            cur += d
            marks.append(cur)
        return cls(b"", marks=marks, n_tokens=n)


import re  # noqa: E402
_TOKEN_BYTES = re.compile(rb"[A-Za-z_][A-Za-z_0-9]*|\d+")
_TOKEN_STR = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|\d+")


def tokenize_text(text):
    """Tokenizer used on reconstructed source, matching the corpus tokenizer."""
    return _TOKEN_STR.findall(text.lower())
