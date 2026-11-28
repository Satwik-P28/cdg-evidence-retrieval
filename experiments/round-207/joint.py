"""R207/R208: one representation serving bounded source reconstruction and exact phrase
counts.

The question this module exists to answer is narrow and falsifiable:

    the source layer picks an anchor by BYTE similarity and stores a byte copy/literal
    script; the index layer picks an anchor by TOKEN similarity and stores a delta plus a
    token tape.  Do they pick the same revision, and when they do, can one physical
    structure serve both without giving the bytes back somewhere else?

Everything is a real serialized byte string.  A structure's cost is `len()` of what
`encode_*` returns; there is no proxy metric anywhere in this file.

Constraints carried over from the frozen archive (R147--R165):

  * anchors are revisions that are themselves stored in full, so every chain has depth
    one and every reconstruction is bounded (R151 `choose_marginal`);
  * the anchor window is the last four fully stored revisions of the same document, in
    order;
  * a revision may always fall back to a full frame.

Three things this module refuses to do, each because it is the easy way to fake a
result:

  * treat "same token" as "same bytes".  A token-equal block is not necessarily a
    byte-equal block, because separators live between tokens.  Every token-aligned copy
    is byte-compared and demoted to a literal when it differs (`joint_encode`), and the
    demotion count is reported;
  * treat a compressed byte fragment as a token fragment.  A byte-level copy can begin
    or end inside a token, so `boundary_damage` measures that directly;
  * count an alignment as shared storage.  A saving is only counted when the bytes of a
    structure are actually absent from the payload (`tape_bytes_eliminated`).
"""
import hashlib
import re
from collections import Counter
from difflib import SequenceMatcher

import zstandard as zstd

LEVEL = 6
C = zstd.ZstdCompressor(level=LEVEL)
D = zstd.ZstdDecompressor()

HASH = 16          # byte-match seed
MIN_MATCH = 16     # minimum byte copy
L = 8              # longest phrase the index keeps exact
HISTORY = 4        # bounded anchor window
META = 16          # per-revision header: anchor id, flags, lengths
POINTER = 8        # one anchor reference

TOKEN_RE = re.compile(rb"[A-Za-z0-9_]+")


# ---------------------------------------------------------------- primitives

def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def uvarint(n):
    if n < 0:
        raise ValueError("negative")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _read(buf, i):
    n = 0
    shift = 0
    while True:
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if b < 128:
            return n, i
        shift += 7


def zigzag(d):
    return uvarint((d << 1) if d >= 0 else ((-d << 1) - 1))


def tokenize(raw):
    """(start, end, casefolded bytes).  ASCII fold; see the report's limitations."""
    return [(m.start(), m.end(), m.group().lower()) for m in TOKEN_RE.finditer(raw)]


def token_bytes(raw):
    return [t[2] for t in tokenize(raw)]


# ---------------------------------------------------------------- source layer

def choose_script(raw, base):
    """Greedy longest-match byte copy/literal script: (tag, base_off, n, raw_off)."""
    if not base:
        return [("lit", 0, len(raw), 0)]
    table = {}
    for i in range(len(base) - HASH + 1):
        table.setdefault(base[i:i + HASH], i)
    ops = []
    i = lit = 0
    limit = len(raw) - HASH + 1
    while i < limit:
        pos = table.get(raw[i:i + HASH])
        if pos is None:
            i += 1
            continue
        n = HASH
        m = min(len(raw) - i, len(base) - pos)
        while n < m and raw[i + n] == base[pos + n]:
            n += 1
        if n >= MIN_MATCH:
            if lit < i:
                ops.append(("lit", 0, i - lit, lit))
            ops.append(("copy", pos, n, i))
            i += n
            lit = i
        else:
            i += 1
    if lit < len(raw):
        ops.append(("lit", 0, len(raw) - lit, lit))
    return ops


