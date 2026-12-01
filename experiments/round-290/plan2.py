"""R273: strict, fail-closed container for the sparse dual plan.

This is the R270 ``plan.py`` container tightened to the parsing contract the
campaign asks for.  Every rejection below is exercised by
``test_round290.py``:

* valid phrase length and version count (``1 <= m <= MAX_M``, ``1 <= V <= MAX_V``)
* exact reference-domain coverage (``slabs[0] == 0`` and ``slabs[-1] == n``,
  strictly increasing, every breakpoint inside ``[0, n]``)
* valid vector ids (``< U``, exactly one per slab, ``U == 0`` when there is one
  breakpoint)
* bounded allocation (``n``, ``S``, ``U``, nonzero counts and the decompressed
  body size are all capped before anything is allocated)
* canonical integer decoding (minimal-length unsigned LEB128 only; explicit
  zero coefficients are rejected because the sparse form omits them)
* nonnegative reconstructed coverage (temporal prefix sums of every vector lie in
  ``[0, n]``)
* overflow checks (|coefficient| and the total element count are bounded)
* reference and tokenizer binding (64-hex reference id; caller-supplied expected
  tokenizer must match)
* trailing-byte rejection
* explicit handling of empty references (``n == 0`` -> one breakpoint, no slabs)

Structural parsing is not cryptographic authentication: nothing here proves who
wrote the bytes, and two archives can share a vector id and be corrupted
together.  Source authenticity is a separate, separately measured property
(R268 §2.1).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "round-251"))

import qcodec as Q  # noqa: E402
from sparse import SparseKernel  # noqa: E402

MAGIC = b"CDGS"
VERSION = 2

MAX_M = 1024
MAX_N = 1 << 24
MAX_V = 1 << 16
MAX_S = 1 << 20
MAX_U = 1 << 20
MAX_NZ = 1 << 22
MAX_COEF = 1 << 30
MAX_CELLS = 1 << 26          # V * U guard against bounded-allocation abuse
MAX_BODY = 1 << 28
HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")


# ------------------------------------------------------------------ integers
def put_uv(buf, v):
    if v < 0:
        raise ValueError("negative unsigned varint")
    Q.put_varint(buf, v)


def get_uv(body, i, limit=64):
    """Canonical minimal-length unsigned LEB128 with an explicit shift bound."""
    n = 0
    shift = 0
    start = i
    while True:
        if i >= len(body):
            raise ValueError("truncated varint")
        b = body[i]
        i += 1
        if shift >= limit:
            raise ValueError("varint exceeds %d bits" % limit)
        n |= (b & 127) << shift
        if b < 128:
            if b == 0 and i - start > 1:
                raise ValueError("non-canonical varint")
            return n, i
        shift += 7


def zigzag(x):
    return (x << 1) ^ (x >> 63)


def unzigzag(u):
    return (u >> 1) ^ -(u & 1)


# ------------------------------------------------------------------ encoding
def encode_body(plan, ref_id, tokenizer):
    """Serialized body plus the byte range of every vector block.

    Returns ``(body, header_bytes, [(start, end), ...])`` so a query can charge
    exactly the block bytes it reads.
    """
    body = bytearray(MAGIC)
    put_uv(body, VERSION)
    put_uv(body, plan.m)
    put_uv(body, plan.n)
    put_uv(body, plan.n_versions)
    rid = ref_id.encode() if isinstance(ref_id, str) else bytes(ref_id)
    if not HEX64.match(rid.decode("ascii", "replace")):
        raise ValueError("reference id must be 64 lowercase hex characters")
    put_uv(body, len(rid))
    body += rid
    tok = tokenizer.encode() if isinstance(tokenizer, str) else bytes(tokenizer)
    if not tok or len(tok) > 64:
        raise ValueError("tokenizer identity must be 1..64 bytes")
    put_uv(body, len(tok))
    body += tok
    S = len(plan.slabs)
    if S < 1:
        raise ValueError("empty slab partition")
    if len(plan.vec_ids) != S - 1:
        raise ValueError("slab/vector-id count mismatch")
    put_uv(body, S)
    prev = 0
    for k, s in enumerate(plan.slabs):
        d = s - prev
        if k and d <= 0:
            raise ValueError("non-monotone slabs")
        if d < 0 or s > plan.n:
            raise ValueError("slab outside the reference domain")
        put_uv(body, d)
        prev = s
    if plan.slabs[0] != 0 or plan.slabs[-1] != plan.n:
        raise ValueError("slabs do not cover the reference domain exactly")
    for vid in plan.vec_ids:
        put_uv(body, vid)
    U = len(plan.nz_pos)
    put_uv(body, U)
    header = len(body)
    blocks = []
    for vid in range(U):
        start = len(body)
        pos = plan.nz_pos[vid]
        val = plan.nz_val[vid]
        if len(pos) != len(val):
            raise ValueError("position/value length mismatch")
        put_uv(body, len(pos))
        prev = -1
        for j in range(len(pos)):
            p = pos[j]
            if not 0 <= p < plan.n_versions:
                raise ValueError("temporal coefficient outside the version range")
            d = p if j == 0 else p - prev
            if j and d <= 0:
                raise ValueError("non-increasing temporal positions")
            if val[j] == 0:
                raise ValueError("explicit zero coefficient is not canonical")
            if abs(val[j]) > MAX_COEF:
                raise ValueError("coefficient exceeds bound")
            put_uv(body, d)
            put_uv(body, zigzag(val[j]))
            prev = p
        blocks.append((start, len(body)))
    if header > MAX_BODY:
        raise ValueError("header exceeds bound")
    return bytes(body), header, blocks


def bytes_of(plan, ref_id, tokenizer):
    """``(framed bytes, body bytes, header bytes, per-vector block sizes)``."""
    body, header, blocks = encode_body(plan, ref_id, tokenizer)
    return (Q.pack(body), len(body), header,
            [b - a for a, b in blocks])


def encode(plan, ref_id, tokenizer):
    return bytes_of(plan, ref_id, tokenizer)[0]


# ------------------------------------------------------------------ decoding
def decode(stored, expect_tokenizer=None, expect_ref_id=None):
    """Parse a stored plan, rejecting every contract violation above."""
    if not stored:
        raise ValueError("empty record")
    body, _decompressed = Q.unpack(stored)
    if len(body) > MAX_BODY:
        raise ValueError("body exceeds bounded allocation")
    if len(body) < 5 or body[:4] != MAGIC:
        raise ValueError("bad magic")
    i = 4
    ver, i = get_uv(body, i)
    if ver != VERSION:
        raise ValueError("unsupported plan version %d" % ver)
    m, i = get_uv(body, i)
    if not 1 <= m <= MAX_M:
        raise ValueError("phrase length outside [1, %d]" % MAX_M)
    n, i = get_uv(body, i, limit=32)
    if n > MAX_N:
        raise ValueError("reference length exceeds bound")
    V, i = get_uv(body, i)
    if not 1 <= V <= MAX_V:
        raise ValueError("version count outside [1, %d]" % MAX_V)
    rl, i = get_uv(body, i)
    if rl != 64 or i + rl > len(body):
        raise ValueError("reference id must be a 64-byte hex digest")
    ref_id = body[i:i + rl].decode("ascii", "replace")
    i += rl
    if not HEX64.match(ref_id):
        raise ValueError("reference id is not 64 lowercase hex characters")
    tl, i = get_uv(body, i)
    if not 1 <= tl <= 64 or i + tl > len(body):
        raise ValueError("tokenizer identity must be 1..64 bytes")
    tokenizer = body[i:i + tl].decode("ascii", "replace")
    i += tl
    if expect_tokenizer is not None and tokenizer != expect_tokenizer:
        raise ValueError("tokenizer binding mismatch")
    if expect_ref_id is not None and ref_id != expect_ref_id:
        raise ValueError("reference binding mismatch")
    S, i = get_uv(body, i)
    if not 1 <= S <= MAX_S:
        raise ValueError("breakpoint count outside [1, %d]" % MAX_S)
    slabs = []
    cur = 0
    for k in range(S):
        d, i = get_uv(body, i, limit=32)
        if k and d == 0:
            raise ValueError("non-monotone slabs")
        cur += d
        if cur > n:
            raise ValueError("slab outside the reference domain")
        slabs.append(cur)
    if slabs[0] != 0:
        raise ValueError("slab partition does not start at zero")
    if slabs[-1] != n:
        raise ValueError("slab partition does not cover the reference domain")
    ids = []
    for _ in range(S - 1):
        v, i = get_uv(body, i)
        ids.append(v)
    U, i = get_uv(body, i)
    if U > MAX_U:
        raise ValueError("vector count exceeds bound")
    if S == 1 and U != 0:
        raise ValueError("nonempty vector table for a single breakpoint")
    if S > 1 and U == 0 and ids:
        raise ValueError("vector ids without a vector table")
    if any(v >= U for v in ids):
        raise ValueError("vector id out of range")
    if V * max(U, 1) > MAX_CELLS:
        raise ValueError("dense equivalent exceeds bounded allocation")
    blocks = []
    nz_pos = []
    nz_val = []
    total_nz = 0
    for _ in range(U):
        start = i
        k, i = get_uv(body, i)
        if k > MAX_NZ:
            raise ValueError("nonzero count exceeds bound")
        total_nz += k
        if total_nz > MAX_NZ:
            raise ValueError("total nonzeros exceed bound")
        pos = []
        val = []
        cur = 0
        for j in range(k):
            d, i = get_uv(body, i)
            if j and d == 0:
                raise ValueError("non-increasing temporal positions")
            if j == 0:
                cur = d
            else:
                cur += d
            if cur >= V:
                raise ValueError("temporal coefficient outside the version range")
            u, i = get_uv(body, i)
            z = unzigzag(u)
            if z == 0:
                raise ValueError("explicit zero coefficient is not canonical")
            if abs(z) > MAX_COEF:
                raise ValueError("coefficient exceeds bound")
            pos.append(cur)
            val.append(z)
        nz_pos.append(pos)
        nz_val.append(val)
        blocks.append((start, i))
    if i != len(body):
        raise ValueError("trailing bytes")
    # nonnegative reconstructed coverage, computed the way a query computes it
    for vid in range(U):
        pos = nz_pos[vid]
        val = nz_val[vid]
        counts = [0] * V
        for j in range(len(pos)):
            counts[pos[j]] += val[j]
        run = 0
        for v in range(V):
            run += counts[v]
            if run < 0:
                raise ValueError("negative reconstructed coverage")
            if run > n:
                raise ValueError("reconstructed coverage exceeds the reference")
    plan = SparseKernel(slabs, ids, nz_pos, nz_val, V, m, n,
                        [b - a for a, b in blocks])
    return plan, {"ref_id": ref_id, "tokenizer": tokenizer,
                  "body_bytes": len(body), "nonzero_total": total_nz,
                  "header_bytes": blocks[0][0] if blocks else len(body)}
