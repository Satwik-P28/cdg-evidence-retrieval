"""R217: freeze a large query workload before any R217/R218 arm is measured.

The R213 workload had 75 instances per corpus, which is not enough to say anything about a
P99 or about per-family tails.  This generator produces at least 500 instances per corpus:

* six query families, each with several distinct queries;
* every query evaluated at five historical cutoffs (paired plans);
* three extra repeats of every query at the latest cutoff, so repeated-run variation is
  visible with a single query set;
* a shuffled evaluation order with a fixed seed, so an arm cannot benefit from memoising
  one family's structures before another's.

The file is written once and committed; arms load it and no arm generates its own queries.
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
sys.path.insert(0, str(HERE.parent / "round-213"))

import core as c  # noqa: E402
from archive import cutoffs_for, load_corpus  # noqa: E402

FAMILIES = ("unigram", "rare_phrase", "common_phrase", "long_phrase", "and", "or", "absent")


def tokens_of(docs):
    return {d: [t[2] for t in c.tokenize(rows[-1][1])] for d, rows in docs.items()}


def grams(tokens, n):
    return [tuple(tokens[i:i + n]) for i in range(max(0, len(tokens) - n + 1))]


def text(phrase):
    return " ".join(t.decode() for t in phrase)


def parse_plan(phrases):
    """The paired plan: the exact token tuples each arm must answer, in order."""
    return [[[t[2].decode() for t in c.tokenize(p.encode())] for p in phrases]]


def generate(docs, cutoffs, seed=217, per_family=12):
    rng = random.Random(seed)
    toks = tokens_of(docs)
    df = Counter()
    for ts in toks.values():
        df.update(set(ts))
    common = [t for t, n in df.most_common() if n >= 2 and len(t) >= 3]
    rare = [t for t, n in df.items() if n == 1 and len(t) >= 4]
    bdf = Counter()
    for ts in toks.values():
        bdf.update(set(grams(ts, 2)))
    bigrams = [g for g in bdf if len(g) == 2 and all(len(x) >= 2 for x in g)]
    bigrams.sort(key=lambda g: (-bdf[g], g))
    common_bigrams = bigrams[:max(2, len(bigrams) // 3)]
    rare_bigrams = [g for g in reversed(bigrams) if bdf[g] == 1]
    long_grams = []
    for n in (6, 5, 4, 3):
        for ts in toks.values():
            for g in grams(ts, n):
                if all(len(t) >= 2 for t in g):
                    long_grams.append(g)
        if long_grams:
            break
    rng.shuffle(long_grams)

    queries = []

    def add(family, op, phrases):
        queries.append(dict(id="r217-q%03d" % len(queries), family=family, op=op,
                            phrases=[text(p) for p in phrases],
                            plan=parse_plan([text(p) for p in phrases])[0]))

    for t in common[:per_family]:
        add("unigram", "SINGLE", [(t,)])
    for t in rare[:max(1, per_family // 3)]:
        add("unigram", "SINGLE", [(t,)])
    for g in rare_bigrams[:per_family]:
        add("rare_phrase", "SINGLE", [g])
    for g in common_bigrams[:per_family]:
        add("common_phrase", "SINGLE", [g])
    for g in long_grams[:per_family]:
        add("long_phrase", "SINGLE", [g])
    pool = common[:min(per_family, 8)]
    for i in range(0, len(pool) - 1, 2):
        add("and", "AND", [(pool[i],), (pool[i + 1],)])
    other = rare[0] if rare else (pool[-1] if pool else b"zzqxjv")
    for i in range(0, len(pool) - 1, 2):
        add("or", "OR", [(pool[i],), (other,)])
    add("absent", "SINGLE", [(b"zzqxjv",)])
    add("absent", "SINGLE", [(b"qqzzxx", b"yywwvv")])
    if pool:
        add("absent", "AND", [(b"zzqxjv",), (pool[0],)])
        add("absent", "OR", [(b"zzqxjv",), (pool[0],)])

    instances = []
    for q in queries:
        for cut in cutoffs:
            instances.append(dict(instance="%s@c%d" % (q["id"], cut), qid=q["id"],
                                  family=q["family"], cutoff=cut, repeat=0, query=q))
    for q in queries:
        for r in (1, 2, 3):
            instances.append(dict(instance="%s@c%d#%d" % (q["id"], cutoffs[-1], r),
                                  qid=q["id"], family=q["family"], cutoff=cutoffs[-1],
                                  repeat=r, query=q))
    rng.shuffle(instances)
    counts = Counter(i["family"] for i in instances)
    return dict(seed=seed, cutoffs=cutoffs, queries=queries, instances=instances,
                family_counts=dict(counts), families=list(FAMILIES))


def frozen_sha(doc):
    body = {k: doc[k] for k in ("seed", "cutoffs", "queries", "instances", "family_counts")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def check(doc, minimum=500):
    """Structural checks a workload must pass before it can be frozen."""
    problems = []
    if len(doc["instances"]) < minimum:
        problems.append("only %d instances" % len(doc["instances"]))
    qids = {q["id"] for q in doc["queries"]}
    for q in doc["queries"]:
        for inst in (i for i in doc["instances"] if i["qid"] == q["id"]):
            if inst["query"] != q:
                problems.append("instance %s carries a different query" % inst["instance"])
    for inst in doc["instances"]:
        if inst["qid"] not in qids:
            problems.append("orphan instance %s" % inst["instance"])
    for q in doc["queries"]:
        paired = {i["cutoff"] for i in doc["instances"] if i["qid"] == q["id"] and not i["repeat"]}
        if paired != set(doc["cutoffs"]):
            problems.append("query %s is not paired across every cutoff" % q["id"])
    for family in FAMILIES:
        if not any(i["family"] == family for i in doc["instances"]):
            problems.append("family %s is empty" % family)
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--per-family", type=int, default=12)
    a = ap.parse_args()
    docs = load_corpus(a.corpus)
    cutoffs = cutoffs_for(docs)
    if len(cutoffs) > 5:
        step = (len(cutoffs) - 1) / 4
        cutoffs = sorted({cutoffs[min(len(cutoffs) - 1, round(i * step))] for i in range(5)})
    doc = generate(docs, cutoffs, per_family=a.per_family)
    doc["corpus"] = Path(a.corpus).stem
    doc["corpus_sha256"] = hashlib.sha256(Path(a.corpus).read_bytes()).hexdigest()
    doc["documents"] = len(docs)
    doc["revisions"] = sum(len(v) for v in docs.values())
    doc["frozen_sha256"] = frozen_sha(doc)
    problems = check(doc)
    doc["problems"] = problems
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    print(json.dumps(dict(corpus=doc["corpus"], instances=len(doc["instances"]),
                          queries=len(doc["queries"]), cutoffs=cutoffs,
                          families=doc["family_counts"], problems=problems,
                          sha=doc["frozen_sha256"])))
    if problems:
        raise SystemExit("invalid workload")


if __name__ == "__main__":
    main()
