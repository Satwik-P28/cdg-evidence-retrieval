"""Independent brute-force historical snapshot oracle.

Deliberately re-implemented: its own tokenizer, its own active-set construction, its own
BM25 loop.  It shares no code with the archive, so agreement is evidence about the
archive rather than about a shared helper.

Input: the target corpus and the frozen query file.  Output: one hit list per instance,
with scores as hex floats so equality is bitwise and not rounded.
"""
import argparse
import json
import math
import re
import sqlite3
from pathlib import Path

TOKEN = re.compile(rb"[A-Za-z0-9_]+")
K1 = 1.2
B = 0.75


def tokens(raw):
    return [m.group().lower() for m in TOKEN.finditer(raw)]


def occurrences(seq, phrase):
    n = len(phrase)
    if n == 0 or len(seq) < n:
        return 0
    if n == 1:
        return seq.count(phrase[0])
    c = 0
    for i in range(len(seq) - n + 1):
        if seq[i] == phrase[0] and seq[i:i + n] == list(phrase):
            c += 1
    return c


def load(path):
    db = sqlite3.connect(str(path))
    rows = {}
    for doc, seq, raw in db.execute("SELECT doc,seq,raw FROM rev"):
        rows.setdefault(doc, {})[seq] = bytes(raw)
    db.close()
    return rows


def snapshot(rows, cutoff):
    active = []
    for doc in sorted(rows):
        seq = min(cutoff, max(rows[doc]))
        tok = tokens(rows[doc][seq])
        active.append((doc, seq, tok))
    return active


def rank(active, query, k=10):
    if not active:
        return []
    n = len(active)
    avg = sum(len(t) for _d, _s, t in active) / n
    phrases = [tuple(p.encode().split()) for p in query["phrases"]]
    tfs, dfs = [], []
    for ph in phrases:
        m = {}
        for doc, seq, tok in active:
            c = occurrences(tok, ph)
            if c:
                m[(doc, seq)] = c
        tfs.append(m)
        dfs.append(len(m))
    weights = [math.log(1.0 + (n - d + 0.5) / (d + 0.5)) for d in dfs]

    def score(key, dl):
        total = 0.0
        for m, w in zip(tfs, weights):
            tf = m.get(key, 0)
            if tf:
                total += w * tf * (K1 + 1.0) / (tf + K1 * (1.0 - B + B * dl / avg))
        return total

    dls = {(d, s): len(t) for d, s, t in active}
    if len(phrases) == 1 or query["op"] == "AND":
        keys = set(tfs[0])
        for m in tfs[1:]:
            keys &= set(m)
    elif query["op"] == "OR":
        keys = set()
        for m in tfs:
            keys |= set(m)
    else:
        raise ValueError(query["op"])
    hits = [(d, s, score((d, s), dls[(d, s)])) for d, s in keys]
    hits.sort(key=lambda h: (-h[2], h[0], h[1]))
    return [[d, s, float(v).hex()] for d, s, v in hits[:k]]


def run(corpus, queries_path):
    rows = load(corpus)
    frozen = json.loads(Path(queries_path).read_text())
    out = []
    cache = {}
    for inst in frozen["instances"]:
        cut = inst["cutoff"]
        if cut not in cache:
            cache[cut] = snapshot(rows, cut)
        out.append(dict(instance=inst["instance"], qid=inst["qid"], cutoff=cut,
                        repeat=inst["repeat"], family=inst["query"]["family"],
                        hits=rank(cache[cut], inst["query"])))
    return dict(corpus=frozen["corpus"], frozen_sha256=frozen["frozen_sha256"],
                instances=out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--queries", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    result = run(a.corpus, a.queries)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(dict(instances=len(result["instances"]),
                          hits=sum(len(i["hits"]) for i in result["instances"]))))


if __name__ == "__main__":
    main()
