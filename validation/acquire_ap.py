"""Acquire the AP (NewsEdits) cohort, and record exactly what was acquired.

R237 reported this cohort as not executable because the data was "not present".
It is in fact a public Google Drive artifact; the blocker was acquisition, not
licensing. This script performs the acquisition fail-closed:

* the selected file must be exactly one `ap-matched-sentences.db(.gz)` in the
  upstream folder, named explicitly rather than discovered by pattern only;
* the downloaded file and the decompressed database are hashed and recorded;
* the decompressed database must equal the `SOURCE_SHA` frozen in
  `experiments/round-138/news_retrieval.py`, which is what every committed AP
  result was produced from. A mismatch aborts: it is drift, not a new cohort.

No text is redistributed. The database stays under `corpora/`, which is
gitignored, and only hashes, sizes and provenance are written into the repo.
"""
import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "https://drive.google.com/drive/folders/17a5S3liA0C91XbgnMBUQBo-NVb22Z9xf"
FILE_ID = "17hPEVAkTPb72vFSKhhX-v342JkDExUHZ"
FILENAME = "ap-matched-sentences.db.gz"
SOURCE_SHA = "005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def inspect(db_path):
    db = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    try:
        rows = db.execute(
            "SELECT entry_id, COUNT(DISTINCT version) FROM split_sentences "
            "GROUP BY entry_id HAVING COUNT(DISTINCT version)>=2").fetchall()
        sentences = db.execute("SELECT COUNT(*) FROM split_sentences").fetchone()[0]
    finally:
        db.close()
    return dict(eligible_articles=len(rows), split_sentences=sentences,
                total_versions=sum(n for _, n in rows))


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=ROOT / "corpora" / "ap")
    p.add_argument("--receipt", type=Path,
                   default=ROOT / "validation" / "evidence" / "ap-acquisition.json")
    a = p.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    gz = a.out / FILENAME
    db = a.out / "ap.db"

    if not gz.exists():
        import gdown  # only needed to acquire, never to verify
        print(f"downloading {FILE_ID}", file=sys.stderr)
        if not gdown.download(id=FILE_ID, output=str(gz), quiet=False):
            print("DOWNLOAD_FAILED", file=sys.stderr)
            return 2
    if not db.exists():
        print("decompressing", file=sys.stderr)
        with gzip.open(gz, "rb") as src, open(db, "wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)

    gz_sha, db_sha = sha256(gz), sha256(db)
    ok = db_sha == SOURCE_SHA
    receipt = dict(
        upstream_folder=FOLDER, file_id=FILE_ID, filename=FILENAME,
        gzip_bytes=gz.stat().st_size, gzip_sha256=gz_sha,
        database_bytes=db.stat().st_size, database_sha256=db_sha,
        frozen_source_sha256=SOURCE_SHA, source_sha256_match=ok,
        schema=inspect(db),
        redistributed=False,
        note=("The database derives from copyrighted wire stories and is not committed; "
              "corpora/ is gitignored. Only this receipt is versioned."),
    )
    a.receipt.parent.mkdir(parents=True, exist_ok=True)
    a.receipt.write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps({k: receipt[k] for k in ("database_sha256", "source_sha256_match",
                                              "database_bytes", "schema")}))
    if not ok:
        print("AP_SOURCE_MISMATCH: decompressed database is not the frozen cohort",
              file=sys.stderr)
        return 1
    print("AP_ACQUIRED_OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
