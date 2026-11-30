#!/usr/bin/env python3
"""R242 Phase 9b: measure corpus properties and relate them to arm outcomes.

The purpose is explanatory, not selective: these properties are computed after the
storage arms were frozen, no parameter is changed as a result, and any association
with an arm outcome is labelled exploratory with the sample size in front of it.
"""
import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
for d in ("round-115", "round-116", "round-117", "round-119", "round-120", "round-131",
          "round-132", "round-137", "round-147", "round-151", "round-206"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import cdc_baseline as cdc  # noqa: E402


def article_events(corpus):
    sys.path.insert(0, str(HERE))
    from wiki_holdout import load_article
    manifest = json.loads((corpus / "manifest.json").read_text())
    out = {}
    for entry in manifest["articles"]:
        out[entry["title"]] = load_article(corpus / entry["file"], entry["title"])
    return out


def properties(events):
    by_doc = {}
    for article, _i, raw in events:
        by_doc.setdefault(article, []).append(raw)
    revs = len(events)
    sizes = [len(r) for _a, _i, r in events]
    changed, unchanged, small, reverts = [], 0, 0, 0
    hashes = [hashlib.sha256(r).digest() for _a, _i, r in events]
    for doc, raws in by_doc.items():
        seen = set()
        prev = None
        for raw in raws:
            h = hashlib.sha256(raw).digest()
            if h in seen:
                reverts += 1
            seen.add(h)
            if prev is not None:
                if raw == prev:
                    unchanged += 1
                d = abs(len(raw) - len(prev))
                changed.append(d)
                if 100 * d < len(prev):
                    small += 1
            prev = raw
    return dict(revisions=revs, documents=len(by_doc), raw_bytes=sum(sizes),
                median_revision_bytes=int(statistics.median(sizes)),
                distinct_revisions=len(set(hashes)),
                exact_repeat_fraction=round(1 - len(set(hashes)) / max(1, revs), 4),
                duplicates=revs - len(set(hashes)),
                median_abs_size_change=int(statistics.median(changed)) if changed else 0,
                small_change_fraction=round(small / max(1, len(changed)), 4),
                unchanged_consecutive=unchanged,
                reverts=reverts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "research" / "round-242" / "raw" / "properties.json")
    a = ap.parse_args()
    rows = []
    wiki = article_events(ROOT / "corpora" / "wiki242")
    for title, events in wiki.items():
        p = properties(events)
        p.update(family="en-wikipedia-holdout", corpus=title)
        rows.append(p)
    for corpus in ("cpython", "bips", "flaskdocs"):
        events, _manifest = cdc.load(corpus)
        p = properties(events)
        p.update(family="technical-documentation", corpus=corpus)
        rows.append(p)
    payload = dict(round=242, phase=9, kind="properties", rows=rows,
                   method="sha256 identity, exact size deltas, consecutive duplicates and reverts per document; no content similarity model",
                   limits=["association with arm outcomes is exploratory: 11 corpora, 3 of them the same documentation family",
                           "size change is not edit distance; a rewrite that preserves length appears small",
                           "properties are computed after the storage arms were frozen and do not tune anything"])
    a.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    for r in rows:
        print("%-32s rev=%3d med=%7d repeat=%.3f small=%.3f" % (r["corpus"], r["revisions"], r["median_revision_bytes"], r["exact_repeat_fraction"], r["small_change_fraction"]))


if __name__ == "__main__":
    main()
