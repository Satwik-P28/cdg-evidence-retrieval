#!/usr/bin/env python3
"""R242 Phase 9: fetch a held-out Wikipedia article family.

The eight titles, the depth and the request parameters below were fixed in the R242
commit that introduced this file, before any text was fetched or measured. None of
these titles appears in the R240 ten-article set, so this is a new, prospective
sample of encyclopedic prose rather than a reuse of R240's data.

Text is CC BY-SA 4.0, is written only under the git-ignored corpora/ directory, and is
not committed.
"""
import argparse
import hashlib
import json
import time
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://en.wikipedia.org/w/api.php"
UA = "cdg-r242-research/1.0 (limitation-resolution study; contact: repository owner)"
ARTICLES = [
    "B-tree",
    "Merkle tree",
    "Content-addressable storage",
    "Rsync",
    "Delta encoding",
    "Unicode",
    "Digital preservation",
    "Consistent hashing",
]
DEPTH = 60
PARAMS = {
    "action": "query",
    "prop": "revisions",
    "rvprop": "ids|timestamp|sha1|size|content",
    "rvslots": "main",
    "rvlimit": "50",
    "rvdir": "older",
    "format": "json",
    "formatversion": "2",
}


def get(params):
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as fh:
                return json.loads(fh.read().decode("utf-8"))
        except Exception as exc:
            if attempt == 4:
                raise
            print("retry", attempt, exc, flush=True)
            time.sleep(2 + 2 * attempt)


def fetch(title, depth):
    revs, cont = [], {}
    skipped = []
    while len(revs) < depth:
        params = dict(PARAMS, titles=title)
        params.update(cont)
        payload = get(params)
        page = payload["query"]["pages"][0]
        if "missing" in page:
            raise SystemExit("missing page: " + title)
        for rev in page.get("revisions", []):
            slot = rev.get("slots", {}).get("main", {})
            content = slot.get("content")
            if content is None:
                # The API withholds main-slot content for a suppressed revision. Skip it
                # and record the skip rather than aborting the whole article: this is a
                # data-acquisition rule, fixed on the first fetch attempt's failure and
                # applied to every article, not a selection made by looking at an outcome.
                skipped.append({"revid": rev["revid"], "timestamp": rev["timestamp"],
                                "reason": "main-slot content withheld by the API"})
                continue
            revs.append({"title": title, "revid": rev["revid"], "parentid": rev.get("parentid"),
                         "timestamp": rev["timestamp"], "api_sha1": rev.get("sha1"),
                         "api_size": rev.get("size"), "content": content})
            if len(revs) >= depth:
                break
        if "continue" not in payload:
            break
        cont = payload["continue"]
    revs.reverse()
    return revs, skipped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "source": "en.wikipedia.org MediaWiki API", "license": "CC BY-SA 4.0",
        "endpoint": API, "params": PARAMS, "depth_per_article": DEPTH,
        "articles_requested": ARTICLES,
        "frozen_before_fetch": "experiments/round-242/fetch_wiki_holdout.py",
        "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "articles": [],
    }
    for title in ARTICLES:
        revs, skipped = fetch(title, DEPTH)
        stem = hashlib.sha256(title.encode()).hexdigest()[:12]
        path = a.out / (stem + ".jsonl")
        with path.open("w", encoding="utf-8") as fh:
            for rev in revs:
                fh.write(json.dumps(rev, ensure_ascii=False) + "\n")
        manifest["articles"].append({
            "title": title, "file": path.name, "revisions": len(revs),
            "first_revid": revs[0]["revid"] if revs else None,
            "last_revid": revs[-1]["revid"] if revs else None,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "raw_bytes": sum(len(r["content"].encode("utf-8")) for r in revs),
            "skipped_revisions": skipped,
        })
        print("fetched", title, len(revs), manifest["articles"][-1]["sha256"], flush=True)
        time.sleep(1.0)
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("WIKI_HOLDOUT_MANIFEST=" + json.dumps(manifest))


if __name__ == "__main__":
    main()
