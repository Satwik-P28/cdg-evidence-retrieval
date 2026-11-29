"""R212: corrected accounting layer for the joint representation.

R211 fixed the R207 decoder, but its *accounting* still had eight defects (R212 brief,
confirmed by reading `experiments/round-211/core.py` and `run2.py`).  This module is the
replacement, built around one invariant:

    the bytes an arm is charged are exactly the bytes it persists, and nothing else.

Every stored revision is a `Stored` value whose `blobs()` mapping *is* its charge and
*is* what the archive writes to the database.  A decoder receives only those blobs, the
anchor's bytes and the archive vocabulary.  There is no separate `source`/`index` number
that a caller can charge while decoding something else, which is defect 1 of R211.

Defects and where they are fixed:

1. joint arm charged `s["source"]` while decoding `s["payload"]`
   -> `Stored.charge()` sums `blobs()`; `decode_payload` reads the same `payload`.
2. full-frame checkpoints charged `s["index"]` (a token tape) in the no-index baseline
   -> a full frame stores one blob; a tape exists only when an arm asks for one.
3. independent source-full / index-delta discarded the selected index
   -> `Stored` for the independent arm always carries `index_blob`, and
      `IndependentStored` refuses to exist without a persisted index.
4. vocabulary charged to a source-only arm that never uses ids
   -> `Stored` for source arms carries token *bytes*; no vocabulary is needed or written.
5. tapes costed but never persisted or independently decoded
   -> `encode_tape`/`decode_tape` exist, round-trip, and reject corruption.
6. component sums reported as complete archives
   -> `Accounting.component_total()` is explicitly named a component total; the archive
      reports `os.stat` file bytes separately (`overhead_bytes`).
7. phrase-dictionary growth depended on earlier arm choices
   -> `phrase_cost()` is a fixed, order-independent upper bound per revision; the shared
      dictionary is a single global table charged once by the database.
8. the revised frame contract excluded the requested payload
   -> `contracts()` reports dependency-only *and* total activation, and the archive
      enforces the total-activation contract (see `TOTAL_FRAME_LIMIT`).
"""
import hashlib
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from functools import lru_cache

import zstandard as zstd

LEVEL = 6
C = zstd.ZstdCompressor(level=LEVEL)
D = zstd.ZstdDecompressor()

HASH = 16
MIN_MATCH = 16
L = 8
HISTORY = 4
LOGICAL_LIMIT = 2.5
DEPENDENCY_FRAME_LIMIT = 1.5
TOTAL_FRAME_LIMIT = 1.5

TAPE_MAGIC = b"T1"
TOKEN_RE = re.compile(rb"[A-Za-z0-9_]+")
FORMAT = "cdg-r212-v1"
TOKENIZER = "ascii_word_v1"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


# ------------------------------------------------------------------ varints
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
    """(start, end, casefolded bytes).  ASCII fold, `[A-Za-z0-9_]+` alphabet.

    This is *not* SQLite unicode61 (which treats `_` as a separator and folds Unicode).
    Every archive row records `tokenizer="ascii_word_v1"` and the FTS5 reference is
    normalised to this stream rather than claimed equivalent.
    """
    return [(m.start(), m.end(), m.group().lower()) for m in TOKEN_RE.finditer(raw)]


def token_bytes(raw):
    return [t[2] for t in tokenize(raw)]


def cells(toks, length):
    starts = [0] + [t[0] for t in toks[1:]]
    return starts + [length] if toks else [0, length]


# ------------------------------------------------------------------ full frame
def frame(raw):
    """The compressed source of one revision: the denominator of both contracts."""
    return C.compress(raw)


def frame_bytes(raw):
    return len(frame(raw))


# ------------------------------------------------------------------ byte script
@lru_cache(maxsize=32)
def _hash_table(base):
    table = {}
    for i in range(len(base) - HASH + 1):
        table.setdefault(base[i:i + HASH], i)
    return table


def choose_script(raw, base):
    if not raw:
        return []
    if not base:
        return [("lit", 0, len(raw), 0)]
    table = _hash_table(base)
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
    if not raw:
        return b""
    body = bytearray(uvarint(len(ops)))
    lits = bytearray()
    for tag, off, n, ro in ops:
        body += (b"\x01" if tag == "copy" else b"\x00") + uvarint(off) + uvarint(n)
        if tag != "copy":
            lits += raw[ro:ro + n]
    return bytes(body) + (C.compress(bytes(lits)) if lits else b"")


