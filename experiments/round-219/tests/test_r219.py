"""R219 tests: shared transformation, all positional arms, caches, stages, scoring."""
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for sub in ("round-219", "round-213", "round-214", "round-217", "round-218", "round-212"):
    sys.path.insert(0, str(ROOT / sub))

import archive as A  # noqa: E402
import cache as K  # noqa: E402
import positions as P  # noqa: E402
import scoring as SC  # noqa: E402
import shared as S  # noqa: E402
import stages as ST  # noqa: E402
import synth  # noqa: E402


# ---------------------------------------------------------------- shared transform
def test_shared_transformation_is_exact_on_adversarial_pairs():
    checked = 0
    for parent, child in synth.adversarial_pairs():
        ops = A.c.opcodes(parent, child)
        blocks = [(i1, j1, i2 - i1) for tag, i1, i2, j1, _j2 in ops
                  if tag == "equal" and i2 > i1]
        ranges = [(j1, j2) for tag, _i1, _i2, j1, j2 in ops if tag != "equal" and j2 > j1]
        by_term_parent, by_term_child = {}, {}
        for p, t in enumerate(parent):
            by_term_parent.setdefault(t, []).append(p)
        for p, t in enumerate(child):
            by_term_child.setdefault(t, []).append(p)
        for term in set(by_term_parent) | set(by_term_child):
            added = S.additions(ranges, by_term_child.get(term, []))
            S.verify(blocks, added, by_term_parent.get(term, []),
                     by_term_child.get(term, []))
            checked += 1
    assert checked > 100


def test_equal_tf_never_implies_equal_positions():
    parent, child = [1, 2, 1], [1, 1, 2]     # term 1: tf 2 in both, positions differ
    blocks, ranges = [(0, 0, 1)], [(1, 2)]
    added = S.additions(ranges, [0, 1])
    assert S.apply(blocks, [0, 2], added) == [0, 1]
    assert S.apply(blocks, [0, 2], added) != [0, 2]


def test_transform_roundtrip():
    blocks = [(0, 0, 3), (5, 4, 2), (9, 7, 1)]
    body = S.encode_transform(blocks, 8)
    assert S.decode_transform(body) == (blocks, 8)


# ---------------------------------------------------------------- caches
def test_byte_cache_evicts_by_bytes_and_counts():
    cache = K.ByteCache(100)
    cache.put("a", 1, 60)
    cache.put("b", 2, 60)
    assert cache.get("a") is None            # evicted first
    assert cache.get("b") == 2
    cache.put("huge", 3, 1000)
    assert cache.get("huge") is None          # refused, not resident
    assert cache.refused == 1
    assert cache.stats()["peak_bytes"] <= 100


def test_byte_cache_invalidation_after_append():
    cache = K.ByteCache(None)
    cache.put(("doc", 1, "a"), [1], 10)
    cache.put(("doc", 2, "a"), [2], 10)
    cache.invalidate(lambda k: k[1] == 1)
    assert cache.get(("doc", 1, "a")) is None
    assert cache.get(("doc", 2, "a")) == [2]
    assert cache.invalidated == 1


def test_charge_models_are_monotone():
    assert K.charge_tokens(100, {"ntok": 10}) > K.charge_tokens(100, {"ntok": 1})
    assert K.charge_positions([], {"positions": 10}) > K.charge_positions([], {"positions": 1})
    assert (K.charge_postings([], {"blob_bytes": 100, "rows": 2})
            > K.charge_postings([], {"blob_bytes": 100, "rows": 1}))


# ---------------------------------------------------------------- stages and scoring
def test_timer_bounded_by_total():
    t = ST.Timer()
    t.mark("parse")
    t.mark("lookup")
    us = t.finish()
    assert 0 <= us["parse"] and 0 <= us["lookup"]
    assert us["total"] >= us["parse"] + us["lookup"]
    q = ST.summarize([us, us])
    assert q["total"]["samples"] == 2


@pytest.fixture(scope="module")
def synth_corpus(tmp_path_factory):
    path = tmp_path_factory.mktemp("r219") / "synth.sqlite"
    synth.write_corpus(path)
    return path


def test_split_scorer_matches_archive(synth_corpus, tmp_path):
    A.build_corpus(synth_corpus, tmp_path / "archive", arms=("A",))
    ar = A.open_archive(tmp_path / "archive" / "arm-A.sqlite")
    checked = 0
    phrases = [("a",), ("a", "b"), ("same", "stream"), ("q1", "q2"), ("solo",)]
    for cutoff in (0, 1, 3, 5):
        active = ar.active(cutoff)
        tfs = [ar.tf_map(p, active, cutoff, {}) for p in phrases]
        for op in ("AND", "OR"):
            query = {"op": op, "phrases": [" ".join(p) for p in phrases]}
            assert SC.parity_check(active, query, tfs)
            checked += 1
        single = {"op": "SINGLE", "phrases": [" ".join(phrases[0])]}
        assert SC.parity_check(active, single, tfs[:1])
        checked += 1
        for a, b in zip(phrases, phrases[1:]):
            query = {"op": "AND", "phrases": [" ".join(a), " ".join(b)]}
            tfs2 = [ar.tf_map(a, active, cutoff, {}), ar.tf_map(b, active, cutoff, {})]
            assert SC.parity_check(active, query, tfs2)
            checked += 1
    ar.con.close()
    assert checked >= 12


