"""R219 adversarial corpora: the edits that break naive temporal position encodings.

Each document isolates one hazard:

insert_before_every  a token inserted before every occurrence of `a` (every position shifts)
delete_every         occurrences removed from the front (suffix shifts)
replace              same term frequency, different positions (the TF trap)
reversion            a revision identical to an earlier one (dedup must collapse it)
empty                revisions with no tokens at all
punctuation          tokens that the tokenizer joins or splits
overlap              `a a a a a`, where phrases overlap at every offset
collision            two documents with the same term stream but different edits
long                40 revisions with random small edits and occasional restores
"""
import random
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))
sys.path.insert(0, str(HERE.parent / "round-212"))

import archive as A  # noqa: E402
c = A.c


def cases():
    out = {}
    out["insert_before_every"] = [
        "a b a b a",
        "x a b a b a",
        "x y a b a b a",
        "x y z a b a b a",
        "x y z w a b a b a",
    ]
    out["delete_every"] = [
        "q1 q2 a b a b a c",
        "a b a b a c",
        "b a b a c",
        "b a c",
        "c",
    ]
    out["replace"] = [
        "a a b c",
        "a b a c",
        "b a a c",
        "a b c a",
        "a b c a",
    ]
    out["reversion"] = [
        "alpha beta gamma",
        "alpha beta gamma delta",
        "alpha beta gamma",
        "alpha gamma",
        "alpha beta gamma",
    ]
    out["empty"] = ["", "", "solo", "", "solo solo", ""]
    out["punctuation"] = [
        "foo_bar foo-bar foo.bar",
        "foo_bar x foo-bar foo.bar",
        "x foo_bar foo-bar foo.bar y",
        "foo_bar foo-bar foo.bar",
    ]
    out["overlap"] = ["a a a a a", "a a a a", "a a a a a a", "a a", "a a a a a"]
    out["collision"] = ["same stream here", "same stream here", "same stream here"]
    rng = random.Random(219)
    long_doc, base = [], " ".join("t%d" % (i % 17) for i in range(120))
    long_doc.append(base)
    for step in range(1, 40):
        toks = long_doc[-1].split()
        if step % 7 == 0:
            toks = base.split()                      # restore (reversion)
        else:
            at = rng.randrange(0, len(toks) + 1)
            if step % 3 == 0 and toks:
                del toks[at:at + rng.randrange(1, 4)]
            elif step % 3 == 1:
                toks[at:at] = ["n%d" % step] * rng.randrange(1, 3)
            else:
                del toks[at:at + 2]
                toks[at:at] = ["n%d" % step]
        long_doc.append(" ".join(toks))
    out["long"] = long_doc
    return out


def write_corpus(path, docs=None):
    docs = docs or cases()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(str(path))
    con.execute("CREATE TABLE rev(doc INTEGER, seq INTEGER, sha TEXT, raw BLOB,"
                " PRIMARY KEY(doc,seq))")
    rows = []
    for doc, revisions in enumerate(docs.values()):
        for seq, text in enumerate(revisions):
            raw = text.encode()
            rows.append((doc, seq, c.sha(raw), raw))
    con.executemany("INSERT INTO rev VALUES (?,?,?,?)", rows)
    con.commit()
    con.close()
    return docs


def adversarial_pairs():
    """(parent, child) token id streams for the property test."""
    pairs = []
    alphabet = "abcde"
    rng = random.Random(4219)
    for _ in range(200):
        n = rng.randrange(0, 40)
        parent = [rng.choice(alphabet) for _ in range(n)]
        child = list(parent)
        for _ in range(rng.randrange(1, 4)):
            if not child:
                child = [rng.choice(alphabet)]
                continue
            at = rng.randrange(0, len(child) + 1)
            kind = rng.choice(["ins", "del", "rep", "dup"])
            if kind == "ins":
                child[at:at] = [rng.choice(alphabet) for _ in range(rng.randrange(1, 5))]
            elif kind == "del":
                del child[at:at + rng.randrange(1, 4)]
            elif kind == "rep":
                del child[at:at + rng.randrange(0, 3)]
                child[at:at] = [rng.choice(alphabet) for _ in range(rng.randrange(0, 4))]
            else:
                child[at:at] = child[:rng.randrange(0, 3)]
        pairs.append((parent, child))
    pairs.append(([], []))
    pairs.append((list("aaaa"), []))
    pairs.append(([], list("aaaa")))
    pairs.append((list("aaaa"), list("aaaa")))
    pairs.append((list("abcabc"), list("abcabcabc")))
    return pairs


if __name__ == "__main__":
    import json
    p = Path("/tmp/r219-synth.sqlite")
    docs = write_corpus(p)
    print(json.dumps({"docs": len(docs), "revisions": sum(map(len, docs.values())),
                      "bytes": p.stat().st_size}))
