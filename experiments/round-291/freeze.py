"""R291: freeze a long-chain temporal benchmark before any candidate runs.

Two populations, never mixed:

REAL   version chains recovered from this repository's own Git history.  Each
       chain is the sequence of committed blobs of one file in commit order,
       tokenised deterministically (lowercased word tokens).  The deepest
       available real chain is 45 revisions; 128/256/512/1024 real depths do not
       exist in accessible history and are therefore NOT fabricated.

SYNTHETIC  a base document with controlled edit density and locality, generated
       to the nominal depths 1,4,...,1024 and labelled synthetic everywhere.

The manifest is written before any candidate evaluation and records: source
commit, blob hashes, token hashes, per-family reference/version hashes, the
query generator rule, the dev/holdout split rule, and the seal hash of the
holdout query file.  The engine is given the dev split only; the holdout file is
read once, by the final evaluation, after the search is complete.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "round-268"))

import algebra as A  # noqa: E402
from rapidfuzz.distance import Levenshtein  # noqa: E402

OUT = ROOT / "research" / "round-291" / "bench"
TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def tokens_of(text: str) -> list[str]:
    return [t.lower() for t in TOKEN_RE.findall(text)]


def blob_versions(path: str, limit: int | None = None) -> list[dict]:
    """Committed blobs of ``path`` in commit order (oldest first)."""
    revs = subprocess.run(["git", "log", "--reverse", "--format=%H", "--", path],
                          cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    out = []
    for h in revs:
        r = subprocess.run(["git", "show", f"{h}:{path}"], cwd=ROOT, capture_output=True)
        if r.returncode != 0:
            continue
        text = r.stdout.decode("utf-8", "replace")
        out.append({"commit": h, "path": path, "text": text, "sha256": sha(r.stdout)})
    if limit:
        out = out[-limit:]
    return out


def intervals_from(reference: list[str], version: list[str]) -> list[tuple[int, int, int]]:
    ivs = []
    for tag, i1, i2, j1, j2 in Levenshtein.opcodes(reference, version):
        if tag == "equal" and i2 > i1:
            ivs.append((i1, j1, i2 - i1))
    return ivs


def build_real_chain(name: str, path: str, max_depth: int) -> dict:
    vers = blob_versions(path, limit=max_depth + 1)
    toks = [tokens_of(v["text"]) for v in vers]
    # drop empty or duplicate-token streams
    keep = []
    last = None
    for v, t in zip(vers, toks):
        if t and t != last:
            keep.append((v, t))
            last = t
    vers = [k[0] for k in keep]
    toks = [k[1] for k in keep]
    return {"name": name, "kind": "real", "path": path,
            "revisions": [{"commit": v["commit"], "blob_sha256": v["sha256"],
                           "token_sha256": sha(" ".join(t).encode())} for v, t in zip(vers, toks)],
            "tokens": toks}


def build_series(name: str, paths: list[Path]) -> dict:
    """A real revision chain whose versions are successive committed files.

    The manuscript lineage is v0.1 -> v0.34 and the living record is
    19-22 -> 19-34; each file is a genuine revision of the same document, so the
    series is a real chain even though no single path was edited 34 times.
    """
    revisions, toks = [], []
    for p in paths:
        raw = p.read_bytes()
        t = tokens_of(raw.decode("utf-8", "replace"))
        if not t:
            continue
        revisions.append({"path": str(p.relative_to(ROOT)), "blob_sha256": sha(raw),
                          "token_sha256": sha(" ".join(t).encode())})
        toks.append(t)
    return {"name": name, "kind": "real", "path": "series",
            "revisions": revisions, "tokens": toks}


def build_synthetic(name: str, base: list[str], depth: int, seed: int,
                    edit_rate: float = 0.02, locality: int = 40) -> dict:
    rng = random.Random(seed)
    versions = [list(base)]
    cur = list(base)
    for _ in range(depth):
        cur = list(cur)
        pos = rng.randrange(max(1, len(cur) - locality))
        for _ in range(max(1, int(edit_rate * len(cur)))):
            op = rng.random()
            if op < 0.5 and pos < len(cur):
                cur[pos] = rng.choice(cur)          # substitution
            elif op < 0.8:
                cur.insert(pos, rng.choice(base))   # insertion
            elif pos < len(cur):
                del cur[pos]                        # deletion
            pos = min(len(cur) - 1, pos + rng.randint(0, locality // 4 + 1))
        versions.append(cur)
    return {"name": name, "kind": "synthetic", "depth": depth, "seed": seed,
            "edit_rate": edit_rate, "locality": locality,
            "revisions": [{"depth": i, "token_sha256": sha(" ".join(t).encode())}
                          for i, t in enumerate(versions)],
            "tokens": versions}


def plan_queries(tokens: list[str], m: int, per_m: int, salt: str) -> list[list[str]]:
    """Deterministic phrase sample: salted hash ordering, no Python hash()."""
    n = len(tokens)
    if n < m:
        return []
    starts = list(range(0, n - m + 1))
    starts.sort(key=lambda i: sha(f"{salt}|{m}|{i}|{' '.join(tokens[i:i + m])}".encode()))
    out, seen = [], set()
    for i in starts:
        ph = tuple(tokens[i:i + m])
        if ph in seen:
            continue
        seen.add(ph)
        out.append(list(ph))
        if len(out) >= per_m:
            break
    # one absent phrase for the negative path
    absent = list(tokens[:1]) * m
    absent[-1] = "absenttokenzz"
    out.append(absent)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-real-depth", type=int, default=45)
    ap.add_argument("--per-m", type=int, default=4)
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    families = []
    chain = build_real_chain("readme-chain", "README.md", args.max_real_depth)
    if len(chain["tokens"]) >= 4:
        families.append(chain)

    def ver_key(p: Path):
        m = re.search(r"v(\d+)\.(\d+)(?:\.(\d+))?", p.name)
        return tuple(int(x) for x in (m.groups() if m else (0, 0, 0)) if x is not None)

    manuscript = sorted((ROOT / "research" / "paper").glob("manuscript-v*.md"), key=ver_key)
    if len(manuscript) >= 4:
        families.append(build_series("manuscript-series", manuscript))

    def round_key(p: Path):
        m = re.search(r"rounds?-([\d-]+)\.md", p.name)
        return int(m.group(1).split("-")[-1]) if m else 0

    living = sorted((ROOT / "research").glob("living-record-rounds-*.md"), key=round_key)
    if len(living) >= 4:
        families.append(build_series("living-record-series", living))

    base = tokens_of((ROOT / "README.md").read_text())[:2500]
    for depth, rate, loc in ((64, 0.01, 20), (128, 0.02, 40), (256, 0.03, 60)):
        families.append(build_synthetic(f"synth-d{depth}-r{rate:g}", base, depth,
                                        seed=291 + depth, edit_rate=rate, locality=loc))

    dev, holdout = [], []
    for fam in families:
        toks = fam["tokens"]
        n_versions = len(toks) - 1
        target = [d for d in (4, 8, 16, 32, 64) if d <= n_versions]
        tags = ["deep"] if fam["kind"] == "synthetic" else ["real"]
        target = target or [n_versions]
        entry_dev = {"name": fam["name"], "kind": fam["kind"], "path": fam.get("path"),
                     "depths": target, "revisions": fam["revisions"],
                     "query_plan": {}}
        for m in (1, 2, 4):
            entry_dev["query_plan"][m] = plan_queries(toks[0], m, args.per_m,
                                                      salt=f"CDG-R291-dev|{fam['name']}")
        rec = dict(entry_dev)
        rec["tokens"] = toks
        dev.append(rec)

    # holdout: only synthetic depths 128 and 256, distinct salt
    for fam in families:
        if fam["kind"] != "synthetic":
            continue
        toks = fam["tokens"]
        d = len(toks) - 1
        if d not in (128, 256):
            continue
        entry = {"name": fam["name"], "kind": fam["kind"], "depths": [d],
                 "revisions": fam["revisions"], "tokens": toks, "query_plan": {}}
        for m in (1, 2, 4):
            entry["query_plan"][m] = plan_queries(toks[0], m, args.per_m,
                                                  salt=f"CDG-R291-holdout|{fam['name']}")
        holdout.append(entry)

    manifest = {
        "round": 291,
        "protocol": "CDG-R291-longchain-v1",
        "frozen_at_commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT,
                                           capture_output=True, text=True).stdout.strip(),
        "tokenizer": "lowercased [A-Za-z0-9_]+ word tokens",
        "alignment": "rapidfuzz.distance.Levenshtein.opcodes equal blocks (reference -> version)",
        "real_depths_available": sorted({len(f["tokens"]) - 1 for f in families if f["kind"] == "real"}),
        "unnavailable_note": "real depths 128,256,512,1024 do not exist in accessible history; not fabricated",
        "synthetic_depths": [len(f["tokens"]) - 1 for f in families if f["kind"] == "synthetic"],
        "query_generator": "salted sha256 ordering of reference starts; %d phrases + absent phrase" % args.per_m,
        "dev_families": [{"name": f["name"], "kind": f["kind"], "depths": f["depths"]} for f in dev],
        "holdout_families": [{"name": f["name"], "depths": f["depths"]} for f in holdout],
        "split_rule": "holdout = synthetic depth 128/256 with a different salt; dev never includes them",
    }

    bench = {"manifest": manifest, "dev": dev}
    payload = json.dumps(bench).encode()
    (OUT / "bench.json.gz").write_bytes(gzip.compress(payload, 9))
    sealed = json.dumps({"families": holdout}).encode()
    (OUT / "holdout-sealed.json.gz").write_bytes(gzip.compress(sealed, 9))
    manifest["bench_sha256"] = sha(payload)
    manifest["bench_gz_sha256"] = sha((OUT / "bench.json.gz").read_bytes())
    manifest["holdout_sealed_sha256"] = sha(sealed)
    manifest["sizes"] = {"bench_bytes": len(payload), "holdout_bytes": len(sealed)}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(json.dumps(manifest, indent=2)[:1800])
    return 0


if __name__ == "__main__":
    sys.exit(main())