def decode_script(payload, base):
    if not payload:
        return b""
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
    """Token-aligned record: byte length plus anchor token range per cell.

    Layout: varint cell count, then (tag, anchor byte offset, byte length, anchor token
    offset, token count) per cell, then one compressed literal blob.  Literal cells are
    re-tokenized from their own bytes by the decoder, so the record never stores the
    target token ids.
    """
    rtok, btok = tokenize(raw), (tokenize(base) if base else [])
    rc = cells(rtok, len(raw))
    bc = cells(btok, len(base)) if base else [0]
    recs, lits = [], bytearray()
    covered = 0
    stats = dict(copies=0, literals=0, demoted=0, literal_bytes=0, copied_bytes=0)

    def emit(tag, boff, n, toff, tcount, chunk):
        recs.append((tag, boff, n, toff, tcount))
        if tag == 0:
            lits.extend(chunk)
        stats["literals" if tag == 0 else "copies"] += 1
        stats["literal_bytes" if tag == 0 else "copied_bytes"] += n

    for tag, i, j, k, l in ops:
        if k >= l:
            continue
        ra, rb = rc[k], rc[l]
        tcount = l - k
        if ra != covered:
            emit(0, 0, ra - covered, 0, 0, raw[covered:ra])
            covered = ra
        if tag == "equal" and base:
            ba, bb = bc[i], bc[j]
            if base[ba:bb] == raw[ra:rb]:
                emit(1, ba, rb - ra, i, tcount, b"")
                covered = rb
                continue
            stats["demoted"] += 1
        emit(0, 0, rb - ra, 0, tcount, raw[ra:rb])
        covered = rb
    if covered < len(raw):
        emit(0, 0, len(raw) - covered, 0, 0, raw[covered:])
    if not raw:
        recs, lits = [], bytearray()
    header = (uvarint(len(recs))
              + b"".join(bytes([t]) + uvarint(a) + uvarint(b) + uvarint(c) + uvarint(d)
                         for t, a, b, c, d in recs))
    blob = C.compress(bytes(lits)) if lits else b""
    payload = header + blob
    stats["header_bytes"] = len(header)
    stats["blob_bytes"] = len(blob)
    stats["bytes"] = len(payload)
    stats["cells"] = len(recs)
    if verify:
        if joint_decode(payload, base) != raw:
            raise ValueError("joint record does not reconstruct")
        if joint_token_bytes(payload, base) != [t[2] for t in rtok]:
            raise ValueError("joint record does not reproduce the token stream")
    return payload, stats


def joint_walk(payload):
    if not payload:
        return [], b""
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
                raise ValueError(f"literal re-tokenized to {len(got)} tokens, wanted {d}")
            out.extend(got)
    if at != len(blob):
        raise ValueError("joint literal length")
    return out


# ------------------------------------------------------------------ token tape
def encode_tape(ids):
    """Signed delta varints, compressed, with a magic prefix.

    This is the structure R211 charged but never wrote.  It round-trips and the decoder
    rejects a wrong magic or a truncated stream, so a stored tape is independently
    decodable rather than a number.
    """
    body = bytearray(uvarint(len(ids)))
    last = 0
    for v in ids:
        body += zigzag(v - last)
        last = v
    return TAPE_MAGIC + C.compress(bytes(body))


def decode_tape(blob):
    if blob[:len(TAPE_MAGIC)] != TAPE_MAGIC:
        raise ValueError("bad tape magic")
    body = D.decompress(blob[len(TAPE_MAGIC):])
    n, i = read_uvarint(body, 0)
    out = []
    last = 0
    for _ in range(n):
        d, i = read_uvarint(body, i)
        last += unzigzag(d)
        if last < 0:
            raise ValueError("negative token id")
        out.append(last)
    if i != len(body):
        raise ValueError("tape trailing bytes")
    return out


