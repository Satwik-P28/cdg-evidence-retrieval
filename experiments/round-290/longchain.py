"""R290: freeze real long chronological histories before any evaluation.

The manifest is written *before* a candidate is run, and it records the whole
provenance of every revision: source repository, acquisition command, resolvable
commit, commit date, raw byte hash, byte length and token length under the
project tokenizer (``cdg-r251-word-lower-v1``: ``[A-Za-z_][A-Za-z_0-9]*|\\d+``,
lowercased).

Nothing here fabricates text: histories come from Git objects, and any file that
cannot be read verbatim is reported as missing rather than substituted.

Acquisition (executed, see ``research/round-290/PROTOCOL.md``)::

    git clone --bare https://github.com/eggert/tz.git tz.git
    git clone --bare --filter=blob:none --single-branch --branch main \
        https://github.com/python/cpython.git cpython.git
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "round-251"))

from corpus251 import TOKEN_RE  # noqa: E402  -- the project tokenizer, unchanged

TOKENIZER = "cdg-r251-word-lower-v1"


def git(repo, *args):
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: "
                           f"{out.stderr.decode('utf8', 'replace')[:400]}")
    return out.stdout


def head_sha(repo):
    return git(repo, "rev-parse", "HEAD").decode().strip()


def revisions(repo, path):
    """``[(commit, iso_date)]`` oldest first for one path."""
    raw = git(repo, "log", "--reverse", "--format=%H %aI", "--", path).decode()
    out = []
    for line in raw.splitlines():
        if not line.strip():
            continue
        sha, date = line.split(" ", 1)
        out.append((sha, date.strip()))
    return out


def read_blobs(repo, specs):
    """Read many ``commit:path`` objects through one ``cat-file --batch``."""
    if not specs:
        return {}
    proc = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"],
                          input=("\n".join(specs) + "\n").encode(),
                          capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf8", "replace")[:400])
    data = proc.stdout
    out = {}
    i = 0
    for spec in specs:
        nl = data.find(b"\n", i)
        if nl < 0:
            raise RuntimeError("truncated cat-file output")
        header = data[i:nl].decode()
        i = nl + 1
        parts = header.split()
        if len(parts) != 3 or parts[1] != "blob":
            out[spec] = None
            # a missing object still has a payload line "missing"
            continue
        size = int(parts[2])
        out[spec] = data[i:i + size]
        i += size + 1
    return out


def tokenize(raw):
    text = raw.decode("utf8", "replace")
    return [m.group().lower() for m in TOKEN_RE.finditer(text)]


def freeze(repo, repo_url, name, paths, limit_revisions=0, max_tokens=0):
    """Build and return a manifest dict; the caller writes it before evaluating."""
    sha = head_sha(repo)
    entries = []
    for path in paths:
        revs = revisions(repo, path)
        if limit_revisions:
            revs = revs[-limit_revisions:]
        specs = [f"{c}:{path}" for c, _d in revs]
        blobs = read_blobs(repo, specs)
        chain = []
        for (commit, date), spec in zip(revs, specs):
            raw = blobs.get(spec)
            if raw is None:
                chain.append({"commit": commit, "date": date, "missing": True})
                continue
            toks = tokenize(raw)
            chain.append({
                "commit": commit,
                "date": date,
                "raw_sha256": hashlib.sha256(raw).hexdigest(),
                "raw_bytes": len(raw),
                "tokens": len(toks),
            })
        if max_tokens:
            chain = [c for c in chain if not c.get("missing")
                     and c["tokens"] <= max_tokens]
        chain.sort(key=lambda c: c["date"])
        entries.append({
            "path": path,
            "revisions": len(chain),
            "chain_sha256": hashlib.sha256(
                "".join(c.get("raw_sha256", "missing") for c in chain).encode()
            ).hexdigest(),
            "first_date": chain[0]["date"] if chain else None,
            "last_date": chain[-1]["date"] if chain else None,
            "tokens_first": chain[0]["tokens"] if chain else 0,
            "tokens_last": chain[-1]["tokens"] if chain else 0,
            "chain": chain,
        })
    return {
        "name": name,
        "repo_url": repo_url,
        "repo_head": sha,
        "acquired_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tokenizer": TOKENIZER,
        "tokenizer_regex": TOKEN_RE.pattern,
        "order": "git log --reverse per path (first-parent linear history)",
        "limit_revisions": limit_revisions,
        "max_tokens": max_tokens,
        "histories": entries,
        "totals": {
            "histories": len(entries),
            "revisions": sum(e["revisions"] for e in entries),
            "max_revisions": max((e["revisions"] for e in entries), default=0),
        },
    }


def load_chain(repo, entry):
    """``[raw bytes]`` in frozen order, verified against the manifest hashes."""
    specs = [f"{c['commit']}:{entry['path']}" for c in entry["chain"]]
    blobs = read_blobs(repo, specs)
    out = []
    for c, spec in zip(entry["chain"], specs):
        raw = blobs.get(spec)
        if raw is None:
            raise RuntimeError(f"missing blob {spec}")
        if hashlib.sha256(raw).hexdigest() != c["raw_sha256"]:
            raise RuntimeError(f"raw hash mismatch for {spec}")
        out.append(raw)
    return out


def write_manifest(manifest, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    return path
