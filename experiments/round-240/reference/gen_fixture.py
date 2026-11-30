#!/usr/bin/env python3
"""R240 Phase 5: externally generated fixtures for the independent reference system.

This generator imports nothing from CDG. It writes a self-contained revision stream
(base64 bytes), a global ingestion order, cutoffs and queries, and it deliberately
contains the cases that break naive implementations: empty and one-byte documents,
reverts, byte-identical repeats, duplicate content across different documents,
Unicode normalization variants, a large insertion and deletion, highly repetitive
text, incompressible random bytes rendered as text, and overlapping phrases.
"""
import argparse, base64, hashlib, json, random
from pathlib import Path

SEED = 240


def b(s):
    return base64.b64encode(s.encode("utf-8")).decode()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    rng = random.Random(SEED)
    words = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima "
             "mike november oscar papa quebec romeo sierra tango uniform victor whiskey "
             "xray yankee zulu").split()
    docs = []

    def doc(path, revisions):
        docs.append({"path": path, "revisions": [{"ord": i, "bytes_b64": b(t)}
                                                 for i, t in enumerate(revisions)]})

    doc("empty.txt", ["", "", "alpha"])
    doc("one.txt", ["a", "ab", "abc"])
    doc("revert.txt", ["alpha bravo charlie", "alpha delta charlie", "alpha bravo charlie"])
    doc("repeat.txt", ["alpha bravo", "alpha bravo", "alpha bravo"])
    doc("dup.txt", ["shared content about alpha", "shared content about alpha and bravo"])
    doc("dup2.txt", ["shared content about alpha", "shared content about alpha and bravo"])
    doc("unicode_nfc.txt", ["caf\u00e9 na\u00efve r\u00e9sum\u00e9",
                            "caf\u00e9 na\u00efve r\u00e9sum\u00e9 alpha"])
    doc("unicode_nfd.txt", ["cafe\u0301 nai\u0308ve re\u0301sume\u0301",
                            "cafe\u0301 nai\u0308ve re\u0301sume\u0301 alpha"])
    doc("repetitive.txt", [" ".join(["echo"] * 200), " ".join(["echo"] * 200 + ["alpha"])])
    doc("random.txt", [" ".join(rng.choice(words) for _ in range(120)),
                       " ".join(rng.choice(words) for _ in range(120)),
                       " ".join(rng.choice(words) for _ in range(120))])
    big_insert = " ".join("word%d" % k for k in range(400))
    doc("large.txt", ["alpha bravo", "alpha bravo " + big_insert, "alpha"])
    doc("phrases.txt", ["alpha bravo charlie delta", "alpha bravo echo delta",
                        "alpha charlie echo delta"])

    # Global ingestion order: interleave documents so cutoffs cut across them.
    order, cursors = [], {d["path"]: 0 for d in docs}
    while any(cursors[d["path"]] < len(d["revisions"]) for d in docs):
        for d in docs:
            i = cursors[d["path"]]
            if i < len(d["revisions"]):
                order.append({"path": d["path"], "ord": i})
                cursors[d["path"]] = i + 1
    n = len(order)
    cutoffs = [n // 4, n // 2, n * 3 // 4, n]
    queries = []
    for p in ("alpha", "charlie", "echo", "caf\u00e9", "cafe\u0301", "zulu", "absent"):
        queries.append({"phrases": [p], "op": "AND"})
    queries += [
        {"phrases": ["alpha", "bravo"], "op": "AND"},
        {"phrases": ["alpha", "bravo"], "op": "OR"},
        {"phrases": ["echo", "delta"], "op": "OR"},
        {"phrases": ["shared content", "alpha"], "op": "AND"},
        {"phrases": ["alpha", "alpha"], "op": "AND"},  # rejected: duplicate phrase
        {"phrases": ["alpha"], "op": "XOR"},           # rejected: unsupported operator
    ]
    payload = {
        "generator": "gen_fixture.py",
        "seed": SEED,
        "documents": docs,
        "ingestion": order,
        "cutoffs": cutoffs,
        "queries": queries,
        "note": ("accepted queries are distinct quoted phrases with AND/OR; the two "
                 "rejected entries document the contract boundary and must be refused "
                 "by both systems"),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    digest = hashlib.sha256(args.out.read_bytes()).hexdigest()
    print("FIXTURE revisions=%d documents=%d cutoffs=%s sha256=%s" %
          (n, len(docs), cutoffs, digest))


if __name__ == "__main__":
    main()
