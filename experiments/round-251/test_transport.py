"""R251 correctness tests: coordinate transport, encodings, temporal accounting.

Run with ``.venv/bin/python experiments/round-251/test_transport.py``; exit status is
non-zero on any failure.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-248"))
sys.path.insert(0, str(HERE.parent / "round-173"))

import qcodec as Q  # noqa: E402
import transport as T  # noqa: E402
import temporal_ctl as TA  # noqa: E402

FAILS = []


def check(name, cond, detail=""):
    if cond:
        print(f"  ok   {name}")
    else:
        print(f"  FAIL {name} {detail}")
        FAILS.append(name)


def intervals_exact(a, b):
    """Independent check: intervals reproduce b's matching structure."""
    iv = T.intervals_of(a, b)
    for a0, b0, ln in iv:
        if a[a0:a0 + ln] != b[b0:b0 + ln]:
            return False
    return True


def test_alignment():
    cases = [
        (["a", "b", "c"], ["a", "b", "c"]),
        (["a", "b", "c"], ["a", "x", "c"]),
        (["a", "b", "c"], ["a", "b", "b", "c"]),
        (["a", "b", "c"], ["a", "c"]),
        ([], []),
        (["a"], []),
        ([], ["a"]),
        (list("abcabcabc"), list("abcabc")),
        (list("abcdef"), list("abxxef")),
        (["w"] * 30, ["w"] * 31),
    ]
    ok = all(intervals_exact(a, b) for a, b in cases)
    check("intervals are exact token matches", ok)
    # translation of a parent occurrence set
    a, b = "the quick brown fox".split(), "the slow brown fox jumps".split()
    iv = T.intervals_of(a, b)
    got = T.translate([2, 3], iv)          # brown, fox
    check("translate maps to child coordinates", got == [2, 3], got)
    got = T.translate([1], iv)             # quick was replaced
    check("translate drops replaced tokens", got == [], got)


def test_map_roundtrip():
    cases = [
        (["a", "b", "c", "d"], ["a", "c", "d"]),
        (["a", "b", "c"], ["x", "a", "b", "c", "y"]),
        (["a", "b", "c", "d", "e"], ["a", "b", "X", "d", "e"]),
        (["a"] * 40, ["a"] * 41),
        (list("0123456789"), list("0123456789")),
        ([], list("abc")),
        (list("abc"), []),
    ]
    ok = True
    for a, b in cases:
        iv = T.intervals_of(a, b)
        for scheme in T.SCHEMES:
            blob = T.encode_map(iv, scheme, len(a), len(b))
            back = T.decode_map(blob, scheme)
            if back != iv:
                ok = False
                print(f"    scheme {scheme} mismatch on {a}->{b}: {back} != {iv}")
    check("every map scheme round-trips the interval list", ok)


def test_map_corruption_detected():
    a, b = list("abcdef"), list("abXdef")
    iv = T.intervals_of(a, b)
    blob = bytearray(T.encode_map(iv, "windows", len(a), len(b)))
    bad = bytes(blob[:-1])            # truncated
    try:
        T.decode_map(bad, "windows")
        check("truncated map is rejected", False)
    except ValueError:
        check("truncated map is rejected", True)


def test_script_byte_exact():
    # normalized token match but different bytes: 'Foo' vs 'foo'
    parent = b"Foo bar baz"
    child = b"foo bar baz"
    ps = [(0, 3), (4, 7), (8, 11)]
    cs = [(0, 3), (4, 7), (8, 11)]
    ops = T.token_opcodes(["foo", "bar", "baz"], ["foo", "bar", "baz"])
    sc = T.build_script(parent, ps, child, cs, ops)
    out = T.apply_script(parent, sc.instr)
    check("script rebuilds child bytes despite case difference", out == child, out)
    kinds = {i[0] for i in sc.instr}
    check("byte difference forces a literal", 1 in kinds, sc.instr)
    # only the first token differs, so only tokens 1..2 may map
    check("byte mismatch excludes the affected token from the map",
          sc.intervals() == [(1, 1, 2)], sc.intervals())


def test_script_roundtrip_serialization():
    parent = b"alpha beta gamma delta\n"
    child = b"alpha gamma delta epsilon\n"
    ps = [(0, 5), (6, 10), (11, 16), (17, 22)]
    cs = [(0, 5), (6, 11), (12, 17), (18, 25)]
    ops = T.token_opcodes(["alpha", "beta", "gamma", "delta"],
                          ["alpha", "gamma", "delta", "epsilon"])
    sc = T.build_script(parent, ps, child, cs, ops)
    parsed = T.Script.parse(sc.serialized())
    check("script serialization round-trips",
          T.apply_script(parent, parsed.instr) == child)
    check("script intervals survive serialization", parsed.intervals() == sc.intervals())


def test_pack_records():
    recs = {1: [0, 3, 9], 4: [7], 9: []}
    blob = T.pack_records(recs)
    check("record blob round-trips", T.unpack_records(blob) == recs)


def test_temporal_layouts():
    blobs = [b"abcdefgh", b"abcdefgX", b"abcXefgY", b"98765432"]
    recs = [{1: b"aa"}, {1: b"bb"}, {1: b"bb", 2: b"cc"}, {1: b"dd"}]
    ok = True
    for name in TA.LAYOUTS:
        layout = TA.Layout(name, checkpoint=2)
        r, store = layout.encode(blobs, recs)
        for i, want in enumerate(blobs):
            got, rb, dec, depth = layout.materialize(r, store, i)
            if got != want:
                ok = False
                print(f"    layout {name} version {i} mismatch")
    check("every temporal layout reconstructs every version", ok)


def test_temporal_read_accounting():
    blobs = [bytes([i % 251]) * 64 for i in range(8)]
    recs = [{1: bytes([i])} for i in range(8)]
    layout = TA.Layout("ckpt", checkpoint=2)
    r, store = layout.encode(blobs, recs)
    depths = [layout.materialize(r, store, i)[3] for i in range(len(blobs))]
    check("checkpoint layout bounds dependency depth", max(depths) <= 1, depths)
    total = layout.archive_bytes(r, store)
    check("archive bytes are charged, not estimated", total > 0, total)


def test_count_lists():
    # "t t t t" contains three overlapping occurrences of "t t"
    check("overlapping occurrences counted",
          T._count_lists([[0, 1, 2, 3], [0, 1, 2, 3]], 10, 2) == 3)
    check("boundary excludes overflow", T._count_lists([[8, 9], [9, 10]], 10, 2) == 1)
    check("empty posting yields zero", T._count_lists([[], [1]], 10, 2) == 0)


def test_codec():
    for body in (b"", b"x", b"abc" * 100):
        stored = Q.pack(body)
        back, dec = Q.unpack(stored)
        if back != body:
            check("codec round-trip", False, body[:8])
            return
    check("codec round-trips all sizes", True)
    raw = Q.pack_raw(b"abc" * 50)
    check("raw framing still charges a flag and a length", len(raw) == 153, len(raw))


if __name__ == "__main__":
    test_alignment()
    test_map_roundtrip()
    test_map_corruption_detected()
    test_script_byte_exact()
    test_script_roundtrip_serialization()
    test_pack_records()
    test_temporal_layouts()
    test_temporal_read_accounting()
    test_count_lists()
    test_codec()
    print(f"\n{len(FAILS)} failures" + ("" if not FAILS else f": {FAILS}"))
    sys.exit(1 if FAILS else 0)
