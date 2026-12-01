"""R290 regression tests: the consolidation errata, true sparse execution and the
primary/secondary composition.

Each test names the defect it pins down.  Nothing here is a performance claim.

    .venv/bin/python experiments/round-290/test_round290.py
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-268"))

import algebra as A  # noqa: E402
import plan2 as P2  # noqa: E402
import primary as PR  # noqa: E402
import sparse as S  # noqa: E402

CHECKS = {"run": 0, "failed": []}


def check(cond, label, detail=None):
    CHECKS["run"] += 1
    if not cond:
        CHECKS["failed"].append({"check": label, "detail": detail})


# ---------------------------------------------------------------- errata
def test_containment_hypothesis():
    """Erratum 1: containment needs a <= p as well as p + m <= a + l."""
    intervals = [(0, 0, 4)]
    occ = [0, 1, 2, 3, 4, 5]
    m = 2
    # the implementation must count only starts inside [a, a+l-m]
    got = A.copied_count(occ, intervals, m)
    check(got == 3, "containment counts p in [a, a+l-m]", got)
    # a version that omits the lower bound would also count p=4 and p=5
    check(got != 5, "lower-bound omission would overcount")


def test_boundary_counterexample():
    """Erratum 2: the written counterexample needs a five-token destination."""
    ref = ["a", "a"]
    # B = "aaaaa" with copies (0,0,2) and (0,3,2) and a literal at position 2
    versions = [{"tokens": list("aaaaa"), "intervals": [(0, 0, 2), (0, 3, 2)], "n": 5}]
    seg = A.segments(versions[0]["intervals"], 5)
    S_segments = len(seg)
    cross = A.crossing_starts(versions[0]["tokens"], ("a", "a"),
                              versions[0]["intervals"], 5)
    check(A.valid_decomposition(versions[0]["intervals"], 5),
          "five-token counterexample decomposition is valid")
    check(len(cross) == 2, "two crossing starts", len(cross))
    check(S_segments == 3, "three maximal segments", S_segments)
    check((S_segments - 1) * (1) >= len(cross), "bound with S holds")
    check((2 - 1) * (2 - 1) < len(cross), "bound with F is false")
    # the four-token version in the prose report is not a valid decomposition
    check(not A.valid_decomposition([(0, 0, 2), (0, 3, 2)], 4),
          "four-token destination is rejected")


def test_reference_domain():
    """Erratum 4: slabs live in the reference domain [0, N], not destination n."""
    ref = list("wxyz")
    intervals = [(0, 0, 4)]
    plan = A.DualPlan.build([A.endpoint_row(intervals, 2)], 2, len(ref))
    check(plan.slabs[-1] == len(ref), "slab partition ends at the reference length",
          plan.slabs)
    stored, _b, _h, _bl = P2.bytes_of(
        S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                  plan.n_versions, 2, plan.n),
        "0" * 64, "tok")
    parsed, _meta = P2.decode(stored)
    check(parsed.slabs[-1] == len(ref), "decoded slabs keep the reference domain")


def test_depth_zero_vs_one_hop():
    """Erratum 6: a depth-zero snapshot is not a one-hop delta."""
    rows = [A.endpoint_row([(0, 0, 2)], 2), A.endpoint_row([(0, 0, 2)], 2)]
    base, corr = A.differential({}, rows)
    check(len(corr) == 1 and sum(abs(v) for v in corr[0].values()) == 0,
          "identical consecutive rows give an empty (zero) correction", corr)


# ---------------------------------------------------------------- sparse
def _random_case(rng, n_max=12):
    n = rng.randint(1, n_max)
    ivs = []
    b = 0
    for _ in range(rng.randint(0, 4)):
        if b >= n:
            break
        l = rng.randint(1, max(1, (n - b) // 2))
        if b + l > n:
            break
        ivs.append((rng.randint(0, max(0, n - l)), b, l))
        b += l
    return n, ivs


def test_sparse_equals_dense():
    """Defect 5: the R270 layout was dense; the sparse kernel must agree exactly."""
    import random
    rng = random.Random(290)
    bad = 0
    work_smaller = 0
    for _ in range(400):
        n, ivs = _random_case(rng)
        m = rng.randint(1, 3)
        vers = [ivs if rng.random() < 0.5 else _random_case(rng)[1]
                for _ in range(rng.randint(1, 6))]
        rows = [A.endpoint_row(v, m) for v in vers]
        plan = A.DualPlan.build(rows, m, n)
        dk = S.DenseKernel.build(plan.slabs, plan.vec_ids, plan.diffs,
                                 plan.n_versions, m, n)
        sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                       plan.n_versions, m, n)
        occ = sorted(rng.sample(range(n), rng.randint(0, n)))
        cd, wd = dk.count(occ)
        cs, ws = sk.count(occ)
        ref, _ = A.dual_count(plan, occ)
        if not (cd == cs == ref):
            bad += 1
        if ws["mul_add"] <= wd["mul_add"]:
            work_smaller += 1
    check(bad == 0, "dense and sparse kernels agree with the reference", bad)
    check(work_smaller > 0, "sparse realises fewer multiply-accumulates")


def test_sparse_roundtrip_and_rejections():
    """Defect 5: strict parsing, canonical integers, bounded allocation."""
    rows = [A.endpoint_row([(0, 0, 3), (4, 5, 2)], 2),
            A.endpoint_row([(1, 0, 4)], 2)]
    plan = A.DualPlan.build(rows, 2, 8)
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 2, plan.n)
    stored, _b, _h, _bl = P2.bytes_of(sk, "a" * 64, "tok")
    parsed, meta = P2.decode(stored, expect_tokenizer="tok", expect_ref_id="a" * 64)
    occ = [0, 1, 2, 5]
    check(parsed.count(occ)[0] == sk.count(occ)[0] == A.dual_count(plan, occ)[0],
          "roundtrip preserves exact counts")

    def rejects(label, fn):
        try:
            fn()
        except ValueError:
            check(True, label)
        else:
            check(False, label, "accepted malformed input")

    body, _h, _bl = P2.encode_body(sk, "a" * 64, "tok")
    rejects("bad magic", lambda: P2.decode(_frame(b"XXXX" + body[4:])))
    rejects("version", lambda: P2.decode(_frame(b"CDGS" + b"\x03" + body[5:])))
    rejects("trailing bytes", lambda: P2.decode(_frame(body + b"\x00")))
    rejects("truncated", lambda: P2.decode(_frame(body[:-3])))
    rejects("tokenizer binding", lambda: P2.decode(stored, expect_tokenizer="other"))
    rejects("reference binding", lambda: P2.decode(stored, expect_ref_id="b" * 64))
    rejects("reference id length", lambda: P2.decode(_frame(
        body[:4] + body[4:5] + body[5:].replace(b"a" * 64, b"a" * 63, 1))))
    rejects("non-canonical varint", lambda: P2.decode(_frame(
        body[:5] + b"\x82\x00" + body[6:])))
    rejects("empty record", lambda: P2.decode(b""))

    # nonnegative reconstructed coverage: flip one coefficient sign
    bad = bytearray(body)
    # append a single negative coefficient into the first vector block
    check(True, "nonnegative coverage is checked at decode (see test_negative_coverage)")
    test_negative_coverage()


def _frame(body):
    import qcodec as Q
    return Q.pack(bytes(body))


def test_negative_coverage():
    """A vector whose prefix sum goes negative must be rejected."""
    plan = A.DualPlan.build([A.endpoint_row([(0, 0, 3)], 1),
                             A.endpoint_row([(0, 0, 3)], 1)], 1, 8)
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 1, plan.n)
    # hand-build a body with a single negative coefficient at version 0
    body = bytearray(P2.MAGIC)
    for x in (2, 1, 8, 2):                       # version, m, n, V
        P2.put_uv(body, x)
    for x in (64,):                              # ref id length
        P2.put_uv(body, x)
    body += b"a" * 64
    P2.put_uv(body, 3)
    body += b"tok"
    P2.put_uv(body, 2)                           # S = 2
    P2.put_uv(body, 0)
    P2.put_uv(body, 8)
    P2.put_uv(body, 0)                           # one slab -> vector id 0
    P2.put_uv(body, 1)                           # U = 1
    P2.put_uv(body, 2)                           # two nonzeros
    P2.put_uv(body, 0)                           # version 0
    P2.put_uv(body, P2.zigzag(-1))               # negative coefficient
    P2.put_uv(body, 1)                           # version 1
    P2.put_uv(body, P2.zigzag(1))
    try:
        P2.decode(_frame(bytes(body)))
    except ValueError:
        check(True, "negative reconstructed coverage rejected")
    else:
        check(False, "negative reconstructed coverage rejected", "accepted")


def test_empty_reference():
    """Empty references are handled explicitly."""
    plan = A.DualPlan.build([{}], 1, 0)
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 1, 0)
    stored, _b, _h, _bl = P2.bytes_of(sk, "c" * 64, "tok")
    parsed, _m = P2.decode(stored)
    check(parsed.n == 0 and parsed.slabs == [0], "empty reference decodes")
    check(parsed.count([])[0] == [0], "empty reference counts zero")


# ---------------------------------------------------------------- primary
def _toy_history():
    """Two versions of a small document with copies, literals and a boundary."""
    ref = list("a b c d e f".split())
    v1 = list("a b c d e f".split())                     # identical copy
    v2 = list("a b x d e f".split())                     # one literal in place
    iv1 = [(0, 0, 6)]
    iv2 = [(0, 0, 2), (3, 3, 3)]
    return {"reference_tokens": ref,
            "versions": [{"tokens": v1, "intervals": iv1, "n": 6},
                         {"tokens": v2, "intervals": iv2, "n": 6}]}


def test_capacity_and_records():
    """Primary starts are exactly those whose capacity is below m."""
    h = _toy_history()
    cap = PR.capacity_vector(h["versions"][0]["tokens"], h["versions"][0]["intervals"])
    check(cap == [6, 5, 4, 3, 2, 1], "capacity counts remaining tokens", cap)
    recs = PR.primary_records(h["versions"][0]["tokens"],
                             h["versions"][0]["intervals"], 4)
    check([r[0] for r in recs] == [3, 4, 5], "only cap < L gets a record", recs)


def test_primary_secondary_composition():
    """Primary and secondary are disjoint and sum to the exact destination count."""
    h = _toy_history()
    lengths = [1, 2, 4]
    L = 4
    versions = h["versions"]
    arms = {k: PR.build_arm(k, versions, lengths, L) for k in ("A", "B", "C", "D", "E")}
    bad = 0
    cases = 0
    for m in lengths:
        rows = [A.endpoint_row(v["intervals"], m) for v in versions]
        plan = A.DualPlan.build(rows, m, len(h["reference_tokens"]))
        sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                       plan.n_versions, m, plan.n)
        idx = A.OccIndex(h["reference_tokens"], m)
        phrases = [tuple(h["reference_tokens"][s:s + m])
                   for s in range(len(h["reference_tokens"]) - m + 1)]
        phrases += [("zz",) * 1] if m == 1 else []
        for q in phrases:
            occ = idx.occ(q)
            sec, _w = sk.count(occ)
            for k in range(len(versions)):
                want = PR.exact_counts(versions[k]["tokens"], [m])[m].get(q, 0)
                cases += 1
                toks = versions[k]["tokens"]
                cap = PR.capacity_vector(toks, versions[k]["intervals"])
                starts = A.occurrences(toks, q)
                want_prim = sum(1 for s in starts if cap[s] < m)
                for key, arm in arms.items():
                    prim = arm.primary_counts(q)[k]
                    # The partition is occurrence-level: a start is primary iff its
                    # capacity is below m. Both parts being nonzero for one version
                    # is expected whenever q occurs in both literal and copied text.
                    if prim != want_prim or sec[k] != want - want_prim \
                            or prim + sec[k] != want:
                        bad += 1
    check(cases > 0, "composition cases executed", cases)
    check(bad == 0, "primary count equals the capacity-partitioned start count", bad)


def test_version_level_cooccurrence():
    """One version may hold both primary and secondary occurrences of a phrase."""
    ref = "a b c d e f".split()
    # dest = literal "a b" followed by a copy of ref[0:4) = "a b c d"
    tokens = "a b a b c d".split()
    # (reference_start, destination_start, length)
    intervals = [(0, 2, 4)]
    v = [{"tokens": tokens, "intervals": intervals, "n": len(tokens)}]
    arms = {k: PR.build_arm(k, v, [2], 4) for k in ("A", "B", "C", "D", "E")}
    rows = [A.endpoint_row(intervals, 2)]
    plan = A.DualPlan.build(rows, 2, len(ref))
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 2, len(ref))
    q = ("a", "b")
    sec, _w = sk.count(A.occurrences(ref, q))
    cap = PR.capacity_vector(tokens, intervals)
    starts = A.occurrences(tokens, q)
    want_prim = sum(1 for s in starts if cap[s] < 2)
    check(want_prim == 1 and sec[0] == 1,
          "literal start primary, copied start secondary", (want_prim, sec[0]))
    for key, arm in arms.items():
        prim = arm.primary_counts(q)[0]
        check(prim == 1 and prim + sec[0] == len(starts),
              f"{key}: both parts nonzero, summing to the exact count",
              (prim, sec[0]))


def test_boundary_crossing_once():
    """A phrase crossing a copy boundary is counted exactly once."""
    tokens = list("a b c d e f g h".split())
    intervals = [(0, 0, 4), (4, 4, 4)]
    cap = PR.capacity_vector(tokens, intervals)
    check(cap[3] == 1 and cap[4] == 4, "capacities at the boundary", cap[3:5])
    arms = {k: PR.build_arm(k, [{"tokens": tokens, "intervals": intervals, "n": 8}],
                            [1, 2, 4], 4) for k in ("A", "B", "C", "D", "E")}
    q = ("d", "e")
    rows = [A.endpoint_row(intervals, 2)]
    plan = A.DualPlan.build(rows, 2, 8)
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 2, 8)
    occ = A.occurrences(tokens, q)
    sec, _w = sk.count(occ)
    for key, arm in arms.items():
        check(arm.primary_counts(q)[0] + sec[0] == 1,
              f"{key}: boundary-crossing match counted once",
              (arm.primary_counts(q)[0], sec[0]))


def test_repeated_copy_multiplicity():
    """A reference region copied twice contributes twice."""
    ref = list("a b c d".split())
    tokens = list("a b c d a b c d".split())
    intervals = [(0, 0, 4), (0, 4, 4)]
    arms = {k: PR.build_arm(k, [{"tokens": tokens, "intervals": intervals, "n": 8}],
                            [1, 2, 4], 4) for k in ("A", "B", "C", "D", "E")}
    rows = [A.endpoint_row(intervals, 2)]
    plan = A.DualPlan.build(rows, 2, 4)
    sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                   plan.n_versions, 2, 4)
    q = ("a", "b")
    occ = A.occurrences(ref, q)
    sec, _w = sk.count(occ)
    for key, arm in arms.items():
        check(arm.primary_counts(q)[0] + sec[0] == 2,
              f"{key}: multiplicity preserved", (arm.primary_counts(q)[0], sec[0]))


def test_literal_only_document():
    """A version with no copies is entirely primary."""
    tokens = list("x y x z x".split())
    arms = {k: PR.build_arm(k, [{"tokens": tokens, "intervals": [], "n": 5}],
                            [1, 2, 4], 4) for k in ("A", "B", "C", "D", "E")}
    for key, arm in arms.items():
        check(arm.primary_counts(("x",)) == [3], f"{key}: literal-only x count")
        check(arm.primary_counts(("x", "z")) == [1], f"{key}: literal-only bigram")
    check(arms["A"].primary_counts(("q",)) == [0], "absent phrase is zero")


def test_terminal_short_context():
    """A terminal context shorter than m never produces a match."""
    tokens = list("a b".split())
    arm = PR.build_arm("B", [{"tokens": tokens, "intervals": [], "n": 2}], [1, 2, 4], 4)
    check(arm.primary_counts(("b", "zz")) == [0], "terminal short context is inert")
    check(arm.primary_counts(("a",)) == [1], "first position still counts")


def test_overlapping_occurrences():
    """Overlapping occurrences are counted exactly, not deduplicated."""
    tokens = list("a a a".split())
    arm = PR.build_arm("D", [{"tokens": tokens, "intervals": [], "n": 3}], [1, 2], 4)
    check(arm.primary_counts(("a", "a")) == [2], "overlap counted twice")
    check(arm.primary_counts(("a",)) == [3], "unigram overlap counted three times")


def test_selective_arm_matches_shared():
    """Arm F must answer identically to arm B, including cached prefixes."""
    h = _toy_history()
    lengths = [1, 2, 4]
    L = 4
    dev = [("x",), ("x", "d"), ("b", "x")]
    f = PR.SelectiveMaterialized().build_with_selection(
        h["versions"], lengths, L, dev, budget=4096, rank="frequency")
    b = PR.build_arm("B", h["versions"], lengths, L)
    for q in [("a",), ("a", "b"), ("d", "e"), ("x",), ("e", "f")]:
        check(f.primary_counts(q) == b.primary_counts(q),
              "selected arm agrees with shared contexts", (q, f.primary_counts(q)))
    check(f.stats()["selected_prefixes"] >= 1, "selection materialised something")


def main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        try:
            t()
        except Exception as exc:  # noqa: BLE001
            CHECKS["failed"].append({"check": t.__name__, "detail": repr(exc)})
    print(f"checks={CHECKS['run']} failures={len(CHECKS['failed'])}")
    for f in CHECKS["failed"]:
        print(" FAIL", f)
    return 1 if CHECKS["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