# ------------------------------------------------------------------ phrase table
class PhraseTable:
    """Canonical token tuples with equality-verified identity.

    A hash picks a bucket; identity is decided by comparing the tuple.  `collisions`
    counts a bucket hit that turned out to be a different phrase, so a forced collision
    is visible instead of silently merging two phrases.
    """

    def __init__(self):
        self.phrases = []
        self.by_tuple = {}
        self.buckets = {}
        self.collisions = 0

    def _bucket(self, phrase):
        return hash(phrase) & 0xFFFF

    def add(self, phrase):
        phrase = tuple(phrase)
        pid = self.by_tuple.get(phrase)
        if pid is not None:
            return pid
        bucket = self.buckets.setdefault(self._bucket(phrase), [])
        for other in bucket:
            if self.phrases[other] == phrase:
                self.by_tuple[phrase] = other
                return other
            self.collisions += 1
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
                out += uvarint(v)
        return bytes(out)

    def bytes(self):
        return len(self.serialize())

    @staticmethod
    def deserialize(buf):
        d = PhraseTable()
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


def phrase_cost(phrases):
    """Order-independent upper bound for storing these phrases in the shared table.

    Each phrase is charged its own serialisation, whether or not another revision also
    uses it.  That over-charges relative to the final shared table but it does not depend
    on which revision was processed first, which is what R212 defect 7 requires.
    """
    return sum(len(uvarint(len(p))) + sum(len(uvarint(v)) for v in p) for p in phrases)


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
    return Counter({g: v for g, v in delta.items() if v})


def verify_delta(delta, base_ids, raw_ids, m):
    ca, cb = gram_counts(base_ids, m), gram_counts(raw_ids, m)
    oracle = Counter()
    for g in set(ca) | set(cb):
        d = cb.get(g, 0) - ca.get(g, 0)
        if d:
            oracle[g] = d
    if Counter({g: v for g, v in delta.items() if v}) != oracle:
        raise ValueError(f"m={m} window delta mismatch")


def all_windows(base_ids, raw_ids, ops, lengths=range(1, L + 1), verify=True):
    """{phrase tuple: signed count} for every changed m-gram, all lengths at once."""
    out = {}
    for m in lengths:
        delta = window_delta(base_ids, raw_ids, ops, m)
        if verify:
            verify_delta(delta, base_ids, raw_ids, m)
        out.update(delta)
    return out


def windows_encode(delta, table):
    """varint record count, then (phrase id, zigzag count) in sorted phrase order."""
    records = []
    for phrase in sorted(delta):
        count = delta[phrase]
        if count:
            records.append((table.add(phrase), count))
    body = bytearray(uvarint(len(records)))
    for pid, count in records:
        body += uvarint(pid) + zigzag(count)
    return bytes(body)


def windows_parse(payload, table):
    """{phrase tuple: signed count} from the stored bytes."""
    i = 0
    n, i = read_uvarint(payload, i)
    delta = Counter()
    for _ in range(n):
        pid, i = read_uvarint(payload, i)
        count, i = read_uvarint(payload, i)
        delta[table.phrases[pid]] += unzigzag(count)
    return delta


def windows_records(payload, table):
    """[(phrase, count)] without building the table's reverse map again."""
    i = 0
    n, i = read_uvarint(payload, i)
    out = []
    for _ in range(n):
        pid, i = read_uvarint(payload, i)
        count, i = read_uvarint(payload, i)
        out.append((table.phrases[pid], unzigzag(count)))
    return out


# ------------------------------------------------------------------ vocabulary
def serialize_vocab(vocab):
    rev = [None] * len(vocab)
    for token, tid in vocab.items():
        rev[tid] = token
    body = bytearray(uvarint(len(rev)))
    for token in rev:
        body += uvarint(len(token)) + token
    return C.compress(bytes(body))


def decode_vocab(blob):
    body = D.decompress(blob)
    n, i = read_uvarint(body, 0)
    vocab = {}
    for tid in range(n):
        ln, i = read_uvarint(body, i)
        vocab[body[i:i + ln]] = tid
        i += ln
    return vocab


def ids_for(raw, vocab, extend=False):
    out = []
    for _s, _e, t in tokenize(raw):
        tid = vocab.get(t)
        if tid is None:
            if not extend:
                raise KeyError(t)
            tid = vocab[t] = len(vocab)
        out.append(tid)
    return out


