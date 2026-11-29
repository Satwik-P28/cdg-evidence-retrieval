"""Freeze the R213 query sets before any arm is measured.

Families: unigram, rare phrase, common phrase, long overlapping phrase, AND/OR, absent
phrase.  Each query is evaluated at every historical cutoff; the repeated block runs the
same query several times at the latest cutoff so warm-run variation is visible.

The file is written once and committed.  Arms load it; no arm may generate its own
queries, and the oracle scores the same instances.
"""
import argparse
import hashlib
import json
import random
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-212"))
sys.path.insert(0, str(HERE))

import core as c  # noqa: E402
from archive import cutoffs_for, load_corpus  # noqa: E402


def token_lists(docs):
    return {d: [t[2] for t in c.tokenize(raw)] for d, (_h, raw) in
            ((d, rows[-1]) for d, rows in docs.items())}


def grams(tokens, n):
    return [tuple(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def phrase_text(phrase):
    return " ".join(t.decode() for t in phrase)


def generate(docs, cutoffs, seed=213, per_family=4):
    rng = random.Random(seed)
    toks = token_lists(docs)
    df = Counter()
    for ts in toks.values():
        df.update(set(ts))
    common = [t for t, n in df.most_common() if n >= 2 and len(t) >= 3]
    rare = [t for t, n in df.items() if n == 1 and len(t) >= 4]
    bdf = Counter()
    for ts in toks.values():
        bdf.update(set(grams(ts, 2)))
    common_bigrams = [g for g, n in bdf.most_common() if n >= 3]
    rare_bigrams = [g for g, n in bdf.most_common() if n == 1]
    long_grams = []
    for ts in toks.values():
        for g in grams(ts, 6):
            if all(len(t) >= 2 for t in g):
                long_grams.append(g)
    rng.shuffle(long_grams)

    queries = []

    def add(family, op, phrases):
        queries.append(dict(id="q%03d" % len(queries), family=family, op=op,
                            phrases=[phrase_text(p) for p in phrases]))

    picks = [common[0], common[len(common) // 4], common[len(common) // 2],
             rare[0] if rare else common[-1]][:per_family]
    for t in picks:
        add("unigram", "SINGLE", [(t,)])

    for g in common_bigrams[:per_family]:
        add("common_phrase", "SINGLE", [g])
    for g in rare_bigrams[:per_family]:
        add("rare_phrase", "SINGLE", [g])
    for g in long_grams[:per_family]:
        add("long_phrase", "SINGLE", [g])

    pairs = [(common[0], common[1]), (common[2], rare[0] if rare else common[3])]
    for a, b in pairs:
        add("and", "AND", [(a,), (b,)])
    for a, b in pairs:
        add("or", "OR", [(a,), (b,)])

    add("absent", "SINGLE", [(b"zzqxjv",)])
    add("absent", "AND", [(b"zzqxjv",), (common[0],)])
    add("absent", "SINGLE", [(b"qqzzxx", b"yywwvv")])

    instances = []
    for q in queries:
        for cut in cutoffs:
            instances.append(dict(instance="%s@c%d" % (q["id"], cut), qid=q["id"],
                                  cutoff=cut, repeat=0, query=q))
    reps = [q for q in queries if q["family"] in ("unigram", "long_phrase")][:2]
    for q in reps:
        for r in range(1, 4):
            instances.append(dict(instance="%s@c%d#%d" % (q["id"], cutoffs[-1], r),
                                  qid=q["id"], cutoff=cutoffs[-1], repeat=r, query=q))
    return dict(seed=seed, cutoffs=cutoffs, queries=queries, instances=instances)


def frozen_sha(doc):
    body = {k: doc[k] for k in ("seed", "cutoffs", "queries", "instances")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    docs = load_corpus(a.corpus)
    cutoffs = cutoffs_for(docs)
    doc = generate(docs, cutoffs)
    doc["corpus"] = Path(a.corpus).stem
    doc["manifest_sha256"] = hashlib.sha256(Path(a.corpus).read_bytes()).hexdigest()
    doc["frozen_sha256"] = frozen_sha(doc)
    Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps(dict(corpus=doc["corpus"], cutoffs=cutoffs,
                          queries=len(doc["queries"]), instances=len(doc["instances"]),
                          sha=doc["frozen_sha256"])))


if __name__ == "__main__":
    main()
