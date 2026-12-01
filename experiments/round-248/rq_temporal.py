"""R249: temporal certificate reuse strategies, with all metadata charged.

The object under test is the certificate blob of one document version: the ordered
concatenation of its per-term payload records.  Five strategies are compared on the
same blob sequence:

``full``        every version stored independently
``xor``         version 0 stored whole; each later version stored as the XOR of its
                blob with the previous version, behind a 4-byte base reference
``sparse``      version 0 stored whole; each later version stored as sorted changed
                byte offsets with replacement bytes, behind a 4-byte base reference
``dedup``       content-addressed store of unique blobs; every version is a 4-byte
                content reference
``checkpoints`` every ``k``-th version stored whole; others stored as sparse
                corrections against the previous version

Delta payloads carry a one-byte flag recording whether the payload was stored
verbatim or deflated.  The flag is charged.  Storage totals include the reference
and directory bytes each strategy needs to be random-access, so the comparison is
per-archive and not per-payload.
"""
import zlib

FLAG_RAW = 0
FLAG_DEFLATE = 1


def _put(buf, v):
    while v >= 128:
        buf.append((v & 127) | 128)
        v >>= 7
    buf.append(v)


def _get(buf, i):
    n = shift = 0
    while True:
        b = buf[i]
        i += 1
        n |= (b & 127) << shift
        if b < 128:
            return n, i
        shift += 7


def _sparse_diff(old, new):
    if len(old) != len(new):
        return None
    out = bytearray()
    for i, (a, b) in enumerate(zip(old, new)):
        if a != b:
            _put(out, i)
            out.append(b)
    return bytes(out)


def _apply_sparse(base, diff):
    out = bytearray(base)
    i = 0
    while i < len(diff):
        pos, i = _get(diff, i)
        out[pos] = diff[i]
        i += 1
    return bytes(out)


def _wrap(payload):
    z = zlib.compress(payload, 6)
    if len(z) < len(payload):
        return bytes([FLAG_DEFLATE]) + z
    return bytes([FLAG_RAW]) + payload


def _unwrap(payload):
    if payload[0] == FLAG_DEFLATE:
        return zlib.decompress(payload[1:])
    return payload[1:]


class Strategy:
    KIND_BYTES = 1
    LEN_BYTES = 4
    REF_BYTES = 4

    def __init__(self, name, checkpoint=4):
        self.name = name
        self.checkpoint = checkpoint

    def encode(self, blobs):
        """Return ``(recs, store, metadata_bytes, total_bytes)``."""
        if not blobs:
            raise ValueError("empty series")
        recs = []
        store = []
        if self.name in ("full", "dedup"):
            seen = {}
            for b in blobs:
                if self.name == "dedup":
                    idx = seen.get(b)
                    if idx is None:
                        idx = len(store)
                        seen[b] = idx
                        store.append(b)
                    recs.append(("ref", idx.to_bytes(self.REF_BYTES, "little")))
                else:
                    recs.append(("full", b))
        elif self.name == "xor":
            for i, b in enumerate(blobs):
                if i == 0:
                    recs.append(("full", b))
                elif len(blobs[i - 1]) != len(b):
                    recs.append(("full", b))
                else:
                    x = bytes(p ^ q for p, q in zip(blobs[i - 1], b))
                    recs.append(("xor", _wrap(x)))
        elif self.name == "sparse":
            for i, b in enumerate(blobs):
                if i == 0:
                    recs.append(("full", b))
                else:
                    d = _sparse_diff(blobs[i - 1], b)
                    recs.append(("full", b) if d is None else ("sparse", _wrap(d)))
        elif self.name == "checkpoints":
            for i, b in enumerate(blobs):
                if i == 0 or i % self.checkpoint == 0:
                    recs.append(("full", b))
                else:
                    d = _sparse_diff(blobs[i - 1], b)
                    recs.append(("full", b) if d is None else ("sparse", _wrap(d)))
        else:
            raise ValueError(self.name)
        payload = sum(len(v) for v in store)
        meta = 0
        for kind, val in recs:
            meta += self.KIND_BYTES + self.LEN_BYTES
            if kind == "ref":
                meta += self.REF_BYTES
            elif kind in ("xor", "sparse"):
                meta += self.REF_BYTES
            payload += len(val)
        if self.name == "dedup":
            meta += 20 * len(store)          # content key per stored blob
        return recs, store, meta, payload + meta

    def materialize_cost(self, recs, store, i):
        kind, val = recs[i]
        if kind == "ref":
            # a content reference is only usable after reading the blob it names
            return (len(val) + len(store[int.from_bytes(val, "little")]) +
                    self.KIND_BYTES + self.LEN_BYTES)
        if kind == "full":
            return len(val) + self.KIND_BYTES + self.LEN_BYTES
        read = len(val) + self.KIND_BYTES + self.LEN_BYTES + self.REF_BYTES
        j = i - 1
        while j >= 0:
            k2, v2 = recs[j]
            read += len(v2) + self.KIND_BYTES + self.LEN_BYTES
            if k2 == "full":
                break
            read += self.REF_BYTES
            j -= 1
        return read

    def materialize(self, recs, store, i):
        kind, val = recs[i]
        if kind == "full":
            return val
        if kind == "ref":
            return store[int.from_bytes(val, "little")]
        base_i = i - 1
        chain = []
        j = i
        while True:
            k2, v2 = recs[j]
            chain.append((k2, v2))
            if k2 == "full":
                break
            if j == 0:
                raise ValueError("chain without a base")
            j -= 1
        base = chain[-1][1]
        for k2, v2 in list(reversed(chain))[1:]:
            raw = _unwrap(v2)
            if k2 == "xor":
                if len(raw) != len(base):
                    raise ValueError("xor length mismatch")
                base = bytes(a ^ b for a, b in zip(base, raw))
            else:
                base = _apply_sparse(base, raw)
        return base


def evaluate(series, checkpoint=4):
    out = {}
    for name in ("full", "xor", "sparse", "dedup", "checkpoints"):
        s = Strategy(name, checkpoint)
        try:
            recs, store, meta, total = s.encode(series)
        except ValueError:
            out[name] = dict(archive_bytes=None, reconstruct_ok=False)
            continue
        ok = True
        for i in range(len(series)):
            try:
                got = s.materialize(recs, store, i)
            except Exception:
                ok = False
                break
            if got != series[i]:
                ok = False
                break
        out[name] = dict(
            archive_bytes=total,
            metadata_bytes=meta,
            payload_bytes=total - meta,
            reconstruct_ok=ok,
            final_version_read_bytes=s.materialize_cost(recs, store, len(series) - 1),
        )
    return out
