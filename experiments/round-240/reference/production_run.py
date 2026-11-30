#!/usr/bin/env python3
"""R240 Phase 5: run the production archive on an externally generated fixture.

This driver uses the production writer, scorer and receipt issuer unmodified. It is
the side that the independent reference is compared against, so it is allowed to
import production code; the reference implementation is not.
"""
import argparse, base64, hashlib, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
for d in ("round-131", "round-132", "round-120", "round-119", "round-117", "round-116", "round-115"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def build(fixture, db_path, ext):
    docs = {d["path"]: [base64.b64decode(r["bytes_b64"]) for r in d["revisions"]]
            for d in fixture["documents"]}
    order = fixture["ingestion"]
    origins = []
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        origins.append(dict(g=g, path=step["path"], ordinal=step["ord"],
                            commit=("%040x" % g), committer_unix=g, blob_sha1=git_blob(raw),
                            source_sha256=hashlib.sha256(raw).hexdigest(), bytes=len(raw)))
    manifest = dict(kind="fixture", repo="synthetic", pin="0" * 40, baseline="0" * 40,
                    license="in-repo fixture", salt="CDG-R240-fixture",
                    window=len(order), requested_paths=len(docs),
                    selected_paths=sorted(docs), excluded_deleted=[],
                    retained_paths=sorted(docs), changed_paths=len(docs),
                    cutoffs=fixture["cutoffs"],
                    first_parent_path_touch_snapshots=[],
                    committer_timestamp_regressions=0, origins=origins)
    db = ba.integrated_setup(db_path, ext, manifest)
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        origin = (manifest["origins"][g - 1]["commit"], g, git_blob(raw))
        got = ba.append_policy(db, step["path"], raw, origin, "snapshot")
        if got != (g, step["ord"]):
            raise AssertionError("generation/ordinal mismatch")
    db.execute("BEGIN")
    if ba.audit(db) != len(order):
        raise AssertionError("audit failed")
    receipts, rejected = [], []
    for c in fixture["cutoffs"]:
        for q in fixture["queries"]:
            try:
                body, digest = ba.issue(db, tuple(q["phrases"]), q["op"], c)
            except Exception as exc:
                rejected.append(dict(query=q, cutoff=c,
                                     error="%s: %s" % (type(exc).__name__, exc)))
                continue
            receipts.append(dict(query=q, cutoff=c, body=body, digest=digest))
    db.rollback()
    sources = []
    for g, step in enumerate(order, 1):
        raw = docs[step["path"]][step["ord"]]
        sources.append(dict(g=g, path=step["path"], ord=step["ord"],
                            sha256=hashlib.sha256(raw).hexdigest(),
                            bytes_b64=base64.b64encode(raw).decode()))
    db.close()
    return receipts, rejected, sources


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", type=Path, required=True)
    ap.add_argument("--db", type=Path, required=True)
    ap.add_argument("--extension", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    fixture = json.loads(args.fixture.read_text())
    fixture_sha = hashlib.sha256(args.fixture.read_bytes()).hexdigest()
    args.db.unlink(missing_ok=True)
    receipts, rejected, sources = build(fixture, args.db, args.extension.resolve())
    result = dict(role="production", fixture_sha256=fixture_sha, receipts=receipts,
                  rejected=rejected, sources=sources,
                  archive_bytes=args.db.stat().st_size,
                  correlation_id=f"PROD-{fixture_sha[:12]}")
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print("PRODUCTION receipts=%d rejected=%d sources=%d archive=%d" %
          (len(receipts), len(rejected), len(sources), result["archive_bytes"]))
    print("CORRELATION " + result["correlation_id"])


if __name__ == "__main__":
    main()
