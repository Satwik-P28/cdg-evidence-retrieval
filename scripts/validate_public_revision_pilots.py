"""Validate bounded public development corpora and emit a portable manifest."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

FILES = ("rust-book-development-pilot.json", "go-docs-development-pilot.json",
         "cpython-docs-development-pilot.json")

def validate(root: Path):
    manifest = {"schema": "cdg-validated-public-pilot-v1", "split": "development",
                "files": [], "records": [], "limitations": [
                    "Small selected path histories, not independent confirmation.",
                    "File-affecting commits from GitHub API; not a complete repository replay.",
                    "Commit timestamps may tie; preserve source record order."]}
    seen = set()
    source_hashes = set()
    for name in FILES:
        raw = (root / name).read_bytes()
        data = json.loads(raw)
        if data["schema"] != "cdg-public-revision-pilot-v1" or data["errors"]:
            raise ValueError(f"bad schema or incomplete acquisition: {name}")
        if not data["license_text"].strip() or not data["records"]:
            raise ValueError(f"missing license or records: {name}")
        manifest["files"].append({"name": name, "sha256": hashlib.sha256(raw).hexdigest(),
                                  "bytes": len(raw), "source": data["source_repository"],
                                  "license": data["license"], "license_ref": data["license_ref"]})
        for ordinal, record in enumerate(data["records"]):
            if record["split"] != "development":
                raise ValueError("pilot must not be treated as holdout")
            key = (record["family"], record["path"], record["commit"])
            if key in seen:
                raise ValueError(f"duplicate revision identity: {key}")
            seen.add(key)
            body = base64.b64decode(record["content_base64"], validate=True)
            if len(body) != record["bytes"]:
                raise ValueError(f"size mismatch: {key}")
            git = hashlib.sha1(f"blob {len(body)}".encode() + bytes([0]) + body).hexdigest()
            if git != record["git_blob_sha1"]:
                raise ValueError(f"Git blob hash mismatch: {key}")
            body.decode("utf-8", errors="strict")
            digest = hashlib.sha256(body).hexdigest()
            source_hashes.add(digest)
            row = {k: v for k, v in record.items() if k != "content_base64"}
            row.update(source_sha256=digest, dataset_file=name, record_ordinal=ordinal)
            manifest["records"].append(row)
    manifest["summary"] = {"revisions": len(seen), "unique_payloads": len(source_hashes),
                           "source_bytes": sum(x["bytes"] for x in manifest["records"]),
                           "families": len({x["family"] for x in manifest["records"]})}
    return manifest

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path("research/data"))
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    m = validate(a.root)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(m["summary"], sort_keys=True))
