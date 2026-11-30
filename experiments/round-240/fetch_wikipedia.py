#!/usr/bin/env python3
"""R240: fetch native Wikipedia revision histories through the MediaWiki API.

WikECD's published evaluation uses Wikipedia revisions. R135 tested it only on Git
documentation histories, so this fetches a small, explicitly enumerated set of
article histories from the English Wikipedia so the published system can be
evaluated on the corpus family it was designed for.

Nothing here inspects an outcome. The article list, the revision depth and the
request parameter set are frozen in the sibling manifest before any compression
experiment runs. Text is CC BY-SA, is never committed, and is written only under
the gitignored corpora/ directory.
"""
import argparse, hashlib, json, time, urllib.parse, urllib.request
from pathlib import Path

API = "https://en.wikipedia.org/w/api.php"
UA = "cdg-r240-research/1.0 (reproducibility study; contact: repository owner)"
ARTICLES = [
    "Linux kernel",
    "Python (programming language)",
    "Git",
    "SQLite",
    "Zstandard",
    "Apache HTTP Server",
    "C (programming language)",
    "Rust (programming language)",
    "Kubernetes",
    "MySQL",
]
DEPTH = 100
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
        except Exception as exc:  # transient API/network failure only
            if attempt == 4:
                raise
            print("retry", attempt, exc, flush=True)
            time.sleep(2 + 2 * attempt)


def fetch(title, depth):
    revs, cont = [], {}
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
                raise SystemExit("no main-slot content for %s@%s" % (title, rev["revid"]))
            revs.append(
                {
                    "title": title,
                    "revid": rev["revid"],
                    "parentid": rev.get("parentid"),
                    "timestamp": rev["timestamp"],
                    "api_sha1": rev.get("sha1"),
                    "api_size": rev.get("size"),
                    "content": content,
                }
            )
            if len(revs) >= depth:
                break
        if "continue" not in payload:
            break
        cont = payload["continue"]
    revs.reverse()  # API serves newest-first here; ingest oldest-first
    return revs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "source": "en.wikipedia.org MediaWiki API",
        "license": "CC BY-SA 4.0",
        "endpoint": API,
        "params": PARAMS,
        "depth_per_article": DEPTH,
        "articles_requested": ARTICLES,
        "fetched_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "articles": [],
    }
    for title in ARTICLES:
        revs = fetch(title, DEPTH)
        stem = hashlib.sha256(title.encode()).hexdigest()[:12]
        path = args.out / (stem + ".jsonl")
        with path.open("w", encoding="utf-8") as fh:
            for rev in revs:
                fh.write(json.dumps(rev, ensure_ascii=False) + "\n")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        manifest["articles"].append(
            {
                "title": title,
                "file": path.name,
                "revisions": len(revs),
                "first_revid": revs[0]["revid"] if revs else None,
                "last_revid": revs[-1]["revid"] if revs else None,
                "sha256": digest,
                "raw_bytes": sum(len(r["content"].encode("utf-8")) for r in revs),
            }
        )
        print("fetched", title, len(revs), digest, flush=True)
        time.sleep(1.0)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print("WIKIPEDIA_MANIFEST=" + json.dumps(manifest))


if __name__ == "__main__":
    main()
