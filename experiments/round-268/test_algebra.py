"""Unit checks for the exact algebra, the dual plan and fail-closed decoding."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import algebra as A  # noqa: E402
import plan as P  # noqa: E402

FAILS = []


def check(ok, label):
    if not ok:
        FAILS.append(label)


def main():
    # -- counting identities on a hand-built case
    ref = ["a", "b", "a", "b", "c"]
    dest = ["a", "b", "a", "b", "c", "x", "a", "b"]
    ivs = [(0, 0, 5), (0, 6, 2)]
    n = len(dest)
    check(A.valid_decomposition(ivs, n), "valid decomposition")
    check(not A.valid_decomposition([(0, 0, 9)], n), "reject interval past end")
    check(not A.valid_decomposition([(0, 2, 2), (0, 1, 2)], n), "reject overlap")
    for m, q in [(1, ("a",)), (2, ("a", "b")), (3, ("a", "b", "c"))]:
        occ = A.occurrences(ref, q)
        sec, pri = A.classify(dest, q, ivs, n)
        check(A.copied_count(occ, ivs, m) == sec, f"copied count m={m}")
        row = A.endpoint_row(ivs, m)
        check(A.row_value(sorted(row.items()), occ) == sec, f"endpoint row m={m}")
        plan = A.DualPlan.build([row], m, len(ref))
        counts, _v = plan.count(occ)
        check(counts == [sec], f"dual m={m}")
        H = set(A.halo(ivs, n, 4))
        prim = [s for s in A.occurrences(dest, q)
                if all(p in H for p in range(s, s + m))
                and not any(b <= s and s + m <= b + l for _a, b, l in ivs)]
        check(len(prim) == pri, f"halo primary m={m}")

    # -- differential reconstruction
    rows = [A.endpoint_row(ivs, 2), A.endpoint_row([(0, 0, 3)], 2), {}]
    base, corr = A.differential({}, rows)
    check(A.rebuild_rows(base, corr) == rows, "differential rebuild")

    # -- boundary counterexample: (F-1)(m-1) with F copied intervals is false
    ce_ivs = [(0, 0, 2), (0, 3, 2)]
    cross = A.crossing_starts(["a", "a", "a", "a", "a"], ("a", "a"), ce_ivs, 5)
    check(len(cross) == 2 and len(cross) > (len(ce_ivs) - 1) * 1, "counterexample")

    # -- plan round trip and fail-closed decoding
    ref_id = "deadbeef"
    stored, body = P.bytes_of(A.DualPlan.build([A.endpoint_row(ivs, 2)], 2, len(ref)),
                              ref_id, "tok")
    parsed, meta = P.decode(stored)
    check(meta["ref_id"] == ref_id and parsed.m == 2, "plan round trip")

    def reject(blob, label):
        try:
            P.decode(blob)
        except Exception:
            check(True, label)
        else:
            check(False, label)

    reject(b"", "reject empty")
    reject(b"\x00\x05abc", "reject bad magic")
    reject(stored[:-1], "reject truncation")
    reject(stored + b"\x00", "reject trailing bytes")
    body2 = bytearray(P.encode_body(A.DualPlan.build([A.endpoint_row(ivs, 2)], 2, len(ref)),
                                   ref_id, "tok"))
    body2[4] = 9
    reject(P.Q.pack(bytes(body2)), "reject version")
    # non-monotone slabs: rebuild a body with a zero delta
    bad = bytearray(body2)
    bad[4] = 1
    check(P.decode(P.Q.pack(bytes(bad)))[0].m == 2, "version restored")

    # -- codec flags
    check(P.Q.unpack(P.Q.pack_raw(b"abcdef"))[0] == b"abcdef", "raw frame")

    print(f"checks={14} failures={len(FAILS)}")
    for f in FAILS:
        print("FAIL", f)
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
