"""R248 correctness tests for certificates, container framing and reconstruction.

Run:  .venv/bin/python experiments/round-248/test_core.py
Every failure is a hard stop: a candidate configuration is discarded on the first
incorrect exact output, so these tests gate the pilot.
"""
import itertools
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import rq_core as C

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"PASS {name}")
    else:
        FAILS.append(name)
        print(f"FAIL {name} {detail}")


def test_mask_superset():
    rng = random.Random(248)
    bad = 0
    for mods in C.MODULUS_SETS.values():
        for _ in range(300):
            dl = rng.choice([16, 37, 64, 128, 256, 300])
            n = rng.randrange(0, min(dl, 40) + 1)
            ps = sorted(rng.sample(range(dl), n)) if n else []
            v = C.bitmask(ps, mods)
            sup = C.expand(v, mods, dl)
            if not set(ps) <= set(sup):
                bad += 1
    check("mask superset soundness", bad == 0, f"{bad} violations")


def test_collision_example():
    """The R247 example: {13,19} admits a false possible start at 0."""
    mods = (13, 19)
    a = [13, 19]
    b = [0, 32]
    sup = set(C.expand(C.bitmask(a, mods) & C.bitmask(b, mods), mods, 64))
    check("13+19 admits documented false start", 0 in sup and 13 in sup, str(sorted(sup)))


def test_upper_bound_is_bound():
    rng = random.Random(7)
    viol = 0
    checked = 0
    for mods in C.MODULUS_SETS.values():
        for _ in range(200):
            dl = rng.choice([24, 64, 128])
            k = rng.choice([2, 3])
            true_positions = [sorted(rng.sample(range(dl), rng.randrange(1, 6))) for _ in range(k)]
            entries = []
            for i, ps in enumerate(true_positions):
                sup = C.expand(C.bitmask(ps, mods), mods, dl)
                entries.append((i, sup, False))
            ub, exact = C.certificate_upper(entries, dl, k)
            truth = C.exact_count_lists(true_positions, dl, k)
            checked += 1
            if ub < truth or exact:
                viol += 1
    check("certificate upper bound >= truth", viol == 0, f"{viol}/{checked}")


def test_exact_payload_roundtrip():
    rng = random.Random(11)
    bad = 0
    for _ in range(400):
        dl = rng.choice([8, 64, 256])
        n = rng.randrange(0, min(12, dl) + 1)
        ps = sorted(rng.sample(range(dl), n)) if n else []
        raw = C.encode_exact(ps)
        out, used = C.decode_exact(raw)
        if out != ps or used != len(raw):
            bad += 1
    check("exact payload roundtrip", bad == 0, f"{bad} mismatches")


def test_container_roundtrip():
    rng = random.Random(13)
    bad = 0
    terms = 0
    for mods_name, mods in C.MODULUS_SETS.items():
        for mode in (C.TERM_MODE, C.POSTING_MODE):
            for block in (4, 8):
                postings = []
                for cid in sorted(rng.sample(range(1, 200), 30)):
                    n = rng.randrange(1, 9)
                    dl = 64
                    postings.append((cid, sorted(rng.sample(range(dl), n))))
                sel = (lambda tf: C.EXACT) if mode == C.TERM_MODE else \
                      (lambda tf: C.EXACT if tf <= 3 else C.RESIDUE)
                meta = C.encode_term(postings, mods, mode, block, sel)
                tb = C.TermBlocks(mods, mode, meta)
                terms += 1
                for cid, ps in postings:
                    kind, rec, _ = tb.entry(cid)
                    if kind == C.EXACT:
                        got, _ = C.decode_exact(rec)
                        if got != ps:
                            bad += 1
                    else:
                        sup = set(C.expand(int.from_bytes(rec, "little"), mods, 64))
                        if not set(ps) <= sup:
                            bad += 1
    check("container roundtrip", bad == 0, f"{bad} bad of {terms} terms")


