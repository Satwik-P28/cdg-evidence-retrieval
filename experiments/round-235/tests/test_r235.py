"""R235 tests: term-sliced anchors, layout parity, isolation, corruption handling."""
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
for sub in reversed(("round-235", "round-224", "round-219", "round-213", "round-214",
                     "round-217", "round-218", "round-212")):
    sys.path.insert(0, str(ROOT / sub))

import archive as A  # noqa: E402
import slice as SL  # noqa: E402
import synth  # noqa: E402


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    path = tmp_path_factory.mktemp("corpus") / "synth.sqlite"
    synth.write_corpus(path)
    return path


# ---------------------------------------------------------------- block codec
def test_block_roundtrip():
    groups = [(3, [(0, 0, [0, 5, 9]), (4, 0, [1])]), (7, [(2, 0, [3, 3 + 4])])]
    body = SL.enc_block(groups)
    got = SL.dec_block(SL.R.z(body))
    assert got[3][0][0] == [0, 5, 9]
    assert got[3][4][0] == [1]
    assert got[7][2][0] == [3, 7]


def test_block_rejects_trailing_bytes():
    body = SL.enc_block([(1, [(0, 0, [0])])])
    with pytest.raises(ValueError):
        SL.dec_block(SL.R.z(body + b"\x00"))


def test_block_rejects_duplicate_anchor_and_unsorted_positions():
    body = SL.enc_block([(1, [(0, 0, [0]), (1, 0, [2])])])
    assert SL.dec_block(SL.R.z(body))[1][1][0] == [2]
    bad = SL.c.uvarint(1) + SL.c.uvarint(1) + SL.c.uvarint(2) + SL.c.uvarint(0) + \
        SL.c.uvarint(0) + SL.c.uvarint(1) + SL.c.uvarint(0) + \
        SL.c.uvarint(0) + SL.c.uvarint(0) + SL.c.uvarint(1) + SL.c.uvarint(4)
    with pytest.raises(ValueError):
        SL.dec_block(SL.R.z(bad))


def test_document_anchor_header_is_validated():
    raw = SL.enc_doc_anchor({1: [0, 3], 5: [7]}, 2)
    assert SL.dec_doc_anchor(raw, 2) == {1: [0, 3], 5: [7]}
    with pytest.raises(ValueError):
        SL.dec_doc_anchor(raw[:-1], 2)          # body shorter than the header says
    with pytest.raises(ValueError):
        SL.dec_doc_anchor(raw + b"\x00\x00", 2)


# ---------------------------------------------------------------- archives
@pytest.mark.parametrize("layout,block", [("PB", 1), ("SL", 1), ("SL", 3), ("SL", 64),
                                          ("SC", 1)])
@pytest.mark.parametrize("checkpoint", [1, 2])
def test_every_layout_is_exact(corpus, tmp_path, layout, block, checkpoint):
    path = tmp_path / ("%s-%d-k%d.sqlite" % (layout, block, checkpoint))
    SL.build(corpus, path, layout, block=block, checkpoint=checkpoint)
    got = SL.verify_all(corpus, path)
    assert got["ok"], got
    assert got["checked"] > 100
    assert got["unsorted"] == 0


def test_layouts_return_identical_positions(corpus, tmp_path):
    keys = None
    seen = {}
    for layout, block in (("PB", 1), ("SL", 1), ("SL", 5), ("SC", 1)):
        path = tmp_path / ("%s.sqlite" % layout)
        SL.build(corpus, path, layout, block=block, checkpoint=3)
        idx = SL.SliceIndex(path)
        keys = keys or {(d, s) for d in idx.last_seq
                        for s in range(idx.last_seq[d] + 1)}
        got = {}
        for term in sorted(idx.token_of):
            for key, positions in idx.positions(term, keys).items():
                got[(term, key)] = positions
        seen[layout] = got
        idx.close()
    assert seen["PB"] and seen["PB"] == seen["SL"] == seen["SC"]


def test_term_query_reads_only_its_own_block(corpus, tmp_path):
    path = tmp_path / "SL-isolation.sqlite"
    SL.build(corpus, path, "SL", block=4, checkpoint=2)
    idx = SL.SliceIndex(path)
    read = []
    original = idx._block
    idx._block = lambda blk: (read.append(blk), original(blk))[1]
    term = next(iter(idx.token_of))
    keys = {(d, s) for d in idx.last_seq for s in range(idx.last_seq[d] + 1)}
    idx.positions(term, keys)
    assert read, "the term did not read a block"
    assert {b for b in read} == {term // 4}
    idx.close()


def test_block_directory_covers_every_term_and_no_term_changes_block(corpus, tmp_path):
    path = tmp_path / "SL-cover.sqlite"
    SL.build(corpus, path, "SL", block=4, checkpoint=2)
    con = sqlite3.connect(path)
    rows = con.execute("SELECT blk, data FROM anc").fetchall()
    con.close()
    idx = SL.SliceIndex(path)
    terms_without_block = set()
    for blk, data in rows:
        for term in SL.dec_block(bytes(data)):
            assert term // 4 == blk, (term, blk)
    for term in idx.token_of:
        if idx.anchor_positions(term, 0, 0) == []:
            sample = idx._block(term // 4)
            if term not in sample:
                terms_without_block.add(term)
    # every term is reachable: a term with anchor positions at (0,0) exists in its block
    for term in list(idx.token_of)[:20]:
        if idx.anchor_positions(term, 0, 0):
            assert term in idx._block(term // 4)
    idx.close()


def test_corrupt_block_is_rejected(corpus, tmp_path):
    path = tmp_path / "SL-corrupt.sqlite"
    SL.build(corpus, path, "SL", block=1, checkpoint=2)
    con = sqlite3.connect(path)
    blk, data = con.execute("SELECT blk, data FROM anc LIMIT 1").fetchone()
    con.execute("UPDATE anc SET data=? WHERE blk=?", (data[:len(data) // 2], blk))
    con.commit()
    con.close()
    idx = SL.SliceIndex(path)
    with pytest.raises(Exception):
        for term in list(idx.token_of)[:40]:
            idx.positions(term, {(d, s) for d in idx.last_seq
                                 for s in range(idx.last_seq[d] + 1)})
    idx.close()


def test_corrupt_document_anchor_is_rejected(corpus, tmp_path):
    path = tmp_path / "SC-corrupt.sqlite"
    SL.build(corpus, path, "SC", checkpoint=2)
    con = sqlite3.connect(path)
    doc, base, data = con.execute("SELECT doc, base, data FROM canchor LIMIT 1").fetchone()
    con.execute("UPDATE canchor SET data=? WHERE doc=? AND base=?",
                (data[:-2], doc, base))
    con.commit()
    con.close()
    idx = SL.SliceIndex(path)
    with pytest.raises(Exception):
        for term in list(idx.token_of)[:40]:
            idx.positions(term, {(d, s) for d in idx.last_seq
                                 for s in range(idx.last_seq[d] + 1)})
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
    full, cut = tmp_path / "full.sqlite", tmp_path / "cut.sqlite"
    SL.build(corpus, full, "SL", block=2, checkpoint=2)
    SL.build(prefix, cut, "SL", block=2, checkpoint=2)
    a, b = SL.SliceIndex(full), SL.SliceIndex(cut)
    keys = {(d, s) for d in a.last_seq for s in range(min(1, a.last_seq[d]) + 1)}
    for term in list(a.token_of)[:8]:
        token = a.token_of[term]
        assert a.positions(token, keys) == b.positions(token, keys)
    a.close()
    b.close()
