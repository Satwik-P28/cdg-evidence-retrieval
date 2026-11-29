"""R217: the budget must be physical, and the workload must be structurally sound."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
import budget as B  # noqa: E402
import overlap as O  # noqa: E402
import workload as W  # noqa: E402

REVS = {
    1: [b"alpha beta gamma", b"alpha beta gamma delta", b"alpha gamma",
        b"alpha beta gamma delta", b"epsilon zeta", b"alpha beta gamma"],
    2: [b"beta delta eta", b"beta delta", b"beta delta eta theta",
        b"beta delta eta", b"beta delta", b"beta delta eta theta"],
    3: [b"gamma iota kappa", b"gamma iota", b"gamma iota kappa lambda",
        b"gamma iota", b"gamma iota kappa", b"gamma iota"],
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


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("r217")
    corpus = make_corpus(tmp / "corpus.sqlite", REVS)
    A.build_corpus(corpus, tmp, arms=("A",))
    return dict(tmp=tmp, corpus=corpus, source=tmp / "arm-A.sqlite")


def test_budget_charges_the_physical_file(source):
    out = source["tmp"] / "budget-admit.sqlite"
    res = B.build_under_cap(source["source"], out, "rare_presence", 5.0, term_budget=10 ** 9)
    assert res["admitted"], res
    measured = res["measured"]
    assert measured["file_bytes"] == B.file_bytes(out)
    assert measured["file_bytes"] <= res["cap_bytes"]
    assert measured["payload_bytes"] <= measured["file_bytes"]
    assert measured["page_overhead"] == measured["file_bytes"] - measured["payload_bytes"]
    assert measured["premium_pct"] == pytest.approx(
        100.0 * measured["file_bytes"] / res["source_bytes"])


def test_budget_below_the_page_floor_is_infeasible_not_empty(source):
    floor = B.minimum_nonempty_index(source["source"], source["tmp"] / "floor.sqlite")
    cap = 0.001 * B.file_bytes(source["source"])
    assert floor["bytes"] > cap
    res = B.build_under_cap(source["source"], source["tmp"] / "tiny.sqlite",
                            "rare_presence", 0.001, term_budget=10 ** 9)
    assert not res["admitted"]
    assert all(not a["feasible"] for a in res["attempts"])
    assert res["attempts"][0]["bytes"] >= floor["bytes"]


def test_region_accounting_matches_sqlite_pages(source):
    info = B.regions(source["source"])
    assert info["pages_match"]
    assert info["page_count_bytes"] == info["file_bytes"]
    assert info["page_size"] in (1024, 2048, 4096, 8192, 16384, 32768, 65536)


def test_integrated_database_does_not_cost_more_than_separate(source):
    res = B.integrated_vs_separate(source["source"], source["tmp"] / "sep.sqlite",
                                   "presence_rev", source["tmp"] / "work")
    # like-for-like: source + separate index database vs one integrated database
    assert res["integrated_complete"] < res["separate_complete"]
    assert res["integrated_saving"] == (res["separate_complete"]
                                         - res["integrated_complete"])
    assert res["integrated_saving"] > 0
    assert res["floor_share_separate"] >= 0


def test_workload_instances_are_paired_and_plans_are_explicit(source):
    docs = A.load_corpus(source["corpus"])
    cutoffs = [0, 1, 2, 5]
    doc = W.generate(docs, cutoffs, per_family=12)
    queries = len(doc["queries"])
    assert len(doc["instances"]) == queries * (len(cutoffs) + 3)
    assert doc["family_counts"]
    for q in doc["queries"]:
        assert len(q["plan"]) == len(q["phrases"])
        assert all(isinstance(tokens, list) and tokens for tokens in q["plan"])
        paired = {i["cutoff"] for i in doc["instances"]
                  if i["qid"] == q["id"] and not i["repeat"]}
        assert paired == set(cutoffs)
    structural = [p for p in W.check(doc)
                  if not p.startswith("only ") and "is empty" not in p]
    assert structural == []


def test_workload_check_rejects_a_short_set(source):
    docs = A.load_corpus(source["corpus"])
    doc = W.generate(docs, [0, 1], per_family=2)
    problems = W.check(doc)
    assert any(p.startswith("only ") for p in problems)


def test_workload_meets_the_frozen_minimum(source):
    docs = A.load_corpus(source["corpus"])
    doc = W.generate(docs, [0, 1, 2, 3, 5], per_family=20)
    if len(doc["instances"]) < 500:
        pytest.skip("tiny fixture cannot generate 500 distinct instances")
    assert W.check(doc) == []
    assert W.frozen_sha(doc) == W.frozen_sha(json.loads(json.dumps(doc)))


def test_overlap_is_decided_on_content_not_ids(source):
    other = make_corpus(source["tmp"] / "other.sqlite", REVS)
    same = O.compare(source["corpus"], other)
    assert same["document_jaccard"] == 1.0
    assert same["disjoint"] is False
    distinct = {9: [b"mu nu xi", b"mu nu"], 10: [b"omicron pi", b"omicron"]}
    third = make_corpus(source["tmp"] / "third.sqlite", distinct)
    diff = O.compare(source["corpus"], third)
    assert diff["document_jaccard"] == 0.0
    assert diff["disjoint"] is True
    assert diff["doc_id_intersection"] == 0
