"""R217: is the R216 evaluation corpus actually disjoint from the R213 development data?

Deterministic selection (sorted entry ids, first N) does not establish disjointness: the
same document can appear under a different id, and overlapping source bytes make a
generalization claim meaningless.  This check compares:

* revision content hashes (sha256 of each revision's bytes),
* document content hashes (sha256 over the document's revision bytes in order),
* the document id sets themselves, reported separately because ids are only local labels.

Jaccard overlap is reported for the two hash sets, plus the absolute counts.
"""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round-213"))

from archive import load_corpus  # noqa: E402


def fingerprints(corpus):
    docs = load_corpus(corpus)
    rev_hashes = set()
    doc_hashes = {}
    for doc, rows in docs.items():
        h = hashlib.sha256()
        for sha, raw in rows:
            rev_hashes.add(hashlib.sha256(raw).hexdigest())
            h.update(raw)
            h.update(b"\x00")
        doc_hashes[doc] = h.hexdigest()
    return dict(documents=len(docs), revisions=sum(len(v) for v in docs.values()),
                revision_hashes=rev_hashes, doc_hashes=doc_hashes)


def compare(dev, ev):
    a, b = fingerprints(dev), fingerprints(ev)
    shared_rev = a["revision_hashes"] & b["revision_hashes"]
    shared_doc = set(a["doc_hashes"].values()) & set(b["doc_hashes"].values())
    union_rev = a["revision_hashes"] | b["revision_hashes"]
    union_doc = set(a["doc_hashes"].values()) | set(b["doc_hashes"].values())
    return dict(
        dev=dict(path=str(dev), documents=a["documents"], revisions=a["revisions"]),
        ev=dict(path=str(ev), documents=b["documents"], revisions=b["revisions"]),
        shared_revision_sha256=len(shared_rev),
        shared_documents=len(shared_doc),
        revision_jaccard=len(shared_rev) / len(union_rev) if union_rev else 0.0,
        document_jaccard=len(shared_doc) / len(union_doc) if union_doc else 0.0,
        dev_doc_ids=sorted(a["doc_hashes"]), ev_doc_ids=sorted(b["doc_hashes"]),
        doc_id_intersection=len(set(a["doc_hashes"]) & set(b["doc_hashes"])),
        disjoint=not shared_rev and not shared_doc,
        note="document ids are local labels; disjointness is decided on content hashes")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", required=True)
    ap.add_argument("--ev", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    report = compare(a.dev, a.ev)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: report[k] for k in (
        "shared_revision_sha256", "shared_documents", "document_jaccard",
        "doc_id_intersection", "disjoint")}))


if __name__ == "__main__":
    main()
