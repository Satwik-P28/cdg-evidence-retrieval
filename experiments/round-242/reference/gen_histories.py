#!/usr/bin/env python3
"""R242 Phase 7: deterministic randomized revision histories.

100 histories, seed 242, varying revision counts, document lengths, redundancy,
edits, reverts, Unicode and incompressible ASCII. The fixture is generated before any
reference comparison and is committed as data (base64) so a reviewer can rerun the
reference without this generator.
"""
import argparse
import base64
import json
import random
import string
from pathlib import Path

WORDS = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima "
         "mike november oscar papa quebec romeo sierra tango uniform victor whiskey "
         "xray yankee zulu system archive revision evidence source query ledger").split()
UNICODE = ["café", "naïve", "Zürich", "résumé", "Ångström", "日本語", "ελληνικά"]


def make_text(rng, words):
    return " ".join(rng.choice(WORDS) for _ in range(max(1, words)))


def edit(rng, prev, kind):
    toks = prev.split(" ")
    if kind == "append":
        return prev + " " + make_text(rng, rng.randint(2, 12))
    if kind == "replace" and toks:
        i = rng.randrange(len(toks))
        toks[i] = rng.choice(WORDS)
        return " ".join(toks)
    if kind == "delete" and len(toks) > 4:
        i = rng.randrange(len(toks))
        return " ".join(toks[:i] + toks[i + 1:])
    if kind == "insert" and toks:
        i = rng.randrange(len(toks))
        return " ".join(toks[:i] + [make_text(rng, 3)] + toks[i:])
    if kind == "unicode":
        return prev + " " + " ".join(rng.sample(UNICODE, 2))
    if kind == "entropy":
        return prev + " " + "".join(rng.choice(string.ascii_letters + string.digits)
                                    for _ in range(rng.randint(200, 1200)))
    if kind == "revert" and toks:
        return prev
    return prev + " tail"


def make_history(h):
    rng = random.Random(242000 + h)
    n_docs = 1 + (h % 4)
    base_words = [3, 8, 25, 90, 260, 700][h % 6]
    docs = []
    for d in range(n_docs):
        path = "doc-%02d-%02d.txt" % (h, d)
        size = max(1, int(base_words * rng.uniform(0.5, 1.6)))
        revisions = [make_text(rng, size)]
        n_rev = 2 + rng.randrange(5)
        for r in range(1, n_rev):
            kind = rng.choice(["append", "replace", "delete", "insert", "unicode",
                               "entropy", "revert"])
            if kind == "revert" and len(revisions) >= 2:
                revisions.append(revisions[rng.randrange(len(revisions))])
            else:
                revisions.append(edit(rng, revisions[-1], kind))
        if h % 7 == 0 and d == 0:
            revisions[rng.randrange(len(revisions))] = ""      # empty source
        docs.append(dict(path=path, revisions=[r.encode("utf-8") for r in revisions]))
    # interleaved ingestion, per-document ordinals stay sequential
    cursors = {d["path"]: 0 for d in docs}
    order = []
    while any(cursors[d["path"]] < len(d["revisions"]) for d in docs):
        for d in docs:
            if cursors[d["path"]] < len(d["revisions"]):
                order.append(dict(path=d["path"], ord=cursors[d["path"]]))
                cursors[d["path"]] += 1
    n = len(order)
    cutoffs = sorted({max(1, n // 3), max(1, 2 * n // 3), n})
    vocab = set()
    for d in docs:
        for raw in d["revisions"]:
            for t in raw.decode("utf-8").split():
                t = t.strip(string.punctuation).lower()
                if t.isascii() and t.isalpha() and 2 < len(t) < 20:
                    vocab.add(t)
    vocab = sorted(vocab)
    queries = []
    if len(vocab) >= 2:
        for q in range(min(4, max(1, len(vocab) // 3))):
            a = vocab[(q * 7 + h) % len(vocab)]
            b = vocab[(q * 11 + 3 * h) % len(vocab)]
            if q % 2 and a != b:
                queries.append(dict(phrases=["%s %s" % (a, b)], op="AND"))
            else:
                queries.append(dict(phrases=[a], op="AND"))
        if len(vocab) >= 4:
            a, b = vocab[h % len(vocab)], vocab[(h + 5) % len(vocab)]
            if a != b:
                queries.append(dict(phrases=[a, b], op="OR"))
    fixtures = []
    for d in docs:
        for i, raw in enumerate(d["revisions"]):
            fixtures.append(dict(path=d["path"], ord=i,
                                 bytes_b64=base64.b64encode(raw).decode()))
    return dict(id="H%03d" % h, seed=242000 + h, documents=[d["path"] for d in docs],
                revisions=fixtures, ingestion=order, cutoffs=cutoffs, queries=queries)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--count", type=int, default=100)
    a = ap.parse_args()
    histories = [make_history(h) for h in range(a.count)]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(dict(round=242, generator="gen_histories.py seed 242",
                                     count=len(histories), histories=histories),
                                sort_keys=True) + "\n")
    total = sum(len(base64.b64decode(r["bytes_b64"])) for h in histories for r in h["revisions"])
    print("HISTORIES %d revisions %d bytes %d" %
          (len(histories), sum(len(h["revisions"]) for h in histories), total))


if __name__ == "__main__":
    main()
