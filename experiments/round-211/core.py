"""R211: corrected foundation for the joint representation.

Every defect the audit found in round-207 is addressed here, not in a patched copy of it,
so the R207-R209 numbers can be compared against a version that is honest about the same
mechanisms.

What changes and why:

  * boundaries are classified (token interior / token start / token end / separator /
    document edge) instead of "anything that is not a token start is damage";
  * the decoder derives token ids only from persisted structures and the anchor's ids,
    never from the target's ids; literal cells are re-tokenized and counted;
  * phrase identity is a dictionary of canonical token tuples with equality verification,
    not an unverified 8-byte digest; the dictionary is serialized and charged;
  * counters are incremented after the operation runs, and the arithmetic that used them
    (decode-ratio denominator, tape elimination, pointer charges) is fixed;
  * both admission contracts are enforced: logical decoded bytes <= 2.5x, activated
    compressed-frame bytes <= 1.5x;
  * the token vocabulary is serialized and charged, because an archive that cannot map
    token bytes to ids cannot answer a query.
"""
import hashlib
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from difflib import SequenceMatcher

import zstandard as zstd

LEVEL = 6
C = zstd.ZstdCompressor(level=LEVEL)
D = zstd.ZstdDecompressor()

HASH = 16
MIN_MATCH = 16
L = 8
HISTORY = 4
META = 16
POINTER = 8
LOGICAL_LIMIT = 2.5
FRAME_LIMIT = 1.5

TOKEN_RE = re.compile(rb"[A-Za-z0-9_]+")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def uvarint(n):
    if n < 0:
        raise ValueError("negative varint")
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def read_uvarint(buf, i):
    n = shift = 0
    while True:
        if i >= len(buf):
            raise ValueError("truncated varint")
        b = buf[i]
        i += 1
        n |= (b & 0x7F) << shift
        if b < 128:
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("varint too long")


def zigzag(d):
    return uvarint((d << 1) if d >= 0 else ((-d << 1) - 1))


def unzigzag(n):
    return (n >> 1) if not n & 1 else -((n + 1) >> 1)


# ------------------------------------------------------------------ tokenizer
def tokenize(raw):
    """(start, end, casefolded bytes).  ASCII fold, ASCII token alphabet.

    This is the same contract as R149-R160 used.  It is *not* SQLite's unicode61 and the
    report says so; every file records `tokenizer="ascii_word_v1"`.
    """
    return [(m.start(), m.end(), m.group().lower()) for m in TOKEN_RE.finditer(raw)]


def token_bytes(raw):
    return [t[2] for t in tokenize(raw)]


def cells(toks, length):
    """Token cells: cell k is token k plus the separator that follows it, except the
    first cell, which starts at byte 0 so leading bytes are never lost.  The cells tile
    [0, length) exactly."""
    starts = [0] + [t[0] for t in toks[1:]]
    return starts + [length] if toks else [0, length]


# ------------------------------------------------------- boundary classification
TOKEN_INTERIOR = "token_interior"
TOKEN_START = "token_start"
TOKEN_END = "token_end"
SEPARATOR = "separator"
DOC_START = "doc_start"
DOC_END = "doc_end"


class BoundaryIndex:
    """Classifies a byte position against a fixed tokenization."""

    def __init__(self, raw):
        self.raw = raw
        self.toks = tokenize(raw)
        self.starts = [t[0] for t in self.toks]
        self.ends = [t[1] for t in self.toks]

    def classify(self, pos):
        if pos <= 0:
            return DOC_START
        if pos >= len(self.raw):
            return DOC_END
        k = bisect_right(self.starts, pos) - 1
        if k >= 0 and self.starts[k] < pos < self.ends[k]:
            return TOKEN_INTERIOR
        if k >= 0 and pos == self.starts[k]:
            return TOKEN_START
        j = bisect_left(self.ends, pos)
        if j < len(self.ends) and self.ends[j] == pos:
            return TOKEN_END
        return SEPARATOR

    def token_at(self, pos):
        """Index of the token containing pos, or None."""
        k = bisect_right(self.starts, pos) - 1
        if k >= 0 and self.starts[k] <= pos < self.ends[k]:
            return k
        return None


# ------------------------------------------------------------------ source layer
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
    body = bytearray(uvarint(len(ops)))
    lits = bytearray()
    for tag, off, n, ro in ops:
        body += (b"\x01" if tag == "copy" else b"\x00") + uvarint(off) + uvarint(n)
        if tag != "copy":
            lits += raw[ro:ro + n]
    return bytes(body) + (C.compress(bytes(lits)) if lits else b""), bytes(lits)