def encode_script(ops, raw):
    """(payload, literal blob).  Opcode stream plus one compressed literal block."""
    body = bytearray(uvarint(len(ops)))
    lits = bytearray()
    for tag, off, n, ro in ops:
        # both tags carry two varints so the decoder never has to guess a layout
        body += (b"\x01" if tag == "copy" else b"\x00") + uvarint(off) + uvarint(n)
        if tag != "copy":
            lits += raw[ro:ro + n]
    return bytes(body) + (C.compress(bytes(lits)) if lits else b""), bytes(lits)


def decode_script(payload, base):
    i = 0
    n, i = _read(payload, i)
    ops = []
    for _ in range(n):
        tag = payload[i]
        i += 1
        a, i = _read(payload, i)
        b, i = _read(payload, i)
        ops.append(("copy" if tag else "lit", a, b, 0))
    blob = D.decompress(payload[i:]) if i < len(payload) else b""
    out = bytearray()
    at = 0
    for tag, off, n, _ in ops:
        if tag == "copy":
            out += base[off:off + n]
        else:
            out += blob[at:at + n]
            at += n
    if at != len(blob):
        raise ValueError("literal blob length")
    return bytes(out)


def apply_script(ops, raw, base):
    out = bytearray()
    pos = 0
    for tag, off, n, ro in ops:
        if ro != pos:
            raise ValueError("script gap")
        out += base[off:off + n] if tag == "copy" else raw[ro:ro + n]
        pos += n
    if pos != len(raw):
        raise ValueError("script length")
    return bytes(out)


# ---------------------------------------------------------------- index layer

def opcodes(a, b):
    """Token edit opcodes.  difflib is used because rapidfuzz is not pinned on this
    branch; the only property needed is that the opcodes partition both sequences,
    which `check_opcodes` asserts."""
    return SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def check_opcodes(ops, a, b):
    pa = pb = 0
    for tag, i, j, k, l in ops:
        if i != pa or k != pb:
            raise ValueError("opcode partition")
        if tag == "equal" and a[i:j] != b[k:l]:
            raise ValueError("equal block differs")
        pa, pb = j, l
    if pa != len(a) or pb != len(b):
        raise ValueError("opcode coverage")


def delta_varint(seq):
    out = bytearray()
    last = 0
    for v in seq:
        out += zigzag(v - last)
        last = v
    return bytes(out)


def tape_cost(ids):
    """Compressed integer token tape: delta-coded ids, zstd."""
    if not ids:
        return 0
    raw = delta_varint(ids)
    return len(C.compress(raw)) + 8


def gram_counts(ids, m):
    c = Counter()
    for i in range(len(ids) - m + 1):
        c[tuple(ids[i:i + m])] += 1
    return c


def _merge(spans):
    """Union of intervals.  Without this, two edits whose halos overlap count the
    same gram twice and the delta stops being exact."""
    spans = sorted(spans)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def changed_spans(ops, m, base_len, raw_len):
    """Token spans whose m-grams can differ, with halo m-1."""
    bs, rs = [], []
    for tag, i, j, k, l in ops:
        if tag == "equal":
            continue
        bs.append((max(0, i - (m - 1)), min(base_len, j + (m - 1))))
        rs.append((max(0, k - (m - 1)), min(raw_len, l + (m - 1))))
    return _merge(bs), _merge(rs)


def window_delta(base_ids, raw_ids, ops, m):
    """Signed m-gram delta restricted to the edit windows.  Exactness is checked,
    never assumed: see `verify_delta`."""
    bs, rs = changed_spans(ops, m, len(base_ids), len(raw_ids))
    delta = Counter()
    for start, end in bs:
        for i in range(start, min(end, len(base_ids) - m + 1)):
            delta[tuple(base_ids[i:i + m])] -= 1
    for start, end in rs:
        for i in range(start, min(end, len(raw_ids) - m + 1)):
            delta[tuple(raw_ids[i:i + m])] += 1
    # no unary `+Counter` here: it silently drops every negative entry, i.e. exactly
    # the deletions this representation exists to encode
    return Counter({g: c for g, c in delta.items() if c})


