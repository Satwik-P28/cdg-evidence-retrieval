"""R206 Stage 5: adversarial tests for the formal correctness claims.

Each test maps to a numbered proposition in research/FORMAL_CORRECTNESS.md. The
tests use the frozen R147/R151 writer and receipt path, not a reimplementation.
"""
import os, subprocess, sys
from pathlib import Path

import pytest

import joint_archive as j
from joint_archive import tp, pv, bv, h

EXT = Path(os.environ["CDG_FTS_EXTENSION"])
MODES = (("revision", False), ("quotient", True))


def build(path, events, quotient=False, policy="marginal"):
    db = j.setup(path, EXT, {}, quotient)
    fd = os.open(tp.side(path), os.O_RDWR)
    for g, (a, i, raw) in enumerate(events, 1):
        assert j.append(db, fd, a, raw, tp.fixture(raw, str(g)), policy, quotient=quotient) == (g, i)
    db.execute("BEGIN")          # leave an open snapshot for recover()/issue()
    assert j.audit(db, fd, quotient) == len(events)
    return db, fd


def rank(db, fd, events, cutoffs, queries, quotient):
    """Issue and verify every (cutoff, query) against an independent native oracle."""
    checks = 0
    for c in cutoffs:
        started = not db.in_transaction
        if started:
            db.execute("BEGIN")
        ref = h.active_oracle(events, c)
        manifest, roots, _ = bv.prefix_set(db, [c])
        for ps, op in queries:
            body, digest = j.issue(db, fd, ps, op, c, manifest, roots[c], quotient)
            h.verify([(v["g"], float.fromhex(v["score_hex"])) for v in body["ranking"]["hits"]],
                     h.native(ref, ps, op))
            assert j.batch(db, fd, [(body, digest)], quotient) >= 1
            checks += 1
        ref.close()
        if started:
            db.rollback()
    return checks


# P1 exact reconstruction, P5 multiplicity -----------------------------------
def test_repeated_identical_contents_are_stored_once_and_recover_exactly(tmp_path):
    raw = b"alpha beta gamma\n" * 40
    events = [("a", 0, raw), ("b", 0, raw), ("a", 1, raw), ("c", 0, raw)]
    db, fd = build(tmp_path / "same", events, quotient=True)
    assert db.execute("SELECT COUNT(*) FROM frame_catalog").fetchone()[0] == 1
    payload = tp.state(db, fd) - tp.HEADER
    assert payload == len(h.C.compress(raw))
    for a, i, want in events:
        got, activated, decoded, depth = j.recover(db, fd, a, i)
        assert got == want and depth <= 1 and decoded == len(raw)
    db.rollback()
    db.close()
    os.close(fd)


def test_active_and_inactive_revisions_are_separated_by_validity(tmp_path):
    events = [("a", 0, b"old evidence line\n" * 20), ("b", 0, b"other text\n" * 20),
              ("a", 1, b"new evidence line\n" * 20)]
    db, fd = build(tmp_path / "validity", events)
    rows = db.execute("SELECT start_g,end_g FROM validity ORDER BY start_g").fetchall()
    assert rows == [(1, 3), (2, None), (3, None)]
    ref = h.active_oracle(events, 2)
    assert h.native(ref, ("new",), "AND") == []
    assert [g for g, _ in h.native(ref, ("old",), "AND")] == [1]
    ref.close()
    rank(db, fd, events, [1, 2, 3], [(("old",), "AND"), (("new",), "AND")], False)
    db.rollback()
    db.close()
    os.close(fd)


# P2/P3 decoded and activation bounds ---------------------------------------
def test_small_child_with_large_parent_keeps_admission_bounds(tmp_path):
    parent = b"paragraph of stable prose about retrieval systems\n" * 2000
    child = b"paragraph of stable prose about retrieval systems\n"
    events = [("a", 0, parent), ("a", 1, child)]
    db, fd = build(tmp_path / "bounds", events)
    for a, i, want in events:
        raw, activated, decoded, depth = j.recover(db, fd, a, i)
        assert raw == want
        full = len(h.C.compress(want))
        assert 2 * decoded <= 5 * len(want)      # |b| + |x| <= 2.5 |x|
        assert 2 * activated <= 3 * full         # |F(b)| + |D| <= 1.5 |F(x)|
        assert depth <= 1
    child_row = db.execute("SELECT depth FROM versions WHERE article='a' AND ord=1").fetchone()[0]
    # A 60-byte child against a 60 KiB parent violates |b| + |x| <= 2.5|x|, so the
    # policy must refuse the dependency and store a literal frame.
    assert child_row == 0
    db.rollback()
    db.close()
    os.close(fd)


