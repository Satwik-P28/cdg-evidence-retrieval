"""R248-R250 corpora and query planning.

Three corpus families:

``ap``      the frozen NewsEdits AP cohort (``corpora/ap/ap.db``, sha256 pinned).
            Document = article version; revisions are ingested in the frozen
            round-robin order used by R138/R173 so the archive has a real
            per-article edit chain.
``stdlib``  the R247 reproduction corpus: 100 lexically first top-level standard
            library modules cut into disjoint 256-token blocks.
``git``     a real code history sampled from this repository's own commits: a
            different corpus family, used only as the prospective holdout.

Query plans are salted and disjoint between development and final evaluation.
"""
import collections
import hashlib
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path
import sysconfig

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|\d+")
TOKEN_SOURCE = TOKEN_RE.pattern

SALT_DEV = "CDG-R248-dev-v1|"
SALT_FINAL = "CDG-R250-final-v1|"


def tokens(text):
    return TOKEN_RE.findall(text.lower())


def sha256_text(s):
    return hashlib.sha256(s.encode("utf8")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


class Corpus:
    """Temporal corpus.

    ``events``  list of dicts ``{g, article, ordinal, version, cid, parent_cid}``
    ``text``    cid -> canonical text (single-space-joined tokens)
    ``lengths`` cid -> token count
    ``heads``   per-article content id at the end of each event
    """

    def __init__(self, name, events, text, manifest):
        self.name = name
        self.events = events
        self.text = text
        self.lengths = {cid: len(t.split(" ")) if t else 0 for cid, t in text.items()}
        self.manifest = manifest
        self.heads = []          # heads[g-1] = {article: cid}
        cur = {}
        for e in events:
            cur[e["article"]] = e["cid"]
            self.heads.append(dict(cur))

    def active(self, g):
        return set(self.heads[g - 1].values())

    def ordered(self, g):
        """Active content ids in ascending order (posting blocks require it)."""
        return sorted(self.heads[g - 1].values())

    def tokens_of(self, cid):
        return self.text[cid].split(" ") if self.text[cid] else []

    def content_sha(self):
        h = hashlib.sha256()
        for e in self.events:
            h.update(f"{e['article']}|{e['ordinal']}|{e['version']}|{e['cid']}|{e['parent_cid']}\n".encode())
        h.update(b"--text--")
        for cid in sorted(self.text):
            h.update(f"{cid}:{sha256_text(self.text[cid])}\n".encode())
        return h.hexdigest()


# ---------------------------------------------------------------- AP cohort
AP_SOURCE_SHA = "005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e"
AP_GZIP_SHA = "af36475baf0ddd9f1e9ec431079e9b5772db437d8b7ba217278893c6ed41b1e6"


def load_ap(db_path, target_revisions, salt="CDG-R138-query-v1|"):
    """Load the frozen AP cohort exactly as R136/R138 select it."""
    path = Path(db_path)
    if sha256_file(path) != AP_SOURCE_SHA:
        raise ValueError("frozen AP database mismatch")
    db = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    cols = {x[1] for x in db.execute("PRAGMA table_info(split_sentences)")}
    if not {"entry_id", "version", "sent_idx", "sentence"} <= cols:
        raise ValueError("unexpected upstream schema")
    rows = db.execute("""SELECT entry_id,COUNT(DISTINCT version) FROM split_sentences
                         GROUP BY entry_id HAVING COUNT(DISTINCT version)>=2""").fetchall()
    rows.sort(key=lambda x: (hashlib.sha256((salt + str(x[0])).encode()).hexdigest(), str(x[0])))
    selected = []
    n = 0
    for a, count in rows:
        selected.append((a, count))
        n += count
        if n >= target_revisions:
            break
    histories = []
    for a, count in selected:
        cur = db.execute("""SELECT version,sent_idx,sentence FROM split_sentences
                            WHERE entry_id=? ORDER BY version,sent_idx""", (a,))
        versions = collections.OrderedDict()
        for v, i, s in cur:
            versions.setdefault(int(v), {})[int(i)] = s
        if len(versions) != count:
            raise ValueError("revision count mismatch")
        histories.append((str(a), [(v, "\n".join(m[i] for i in sorted(m))) for v, m in sorted(versions.items())]))
    db.close()
    events = []
    maxlen = max(len(vs) for _, vs in histories)
    g = 0
    for ordinal in range(maxlen):
        for a, vs in histories:
            if ordinal >= len(vs):
                continue
            v, raw = vs[ordinal]
            canonical = " ".join(tokens(raw))
            g += 1
            events.append(dict(g=g, article=a, ordinal=ordinal, version=v,
                               canonical=canonical))
    text = {}
    cids = {}
    for e in events:
        key = e["canonical"]
        cid = cids.get(key)
        if cid is None:
            cid = cids[key] = len(cids) + 1
            text[cid] = key
        e["cid"] = cid
        e["parent_cid"] = None
    per_article = {}
    for e in events:
        prev = per_article.get(e["article"])
        if prev is not None:
            e["parent_cid"] = prev
        per_article[e["article"]] = e["cid"]
    manifest = dict(corpus="ap", source_sha256=AP_SOURCE_SHA,
                    selection_salt=salt, forked_from="R136 newsedits_scale.sample",
                    requested_revisions=target_revisions, revisions=len(events),
                    articles=len(histories), unique_contents=len(text),
                    ingested_in_round_robin_order=True,
                    provenance="synthetic SHA1 upstream identity; no Git history, no timestamps")
    return Corpus("ap", events, text, manifest)


# ---------------------------------------------------------------- R247 stdlib
def load_stdlib(n_files=100, block=256):
    """The R247 reproduction corpus: lexically first top-level stdlib modules."""
    root = Path(sysconfig.get_path("stdlib"))
    docs = []
    files = []
    for f in sorted(root.glob("*.py"))[:n_files]:
        t = tokens(f.read_text(errors="replace"))
        files.append(dict(path=f.name, tokens=len(t), sha256=sha256_text(f.read_text(errors="replace"))))
        docs.extend(t[i:i + block] for i in range(0, len(t) - block + 1, block))
    events = []
    text = {}
    for i, t in enumerate(docs):
        cid = i + 1
        text[cid] = " ".join(t)
        events.append(dict(g=cid, article=f"block-{cid}", ordinal=0, version=0,
                           cid=cid, parent_cid=None))
    h = hashlib.sha256("\n".join(" ".join(t) for t in docs).encode()).hexdigest()
    manifest = dict(corpus="stdlib", files=len(files), blocks=len(docs), block_tokens=block,
                    token_corpus_sha256=h, python=sys.version.split()[0],
                    tokenizer=TOKEN_SOURCE, r247_reported_sha256=
                    "9e133ca3c6f8690da581898e10744ea3358930b4f1e9703f0727548c3e5ef2d2",
                    file_sha256=files)
    return Corpus("stdlib", events, text, manifest)


# ---------------------------------------------------------------- git holdout
GIT_SUFFIXES = (".py", ".md", ".json")


def load_git(repo, max_commits=260, per_commit=3):
    """Prospective holdout family: real commit history of a code repository."""
    repo = Path(repo)

    def run(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout

    commits = run("rev-list", "--reverse", "HEAD").split()
    if not commits:
        raise ValueError("no git history")
    step = max(1, len(commits) // max_commits)
    picked = commits[::step][:max_commits]
    events = []
    text = {}
    cids = {}
    per_file = {}
    g = 0
    for c in picked:
        names = [n for n in run("diff-tree", "--no-commit-id", "--name-only", "-r", c).split()
                 if n.endswith(GIT_SUFFIXES)][:per_commit]
        for name in names:
            blob = subprocess.run(["git", "-C", str(repo), "show", f"{c}:{name}"],
                                  capture_output=True).stdout
            if not blob or len(blob) > 400_000:
                continue
            canonical = " ".join(tokens(blob.decode("utf8", "replace")))
            if not canonical:
                continue
            cid = cids.get(canonical)
            if cid is None:
                cid = cids[canonical] = len(cids) + 1
                text[cid] = canonical
            g += 1
            parent = per_file.get(name)
            events.append(dict(g=g, article=name, ordinal=0, version=len(picked),
                               cid=cid, parent_cid=parent))
            per_file[name] = cid
    if not events:
        raise ValueError("empty git corpus")
    for i, e in enumerate(events, 1):
        e["g"] = i
    manifest = dict(corpus="git", repo=str(repo), commits_scanned=len(commits),
                    commits_used=len(picked), events=len(events),
                    unique_contents=len(text), suffixes=list(GIT_SUFFIXES),
                    sample_step=step, per_commit=per_commit)
    return Corpus("git", events, text, manifest)


# ---------------------------------------------------------------- query plans
def _salted(salt, s):
    return hashlib.sha256((salt + s).encode()).hexdigest()


def plan_queries(corpus, final_g, salt, n_per_class=40, rng_seed=248):
    """Salted phrase plan.  Classes are disjoint between dev and final salts."""
    import random
    active = corpus.ordered(final_g)
    rng = random.Random(rng_seed)
    docfreq = collections.Counter()
    for cid in active:
        for t in set(corpus.tokens_of(cid)):
            docfreq[t] += 1
    terms = sorted(docfreq)
    by_df = {}
    for t in terms:
        df = docfreq[t]
        bucket = 0 if df <= 3 else 1 if df <= 30 else 2 if df <= 300 else 3
        by_df.setdefault(bucket, []).append(t)
    plan = []
    for bucket, label in ((0, "rare"), (1, "mid"), (2, "frequent"), (3, "very_frequent")):
        pool = sorted(by_df.get(bucket, []), key=lambda t: _salted(salt, t))
        for t in pool[:n_per_class]:
            plan.append(dict(id=f"u1-{label}-{t}", terms=[t], cls=f"unigram_{label}"))
    # contiguous phrases of length 2..4 drawn from active documents
    made = 0
    tries = 0
    seen = set()
    while made < n_per_class * 3 and tries < n_per_class * 60:
        tries += 1
        cid = active[rng.randrange(len(active))]
        toks = corpus.tokens_of(cid)
        k = rng.choice([2, 3, 4])
        if len(toks) < k + 1:
            continue
        i = rng.randrange(len(toks) - k + 1)
        q = tuple(toks[i:i + k])
        key = (q, k)
        if key in seen:
            continue
        seen.add(key)
        plan.append(dict(id=f"p{k}-{i}-{abs(hash(q)) % 10**8}", terms=list(q),
                         cls=f"phrase_{k}", source_doc=cid, source_pos=i))
        made += 1
    # within-document but non-adjacent tuples: expected mostly negative
    made = 0
    tries = 0
    while made < n_per_class and tries < n_per_class * 40:
        tries += 1
        cid = active[rng.randrange(len(active))]
        toks = corpus.tokens_of(cid)
        k = rng.choice([2, 3])
        if len(toks) < 3 * k:
            continue
        idx = sorted(rng.sample(range(len(toks)), k))
        if any(b - a < 2 for a, b in zip(idx, idx[1:])):
            continue
        q = tuple(toks[i] for i in idx)
        if q in seen:
            continue
        seen.add(q)
        plan.append(dict(id=f"nc{k}-{abs(hash(q)) % 10**8}", terms=list(q), cls="nonadjacent",
                         source_doc=cid))
        made += 1
    # repeated terms and boundary conditions
    pool = sorted(terms, key=lambda t: _salted(salt + "rep", t))
    for t in pool[:16]:
        plan.append(dict(id=f"rep-{t}", terms=[t, t], cls="repeated_term"))
        plan.append(dict(id=f"rep3-{t}", terms=[t, t, t], cls="repeated_term"))
    for t in pool[16:32]:
        plan.append(dict(id=f"absent-{t}x", terms=[t, f"{t}zqx"], cls="absent_phrase"))
    return plan


def oracle_counts(corpus, index, plan, g):
    active = corpus.active(g)
    out = {}
    for item in plan:
        q = tuple(item["terms"])
        if any(t not in index.postings for t in q):
            out[item["id"]] = {}
            continue
        out[item["id"]] = index.count_phrase(q, active)
    return out


def freeze_manifest(path, payload):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    Path(path).write_text(body)
    return hashlib.sha256(body.encode()).hexdigest()