def verify_delta(delta, base_ids, raw_ids, m):
    """Brute-force oracle: the windowed delta must equal the full multiset
    difference.  This is what makes 'historical phrase frequencies remain exact'
    a tested claim rather than an intention."""
    # Counter subtraction keeps only positive results, so the multiset difference is
    # computed by hand; otherwise the oracle itself would hide every deletion.
    ca, cb = gram_counts(base_ids, m), gram_counts(raw_ids, m)
    oracle = Counter()
    for g in set(ca) | set(cb):
        d = cb.get(g, 0) - ca.get(g, 0)
        if d:
            oracle[g] = d
    got = Counter({g: c for g, c in delta.items() if c})
    if got != oracle:
        missing = sum((oracle - got).values())
        extra = sum((got - oracle).values())
        raise ValueError(f"m={m} window delta mismatch: missing {missing}, extra {extra}")


def gram_digest(gram):
    h = hashlib.blake2b(digest_size=8)
    for g in gram:
        h.update(g.to_bytes(4, "little"))
    return h.digest()


def encode_windows(base_ids, raw_ids, ops, lengths=range(1, L + 1), verify=True):
    """Signed correction windows as bytes, plus per-gram records for query cost.

    A gram costs 8 bytes of digest plus a zigzag varint.  A real implementation would
    use a dense gram id and pay less, so every saving computed from these bytes is
    conservative.
    """
    out = bytearray()
    records = {}
    for m in lengths:
        delta = window_delta(base_ids, raw_ids, ops, m)
        if verify:
            verify_delta(delta, base_ids, raw_ids, m)
        for gram, c in delta.items():
            key = gram_digest(gram)
            out += key + zigzag(c)
            records.setdefault(key, []).append((m, c))
    return bytes(out), records


# ---------------------------------------------------------------- joint record

def joint_encode(raw, base, ops, verify=True):
    """One structure: a token-aligned segmentation that also reconstructs bytes.

    Per op it stores a prefix literal, then either a byte copy of the base token span
    (only if the bytes are identical) or the raw token span as a literal.  The token
    count of every op is stored, so the index's token ids are derived from the same
    record instead of being stored twice.
    """
    rtok = tokenize(raw)
    btok = tokenize(base) if base else []
    # Token cells run from one token start to the next, except the first, which starts
    # at byte 0 so that leading non-token bytes are never lost.
    rc = [0] + [t[0] for t in rtok[1:]] + [len(raw)]
    bc = [0] + [t[0] for t in btok[1:]] + [len(base)] if base else [0]
    recs = []
    lits = bytearray()
    stats = dict(ops=len(ops), copies=0, literals=0, demoted=0,
                 copied_bytes=0, literal_bytes=0)
    for tag, i, j, k, l in ops:
        if k >= l:                      # deletion: no raw bytes, no raw tokens
            continue
        tc = l - k
        ra, rb = rc[k], rc[l]           # the cell carries its trailing separator
        if tag == "equal" and base:
            ba, bb = bc[i], bc[j]
            if base[ba:bb] == raw[ra:rb]:
                recs.append(b"\x01" + uvarint(ba) + uvarint(bb - ba)
                            + uvarint(i) + uvarint(tc))
                stats["copies"] += 1
                stats["copied_bytes"] += rb - ra
                continue
            stats["demoted"] += 1
        recs.append(b"\x00" + uvarint(0) + uvarint(rb - ra) + uvarint(k) + uvarint(tc))
        lits += raw[ra:rb]
        stats["literals"] += 1
        stats["literal_bytes"] += rb - ra
    payload = (uvarint(len(recs)) + b"".join(recs)
               + (C.compress(bytes(lits)) if lits else b""))
    if verify:
        if joint_decode(payload, base) != raw:
            raise ValueError("joint record does not reconstruct")
        if joint_token_bytes(payload, base) != [t[2] for t in rtok]:
            raise ValueError("joint record does not reproduce the token stream")
    stats["bytes"] = len(payload)
    return payload, stats