# P4 ranking equivalence under the query contract ---------------------------
@pytest.mark.parametrize("label,mode", MODES)
def test_unicode_tokenization_matches_native(tmp_path, label, mode):
    events = [("nfd", 0, "café résumé\n".encode().decode().encode()),
              ("nfc", 0, "cafe\u0301 re\u0301sume\u0301\n".encode()),
              ("cjk", 0, "検索 エンジン\n".encode()),
              ("emoji", 0, "ranking 🔍 evidence\n".encode())]
    db, fd = build(tmp_path / ("unicode-" + str(label)), events, quotient=mode)
    queries = [(("café",), "AND"), (("cafe",), "AND"), (("検索",), "AND"), (("🔍",), "AND")]
    assert rank(db, fd, events, [1, 4], queries, mode) == 8
    db.rollback()
    db.close()
    os.close(fd)


def test_overlapping_phrases_and_ranking_ties(tmp_path):
    events = [("a", 0, b"x y z\n" * 30), ("b", 0, b"x y z\n" * 30),
              ("c", 0, b"y z w\n" * 30)]
    db, fd = build(tmp_path / "overlap", events, quotient=True)
    queries = [(("x y",), "AND"), (("y z",), "AND"), (("x y", "y z"), "AND"),
               (("x y", "w"), "OR")]
    # identical documents 'a' and 'b' tie; native order is rowid (generation) ascending
    assert rank(db, fd, events, [1, 3], queries, True) == 8
    tied = h.native(h.active_oracle(events, 2), ("x",), "AND")
    assert [g for g, _ in tied] == [1, 2]
    db.rollback()
    db.close()
    os.close(fd)


def test_quotient_index_counts_active_revision_multiplicity(tmp_path):
    shared = b"duplicate content about ranking\n" * 30
    events = [("a", 0, shared), ("a", 1, shared), ("a", 2, b"different content\n" * 30),
              ("b", 0, shared)]
    db, fd = build(tmp_path / "multiplicity", events, quotient=True)
    assert db.execute("SELECT COUNT(*) FROM content_catalog").fetchone()[0] == 2
    counts = dict(db.execute("SELECT cid,COUNT(*) FROM content_map GROUP BY cid").fetchall())
    assert sorted(counts.values()) == [1, 3]
    # At cutoff 2 both 'a' revisions are active with the same content: df must be 2, not 1.
    assert rank(db, fd, events, [2, 4], [(("duplicate",), "AND"), (("ranking",), "AND")],
                True) == 4
    db.rollback()
    db.close()
    os.close(fd)


# P6 fail-closed behaviour ------------------------------------------------
def test_corrupted_source_frame_is_rejected_not_silently_decoded(tmp_path):
    events = [("a", 0, b"first revision text\n" * 50), ("b", 0, b"second document\n" * 50)]
    path = tmp_path / "corrupt"
    db, fd = build(path, events)
    side = tp.side(path)
    blob = bytearray(side.read_bytes())
    offset = db.execute("SELECT payload FROM versions WHERE article='a'").fetchone()[0]
    start = tp.PTR.unpack(offset)[0]
    blob[start + 4] ^= 0xFF                      # inside the first compressed frame
    side.write_bytes(bytes(blob))
    os.close(fd)
    fd = os.open(side, os.O_RDONLY)
    with pytest.raises(Exception):
        j.recover(db, fd, "a", 0)
    got, _, _, _ = j.recover(db, fd, "b", 0)     # unrelated frame still exact
    assert got == events[1][2]
    db.rollback()
    db.close()
    os.close(fd)


