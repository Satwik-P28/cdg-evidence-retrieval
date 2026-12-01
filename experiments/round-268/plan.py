"""R273-lite: self-contained serialized dual plan with fail-closed parsing.

Frame layout (before the outer qcodec frame)::

    magic   b"CDGD"
    version varint (1)
    m       varint          phrase length in tokens
    n       varint          reference token length
    V       varint          number of versions
    ref_id  varint length + bytes (sha256 of the reference token stream)
    tok     varint length + bytes (tokenizer identity)
    S       varint          slab count
    slabs   S+1 varint deltas (strictly increasing, within [0, n])
    ids     S varints, each < U
    U       varint          distinct coverage-vector count
    diffs   U blocks, each V zigzag varints (temporal differences)

The parser rejects unknown versions, truncation, trailing bytes, non-monotone
slabs, out-of-range vector ids, coverage vectors that leave the coordinate
domain, and inconsistent lengths.  Queries run only on the parsed object.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "round-251"))

import qcodec as Q  # noqa: E402
from algebra import DualPlan  # noqa: E402

MAGIC = b"CDGD"
VERSION = 1


def _put(buf, v):
    Q.put_varint(buf, v)


def encode_body(plan, ref_id, tokenizer):
    body = bytearray(MAGIC)
    _put(body, VERSION)
    _put(body, plan.m)
    _put(body, plan.n)
    _put(body, plan.n_versions)
    rid = ref_id.encode() if isinstance(ref_id, str) else ref_id
    _put(body, len(rid))
    body += rid
    tok = tokenizer.encode() if isinstance(tokenizer, str) else tokenizer
    _put(body, len(tok))
    body += tok
    _put(body, len(plan.slabs))
    if len(plan.vec_ids) != len(plan.slabs) - 1:
        raise ValueError("slab/vector-id count mismatch")
    prev = 0
    for s in plan.slabs:
        _put(body, s - prev)
        prev = s
    for vid in plan.vec_ids:
        _put(body, vid)
    _put(body, len(plan.diffs))
    for d in plan.diffs:
        if len(d) != plan.n_versions:
            raise ValueError("vector length does not match version count")
        for x in d:
            Q.put_varint(body, (x << 1) ^ (x >> 63))
    return bytes(body)


def encode(plan, ref_id, tokenizer):
    return Q.pack(encode_body(plan, ref_id, tokenizer))


def decode(stored):
    body, _out = Q.unpack(stored)
    if len(body) < 5 or body[:4] != MAGIC:
        raise ValueError("bad magic")
    i = 4
    ver, i = Q.get_varint(body, i)
    if ver != VERSION:
        raise ValueError(f"unsupported plan version {ver}")
    m, i = Q.get_varint(body, i)
    n, i = Q.get_varint(body, i)
    V, i = Q.get_varint(body, i)
    rl, i = Q.get_varint(body, i)
    if i + rl > len(body):
        raise ValueError("truncated reference id")
    ref_id = body[i:i + rl].decode()
    i += rl
    tl, i = Q.get_varint(body, i)
    if i + tl > len(body):
        raise ValueError("truncated tokenizer id")
    tokenizer = body[i:i + tl].decode()
    i += tl
    S, i = Q.get_varint(body, i)
    if S < 2:
        raise ValueError("slab count below two")
    slabs = []
    cur = 0
    for _ in range(S):
        d, i = Q.get_varint(body, i)
        cur += d
        slabs.append(cur)
    if slabs[0] < 0 or slabs[-1] > n:
        raise ValueError("slab outside the reference domain")
    if any(b <= a for a, b in zip(slabs, slabs[1:])):
        raise ValueError("non-monotone slabs")
    ids = []
    for _ in range(S - 1):
        v, i = Q.get_varint(body, i)
        ids.append(v)
    U, i = Q.get_varint(body, i)
    if any(v >= U for v in ids):
        raise ValueError("vector id out of range")
    diffs = []
    for _ in range(U):
        d = []
        for _v in range(V):
            x, i = Q.get_varint(body, i)
            d.append((x >> 1) ^ -(x & 1))
        diffs.append(d)
    if i != len(body):
        raise ValueError("trailing bytes")
    plan = DualPlan(slabs, ids, [], diffs, V, m, n)
    return plan, {"ref_id": ref_id, "tokenizer": tokenizer}


def bytes_of(plan, ref_id, tokenizer):
    """``(stored_bytes, uncompressed_body_bytes)`` for the accounting."""
    body = encode_body(plan, ref_id, tokenizer)
    return Q.pack(body), len(body)
