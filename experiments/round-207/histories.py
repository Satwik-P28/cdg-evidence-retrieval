"""Build R207 revision histories from AP NewsEdits and a Git documentation tree.

Both corpora are reduced to the same shape: a document id, a revision sequence, and the
exact source bytes of each revision.  The manifest records a SHA-256 per revision so a
result can be tied to the bytes it was measured on without committing the bytes.

  AP NewsEdits  external/newsedits/ap.db, table split_sentences(entry_id, version,
                sent_idx, sentence).  A revision is the sentences of one
                (entry_id, version) joined by newlines.

  Git docs      a blob-filtered clone, `git log --first-parent --reverse --raw -- docs`.
                A revision is the blob of one path at one commit.

Selection is deterministic and salted, so the cohort is fixed by the code rather than by
whatever order the filesystem returns.
"""
import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
from pathlib import Path


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _salted(salt, key):
    return hashlib.sha256(f"{salt}:{key}".encode()).digest()


def build_ap(db_path, out, salt, families, max_revs):
    src = sqlite3.connect(db_path)
    eligible = [r[0] for r in src.execute(
        "SELECT entry_id FROM split_sentences GROUP BY entry_id "
        "HAVING COUNT(DISTINCT version) >= 3")]
    eligible.sort(key=lambda e: _salted(salt, e))
    chosen = eligible[:families]
    docs = []
    for entry in chosen:
        rows = src.execute(
            "SELECT version, sent_idx, sentence FROM split_sentences "
            "WHERE entry_id=? ORDER BY version, sent_idx", (entry,)).fetchall()
        by_version = {}
        for version, idx, sentence in rows:
            by_version.setdefault(version, []).append(sentence)
        revs = [("\n".join(by_version[v])).encode("utf-8") for v in sorted(by_version)]
        revs = revs[-max_revs:]
        if len(revs) >= 3:
            docs.append((f"ap-{entry}", revs))
    return docs


def git_raw_log(repo, pathspec="docs"):
    out = subprocess.run(
        ["git", "-C", str(repo), "log", "--first-parent", "--reverse", "--raw",
         "--no-abbrev", "--format=%x01%H", "--", pathspec],
        capture_output=True, check=True).stdout
    per_path = {}
    commit = None
    for line in out.split(b"\n"):
        if line.startswith(b"\x01"):
            commit = line[1:].decode()
            continue
        if not line.startswith(b":"):
            continue
        meta, path = line[1:].split(b"\t", 1)
        fields = meta.split()
        new_sha, status = fields[3].decode(), fields[4].decode()
        if status.startswith("D"):
            continue
        if not path.endswith((b".rst", b".md", b".txt")):
            continue
        per_path.setdefault(path.decode(), []).append((commit, new_sha))
    return per_path


def build_git(repo, out, salt, documents, max_revs):
    per_path = git_raw_log(repo)
    paths = [p for p, revs in per_path.items() if len(revs) >= 3]
    paths.sort(key=lambda p: _salted(salt, p))
    chosen = paths[:documents]
    wanted = []
    for path in chosen:
        revs = per_path[path][-max_revs:]
        seen, keep = set(), []
        for commit, blob in revs:
            if blob in seen:
                continue
            seen.add(blob)
            keep.append((commit, blob))
        if len(keep) >= 3:
            wanted.append((path, keep))
    blobs = {}
    ids = sorted({b for _, keep in wanted for _, b in keep})
    proc = subprocess.Popen(
        ["git", "-C", str(repo), "cat-file", "--batch"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    payload = ("\n".join(ids) + "\n").encode()
    out_bytes, _ = proc.communicate(payload)
    i = 0
    while i < len(out_bytes):
        nl = out_bytes.index(b"\n", i)
        header = out_bytes[i:nl].split()
        blob = header[0].decode()
        size = int(header[2])
        body = out_bytes[nl + 1:nl + 1 + size]
        blobs[blob] = body
        i = nl + 1 + size + 1
    docs = []
    for path, keep in sorted(wanted):
        revs = [blobs[b] for _, b in keep]
        docs.append((path, revs))
    return docs


def write_corpus(docs, path, corpus, selection):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE rev(doc INTEGER NOT NULL, seq INTEGER NOT NULL, "
               "sha TEXT NOT NULL, raw BLOB NOT NULL, PRIMARY KEY(doc, seq))")
    rows = []
    manifest = []
    for d, (name, revs) in enumerate(docs):
        entry = dict(doc=d, name=name, revisions=[])
        for s, raw in enumerate(revs):
            h = sha(raw)
            rows.append((d, s, h, raw))
            entry["revisions"].append(dict(seq=s, sha256=h, bytes=len(raw)))
        manifest.append(entry)
    db.executemany("INSERT INTO rev VALUES(?,?,?,?)", rows)
    db.commit()
    db.close()
    doc = dict(corpus=corpus, selection=selection,
               documents=len(manifest), revisions=len(rows),
               source_bytes=sum(len(r) for _, revs in docs for r in revs),
               manifest_sha256=sha(json.dumps(manifest, sort_keys=True).encode()),
               manifest=manifest)
    (path.parent / f"manifest-{path.stem}.json").write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True, choices=["ap", "git"])
    ap.add_argument("--source", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--salt", default="r207")
    ap.add_argument("--families", type=int, default=120)
    ap.add_argument("--documents", type=int, default=40)
    ap.add_argument("--max-revs", type=int, default=8)
    a = ap.parse_args()
    out = Path(a.out)
    if a.corpus == "ap":
        docs = build_ap(a.source, out, a.salt, a.families, a.max_revs)
        selection = dict(salt=a.salt, families=a.families, max_revs=a.max_revs,
                         rule="entries with >=3 versions, salted SHA-256 order")
    else:
        docs = build_git(a.source, out, a.salt, a.documents, a.max_revs)
        selection = dict(salt=a.salt, documents=a.documents, max_revs=a.max_revs,
                         rule="paths under docs/ with >=3 distinct blobs, salted order")
    doc = write_corpus(docs, out, a.corpus, selection)
    print(json.dumps({k: doc[k] for k in
                      ("corpus", "documents", "revisions", "source_bytes",
                       "manifest_sha256")}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
