"""R213 tests: the archive must be complete, reopenable, and exactly parity-correct.

The fresh-process test is the one that matters for independence: a new interpreter opens
the database with no corpus, no token stream and no oracle answer, and reproduces every
revision digest and one ranking.
"""
import json
import random
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as a  # noqa: E402
c = a.c  # the corrected layer, whichever `core` module an earlier suite left behind
import oracle  # noqa: E402
import queries as q  # noqa: E402


def build_corpus_file(path):
    rng = random.Random(4242)
    vocab = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "theta", "kappa"]

    def body(n):
        return " ".join(rng.choice(vocab) for _ in range(n)).encode()

    rows = []
    raw = body(40)
    for seq in range(7):
        rows.append((0, seq, c.sha(raw), raw))
        if seq == 2:
            raw = b""                                  # empty revision
        elif seq == 4:
            raw = b"... ;; ---  \n"                    # punctuation only
        else:
            b = bytearray(raw or body(30))
            for _ in range(3):
                i = rng.randrange(max(1, len(b)))
                b[i:i + 5] = body(2)
            raw = bytes(b)
    raw = b"naive caf\xc3\xa9 under_score \xce\xb1\xce\xb2 end " * 3
    for seq in range(5):
        rows.append((1, seq, c.sha(raw), raw))
        raw = raw + b"extra " + body(3)
    raw = b""
    for seq in range(6):
        rows.append((2, seq, c.sha(raw), raw))
        raw = (raw + b"delta epsilon " + body(2))[:200]
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
               " PRIMARY KEY(doc,seq))")
    db.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    db.commit()
    db.close()
    return path


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    d = tmp_path_factory.mktemp("r213")
    return build_corpus_file(d / "corpus.sqlite")


@pytest.fixture(scope="module")
def built(corpus, tmp_path_factory):
    d = tmp_path_factory.mktemp("r213-arms")
    report = a.build_corpus(corpus, d, arms=a.ARMS)
    docs = a.load_corpus(corpus)
    frozen = q.generate(docs, a.cutoffs_for(docs), per_family=3)
    frozen["corpus"] = "synthetic"
    frozen["frozen_sha256"] = q.frozen_sha(frozen)
    qp = d / "queries.json"
    qp.write_text(json.dumps(frozen, indent=1))
    orc = oracle.run(corpus, qp)
    return dict(dir=d, report=report, frozen=frozen, oracle={i["instance"]: i["hits"]
                                                             for i in orc["instances"]},
                queries=qp)


def test_every_arm_reconstructs_every_revision(built):
    for arm in a.ARMS:
        ar = a.open_archive(built["dir"] / ("arm-%s.sqlite" % arm))
        ver = ar.verify()
        assert ver["revisions"] == 18
        assert ver["max_logical"] <= c.LOGICAL_LIMIT + 1e-9
        ar.con.close()


def test_every_arm_matches_the_independent_oracle(built):
    for arm in a.ARMS:
        ar = a.open_archive(built["dir"] / ("arm-%s.sqlite" % arm))
        for inst in built["frozen"]["instances"]:
            got = [list(h) for h in a.search(ar, inst["cutoff"], inst["query"],
                                             cache=(arm != "A"))]
            assert got == built["oracle"][inst["instance"]], (arm, inst["instance"])
        ar.con.close()


def test_source_only_arms_store_no_vocabulary_or_phrase_table(built):
    for arm in ("A", "B", "H"):
        con = sqlite3.connect(str(built["dir"] / ("arm-%s.sqlite" % arm)))
        names = {r[0] for r in con.execute("SELECT name FROM blob")}
        con.close()
        assert names == set(), (arm, names)
    for arm in ("C", "D", "E", "F", "G", "I"):
        con = sqlite3.connect(str(built["dir"] / ("arm-%s.sqlite" % arm)))
        names = {r[0] for r in con.execute("SELECT name FROM blob")}
        con.close()
        assert "vocab" in names, arm


