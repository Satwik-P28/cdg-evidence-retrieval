#!/usr/bin/env python3
"""R242 Phase 9: storage generalization on a held-out encyclopedic family.

Reads the frozen holdout manifest, then for each article measures:

  literal   one zstd level-6 frame per distinct revision text, plus a 44 B frame
            directory entry and a 56 B revision entry (the same catalog charge the
            R242 CDC arms use), with every revision reconstructed and digest-checked;
  gear-512  the R242 CDC arm: gear content-defined chunks, 512 B target, one frame per
            revision, every revision reconstructed from the serialized image;
  cdg       the frozen source-only bounded-anchor encoding (accounting arm).

This is a storage-accounting generalization, not a retrieval experiment: no index,
ranking or receipt claim is re-measured here. The R240 held-out repositories cover the
retrieval side; this round adds a prose family that no earlier round ingested.
"""
import argparse
import hashlib
import json
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
for d in ("round-115", "round-116", "round-117", "round-119", "round-120", "round-131",
          "round-132", "round-137", "round-147", "round-151", "round-206"):
    sys.path.insert(0, str(ROOT / "experiments" / d))

import zstandard  # noqa: E402
import cdc_baseline as cdc  # noqa: E402


def load_article(path, title):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda r: (r["timestamp"], r["revid"]))
    seen, events = set(), []
    for row in rows:
        if row["revid"] in seen:
            continue
        seen.add(row["revid"])
        raw = row["content"].encode("utf-8")
        if hashlib.sha1(raw).hexdigest() != row.get("api_sha1"):
            raise SystemExit("sha1 mismatch %s@%s" % (title, row["revid"]))
        events.append((title, len(events), raw))
    return events


def literal_arm(events, level=6):
    comp = zstandard.ZstdCompressor(level=level)
    payload = frames = exact = 0
    seen = set()
    for _a, _i, raw in events:
        frame = comp.compress(raw)
        key = hashlib.sha256(frame).digest()
        if key not in seen:
            seen.add(key)
            payload += len(frame)
            frames += 1
        if zstandard.ZstdDecompressor().decompress(frame) != raw:
            raise AssertionError("literal reconstruction")
        exact += 1
    catalog = frames * 44 + len(events) * 56
    return dict(arm="literal", revisions=len(events), unique_frames=frames,
                payload_bytes=payload, catalog_bytes=catalog, retained_bytes=payload + catalog,
                raw_bytes=sum(len(r) for _a, _i, r in events), exact=exact)


def gear_arm(events, target=512, level=6):
    image, stats, _layout = cdc.build_store(events, "gear", target, "individual", level)
    with tempfile.NamedTemporaryFile(dir="/tmp", delete=False) as fh:
        fh.write(image)
        path = fh.name
    exact = 0
    try:
        image = Path(path).read_bytes()
        for idx, (_a, _i, raw) in enumerate(events):
            got, _c = cdc.reconstruct_v3(image, idx, None)
            if got != raw:
                raise AssertionError("gear reconstruction %d" % idx)
            exact += 1
    finally:
        Path(path).unlink(missing_ok=True)
    out = dict(stats)
    out["arm"] = "gear-512"
    out["reconstructed"] = exact
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", type=Path,
                    default=ROOT / "corpora" / "wiki242")
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    manifest = json.loads((a.corpus / "manifest.json").read_text())
    rows = []
    for entry in manifest["articles"]:
        events = load_article(a.corpus / entry["file"], entry["title"])
        digest = hashlib.sha256((a.corpus / entry["file"]).read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise SystemExit("file digest drift " + entry["title"])
        lit = literal_arm(events)
        gear = gear_arm(events)
        cdg = cdc.cdg_source_arm(events)
        row = dict(title=entry["title"], file=entry["file"], file_sha256=digest,
                   revisions=len(events), raw_bytes=lit["raw_bytes"],
                   literal=lit, gear_512=gear, cdg=cdg)
        rows.append(row)
        print("ARTICLE %-30s rev=%3d raw=%8d lit=%7d gear=%7d cdg=%7d" %
              (entry["title"], len(events), lit["raw_bytes"], lit["retained_bytes"],
               gear["retained_bytes"], cdg["retained_bytes"]), flush=True)
    raw = sum(r["raw_bytes"] for r in rows)
    total = {name: sum(r[name]["retained_bytes"] for r in rows) for name in ("literal", "gear_512", "cdg")}
    ratios = {name + "_bp": 10000.0 * total[name] / raw for name in total}
    payload = dict(round=242, phase=9, family="en-wikipedia-holdout-2026-11",
                   manifest_sha256=hashlib.sha256((a.corpus / "manifest.json").read_bytes()).hexdigest(),
                   fetched_utc=manifest.get("fetched_utc"), articles=rows,
                   totals=dict(raw_bytes=raw, retained=total, ratios_bp=ratios),
                   exact_reconstruction=dict(
                       literal=sum(r["literal"]["exact"] for r in rows),
                       gear_512=sum(r["gear_512"]["reconstructed"] for r in rows),
                       cdg="accounting arm: decode is not re-run on this family"),
                   verdict=dict(
                       cdg_smaller_than_literal=total["cdg"] < total["literal"],
                       cdg_smaller_than_gear=total["cdg"] < total["gear_512"],
                       gear_smaller_than_literal=total["gear_512"] < total["literal"]),
                   limits=[
                       "storage accounting only on this family; retrieval ranking, receipts and the positional index are not re-measured",
                       "the CDG arm is the frozen source-only bounded-anchor accounting path; its decode is verified on the R242 fixture, not here",
                       "Wikipedia prose is CC BY-SA 4.0 and is not committed; only digests and sizes are recorded",
                       "the article set is new relative to R240, but it is still English Wikipedia, so the family is not independent of the encyclopedic genre"],
                   provenance=dict(tool="experiments/round-242/wiki_holdout.py",
                                   fetch="experiments/round-242/fetch_wiki_holdout.py",
                                   fetched_titles=manifest["articles_requested"]))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    print("TOTALS", json.dumps(ratios, sort_keys=True))


if __name__ == "__main__":
    main()