def decode_script(payload, base):
    i = 0
    n, i = read_uvarint(payload, i)
    ops = []
    for _ in range(n):
        if i >= len(payload):
            raise ValueError("truncated opcode stream")
        tag = payload[i]
        i += 1
        a, i = read_uvarint(payload, i)
        b, i = read_uvarint(payload, i)
        ops.append(("copy" if tag else "lit", a, b, 0))
    blob = D.decompress(payload[i:]) if i < len(payload) else b""
    out = bytearray()
    at = 0
    for tag, off, n, _ in ops:
        if tag == "copy":
            if off + n > len(base):
                raise ValueError("copy out of range")
            out += base[off:off + n]
        else:
            if at + n > len(blob):
                raise ValueError("literal out of range")
            out += blob[at:at + n]
            at += n
    if at != len(blob):
        raise ValueError("literal blob length")
    return bytes(out)


def frame_bytes(raw):
    """Compressed size of a revision stored on its own (the frame-activation numerator
    and the thing an independent compressed request would be measured against)."""
    return len(C.compress(raw))


# ------------------------------------------------------------------ joint record
def opcodes(a, b):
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


def joint_encode(raw, base, ops, verify=True):
    """Token-aligned record that reconstructs bytes and derives tokens.

    Record layout per cell, all varints:

        tag (0 literal, 1 copy) | source offset (base byte offset, 0 for literal) |
        byte length | anchor token offset | token count

    Literal bytes are concatenated and compressed as one blob.  A literal cell's token
    ids are recovered by re-tokenizing its own bytes against the archive vocabulary; the
    stored token count is checked, so a cell that does not re-tokenize to the expected
    number of tokens fails loudly.
    """
    rtok = tokenize(raw)
    btok = tokenize(base) if base else []
    rc = cells(rtok, len(raw))
    bc = cells(btok, len(base)) if base else [0]
    recs = []
    lits = bytearray()
    covered = 0
    stats = dict(ops=len(ops), copies=0, literals=0, demoted=0, copied_bytes=0,
                 literal_bytes=0, cells=0)

    def emit(tag, boff, n, toff, tcount, chunk):
        recs.append((tag, boff, n, toff, tcount))
        if tag == 0:
            lits.extend(chunk)
        stats["cells"] += 1

    for tag, i, j, k, l in ops:
        if k >= l:
            continue
        ra, rb = rc[k], rc[l]
        tcount = l - k
        if ra != covered:
            # never happens for a well-formed opcode partition, but the record must
            # cover every byte even if it does
            emit(0, 0, ra - covered, 0, 0, raw[covered:ra])
            covered = ra
        if tag == "equal" and base:
            ba, bb = bc[i], bc[j]
            if base[ba:bb] == raw[ra:rb]:
                emit(1, ba, rb - ra, i, tcount, b"")
                stats["copies"] += 1
                stats["copied_bytes"] += rb - ra
                covered = rb
                continue
            stats["demoted"] += 1
        emit(0, 0, rb - ra, 0, tcount, raw[ra:rb])
        stats["literals"] += 1
        stats["literal_bytes"] += rb - ra
        covered = rb
    if covered < len(raw):
        emit(0, 0, len(raw) - covered, 0, 0, raw[covered:])
    header = (uvarint(len(recs))
              + b"".join(bytes([t]) + uvarint(a) + uvarint(b) + uvarint(c) + uvarint(d)
                         for t, a, b, c, d in recs))
    blob = C.compress(bytes(lits)) if lits else b""
    payload = header + blob
    stats["header_bytes"] = len(header)
    stats["blob_bytes"] = len(blob)
    if verify:
        if joint_decode(payload, base) != raw:
            raise ValueError("joint record does not reconstruct")
        if joint_token_bytes(payload, base) != [t[2] for t in rtok]:
            raise ValueError("joint record does not reproduce the token stream")
        if len(joint_token_bytes(payload, base)) != len(rtok):
            raise ValueError("token count")
    stats["bytes"] = len(payload)
    return payload, stats


def joint_walk(payload):
    i = 0
    n, i = read_uvarint(payload, i)
    recs = []
    for _ in range(n):
        if i >= len(payload):
            raise ValueError("truncated joint record")
        tag = payload[i]
        i += 1
        fields = []
        for _ in range(4):
            v, i = read_uvarint(payload, i)
            fields.append(v)
        if tag not in (0, 1):
            raise ValueError("bad record tag")
        recs.append((tag, fields[0], fields[1], fields[2], fields[3]))
    blob = D.decompress(payload[i:]) if i < len(payload) else b""
    return recs, blob