def test_fts5_token_stream_is_equivalent_after_documented_normalisation(built):
    con = sqlite3.connect(str(built["dir"] / "arm-FTS5.sqlite"))
    assert con.execute("SELECT v FROM meta WHERE k='fts_token_mismatches'").fetchone()[0] == "0"
    con.close()


def test_signed_index_blobs_are_persisted_and_decodable(built):
    for arm, kinds in (("F", {"tape", "win"}), ("G", {"tape", "win"}), ("I", {"tape", "win"})):
        ar = a.open_archive(built["dir"] / ("arm-%s.sqlite" % arm))
        seen = set()
        for key, r in ar.rows.items():
            if r["index_kind"] == "tape":
                assert isinstance(c.decode_tape(ar.index(*key)), list)
                seen.add("tape")
            elif r["index_kind"] == "win":
                assert isinstance(ar.windows(*key), dict)
                seen.add("win")
        assert seen <= kinds and seen, (arm, seen)
        ar.con.close()


def test_archive_bytes_include_page_overhead(built):
    for arm in a.ARMS:
        cell = built["report"]["arms"][arm]
        named = (cell["component_payload"] + cell["component_index"]
                 + cell["component_vocabulary"] + cell["component_phrases"])
        assert cell["bytes"] > named or arm == "A", arm
        assert cell["page_count"] * cell["page_size"] == cell["bytes"]


def test_fresh_process_reopens_without_the_corpus(built, corpus):
    target = built["dir"] / "arm-H.sqlite"
    script = r"""
import json, sys
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2])
import archive as a
ar = a.open_archive(sys.argv[3])
out = {"revisions": 0, "shas": [], "hits": None, "meta": ar.arm}
for key in sorted(ar.rows):
    out["revisions"] += 1
    out["shas"].append(a.c.sha(ar.raw(*key)))
query = {"op": "SINGLE", "phrases": ["delta epsilon"]}
out["hits"] = [list(h) for h in a.search(ar, sys.argv[4], query)]
print(json.dumps(out))
"""
    cut = str(built["frozen"]["cutoffs"][-1])
    proc = subprocess.run([sys.executable, "-c", script, str(HERE), str(HERE.parent / "round-212"),
                           str(target), cut], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert got["revisions"] == 18
    con = sqlite3.connect(str(corpus))
    want = [row[0] for row in con.execute("SELECT sha FROM rev ORDER BY doc,seq")]
    con.close()
    assert got["shas"] == want
    ar = a.open_archive(target)
    expected = [list(h) for h in a.search(ar, int(cut), {"op": "SINGLE",
                                                         "phrases": ["delta epsilon"]})]
    ar.con.close()
    assert got["hits"] == expected


def test_corruption_is_detected(built, tmp_path):
    src = built["dir"] / "arm-A.sqlite"
    dst = tmp_path / "corrupt.sqlite"
    shutil.copy(src, dst)
    con = sqlite3.connect(str(dst))
    doc, seq, payload = con.execute("SELECT doc,seq,payload FROM rev ORDER BY doc,seq LIMIT 1").fetchone()
    bad = bytearray(payload)
    bad[-1] ^= 0xFF
    con.execute("UPDATE rev SET payload=? WHERE doc=? AND seq=?", (bytes(bad), doc, seq))
    con.commit()
    con.close()
    ar = a.open_archive(dst)
    with pytest.raises(Exception):
        ar.verify()
    ar.con.close()


def test_truncated_database_is_rejected(tmp_path, built):
    src = built["dir"] / "arm-B.sqlite"
    dst = tmp_path / "trunc.sqlite"
    data = src.read_bytes()
    dst.write_bytes(data[:len(data) // 2])
    with pytest.raises(Exception):
        ar = a.open_archive(dst)
        ar.verify()


def test_absent_and_empty_queries_are_exact(built):
    ar = a.open_archive(built["dir"] / "arm-E.sqlite")
    for cut in built["frozen"]["cutoffs"]:
        assert a.search(ar, cut, {"op": "SINGLE", "phrases": ["zzqxjv"]}) == []
        assert a.search(ar, cut, {"op": "AND", "phrases": ["zzqxjv", "alpha"]}) == []
    ar.con.close()