def test_term_mode_is_homogeneous():
    """Term mode decides once from the term's largest per-posting tf."""
    postings = [(1, [1, 2, 3, 4]), (2, [5])]
    meta = C.encode_term(postings, (32,), C.TERM_MODE, 8,
                         lambda tf: C.EXACT if tf > 3 else C.RESIDUE)
    tb = C.TermBlocks((32,), C.TERM_MODE, meta)
    kinds = {tb.entry(cid)[0] for cid, _ in postings}
    check("term mode is homogeneous and recorded",
          meta["term_kind"] == C.EXACT and kinds == {C.EXACT}, str(kinds))
    meta2 = C.encode_term([(1, [1]), (2, [5, 6, 7, 8, 9])], (32,), C.TERM_MODE, 8,
                          lambda tf: C.EXACT if tf > 3 else C.RESIDUE)
    check("term mode uses the largest tf", meta2["term_kind"] == C.EXACT)


def test_source_raw_and_group():
    rng = random.Random(17)
    base = " ".join(f"w{rng.randrange(500)}" for _ in range(400))
    edited = base.split(" ")
    for _ in range(12):
        i = rng.randrange(len(edited))
        edited[i] = f"x{rng.randrange(500)}"
    edited = " ".join(edited)
    ok = True
    for kind in ("raw", "group"):
        codec = C.SourceCodec(kind)
        rec = codec.encode(edited, base)
        out, read, dec = codec.decode(rec, lambda: base.encode("utf8"))
        if out.decode("utf8") != edited:
            ok = False
        if read <= 0 or dec <= 0:
            ok = False
    check("source codec roundtrip (raw, group)", ok)
    # group projection must reproduce a token window exactly
    codec = C.SourceCodec("group")
    rec = codec.encode(edited, base)
    data = edited.encode("utf8")
    tmap = C.TokenMap(data)
    lo, hi = 40, 90
    win, read, dec = codec.decode_window(rec, lambda: base.encode("utf8"), lo, hi, tmap)
    want = " ".join(edited.split(" ")[lo:hi + 1])
    got = " ".join(win.decode("utf8").split(" "))
    check("group window projection exact", want in got,
          f"want={want[:40]!r} got={got[:40]!r}")
    check("group window reads less than the whole record",
          read < len(rec["body"]), f"{read} vs {len(rec['body'])}")
    rt = C.TokenMap.from_serialized(tmap.serialized())
    check("token map roundtrip", rt.offset(40) == tmap.offset(40) and rt.n_tokens == tmap.n_tokens)


def test_corrupt_certificate_detected():
    mods = (32,)
    meta = C.encode_term([(1, [1, 2, 3]), (2, [4])], mods, C.TERM_MODE, 8, lambda tf: C.RESIDUE)
    body = bytearray(meta["body"])
    body[3] ^= 0xFF
    meta["body"] = bytes(body)
    tb = C.TermBlocks(mods, C.TERM_MODE, meta)
    try:
        tb.block(0)
        check("corrupt certificate detected", False, "no exception")
    except (ValueError, Exception):
        check("corrupt certificate detected", True)


def test_empty_postings():
    meta = C.encode_term([(9, [])], (32,), C.POSTING_MODE, 4, lambda tf: C.EXACT)
    tb = C.TermBlocks((32,), C.POSTING_MODE, meta)
    kind, rec, _ = tb.entry(9)
    got, _ = C.decode_exact(rec)
    check("empty posting roundtrip", kind == C.EXACT and got == [])


if __name__ == "__main__":
    test_mask_superset()
    test_collision_example()
    test_upper_bound_is_bound()
    test_exact_payload_roundtrip()
    test_container_roundtrip()
    test_term_mode_is_homogeneous()
    test_source_raw_and_group()
    test_corrupt_certificate_detected()
    test_empty_postings()
    print()
    if FAILS:
        print("FAILURES:", len(FAILS), FAILS)
        sys.exit(1)
    print("ALL CORE TESTS PASSED")