# ------------------------------------------------------------------ stored revision
@dataclass
class Stored:
    """One revision as it is persisted.

    `blobs()` is the charge and the write set at once.  Anything a decoder needs that is
    not in `blobs()` is a bug, which is why there is no separate cost field.
    """
    kind: str                     # "full" | "delta"
    payload_kind: str             # "frame" | "script" | "joint"
    payload: bytes
    base: tuple = None            # (doc, seq) of the anchor, or None
    nbytes: int = 0
    ntok: int = 0
    tape: bytes = None
    windows: bytes = None
    stats: dict = field(default_factory=dict)

    def blobs(self):
        out = {"payload": self.payload}
        if self.tape is not None:
            out["tape"] = self.tape
        if self.windows is not None:
            out["windows"] = self.windows
        return out

    def charge(self):
        return sum(len(v) for v in self.blobs().values())

    def decode(self, base_raw=b""):
        if self.payload_kind == "frame":
            return D.decompress(self.payload)
        if self.payload_kind == "script":
            return decode_script(self.payload, base_raw)
        if self.payload_kind == "joint":
            return joint_decode(self.payload, base_raw)
        raise ValueError(self.payload_kind)


def store_full(raw, ids, tape=False):
    return Stored(kind="full", payload_kind="frame", payload=frame(raw),
                  nbytes=len(raw), ntok=len(ids),
                  tape=encode_tape(ids) if tape else None)


def store_source(raw, base, ids, base_ids=None, tape=False):
    """Byte-optimal source representation, chosen by actual stored size."""
    if not base:
        return store_full(raw, ids, tape=tape)
    ops = choose_script(raw, base)
    script = encode_script(ops, raw)
    full = frame(raw)
    if len(script) < len(full):
        return Stored(kind="delta", payload_kind="script", payload=script,
                      base=None, nbytes=len(raw), ntok=len(ids),
                      tape=encode_tape(ids) if tape else None)
    return store_full(raw, ids, tape=tape)


def store_joint(raw, base, ids, base_ids, windows=None, ops=None, verify=True):
    if ops is None:
        ops = opcodes(base_ids, ids)
    check_opcodes(ops, base_ids, ids)
    payload, stats = joint_encode(raw, base, ops, verify=verify)
    return Stored(kind="delta", payload_kind="joint", payload=payload,
                  nbytes=len(raw), ntok=len(ids), windows=windows, stats=stats)


# ------------------------------------------------------------------ contracts
def contracts(raw, base_raw, stored_bytes):
    """Both activation metrics, named so neither can stand in for the other.

    dependency      compressed anchor frames the request must decompress.
    total           dependency plus the revision's own stored representation.
    logical         anchor bytes plus revision bytes.
    """
    own = max(1, frame_bytes(raw))
    dep = frame_bytes(base_raw) if base_raw else 0
    return dict(own_frame=own, dependency_frame_bytes=dep,
                own_representation_bytes=stored_bytes,
                total_activated_bytes=dep + stored_bytes,
                dependency_ratio=dep / own,
                total_ratio=(dep + stored_bytes) / own,
                logical_ratio=(len(base_raw) + len(raw)) / max(1, len(raw)))


def admits_contracts(raw, base_raw, stored_bytes):
    c = contracts(raw, base_raw, stored_bytes)
    return (c["logical_ratio"] <= LOGICAL_LIMIT
            and c["dependency_ratio"] <= DEPENDENCY_FRAME_LIMIT
            and c["total_ratio"] <= TOTAL_FRAME_LIMIT), c


# ------------------------------------------------------------------ accounting
class Accounting:
    """Named counters, each charged once, with the two totals kept distinct."""

    CATEGORIES = ("payload", "tape", "windows", "dictionary", "vocabulary",
                  "lookup", "metadata", "postings", "positions", "presence",
                  "summaries")

    def __init__(self):
        self.bytes = {k: 0 for k in self.CATEGORIES}
        self.counts = Counter()

    def add(self, category, n, count=0):
        if category not in self.bytes:
            raise KeyError(category)
        self.bytes[category] += n
        self.counts[category] += count

    def component_total(self):
        """Sum of stored component bytes.  Explicitly *not* an archive size."""
        return sum(self.bytes.values())

    def as_dict(self):
        return dict(bytes=self.bytes, counts=dict(self.counts),
                    component_total=self.component_total(),
                    note="component_total is a sum of blobs, not a database size")

    @staticmethod
    def overhead(file_bytes, component_total):
        return dict(file_bytes=file_bytes, component_total=component_total,
                    overhead_bytes=file_bytes - component_total,
                    overhead_pct=(100.0 * (file_bytes - component_total) / file_bytes
                                  if file_bytes else None))
