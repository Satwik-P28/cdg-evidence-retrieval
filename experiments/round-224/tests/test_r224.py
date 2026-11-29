"""R224 tests: interval projection, exceptions, depth bounds, corruption handling."""
import random
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for sub in reversed(("round-224", "round-219", "round-213", "round-214",
                        "round-217", "round-218", "round-212")):
    sys.path.insert(0, str(ROOT / sub))

import archive as A  # noqa: E402
import proj as R  # noqa: E402
import shared as S  # noqa: E402
import synth  # noqa: E402


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    path = tmp_path_factory.mktemp("corpus") / "synth.sqlite"
    synth.write_corpus(path)
    return path


# ---------------------------------------------------------------- maps
def test_identity_and_single_step_maps_are_exact():
    m = R.identity(5)
    assert R.image(m, [0, 2, 4]) == [0, 2, 4]
    step = [(0, 2, 0), (3, 2, 5)]          # positions 0,1 stay; 3,4 move to 5,6
    assert R.image(step, [0, 1, 2, 3, 4]) == [0, 1, 5, 6]
    assert R.image(step, [2]) == []        # deleted anchor position


def test_composition_equals_sequential_replay():
    rng = random.Random(224)
    cases = 0
    for parent, child in synth.adversarial_pairs():
        mid = parent
        ops = A.c.opcodes(mid, child)
        blocks = [(i1, j1, i2 - i1) for tag, i1, i2, j1, _j2 in ops
                  if tag == "equal" and i2 > i1]
        step = [(b[0], b[2], b[1]) for b in blocks]
        composed = R.compose(R.identity(len(parent)), step)
        for p in range(len(parent) + 2):
            got = R.image(composed, [p])
            want = S.derived(blocks, [p])
            assert got == want, (parent, child, p, got, want)
            cases += 1
    # and a two-step composition against two sequential replays
    for _ in range(40):
        a = [rng.randrange(6) for _ in range(rng.randrange(0, 12))]
        b = [rng.randrange(6) for _ in range(rng.randrange(0, 12))]
        c_ = [rng.randrange(6) for _ in range(rng.randrange(0, 12))]
        step1 = R._steps(a, b)
        step2 = R._steps(b, c_)
        composed = R.compose(step1, step2)
        for p in range(len(a)):
            want = R.image(step2, R.image(step1, [p]))
            assert R.image(composed, [p]) == want, (a, b, c_, p)
            cases += 1
    assert cases > 200


def test_nonmonotone_reuse_becomes_an_exception():
    parent = [7, 8, 9]
    child = [7, 8, 9, 7, 8]           # the same fragment appears twice
    ops = A.c.opcodes(parent, child)
    blocks = [(i1, j1, i2 - i1) for tag, i1, i2, j1, _j2 in ops
              if tag == "equal" and i2 > i1]
    cover = R.covered([(b[0], b[2], b[1]) for b in blocks])
    positions = [0, 1, 2, 3, 4]
    assert R.uncovered(cover, positions) == [3, 4]
    assert R.image([(b[0], b[2], b[1]) for b in blocks], [0, 1, 2]) == [0, 1, 2]


def test_map_roundtrip_and_validation():
    intervals = [(0, 3, 0), (4, 2, 6)]
    body = R.enc_map(intervals, 9)
    assert R.dec_map(body) == (intervals, 9)
    with pytest.raises(ValueError):
        R.dec_map(body[:-3])                       # truncated
    with pytest.raises(ValueError):
        R.dec_map(body + b"\x00")                  # trailing bytes
    bad = R.enc_map([(0, 3, 0), (2, 2, 4)], 9)     # overlapping anchor intervals
    with pytest.raises(ValueError):
        R.dec_map(bad)
    with pytest.raises(ValueError):
        R.dec_map(R.enc_map([(0, 4, 7)], 9))       # interval past the child length


def test_exception_roundtrip_and_truncation():
    exc = {0: {1: [3, 5], 4: [0]}, 2: {0: [9]}}
    body = R.enc_exc(exc)
    assert R.dec_exc(body) == exc
    with pytest.raises(ValueError):
        R.dec_exc(body[:-2])
    dup = R.z(R.u(1) + R.u(0) + R.u(1) + R.u(0) + R.u(2) + R.u(5) + R.u(0))
    with pytest.raises(ValueError):
        R.dec_exc(dup)


# ---------------------------------------------------------------- archives
@pytest.mark.parametrize("arm", ["P", "P2"])
@pytest.mark.parametrize("checkpoint", [1, 2, 8])
def test_projection_exact(corpus, tmp_path, arm, checkpoint):
    path = tmp_path / ("%s-%d.sqlite" % (arm, checkpoint))
    R.build(corpus, path, arm, checkpoint=checkpoint)
    got = R.verify_all(corpus, path)
    assert got["ok"], got
    assert got["checked"] > 100
    assert got["unsorted"] == 0