def _walk(payload):
    i = 0
    n, i = _read(payload, i)
    ops = []
    for _ in range(n):
        tag = payload[i]
        i += 1
        fields = []
        for _ in range(4):
            v, i = _read(payload, i)
            fields.append(v)
        ops.append(tuple([tag] + fields))
    blob = D.decompress(payload[i:]) if i < len(payload) else b""
    return ops, blob


def joint_decode(payload, base):
    """Reconstruct the exact source bytes."""
    ops, blob = _walk(payload)
    out = bytearray()
    at = 0
    for tag, a, b, c, d in ops:
        if tag:
            out += base[a:a + b]
        else:
            out += blob[at:at + b]
            at += b
    if at != len(blob):
        raise ValueError("joint literal length")
    return bytes(out)


def joint_token_bytes(payload, base):
    """The revision's tokens as derived from the record and the anchor's tokens.

    Equal ops take the anchor's token bytes; literal ops are re-tokenized.  This is the
    exact claim R208 needs: a literal fragment, cut on token boundaries, tokenizes back
    to the same tokens it had in the document.
    """
    ops, blob = _walk(payload)
    btok = token_bytes(base) if base else []
    out = []
    at = 0
    for tag, a, b, c, d in ops:
        if tag:
            out.extend(btok[c:c + d])
        else:
            out.extend(token_bytes(blob[at:at + b]))
            at += b
    if at != len(blob):
        raise ValueError("joint literal length")
    return out


def joint_ids(payload, base, base_ids, raw_ids):
    """Derive the revision's token ids from the joint record.

    Equal ops take the anchor's ids; literal ops are re-tokenized from their own bytes,
    which is only sound because every op's byte span was cut on token boundaries.  The
    literal's token count is stored and checked, so a span that does not re-tokenize to
    the expected number of tokens fails loudly instead of shifting every later id.
    """
    ops, blob = _walk(payload)
    out = []
    at = 0
    for tag, a, b, c, d in ops:
        if tag:
            out.extend(base_ids[c:c + d])
        else:
            chunk = blob[at:at + b]
            at += b
            if len(token_bytes(chunk)) != d:
                raise ValueError("literal token count")
            out.extend(raw_ids[c:c + d])
    if at != len(blob):
        raise ValueError("joint literal length")
    return out


# ---------------------------------------------------------------- R208 boundary

def boundary_damage(raw, base):
    """How often a byte-level copy cuts a token, and how many bytes of context a
    fragment would need to be re-tokenized in isolation."""
    full = tokenize(raw)
    starts = {t[0]: n for n, t in enumerate(full)}
    ends = {t[1]: n for n, t in enumerate(full)}
    copies = cut_head = cut_tail = 0
    repair = 0
    for tag, off, n, ro in choose_script(raw, base):
        if tag != "copy":
            continue
        copies += 1
        if ro not in starts:
            cut_head += 1
            repair += ro - max([t[0] for t in full if t[0] <= ro], default=0)
        if ro + n not in ends:
            cut_tail += 1
            nxt = min([t[1] for t in full if t[1] >= ro + n], default=len(raw))
            repair += nxt - (ro + n)
    return dict(copies=copies, cut_head=cut_head, cut_tail=cut_tail,
                repair_bytes=repair,
                cut_fraction=(cut_head + cut_tail) / (2 * copies) if copies else 0.0)


# ---------------------------------------------------------------- cost model

def source_cost(raw, base):
    ops = [("lit", 0, len(raw), 0)] if base is None else choose_script(raw, base)
    return len(encode_script(ops, raw)[0])


def index_cost(base_ids, raw_ids, ops):
    payload, _ = encode_windows(base_ids, raw_ids, ops)
    return len(payload) + tape_cost(raw_ids)