# ---------------------------------------------------------------- positional arms
ARMS = ("A", "B", "C", "D", "E", "F", "G", "H", "I")


@pytest.mark.parametrize("arm", ARMS)
def test_positions_arm_exact(synth_corpus, tmp_path, arm):
    path = tmp_path / ("pos-%s.sqlite" % arm)
    P.build(synth_corpus, path, arm)
    got = P.verify_all(synth_corpus, path)
    assert got["ok"], (arm, got)
    assert got["checked"] > 0
    # every arm is persisted: reopening a closed file must give the same answers
    first = P.PosIndex(path)
    term = first.term_of[b"a"] if b"a" in first.term_of else sorted(first.term_of)[0]
    got1 = first.positions(term, {(0, 0), (0, 1), (0, 2)})
    first.close()
    second = P.PosIndex(path)
    got2 = second.positions(term, {(0, 0), (0, 1), (0, 2)})
    second.close()
    assert got1 == got2


@pytest.mark.parametrize("arm", ("A", "C", "E", "H"))
def test_positions_phrase_counts_exact(synth_corpus, tmp_path, arm):
    path = tmp_path / ("pos-%s.sqlite" % arm)
    P.build(synth_corpus, path, arm)
    phrases = [(b"a",), (b"a", b"b"), (b"a", b"a"), (b"a", b"a", b"a"),
               (b"same", b"stream"), (b"foo_bar",)]
    rows = P.verify_phrases(synth_corpus, path, phrases, (0, 2, 4))
    assert all(r["match"] for r in rows), rows
    # overlapping phrases must be counted at every offset, not once per document
    assert any(r["occurrences"] > 1 for r in rows)


def test_positions_sorted_and_distinct(synth_corpus, tmp_path):
    path = tmp_path / "pos-E.sqlite"
    P.build(synth_corpus, path, "E")
    idx = P.PosIndex(path)
    keys = {(0, s) for s in range(5)}
    for term in idx.term_of:
        for positions in idx.positions(term, keys).values():
            assert positions == sorted(positions)
            assert len(positions) == len(set(positions))
    idx.close()


def test_dedup_collapses_reversions(synth_corpus, tmp_path):
    path_b = tmp_path / "pos-B.sqlite"
    path_c = tmp_path / "pos-C.sqlite"
    P.build(synth_corpus, path_b, "B")
    P.build(synth_corpus, path_c, "C")
    # the reversion document must be stored once: decoding B's per-term blob shows fewer
    # unique lists than revisions, and the interval arm needs at most as many runs
    idx_b, idx_c = P.PosIndex(path_b), P.PosIndex(path_c)
    term = idx_b.term_of[b"alpha"]
    lists, revs = P.dec_dedup(idx_b.con.execute(
        "SELECT data FROM dedup WHERE term=?", (term,)).fetchone()[0])
    assert len(lists) < len(revs)          # the reversion collapsed
    runs = P.dec_run_inline(idx_c.con.execute(
        "SELECT data FROM runs WHERE term=?", (term,)).fetchone()[0])
    assert len(runs) <= len(lists)
    idx_b.close()
    idx_c.close()


def test_shared_transform_beats_independent_deltas_on_shifted_positions(synth_corpus, tmp_path):
    a = tmp_path / "pos-A.sqlite"
    e = tmp_path / "pos-E.sqlite"
    P.build(synth_corpus, a, "A")
    P.build(synth_corpus, e, "E")
    # the insertion document shifts every occurrence; the shared transform should not need
    # one exception record per term occurrence
    import sqlite3
    con = sqlite3.connect(e)
    exceptions = con.execute("SELECT COUNT(*) FROM exc").fetchone()[0]
    xforms = con.execute("SELECT COUNT(*) FROM xform").fetchone()[0]
    con.close()
    assert xforms > 0
    assert exceptions <= xforms * 40       # bounded, not one row per occurrence


def test_tf_header_reads_without_positions(synth_corpus, tmp_path):
    plain = tmp_path / "pos-C.sqlite"
    with_tf = tmp_path / "pos-C-tf.sqlite"
    P.build(synth_corpus, plain, "C")
    P.build(synth_corpus, with_tf, "C", tf_header=True)
    idx = P.PosIndex(with_tf)
    term = idx.term_of[b"a"]
    keys = {(0, 0), (0, 1)}
    tf = idx.tf_header_map(term, keys)
    pos = idx.positions(term, keys)
    assert tf == {k: len(v) for k, v in pos.items()}
    assert idx.tf_header is True
    assert not P.PosIndex(plain).tf_header
    idx.close()
