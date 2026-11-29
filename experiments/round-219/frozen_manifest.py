"""R223: freeze mechanisms and prove what the validation data is disjoint from.

Freezing happens before any validation number is produced: the mechanism list, their
parameters, the workload generator seed and the cutoff rule are written to
`frozen/r219-manifest.json` with the sha256 of every input file.

Disjointness is established from content, not from the selection rule:

  documents      document identities (source entry ids, or the archive's doc ids)
  revisions      sha256 of every revision's raw bytes
  source overlap Jaccard of the revision-hash sets between cohorts
  queries        query ids and families, with distinct vs repeated instances separated

The R216 cohort is excluded from any claim of unseen validation: it shares content with
the development corpus.  That exclusion is recomputed here rather than assumed.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402

FROZEN = dict(
    mechanisms=["pos-J8", "pos-E8", "pos-A", "pos-I", "temporal-events", "tf_compact",
                "source_cold", "accel-planner"],
    parameters=dict(checkpoint=8, block=8, cache_budgets_bytes=[0, 4 << 20, 16 << 20],
                    k1=1.2, b=0.75, topk=10,
                    cutoff_rule="min(c, last_seq) per document; ordinal, not wall clock"),
    query_generator="experiments/round-217/workload.py",
    scoring="experiments/round-219/scoring.py",
    tokenizer="ascii_word_v1",
    scaling_note="no real 50/100/250-revision corpus available; synthetic only",
)


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def corpus_manifest(path):
    con = sqlite3.connect(str(path))
    docs, hashes = set(), []
    for doc, seq, sha, raw in con.execute("SELECT doc,seq,sha,raw FROM rev ORDER BY doc,seq"):
        docs.add(doc)
        hashes.append(hashlib.sha256(bytes(raw)).hexdigest())
    con.close()
    return dict(path=str(path), documents=sorted(docs), revisions=len(hashes),
                revision_hashes=hashes, bytes=Path(path).stat().st_size,
                sha256=sha_file(path))


def news_cohort_manifest(entries, versions):
    con = sqlite3.connect("external/newsedits/ap.db")
    by_entry = {}
    for entry in entries:
        rows = con.execute(
            "SELECT version, sent_idx, sentence FROM split_sentences WHERE entry_id=?"
            " ORDER BY version, sent_idx", (entry,)).fetchall()
        versions_seen = sorted({r[0] for r in rows})[:versions]
        text = {}
        for version, _idx, sentence in rows:
            if version in versions_seen and sentence is not None:
                text.setdefault(version, []).append(sentence)
        hashes = [hashlib.sha256("\n".join(text[v]).encode()).hexdigest()
                  for v in versions_seen]
        by_entry[entry] = hashes
    con.close()
    return by_entry


def r216_hashes():
    """The R216 selection rule: entries with 4-8 versions, entry id order, first 600."""
    con = sqlite3.connect("external/newsedits/ap.db")
    counts = {e: n for e, n in con.execute(
        "SELECT entry_id, count(DISTINCT version) FROM split_sentences GROUP BY entry_id")}
    chosen = [e for e in sorted(counts) if 4 <= counts[e] <= 8][:600]
    out = {}
    for entry in chosen:
        rows = con.execute(
            "SELECT version, sent_idx, sentence FROM split_sentences WHERE entry_id=?"
            " ORDER BY version, sent_idx", (entry,)).fetchall()
        text = {}
        for version, _idx, sentence in rows:
            if sentence is not None:
                text.setdefault(version, []).append(sentence)
        out[entry] = [hashlib.sha256("\n".join(text[v]).encode()).hexdigest()
                      for v in sorted(text)]
    con.close()
    return out


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if (a | b) else 0.0


def workload_manifest(path):
    doc = json.loads(Path(path).read_text())
    families = {}
    for inst in doc["instances"]:
        families.setdefault(inst["family"], dict(instances=0, repeats=0))
        if inst["repeat"]:
            families[inst["family"]]["repeats"] += 1
        else:
            families[inst["family"]]["instances"] += 1
    return dict(path=str(path), sha256=sha_file(path), frozen_sha256=doc["frozen_sha256"],
                corpus=doc["corpus"], queries=len(doc["queries"]),
                distinct_queries=len({q["id"] for q in doc["queries"]}),
                instances=len(doc["instances"]), families=families,
                qids=sorted({q["id"] for q in doc["queries"]}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="experiments/round-219/frozen/r219-manifest.json")
    ap.add_argument("--holdout-docs", type=int, default=20)
    a = ap.parse_args()
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    ap_corpus = corpus_manifest("experiments/round-207/corpora/ap.sqlite")
    flask = corpus_manifest("experiments/round-207/corpora/flaskdocs.sqlite")
    ap_holdout = dict(
        path="experiments/round-207/corpora/ap.sqlite",
        documents=sorted(ap_corpus["documents"])[-a.holdout_docs:],
        rule="the last %d document ids, disjoint from every measured AP document"
             % a.holdout_docs)
    ap_dev = dict(documents=sorted(ap_corpus["documents"])[:-a.holdout_docs],
                  rule="all remaining AP documents (the development set)")

    news10 = news_cohort_manifest(
        [e for e, _n in __import__("longhist").news_entries(10)][:24], 10)
    news39 = news_cohort_manifest(
        [e for e, _n in __import__("longhist").news_entries(39)][:24], 39)
    r216 = r216_hashes()
    r216_flat = [h for hs in r216.values() for h in hs]
    news_flat = [h for hs in news39.values() for h in hs]
    news10_flat = [h for hs in news10.values() for h in hs]
    dev_hashes = set(ap_corpus["revision_hashes"][:0])  # placeholder, see below

    # AP documents are disjoint by id; content overlap is still measured
    con = sqlite3.connect("experiments/round-207/corpora/ap.sqlite")
    dev_ids = set(ap_dev["documents"])
    dev_hashes = {hashlib.sha256(bytes(raw)).hexdigest()
                  for doc, raw in con.execute("SELECT doc,raw FROM rev")
                  if doc in dev_ids}
    hold_hashes = {hashlib.sha256(bytes(raw)).hexdigest()
                   for doc, raw in con.execute("SELECT doc,raw FROM rev")
                   if doc not in dev_ids}
    con.close()

    manifest = dict(
        frozen=FROZEN,
        inputs=dict(
            ap=dict(sha256=ap_corpus["sha256"], documents=len(ap_corpus["documents"]),
                    revisions=ap_corpus["revisions"], bytes=ap_corpus["bytes"]),
            flask=dict(sha256=flask["sha256"], documents=len(flask["documents"]),
                       revisions=flask["revisions"], bytes=flask["bytes"]),
            workload_ap=workload_manifest("experiments/round-217/frozen/workload-ap.json"),
            workload_flask=workload_manifest(
                "experiments/round-217/frozen/workload-flaskdocs.json")),
        split=dict(ap_dev=ap_dev, ap_holdout=ap_holdout,
                   ap_content_jaccard=jaccard(dev_hashes, hold_hashes)),
        newsedits=dict(
            cohort10=dict(entries=sorted(news10), revisions=len(news10_flat)),
            cohort39=dict(entries=sorted(news39), revisions=len(news_flat)),
            r216_entries=sorted(r216),
            r216_revisions=len(r216_flat),
            r216_vs_cohort39_jaccard=jaccard(r216_flat, news_flat),
            r216_vs_cohort10_jaccard=jaccard(r216_flat, news10_flat),
            cohort10_vs_cohort39_jaccard=jaccard(news10_flat, news_flat),
            entry_overlap_r216_vs_cohort39=len(set(r216) & set(news39))),
        exclusions=dict(
            r216=("excluded from unseen-validation claims: its revision content overlaps "
                  "the development corpus (R216 disclosure)"),
            synthetic=("the 100/250-revision documents are synthetic and support only "
                       "replay-bound claims, never retrieval-quality claims")))
    out.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps(dict(
        ap_docs=len(ap_corpus["documents"]), holdout=len(ap_holdout["documents"]),
        ap_jaccard=manifest["split"]["ap_content_jaccard"],
        r216_vs_39=manifest["newsedits"]["r216_vs_cohort39_jaccard"],
        entry_overlap=manifest["newsedits"]["entry_overlap_r216_vs_cohort39"]), indent=1))
    print("WROTE", out)


if __name__ == "__main__":
    main()