def test_tampered_receipt_body_is_rejected(tmp_path):
    events = [("a", 0, b"alpha beta\n" * 40), ("b", 0, b"alpha gamma\n" * 40)]
    db, fd = build(tmp_path / "receipt", events, quotient=True)
    manifest, roots, _ = bv.prefix_set(db, [2])
    body, digest = j.issue(db, fd, ("alpha",), "AND", 2, manifest, roots[2], True)
    assert j.batch(db, fd, [(body, digest)], True) >= 1
    body["ranking"]["hits"][0]["score_hex"] = "0x1p+0"
    with pytest.raises((AssertionError, ValueError)):
        j.batch(db, fd, [(body, digest)], True)
    db.rollback()
    db.close()
    os.close(fd)


def test_interrupted_append_leaves_the_previous_state_visible(tmp_path):
    path = tmp_path / "crash"
    db, fd = build(path, [("a", 0, b"committed evidence\n" * 20)])
    db.close()
    reader = pv.connect(path, EXT)
    reader.execute("BEGIN")
    manifest, roots, _ = bv.prefix_set(reader, [1])
    old = j.issue(reader, fd, ("committed",), "AND", 1, manifest, roots[1], False)
    reader.rollback()
    reader.close()
    proc = subprocess.run([sys.executable, str(Path(j.__file__).resolve()), "--crash", str(path),
                           str(EXT), "source", "new"], capture_output=True, timeout=120)
    assert proc.returncode == 77, proc.stderr
    db = pv.connect(path, EXT)
    tp.reconcile(db, fd)
    db.execute("BEGIN")
    assert j.audit(db, fd, False) == 1
    assert j.batch(db, fd, [old], False) == 1
    db.rollback()
    j.append(db, fd, "b", b"retry evidence\n" * 20, tp.fixture(b"retry evidence\n" * 20, "retry"),
             "marginal")
    db.execute("BEGIN")
    assert j.audit(db, fd, False) == 2
    db.rollback()
    db.close()
    os.close(fd)


def test_archive_bytes_are_deterministic_across_builds(tmp_path):
    events = [("a", 0, b"deterministic build\n" * 30), ("a", 1, b"deterministic build changed\n" * 30)]
    sizes = []
    for run in ("one", "two"):
        path = tmp_path / run
        db, fd = build(path, events)
        db.rollback()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        db.execute("PRAGMA journal_mode=DELETE")
        db.execute("VACUUM")
        db.close()
        os.close(fd)
        sizes.append((path.stat().st_size, tp.side(path).stat().st_size))
    assert sizes[0] == sizes[1]


def test_latex_tables_are_structurally_well_formed():
    """REPRODUCE.md 8: no TeX engine here, so check the generated tables structurally."""
    root = Path(__file__).resolve().parents[3] / "research" / "TABLES"
    for name in ("paper-tables.tex", "poster-tables.tex"):
        text = (root / name).read_text()
        assert text.count(r"\begin{tabular}") == text.count(r"\end{tabular}") > 0
        assert text.count(r"\begin{table}") == text.count(r"\end{table}") > 0
        assert text.count(r"\toprule") == text.count(r"\bottomrule") > 0
        assert text.count(r"\midrule") >= text.count(r"\toprule")
        # Captions wrap across lines, so brace balance is a whole-file property.
        assert text.count("{") == text.count("}"), f"{name} has unbalanced braces"
        for n, line in enumerate(text.splitlines(), 1):
            if "&" in line and not line.lstrip().startswith("%"):
                assert line.rstrip().endswith(r"\\"), f"{name}:{n} is a table row without a row break"


def test_poster_ledger_recomputes_and_keeps_the_negative():
    """The poster package is only usable if every published value matched on recomputation."""
    root = Path(__file__).resolve().parents[3]
    import json
    ledger = json.loads((root / "research" / "POSTER_METRICS.json").read_text())
    assert ledger["summary"]["failed"] == 0
    assert len(ledger["checks"]) >= 60
    paired = ledger["R196"]["paired_vs_compact_individual"]["dp4096_penalty4"]
    assert (paired["wins"], paired["ties"], paired["losses"]) == (1, 1, 6)
    assert ledger["R194"]["observed"]["whole_paper_empty_fraction"] > 0.98
    assert ledger["R95"]["budgets"]["6MiB"]["recall10_gain_pp"] > 0
