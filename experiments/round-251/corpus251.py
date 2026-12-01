"""R251 corpora: historical revisions with the original bytes retained.

The R248 loader kept only the canonical token string, so "byte exact source
reconstruction" could only ever mean "exact over the canonical form".  This loader
keeps the original bytes as the source object and derives positions from tokens
found in those bytes, so a normalized token match can be checked against byte
equality instead of assumed (the R165/R169 warning).

``spans(cid)`` gives, for every token position, the byte range of that token in the
original text.  Reconstruction is exact when the rebuilt byte string equals
``raw[cid]``.
"""
import collections
import hashlib
import re
import sqlite3
import subprocess
from pathlib import Path

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*|\d+")
AP_SOURCE_SHA = "005cf42b35f6b42700e16bf69d9a9e7cbd541d74faa0cd3b4c5b666e5c319e1e"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return h.hexdigest()


class ByteCorpus:
    """``tokens_of`` and ``spans`` are both derived from ``raw``."""

    def __init__(self, name, events, raw, manifest):
        self.name = name
        self.events = events
        self.raw = raw                      # cid -> bytes (the source object)
        self.manifest = manifest
        self._tok = {}
        self._span = {}
        self.heads = []
        cur = {}
        for e in events:
            cur[e["article"]] = e["cid"]
            self.heads.append(dict(cur))
        for cid, data in raw.items():
            text = data.decode("utf8")
            toks, spans = [], []
            for m in TOKEN_RE.finditer(text):
                toks.append(m.group().lower())
                spans.append((m.start(), m.end()))
            self._tok[cid] = toks
            self._span[cid] = spans
            if len(spans) != len(toks):
                raise ValueError("span/token mismatch")
        self.lengths = {cid: len(t) for cid, t in self._tok.items()}

    def tokens_of(self, cid):
        return self._tok[cid]

    def spans(self, cid):
        return self._span[cid]

    def text_of(self, cid):
        return self.raw[cid].decode("utf8")

    def ordered(self, g):
        return sorted(self.heads[g - 1].values())

    def active(self, g):
        return set(self.heads[g - 1].values())

    def cids(self, g):
        """Every content id reachable up to revision g (the temporal archive set)."""
        return sorted({e["cid"] for e in self.events[:g]})

    def parent_of(self):
        out = {}
        for e in self.events:
            if e["parent_cid"] is not None and e["parent_cid"] != e["cid"]:
                out.setdefault(e["cid"], e["parent_cid"])
        return out

    def content_sha(self):
        h = hashlib.sha256()
        for e in self.events:
            h.update(f"{e['article']}|{e['ordinal']}|{e['cid']}|{e['parent_cid']}\n".encode())
        for cid in sorted(self.raw):
            h.update(f"{cid}:{hashlib.sha256(self.raw[cid]).hexdigest()}\n".encode())
        return h.hexdigest()


# ---------------------------------------------------------------- AP cohort
def load_ap(db_path, target_revisions, salt="CDG-R138-query-v1|"):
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
        histories.append((str(a), [(v, "\n".join(m[i] for i in sorted(m)))
                                   for v, m in sorted(versions.items())]))
    db.close()
    events = []
    raw = {}
    cids = {}
    maxlen = max(len(vs) for _, vs in histories)
    g = 0
    per_article = {}
    for ordinal in range(maxlen):
        for a, vs in histories:
            if ordinal >= len(vs):
                continue
            v, text = vs[ordinal]
            g += 1
            key = "\x00".join(TOKEN_RE.findall(text.lower()))
            cid = cids.get(key)
            if cid is None:
                cid = cids[key] = len(cids) + 1
                # The frozen cohort stores sentences without their original spacing;
                # the source object is therefore the newline-joined sentence text,
                # kept verbatim rather than re-joined from tokens.
                raw[cid] = text.encode("utf8")
            parent = per_article.get(a)
            events.append(dict(g=g, article=a, ordinal=ordinal, version=v,
                               cid=cid, parent_cid=parent))
            per_article[a] = cid
    manifest = dict(corpus="ap", source_sha256=AP_SOURCE_SHA, selection_salt=salt,
                    requested_revisions=target_revisions, revisions=len(events),
                    articles=len(histories), unique_contents=len(raw),
                    source_object="upstream sentence text, newline joined, verbatim",
                    provenance="synthetic SHA1 upstream identity; no Git history")
    return ByteCorpus("ap", events, raw, manifest)


# ---------------------------------------------------------------- git family
GIT_SUFFIXES = (".py", ".md", ".json")


