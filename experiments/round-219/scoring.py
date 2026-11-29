"""R219A: the archive's BM25 contract, split into stage-timed pieces.

`archive.rank_from_tfs` computes statistics, scoring and ranking in one function.  This
module reproduces the same arithmetic (`k1=1.2`, `b=0.75`, idf = ln(1+(N-df+.5)/(df+.5)),
ties on (doc, seq) ascending, top-k = 10, score reported as `float.hex`) while exposing
the three stages separately.  `parity_check` proves the split is equivalent to the
original on real active sets; the benchmark refuses to report an arm whose split scorer
disagrees with `archive.rank_from_tfs`.
"""
import math

import archive as A


def population(active):
    """N, avgdl and the per-revision length map for one active snapshot."""
    n = len(active)
    if not n:
        return 0, 0.0, {}
    avgdl = sum(r[2] for r in active) / n
    return n, avgdl, {(d, s): nt for d, s, nt in active}


def weights(n, counts):
    """BM25 idf for each phrase, from its active document frequency."""
    return [A.idf(n, c) for c in counts]


def keys_for(op, tfs):
    if not tfs:
        return set()
    if op == "AND" or len(tfs) == 1:
        keys = set(tfs[0])
        for t in tfs[1:]:
            keys &= set(t)
        return keys
    if op == "OR":
        keys = set()
        for t in tfs:
            keys |= set(t)
        return keys
    raise ValueError(op)


def score(keys, tfs, weights_, dl, avgdl):
    hits = []
    for key in keys:
        total = 0.0
        for tf, w in zip(tfs, weights_):
            v = tf.get(key, 0)
            if v:
                total += A.bm25(v, dl[key], avgdl, w)
        hits.append((key[0], key[1], total))
    return hits


def topk(hits, k=A.TOPK):
    hits.sort(key=lambda h: (-h[2], h[0], h[1]))
    return [(d, s, float(sc).hex()) for d, s, sc in hits[:k]]


def parity_check(active, query, tfs, k=A.TOPK):
    """The split scorer must reproduce `archive.rank_from_tfs` exactly."""
    n, avgdl, dl = population(active)
    if not n:
        return A.rank_from_tfs(active, query, tfs, k) == []
    w = weights(n, [len(t) for t in tfs])
    got = topk(score(keys_for(query["op"], tfs), tfs, w, dl, avgdl), k)
    want = A.rank_from_tfs(active, query, tfs, k)
    return got == want


def math_note():
    return dict(k1=A.K1, b=A.B, topk=A.TOPK,
                idf="ln(1+(N-df+0.5)/(df+0.5))", ties="(doc, seq) ascending",
                score="float.hex")