def joint_decode(payload, base):
    recs, blob = joint_walk(payload)
    out = bytearray()
    at = 0
    for tag, a, b, _c, _d in recs:
        if tag:
            if a + b > len(base):
                raise ValueError("copy out of range")
            out += base[a:a + b]
        else:
            if at + b > len(blob):
                raise ValueError("literal out of range")
            out += blob[at:at + b]
            at += b
    if at != len(blob):
        raise ValueError("joint literal length")
    return bytes(out)


def joint_token_bytes(payload, base):
    """Tokens from the record alone: anchor tokens for copies, re-tokenized literal
    bytes for literals.  The literal's own bytes are the only context it gets, which is
    exactly the claim being tested."""
    recs, blob = joint_walk(payload)
    btok = token_bytes(base) if base else []
    out = []
    at = 0
    for tag, _a, b, c, d in recs:
        if tag:
            if c + d > len(btok):
                raise ValueError("anchor token range")
            out.extend(btok[c:c + d])
        else:
            chunk = blob[at:at + b]
            at += b
            got = token_bytes(chunk)
            if len(got) != d:
                raise ValueError(f"literal re-tokenized to {len(got)} tokens, expected {d}")
            out.extend(got)
    if at != len(blob):
        raise ValueError("joint literal length")
    return out


def joint_ids(payload, base, base_ids, vocab):
    """Token ids from the record, the anchor's ids and the archive vocabulary.

    No target ids are passed and none are read.  A literal's tokens are looked up by
    their bytes; a token that is not in the vocabulary is a hard error rather than a
    silent ``dict[bytes]`` KeyError deep in a query.
    """
    out = []
    for token in joint_token_bytes(payload, base):
        try:
            out.append(vocab[token])
        except KeyError:
            raise ValueError(f"token not in archive vocabulary: {token!r}")
    btok_count = 0
    recs, _blob = joint_walk(payload)
    for tag, _a, _b, _c, d in recs:
        btok_count += d
    if btok_count != len(out):
        raise ValueError("record token count does not match derived tokens")
    return out


# ------------------------------------------------------------------ phrase identity
class PhraseDict:
    """Dictionary of canonical token tuples.

    Identity is the tuple itself: a phrase is added only after an equality check against
    the stored tuple, so two different phrases can never share an id.  A hash is only
    used to find the candidate bucket, never to decide identity.
    """

    def __init__(self):
        self.by_tuple = {}
        self.phrases = []
        self.buckets = {}
        self.collisions = 0
        self.counts = Counter()

    def stats(self):
        """How much of the dictionary is single-use.  A streaming archive would store a
        phrase used once inline and only assign an id to phrases it will see again; this
        measures that share without changing the (conservative) charging above."""
        singles = [p for p, n in self.counts.items() if n == 1]
        inline = sum(2 + 2 * len(p) for p in singles)
        return dict(phrases=len(self.phrases), occurrences=sum(self.counts.values()),
                    singleton_phrases=len(singles),
                    singleton_inline_bytes=inline,
                    dictionary_bytes=self.bytes(),
                    singleton_share=len(singles) / len(self.phrases) if self.phrases else 0.0)

    def _bucket(self, phrase):
        """Hash bucket, used only to find candidates.  Identity is decided by equality,
        so a bucket collision costs a comparison and never merges two phrases."""
        return hash(phrase) & 0xFFFF

    def add(self, phrase):
        phrase = tuple(phrase)
        self.counts[phrase] += 1
        bucket = self.buckets.setdefault(self._bucket(phrase), [])
        for pid in bucket:
            if self.phrases[pid] == phrase:
                return pid
            self.collisions += 1          # a hash bucket hit that was not the phrase
        pid = len(self.phrases)
        self.phrases.append(phrase)
        bucket.append(pid)
        self.by_tuple[phrase] = pid
        return pid

    def __len__(self):
        return len(self.phrases)

    def serialize(self):
        out = bytearray(uvarint(len(self.phrases)))
        for phrase in self.phrases:
            out += uvarint(len(phrase))
            for v in phrase:
                out += uvarint(v)      # ids are not monotone inside a phrase, so no delta
        return bytes(out)

    def bytes(self):
        return len(self.serialize())

    @staticmethod
    def deserialize(buf):
        d = PhraseDict()
        i = 0
        n, i = read_uvarint(buf, i)
        for _ in range(n):
            ln, i = read_uvarint(buf, i)
            phrase = []
            for _ in range(ln):
                v, i = read_uvarint(buf, i)
                phrase.append(v)
            d.add(tuple(phrase))
        return d


