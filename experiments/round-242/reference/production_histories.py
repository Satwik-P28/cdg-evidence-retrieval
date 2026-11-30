#!/usr/bin/env python3
"""R242 Phase 7: production side of the randomized-history reference comparison.

Builds one production archive per history with the frozen writer, issues the
history's receipts at every cutoff, dumps the complete rank ledger (including the
stored prefix commitment) and encodes the same history with the frozen bounded-anchor
source policy so the Node reference can decode literal and differential frames itself.

This side is allowed to import production code. The reference is not.
"""
import argparse
import base64
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for d in ("round-131", "round-132", "round-120", "round-119", "round-117", "round-116",
          "round-115", "round-206"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402
import anchor_bench as ab  # noqa: E402


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def build(h, folder, ext):
    docs = {}
    for row in h["revisions"]:
        docs.setdefault(row["path"], {})[row["ord"]] = base64.b64decode(row["bytes_b64"])
    order = h["ingestion"]
    origins = []
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        origins.append(dict(g=g, path=step["path"], ordinal=step["ord"],
                            commit=("%040x" % g), committer_unix=g,
                            blob_sha1=git_blob(raw),
                            source_sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw)))
    manifest = dict(kind="history", repo="synthetic", pin="0" * 40, baseline="0" * 40,
                    license="in-repo fixture", salt="CDG-R242-histories",
                    window=len(order), requested_paths=len(docs),
                    selected_paths=sorted(docs), excluded_deleted=[],
                    retained_paths=sorted(docs), changed_paths=len(docs),
                    cutoffs=h["cutoffs"], first_parent_path_touch_snapshots=[],
                    committer_timestamp_regressions=0, origins=origins)
    path = folder / (h["id"] + ".sqlite")
    db = ba.integrated_setup(path, ext, manifest)
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        origin = (manifest["origins"][g - 1]["commit"], g, git_blob(raw))
        got = ba.append_policy(db, step["path"], raw, origin, "snapshot")
        if got != (g, step["ord"]):
            raise AssertionError("generation/ordinal mismatch")
    if ba.audit(db) != len(order):
        raise AssertionError("audit failed")
    rows = db.execute("""SELECT l.g,l.dl,l.total,l.prefix_sha,v.article,v.ord,v.digest
                         FROM rank_ledger l
                         JOIN revisions r ON r.generation=l.g
                         JOIN versions v ON v.article=r.article AND v.ord=r.ord
                         ORDER BY l.g""").fetchall()
    ledger = [dict(g=g, dl=dl, total=total, prefix_sha256=prefix.hex(),
                   article=article, ordinal=ordinal,
                   source_sha256=digest.hex()) for g, dl, total, prefix, article, ordinal, digest in rows]
    receipts, rejected = [], []
    db.execute("BEGIN")
    for c in h["cutoffs"]:
        for q in h["queries"]:
            try:
                body, digest = ba.issue(db, tuple(q["phrases"]), q["op"], c)
            except Exception as exc:  # recorded, never hidden
                rejected.append(dict(query=q, cutoff=c,
                                     error="%s: %s" % (type(exc).__name__, exc)))
                continue
            receipts.append(dict(query=q, cutoff=c, body=body, digest=digest))
    db.rollback()
    db.close()
    # frozen bounded-anchor encoding of the same history, for an independent decoder
    hist = {}
    frames = []
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        h_rows = hist.setdefault(step["path"], [])
        full = ab.C.compress(raw)
        parent, depth, payload = ab.choose(raw, len(h_rows), h_rows, "bounded_anchor")
        h_rows.append((raw, len(payload), depth))
        parent_g = None
        if parent is not None:
            parent_g = next(i for i, s in enumerate(order, 1)
                            if s["path"] == step["path"] and s["ord"] == parent)
        frames.append(dict(g=g, n=len(raw), depth=depth, parent_g=parent_g,
                           frame_b64=base64.b64encode(payload).decode(),
                           source_sha256=hashlib.sha256(raw).hexdigest()))
    sources = [dict(g=g, path=s["path"], ord=s["ord"],
                    sha256=hashlib.sha256(docs[s["path"]][s["ord"]]).hexdigest(),
                    bytes_b64=base64.b64encode(docs[s["path"]][s["ord"]]).decode())
               for g, s in enumerate(order, 1)]
    return dict(ledger=ledger, receipts=receipts, rejected=rejected, frames=frames,
                sources=sources, archive_bytes=path.stat().st_size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--histories", type=Path, required=True)
    ap.add_argument("--extension", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    data = json.loads(a.histories.read_text())
    histories = data["histories"][:a.limit] if a.limit else data["histories"]
    ext = a.extension.resolve()
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for h in histories:
            r = build(h, Path(tmp), ext)
            r["id"] = h["id"]
            out.append(r)
            print("HISTORY %s revisions=%d receipts=%d frames=%d" %
                  (h["id"], len(r["ledger"]), len(r["receipts"]), len(r["frames"])), flush=True)
    payload = dict(round=242, phase=7, role="production", histories=out,
                   fixture_sha256=hashlib.sha256(a.histories.read_bytes()).hexdigest(),
                   limits=["snapshot policy only: this comparison covers literal frames and receipts, not the bounded-anchor writer",
                           "the frame fixture is encoded with the frozen bounded_anchor policy, not the snapshot writer"])
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(payload, sort_keys=True) + "\n")
    print("PRODUCTION histories=%d receipts=%d" %
          (len(out), sum(len(h["receipts"]) for h in out)))


if __name__ == "__main__":
    main()
