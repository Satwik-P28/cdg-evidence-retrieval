"""Bounded corpus acquisition; publish metadata, not raw copyrighted payloads."""
import argparse
import gzip
import hashlib
import json
import subprocess
import time
from pathlib import Path

CATALOG = Path("research/data/parallel-acquisition-v1.json")
CHUNK = 1024 * 1024

def digest_stream(stream, cap):
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    total = 0
    while True:
        block = stream.read(CHUNK)
        if not block:
            break
        total += len(block)
        if total > cap:
            raise ValueError("expanded or downloaded size exceeds cap")
        sha.update(block)
        md5.update(block)
    if not total:
        raise ValueError("empty payload")
    return total, sha.hexdigest(), md5.hexdigest()

def verify(value, expected, label):
    if expected is not None and value != expected:
        raise ValueError(f"{label}: expected {expected}, observed {value}")

def acquire(spec, work):
    archive = work / "source.archive"
    start = time.monotonic()
    proc = subprocess.run([
        "curl", "--fail", "--location", "--proto", "=https",
        "--proto-redir", "=https", "--max-redirs", "5",
        "--connect-timeout", "25", "--max-time", "600", "--retry", "2",
        "--retry-max-time", "600", "--max-filesize", str(spec["max_download"]),
        "--silent", "--show-error", "--output", str(archive),
        "--write-out", "%{url_effective}", spec["url"]
    ], check=True, capture_output=True, text=True, timeout=660)
    download_seconds = time.monotonic() - start
    with archive.open("rb") as stream:
        n, sha, _ = digest_stream(stream, spec["max_download"])
    verify(n, spec.get("expected_download_bytes"), "download bytes")
    verify(sha, spec.get("expected_download_sha256"), "upstream SHA256")
    start = time.monotonic()
    if spec["format"] in ("gzip", "tar-gzip"):
        with gzip.open(archive, "rb") as stream:
            raw_n, raw_sha, raw_md5 = digest_stream(stream, spec["max_expanded"])
    elif spec["format"] == "zstd":
        with subprocess.Popen(["zstd", "-q", "-d", "-c", "--", str(archive)],
                              stdout=subprocess.PIPE) as decoder:
            try:
                raw_n, raw_sha, raw_md5 = digest_stream(decoder.stdout, spec["max_expanded"])
            except BaseException:
                decoder.kill()
                raise
            if decoder.wait() != 0:
                raise ValueError("zstd decompression failed")
    else:
        raise ValueError("unknown format")
    verify(raw_n, spec.get("expected_bytes"), "expanded bytes")
    verify(raw_md5, spec.get("expected_expanded_md5"), "upstream expanded MD5")
    trusted = bool(spec.get("expected_download_sha256") or spec.get("expected_expanded_md5"))
    return {"id": spec["id"], "status": "ACQUIRED", "source": spec["source"],
            "requested_url": spec["url"], "effective_url": proc.stdout.strip().split("?")[0],
            "compressed_bytes": n, "compressed_sha256": sha,
            "expanded_bytes": raw_n, "expanded_sha256": raw_sha,
            "expanded_md5": raw_md5,
            "upstream_digest_matched": trusted,
            "upstream_digest_kind": ("sha256" if spec.get("expected_download_sha256") else
                                     "md5" if spec.get("expected_expanded_md5") else None),
            "download_seconds": download_seconds,
            "decode_hash_seconds": time.monotonic() - start,
            "split": "development", "purpose": spec["purpose"], "license": spec["license"],
            "raw_retained": False,
            "limitations": ["MD5 is publisher integrity only, not collision-resistant authenticity.",
                            "Tar-gzip is validated as a stream; members are not extracted or interpreted.",
                            "Acquisition does not establish revision boundaries, labels, or benchmark wins."]}

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", required=True)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    catalog = json.loads(CATALOG.read_text())
    spec, = [s for s in catalog["datasets"] if s["id"] == a.dataset]
    a.work.mkdir(parents=True, exist_ok=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = acquire(spec, a.work)
    except Exception as exc:
        # No full response body, credentials or redirect query tokens in evidence.
        report = {"id": a.dataset, "status": "FAILED", "error_type": type(exc).__name__,
                  "error": str(exc).split("?")[0][:500], "source": spec["source"]}
        a.out.write_text(json.dumps(report, indent=2) + "\n")
        raise
    finally:
        (a.work / "source.archive").unlink(missing_ok=True)
    a.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, sort_keys=True))

if __name__ == "__main__":
    main()
