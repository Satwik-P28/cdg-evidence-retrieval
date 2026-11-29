"""R218 temporal postings: exactness, absence semantics, causality, edge cases."""
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import core as c  # noqa: E402
import temporal as T  # noqa: E402

KINDS = ("independent", "runs", "events", "checkpoints", "adaptive", "shared")

REVS = {
    1: [b"alpha beta alpha", b"alpha beta alpha gamma", b"alpha gamma",
        b"alpha beta alpha gamma", b"", b"alpha beta alpha gamma"],
    2: [b"delta delta epsilon", b"delta epsilon", b"delta epsilon zeta zeta",
        b"delta epsilon", b"delta epsilon"],
    3: [b"--- ... ,,,", b"alpha", b"alpha alpha alpha", b"omega", b"alpha"],
}


def make_corpus(path, revs):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
                " PRIMARY KEY(doc,seq))")
    for doc, rows in revs.items():
        for seq, raw in enumerate(rows):
            import hashlib
            con.execute("INSERT INTO rev VALUES (?,?,?,?)",
                        (doc, seq, hashlib.sha256(raw).hexdigest(), raw))
    con.commit()
    con.close()
    return path


def brute(revs):
    """{(doc,seq): {term: tf}} from the source bytes, independent of every encoder."""
    out = {}
    for doc, rows in revs.items():
        for seq, raw in enumerate(rows):
            tf = {}
            for start, _end, token in c.tokenize(raw):
                tf[token] = tf.get(token, 0) + 1
            out[(doc, seq)] = tf
    return out


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("r218")
    corpus = make_corpus(tmp / "corpus.sqlite", REVS)
    paths = {}
    for kind in KINDS:
        paths[kind] = tmp / ("%s.sqlite" % kind)
        T.build(corpus, paths[kind], kind)
    return dict(tmp=tmp, corpus=corpus, paths=paths)


@pytest.mark.parametrize("kind", KINDS)
def test_every_revision_vector_is_exact(built, kind):
    truth = brute(REVS)
    idx = T.Temporal(built["paths"][kind])
    for (doc, seq), want in truth.items():
        if kind in ("independent", "runs"):
            got = {}
            for token, tf in want.items():
                t = idx.term_of[token]
                hits = idx.term_hits(t, {(doc, seq)})
                if hits.get((doc, seq), 0) != tf:
                    got[(doc, seq, token)] = (hits.get((doc, seq), 0), tf)
            assert not got, (kind, got)
        else:
            got = {idx.token_of[t]: n for t, n in idx.vector(doc, seq).items()}
            assert got == want, (kind, doc, seq)
    idx.close()


@pytest.mark.parametrize("kind", ("runs", "events", "checkpoints", "adaptive", "shared"))
def test_absent_term_is_zero_inside_the_written_range(built, kind):
    idx = T.Temporal(built["paths"][kind])
    absent = idx.term_of.get(b"zeta") or idx.term_of.get(b"omega")
    if absent is not None:
        if kind == "runs":
            assert idx.run_lookup(absent, 1, 0) == 0
        else:
            assert idx.vector(1, 0).get(absent, 0) == 0
    idx.close()


@pytest.mark.parametrize("kind", ("events", "checkpoints", "adaptive", "shared"))
def test_lookup_past_the_last_written_revision_is_an_error(built, kind):
    idx = T.Temporal(built["paths"][kind])
    with pytest.raises(KeyError):
        idx.vector(1, 99)
    idx.close()


def test_runs_are_fewer_than_postings_and_maximal(built):
    idx = T.Temporal(built["paths"]["runs"])
    stats = T.build(built["corpus"], built["tmp"] / "check-runs.sqlite", "runs")
    assert stats["runs"] < stats["postings"]
    assert stats["run_length_max"] >= 2
    assert stats["runs_per_posting"] <= 1.0
    # every run is maximal: no two adjacent runs of one term share a tf
    for term in idx.term_of.values():
        rows = idx._runs.get(term)
        if rows is None:
            row = idx.con.execute("SELECT data FROM runs WHERE term=?", (term,)).fetchone()
            rows = T.dec_runs(bytes(row[0])) if row else []
        by_doc = {}
        for doc, start, length, tf in rows:
            by_doc.setdefault(doc, []).append((start, length, tf))
        for doc, rs in by_doc.items():
            rs.sort()
            for (s1, l1, f1), (s2, _l2, f2) in zip(rs, rs[1:]):
                assert s1 + l1 <= s2
                if s1 + l1 == s2:
                    assert f1 != f2
    idx.close()


def test_shared_collapses_reversions(built):
    # revision 1 of doc 2 is repeated at seq 3 and 4; doc 1 seq 1 repeats at seq 3
    stats = T.build(built["corpus"], built["tmp"] / "check-shared.sqlite", "shared")
    assert stats["unique_content"] < stats["revisions"]


def test_checkpoint_arm_replays_the_same_state_as_events(built):
    ev = T.Temporal(built["paths"]["events"])
    ck = T.Temporal(built["paths"]["checkpoints"])
    for doc in REVS:
        for seq in range(len(REVS[doc])):
            assert ev.vector(doc, seq) == ck.vector(doc, seq)
    ev.close()
    ck.close()


def test_adaptive_chooses_per_document_and_still_matches(built):
    idx = T.Temporal(built["paths"]["adaptive"])
    assert idx._mode, "adaptive arm recorded no per-document mode"
    assert set(idx._mode.values()) <= {"events", "checkpoints"}
    truth = brute(REVS)
    for (doc, seq), want in truth.items():
        assert {idx.token_of[t]: n for t, n in idx.vector(doc, seq).items()} == want
    idx.close()


@pytest.mark.parametrize("kind", KINDS)
def test_causal_prefix_never_reads_the_future(built, kind):
    res = T.causal_prefix_check(built["corpus"], built["tmp"] / ("causal-" + kind),
                                kind, upto=9)
    assert res["diffs"] == 0, res
    assert res["checked"] == 9


def test_empty_punctuation_only_and_repeated_fragments(built):
    idx = T.Temporal(built["paths"]["runs"])
    assert idx.term_hits(idx.term_of[b"alpha"], {(1, 4)}) == {}
    assert idx.term_hits(idx.term_of[b"alpha"], {(3, 0)}) == {}
    assert idx.term_hits(idx.term_of[b"alpha"], {(3, 2)}) == {(3, 2): 3}
    idx.close()


def test_query_tf_map_is_exact_and_never_negative(built):
    # compare temporal tf_map against a brute-force count over the source bytes
    idx = T.Temporal(built["paths"]["checkpoints"])
    active = [(doc, seq, 0) for doc in REVS for seq in range(len(REVS[doc]))]
    for phrase in ((b"alpha",), (b"alpha", b"beta"), (b"delta", b"epsilon"),
                   (b"alpha", b"alpha")):
        got = idx.tf_map(phrase, active, _Archive(REVS), None)
        want = {}
        for (doc, seq), tf in brute(REVS).items():
            toks = [t for _s, _e, t in c.tokenize(REVS[doc][seq])]
            n = sum(1 for i in range(len(toks) - len(phrase) + 1)
                    if tuple(toks[i:i + len(phrase)]) == phrase)
            if n:
                want[(doc, seq)] = n
        assert got == want, phrase
    idx.close()


class _Archive:
    """Minimal token source: the temporal reader may verify a phrase against the source."""

    def __init__(self, revs):
        self.revs = revs

    def tokens(self, doc, seq, cache=None):
        return [t for _s, _e, t in c.tokenize(self.revs[doc][seq])]