def load_git(repo, max_commits=240, per_commit=3):
    repo = Path(repo)

    def run(*a):
        return subprocess.run(["git", "-C", str(repo), *a], capture_output=True, text=True).stdout

    commits = run("rev-list", "--reverse", "HEAD").split()
    if not commits:
        raise ValueError("no git history")
    step = max(1, len(commits) // max_commits)
    picked = commits[::step][:max_commits]
    events = []
    raw = {}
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
            text = blob.decode("utf8", "replace")
            toks = TOKEN_RE.findall(text.lower())
            if not toks:
                continue
            key = hashlib.sha256(blob).digest()
            cid = cids.get(key)
            if cid is None:
                cid = cids[key] = len(cids) + 1
                raw[cid] = blob
            g += 1
            parent = per_file.get(name)
            events.append(dict(g=g, article=name, ordinal=0, version=len(picked),
                               cid=cid, parent_cid=parent))
            per_file[name] = cid
    if not events:
        raise ValueError("empty git corpus")
    for i, e in enumerate(events, 1):
        e["g"] = i
    manifest = dict(corpus="git", repo=str(repo), commits_used=len(picked),
                    events=len(events), unique_contents=len(raw),
                    suffixes=list(GIT_SUFFIXES), source_object="raw blob bytes",
                    sample_step=step, per_commit=per_commit)
    return ByteCorpus("git", events, raw, manifest)


# ---------------------------------------------------------------- stdlib pilot
def load_stdlib(n_files=60, block=256):
    import sysconfig
    root = Path(sysconfig.get_path("stdlib"))
    docs = []
    for f in sorted(root.glob("*.py"))[:n_files]:
        text = f.read_text(errors="replace")
        toks = TOKEN_RE.findall(text.lower())
        for i in range(0, len(toks) - block + 1, block):
            docs.append(" ".join(toks[i:i + block]))
    events = []
    raw = {}
    for i, t in enumerate(docs):
        cid = i + 1
        raw[cid] = t.encode("utf8")
        events.append(dict(g=cid, article=f"block-{cid}", ordinal=0, version=0,
                           cid=cid, parent_cid=None))
    h = hashlib.sha256(b"\n".join(raw[c] for c in sorted(raw))).hexdigest()
    manifest = dict(corpus="stdlib", blocks=len(docs), block_tokens=block,
                    token_corpus_sha256=h, source_object="canonical token block")
    return ByteCorpus("stdlib", events, raw, manifest)


# ---------------------------------------------------------------- query plans
def _salted(salt, s):
    return hashlib.sha256((salt + s).encode()).hexdigest()


SALT_DEV = "CDG-R251-dev-v1|"
SALT_FINAL = "CDG-R251-final-v1|"


def plan_queries(corpus, g, salt, n_per_class=24, rng_seed=251):
    """Salted phrase plan with the adversarial classes Phase D requires."""
    import random
    active = corpus.ordered(g)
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
    made = tries = 0
    seen = set()
    while made < n_per_class * 3 and tries < n_per_class * 80:
        tries += 1
        cid = active[rng.randrange(len(active))]
        toks = corpus.tokens_of(cid)
        k = rng.choice([2, 3, 4])
        if len(toks) < k + 1:
            continue
        i = rng.randrange(len(toks) - k + 1)
        q = tuple(toks[i:i + k])
        if (q, k) in seen:
            continue
        seen.add((q, k))
        plan.append(dict(id=f"p{k}-{i}-{abs(hash(q)) % 10**8}", terms=list(q),
                         cls=f"phrase_{k}", source_doc=cid, source_pos=i))
        made += 1
    made = tries = 0
    while made < n_per_class and tries < n_per_class * 60:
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
        plan.append(dict(id=f"nc{k}-{abs(hash(q)) % 10**8}", terms=list(q),
                         cls="nonadjacent", source_doc=cid))
        made += 1
    pool = sorted(terms, key=lambda t: _salted(salt + "rep", t))
    for t in pool[:12]:
        plan.append(dict(id=f"rep2-{t}", terms=[t, t], cls="repeated_term"))
        plan.append(dict(id=f"rep3-{t}", terms=[t, t, t], cls="repeated_term"))
    for t in pool[12:24]:
        plan.append(dict(id=f"absent-{t}x", terms=[t, f"{t}zqx"], cls="absent_phrase"))
    # overlapping occurrences: a term repeated adjacently, e.g. ("a","a") where
    # "a a a" yields two overlapping matches.
    made = 0
    for t in pool[:24]:
        if made >= 12:
            break
        q = [t, t]
        if any(corpus.tokens_of(c)[i:i + 3] == [t, t, t]
               for c in active[:40] for i in range(max(0, len(corpus.tokens_of(c)) - 2))):
            plan.append(dict(id=f"ovl-{t}", terms=q, cls="overlapping"))
            made += 1
    return plan


def freeze_manifest(path, payload):
    import json
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    Path(path).write_text(body)
    return hashlib.sha256(body.encode()).hexdigest()