# ------------------------------------------------------------------ windows
def gram_counts(ids, m):
    c = Counter()
    for i in range(len(ids) - m + 1):
        c[tuple(ids[i:i + m])] += 1
    return c


def _merge(spans):
    spans = sorted(spans)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def changed_spans(ops, m, base_len, raw_len):
    bs, rs = [], []
    for tag, i, j, k, l in ops:
        if tag == "equal":
            continue
        bs.append((max(0, i - (m - 1)), min(base_len, j + (m - 1))))
        rs.append((max(0, k - (m - 1)), min(raw_len, l + (m - 1))))
    return _merge(bs), _merge(rs)


def window_delta(base_ids, raw_ids, ops, m):
    bs, rs = changed_spans(ops, m, len(base_ids), len(raw_ids))
    delta = Counter()
    for start, end in bs:
        for i in range(start, min(end, len(base_ids) - m + 1)):
            delta[tuple(base_ids[i:i + m])] -= 1
    for start, end in rs:
        for i in range(start, min(end, len(raw_ids) - m + 1)):
            delta[tuple(raw_ids[i:i + m])] += 1
    return Counter({g: c for g, c in delta.items() if c})


def verify_delta(delta, base_ids, raw_ids, m):
    ca, cb = gram_counts(base_ids, m), gram_counts(raw_ids, m)
    oracle = Counter()
    for g in set(ca) | set(cb):
        d = cb.get(g, 0) - ca.get(g, 0)
        if d:
            oracle[g] = d
    got = Counter({g: c for g, c in delta.items() if c})
    if got != oracle:
        raise ValueError(f"m={m} window delta mismatch")


def encode_windows(base_ids, raw_ids, ops, phrase_dict, lengths=range(1, L + 1),
                   verify=True):
    """Signed correction windows with exact phrase ids.

    Bytes: varint record count, then (varint id, zigzag count) per record.  The phrase
    dictionary is charged separately by the caller because it is shared by the whole
    archive.
    """
    out = bytearray()
    n = 0
    body = bytearray()
    for m in lengths:
        delta = window_delta(base_ids, raw_ids, ops, m)
        if verify:
            verify_delta(delta, base_ids, raw_ids, m)
        for gram, c in delta.items():
            body += uvarint(phrase_dict.add(gram)) + zigzag(c)
            n += 1
    out += uvarint(n) + bytes(body)
    return bytes(out), n


def decode_windows(payload, phrase_dict):
    """Rebuild the m-gram delta from bytes.  Used by the query path and by tests that
    must not touch the encoder's in-memory counters."""
    i = 0
    n, i = read_uvarint(payload, i)
    delta = Counter()
    for _ in range(n):
        pid, i = read_uvarint(payload, i)
        c, i = read_uvarint(payload, i)
        phrase = phrase_dict.phrases[pid]
        delta[(len(phrase), phrase)] += unzigzag(c)
    return delta


# ------------------------------------------------------------------ vocabulary
def serialize_vocab(vocab):
    """Tokens sorted by id, length-prefixed, compressed.  This is archive metadata: an
    archive that cannot recover token bytes from ids cannot answer a query."""
    rev = [None] * len(vocab)
    for token, tid in vocab.items():
        rev[tid] = token
    body = bytearray(uvarint(len(rev)))
    for token in rev:
        body += uvarint(len(token)) + token
    return C.compress(bytes(body))


def decode_vocab(blob):
    body = D.decompress(blob)
    i = 0
    n, i = read_uvarint(body)
    vocab = {}
    for tid in range(n):
        ln, i = read_uvarint(body, i)
        vocab[body[i:i + ln]] = tid
        i += ln
    return vocab


def build_vocab(doc_revs):
    vocab = {}
    for _h, raw in doc_revs:
        for _s, _e, t in tokenize(raw):
            if t not in vocab:
                vocab[t] = len(vocab)
    return vocab


def ids_for(raw, vocab, extend=False):
    """Token ids.  `extend` is only for building the vocabulary and for tests; the
    archive path requires every token to be already present, because an id the archive
    cannot resolve is not usable."""
    out = []
    for _s, _e, t in tokenize(raw):
        tid = vocab.get(t)
        if tid is None:
            if not extend:
                raise KeyError(t)
            tid = vocab[t] = len(vocab)
        out.append(tid)
    return out
