#!/usr/bin/env python3
"""R240 Phase 2b: CDG storage on exactly the WikECD development/evaluation partitions.

The WikECD cells in `wikecd-*.json` are measured per partition (odd articles = dev,
even articles = eval). Comparing a partition total against a whole-corpus CDG total
would overstate CDG by roughly a factor of two, so this script archives each partition
on its own and reports the matched numbers. Archiving a partition on its own is a
different archive from archiving the corpus: an anchor that exists in the corpus may
not exist in the half, which is exactly why the halves are measured separately.
"""
import argparse, hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for d in ("round-131", "round-132", "round-206", "round-120", "round-119", "round-116"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402

RAW = ROOT / "research" / "round-240" / "raw"


def load_events(corpus, depth=None):
    if corpus in ("cpython", "bips"):
        return ba.collect(ROOT / "corpora" / corpus, corpus)
    if corpus == "wikipedia":
        events = []
        for path in sorted((ROOT / "corpora" / "wikipedia").glob("*.jsonl")):
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
            rows = rows[-depth:] if depth else rows
            if len(rows) < 3:
                continue
            title = rows[0]["title"]
            for i, row in enumerate(rows):
                events.append((title, i, row["content"].encode("utf-8")))
        return events, None
    import corpus as r206
    return r206.collect(corpus, ROOT / "corpora" / "flask")


def scan(events, db_path, ext, policy, corpus):
    db = ba.integrated_setup(db_path, ext, dict(
        kind=corpus, repo="partition-only", pin="0" * 40, baseline="0" * 40,
        license="see the parent corpus entry", salt="CDG-R240-partition",
        scope="one disjoint partition of the corpus, archived on its own"))
    for g, (name, i, raw) in enumerate(events, 1):
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        ba.append_policy(db, name, raw, ("%040x" % g, i, blob), policy)
    stats = ba.compact(db, db_path)
    db.close()
    decoded = activated = 0
    db = ba.connect(db_path, ext)
    db.execute("BEGIN")
    for name, i, want in events:
        raw, ab, dd, _depth = ba.recover(db, name, i)
        if raw != want:
            raise AssertionError("source mismatch")
        decoded += dd
        activated += ab
    db.rollback()
    db.close()
    raw_bytes = sum(len(r) for _n, _i, r in events)
    return dict(revisions=len(events), raw_bytes=raw_bytes, **stats,
                decoded_bytes=decoded, activated_bytes=activated,
                decode_amplification=decoded / raw_bytes)


def hypothetical(names, events, level=6):
    """Our own composition, NOT upstream WikECD: adjacent diffs behind a literal anchor.

    WikECD 0.1.1 never selects a delta on these corpora because its value model
    (`memory_saved_values = 2*|delta| - size_prev`) is negative for every candidate.
    To show what a *repaired* value model could reach, this arm stores the first
    revision of each article as text and every later revision as a compressed unified
    diff against its predecessor, which is the same candidate geometry WikECD's
    adjacent partitioner produces. It is disclosed as an experimental composition and
    must not be read as an upstream WikECD result.
    """
    import difflib, zstandard
    c = zstandard.ZstdCompressor(level=level)
    total = 0
    max_ratio = 0.0
    per_doc = {}
    for name in sorted(names):
        ordered = [raw for a, _i, raw in events if a == name]
        if not ordered:
            continue
        doc = len(c.compress(ordered[0]))
        chain = [len(ordered[0])]
        for i in range(1, len(ordered)):
            diff = "".join(difflib.unified_diff(
                ordered[i - 1].decode("utf-8", "surrogateescape").splitlines(keepends=True),
                ordered[i].decode("utf-8", "surrogateescape").splitlines(keepends=True), n=0))
            blob = diff.encode("utf-8", "surrogateescape")
            doc += len(c.compress(blob))
            chain.append(len(ordered[0]) + sum(len(ordered[j]) for j in range(1, i + 1)))
        per_doc[name] = doc
        total += doc
        if ordered[-1]:
            max_ratio = max(max_ratio, chain[-1] / max(1, len(ordered[-1])))
    return dict(bytes=total, max_decode_ratio=max_ratio,
                scope="anchor text plus compressed adjacent unified diffs, per article",
                disclosure="experimental composition written in R240; not upstream WikECD")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--corpora", default="wikipedia,cpython,bips")
    ap.add_argument("--extension", type=Path, default=ROOT / "artifact" / "build" / "cdgfts.so")
    args = ap.parse_args()
    out = {}
    for corpus in args.corpora.split(","):
        source = RAW / ("wikecd-%s.json" % corpus)
        data = json.loads(source.read_text())
        events, _manifest = load_events(corpus, data.get("depth"))
        articles = data["articles"]
        dev = set(data["dev_eval_split"]["dev"])
        ev = set(data["dev_eval_split"]["eval"])
        assert len(dev) + len(ev) == len(articles), (len(dev), len(ev), len(articles))
        block = dict(corpus=corpus, source=source.name, articles=len(articles),
                     partitions={})
        for part, names in (("dev", dev), ("eval", ev)):
            subset = [e for e in events if e[0] in names]
            with __import__("tempfile").TemporaryDirectory() as tmp:
                d = Path(tmp)
                arms = {p: scan(subset, d / (p + ".sqlite"), args.extension, p, corpus)
                        for p in ("snapshot", "bounded_anchor")}
            block["partitions"][part] = dict(articles=len(names), arms=arms,
                                             hypothetical_adjacent_diff=hypothetical(names, subset))
            print("CDG %s %s revisions=%d bounded=%d snapshot=%d" %
                  (corpus, part, len(subset), arms["bounded_anchor"]["payload_bytes"],
                   arms["snapshot"]["payload_bytes"]), flush=True)
        cells = {c["config"]["id"]: c for c in data["cells"] if c["status"] == "ok"}
        tuned = cells[data["tuned"]["config_id"]]
        block["wikecd"] = {
            part: dict(serialized_bytes=tuned["partitions"][part]["serialized_bytes"],
                       raw_bytes=tuned["partitions"][part]["raw_bytes"],
                       max_decode_ratio=tuned["partitions"][part]["max_decode_ratio"],
                       config=data["tuned"]["config_id"])
            for part in ("dev", "eval")}
        for part in ("dev", "eval"):
            w = block["wikecd"][part]
            c = block["partitions"][part]["arms"]["bounded_anchor"]
            w["cdg_payload_bytes"] = c["payload_bytes"]
            w["ratio_wikecd_over_cdg"] = w["serialized_bytes"] / c["payload_bytes"]
            w["raw_bytes_match"] = w["raw_bytes"] == c["raw_bytes"]
        out[corpus] = block
    args.out.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