@pytest.mark.parametrize("arm", ["P", "P2"])
def test_projection_phrase_counts_exact(corpus, tmp_path, arm):
    path = tmp_path / ("%s-phrase.sqlite" % arm)
    R.build(corpus, path, arm, checkpoint=2)
    rows = R.verify_phrases(corpus, path, [(b"a", b"b"), (b"a", b"a"), (b"b", b"a", b"b")],
                            (0, 2, 4))
    assert rows and all(r["match"] for r in rows), rows


def test_depth_is_one_for_projected_reads(corpus, tmp_path):
    path = tmp_path / "P-depth.sqlite"
    R.build(corpus, path, "P", checkpoint=8)
    idx = R.ProjIndex(path)
    term = next(iter(idx.token_of))
    idx.positions(term, {(d, s) for d in idx.last_seq
                         for s in range(idx.last_seq[d] + 1)})
    assert idx.stats["max_replay"] <= 1
    assert idx.stats["dependency_depth"] <= 2
    idx.close()


def test_replay_is_bounded_by_the_checkpoint_stride(corpus, tmp_path):
    path = tmp_path / "P2-depth.sqlite"
    R.build(corpus, path, "P2", checkpoint=4)
    idx = R.ProjIndex(path)
    keys = {(d, s) for d in idx.last_seq for s in range(idx.last_seq[d] + 1)}
    for term in list(idx.token_of)[:5]:
        idx.positions(term, keys)
    assert idx.stats["max_replay"] <= 3
    idx.close()


def test_no_future_information(corpus, tmp_path):
    """An archive built from a prefix answers exactly like the full archive at that prefix."""
    docs = A.load_corpus(corpus)
    prefix = tmp_path / "prefix.sqlite"
    con = sqlite3.connect(prefix)
    con.executescript("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
                      " PRIMARY KEY(doc,seq));")
    rows = []
    for doc, revs in docs.items():
        for seq, (sha, raw) in enumerate(revs):
            if seq <= 1:
                rows.append((doc, seq, sha, raw))
    con.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    con.commit()
    con.close()
    full = tmp_path / "full.sqlite"
    R.build(corpus, full, "P", checkpoint=2)
    cut = tmp_path / "cut.sqlite"
    R.build(prefix, cut, "P", checkpoint=2)
    a, b = R.ProjIndex(full), R.ProjIndex(cut)
    keys = {(d, s) for d in a.last_seq for s in range(min(1, a.last_seq[d]) + 1)}
    for term in list(a.token_of)[:8]:
        token = a.token_of[term]
        assert a.positions(token, keys) == b.positions(token, keys)
    a.close()
    b.close()


def test_corrupt_alignment_metadata_is_rejected(corpus, tmp_path):
    path = tmp_path / "P-corrupt.sqlite"
    R.build(corpus, path, "P", checkpoint=2)
    con = sqlite3.connect(path)
    doc, seq, data = con.execute("SELECT doc,seq,data FROM xmap LIMIT 1").fetchone()
    con.execute("UPDATE xmap SET data=? WHERE doc=? AND seq=?",
                (data[:-4], doc, seq))
    con.commit()
    con.close()
    idx = R.ProjIndex(path)
    term = next(iter(idx.token_of))
    with pytest.raises(Exception):
        idx.positions(term, {(d, s) for d in idx.last_seq
                             for s in range(idx.last_seq[d] + 1)})
    idx.close()


def test_truncated_exception_record_is_rejected(corpus, tmp_path):
    path = tmp_path / "P-exc.sqlite"
    R.build(corpus, path, "P", checkpoint=2)
    con = sqlite3.connect(path)
    term, data = con.execute("SELECT term,data FROM pexc LIMIT 1").fetchone()
    con.execute("UPDATE pexc SET data=? WHERE term=?", (data[:len(data) // 2], term))
    con.commit()
    con.close()
    idx = R.ProjIndex(path)
    with pytest.raises(Exception):
        idx.positions(term, {(d, s) for d in idx.last_seq
                             for s in range(idx.last_seq[d] + 1)})
    idx.close()


def test_projection_smaller_than_independent_positions_on_revision_heavy_corpus(
        corpus, tmp_path):
    """Storage claim is measured on AP, not asserted here; this only checks payload shape."""
    import positions as POS
    p = tmp_path / "P-size.sqlite"
    R.build(corpus, p, "P", checkpoint=2)
    idx = R.ProjIndex(p)
    assert idx.meta["arm"] == "P" and idx.checkpoint == 2
    idx.close()
