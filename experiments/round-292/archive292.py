"""R292: one self-contained historical archive, and a reader that needs nothing
from construction time.

What the archive retains (all of it charged, none of it assumed):

``catalog``   path, reference id, per-revision commit, date, raw sha256, raw byte
              length and token length, tokenizer identity.
``sources``   the exact bytes of every revision *and* of the reference, each
              framed by the one project codec.
``dict``      the token dictionary (front-coded, ids in lexicographic order) that
              every token-id representation depends on.
``refpos``    the reference occurrence index: gap-encoded positions per token id.
``dual<m>``   the sparse secondary dual plan for each supported phrase length,
              in the R290 fail-closed container (``plan2``), bound to the
              reference id and the tokenizer.
``primary``   one primary-context representation (grouped sparse by default),
              token ids, decoded only through its own payload.

The reader opens the blob, verifies the per-section digests and the body digest,
decodes the dictionary and the reference index, and answers exact phrase counts
with an exact source-scan fallback for unsupported lengths.  It never imports a
build-side object: ``Archive.open(blob)`` is the only entry point.

Costs are reported separately: archive-open time (parse + verify + decode the
shared lookups), reconstruction time (decoding a secondary plan and a primary
representation), and per-query stage times.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (HERE, HERE.parent / "round-290", HERE.parent / "round-268",
           HERE.parent / "round-251"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import algebra as A  # noqa: E402
import common292 as C  # noqa: E402
import plan2 as P2  # noqa: E402
import primary292 as PR2  # noqa: E402
import qcodec as Q  # noqa: E402
import sparse as S  # noqa: E402

MAGIC = b"CDGA"
FORMAT = "cdg-archive"
VERSION = 1
SENT_LOW_ID = PR2.SENT_LOW_ID
SENT_HIGH_ID = PR2.SENT_HIGH_ID


# ------------------------------------------------------------------ encoders
def enc_front_coded_tokens(tokens):
    body = bytearray()
    Q.put_varint(body, len(tokens))
    prev = ""
    for t in tokens:
        shared = 0
        limit = min(len(prev), len(t))
        while shared < limit and prev[shared] == t[shared]:
            shared += 1
        Q.put_varint(body, shared)
        Q.put_varint(body, len(t) - shared)
        body += t[shared:].encode()
        prev = t
    return bytes(body)


def dec_front_coded_tokens(body):
    i = 0
    n, i = Q.get_varint(body, i)
    out = []
    prev = ""
    for _ in range(n):
        shared, i = Q.get_varint(body, i)
        k, i = Q.get_varint(body, i)
        t = prev[:shared] + body[i:i + k].decode()
        i += k
        out.append(t)
        prev = t
    return out


def enc_positions(lists):
    body = bytearray()
    Q.put_varint(body, len(lists))
    for tid, ps in lists:
        Q.put_varint(body, tid)
        Q.put_varint(body, len(ps))
        prev = -1
        for p in ps:
            Q.put_varint(body, p - prev - 1)
            prev = p
    return bytes(body)


def dec_positions(body):
    i = 0
    n, i = Q.get_varint(body, i)
    out = {}
    for _ in range(n):
        tid, i = Q.get_varint(body, i)
        k, i = Q.get_varint(body, i)
        ps = []
        cur = -1
        for _j in range(k):
            d, i = Q.get_varint(body, i)
            cur += d + 1
            ps.append(cur)
        out[tid] = ps
    return out


# ------------------------------------------------------------------ build
def build(hist, lengths=(1, 2, 4, 8), L=8, primary_kind="G", primary_payload=None,
          base_sections=None):
    """Serialize one self-contained archive.

    ``base_sections`` reuses an already built catalog/source/dictionary/
    reference/dual set and replaces only the primary section, so comparing two
    primary arms is a like-for-like repack rather than two different builds.
    """
    docs = [v["tokens"] for v in hist["versions"]]
    raws = [v["raw"] for v in hist["versions"]] + [hist["ref_raw"]]
    reference = hist["reference_tokens"]
    vocab = sorted({t for d in docs + [reference] for t in d})
    ids = {t: i for i, t in enumerate(vocab)}
    if base_sections is not None:
        sections = dict(base_sections)
        sections["primary"] = primary_payload
        return _finish(hist, sections, lengths, L, primary_kind, {}, len(vocab))
    sections = {}
    build_info = {}

    catalog = {
        "path": hist["path"],
        "ref_id": hist["ref_id"],
        "tokenizer": C.TOKENIZER,
        "reference_tokens": len(reference),
        "first_date": hist["first_date"],
        "last_date": hist["last_date"],
        "active_version": len(docs) - 1,
        "versions": [{"commit": v["commit"], "date": v.get("date"),
                      "raw_sha256": hashlib.sha256(v["raw"]).hexdigest(),
                      "raw_bytes": len(v["raw"]), "tokens": len(v["tokens"]),
                      "intervals": len(v["intervals"])}
                     for v in hist["versions"]],
    }
    sections["catalog"] = Q.pack(json.dumps(catalog, sort_keys=True,
                                           separators=(",", ":")).encode())

    body = bytearray()
    Q.put_varint(body, len(raws))
    for raw in raws:
        frame = Q.pack(raw)
        Q.put_varint(body, len(frame))
        body += frame
    sections["sources"] = Q.pack(bytes(body))

    sections["dict"] = Q.pack(enc_front_coded_tokens(vocab))

    pos = {}
    for i, t in enumerate(reference):
        pos.setdefault(t, []).append(i)
    sections["refpos"] = Q.pack(enc_positions(sorted((ids[t], ps)
                                                     for t, ps in pos.items())))

    t0 = time.perf_counter()
    for m in lengths:
        rows = [A.endpoint_row(v["intervals"], m) for v in hist["versions"]]
        plan = A.DualPlan.build(rows, m, len(reference))
        sk = S.SparseKernel.from_dense(plan.slabs, plan.vec_ids, plan.diffs,
                                       plan.n_versions, m, len(reference))
        stored, _b, _h, _bl = P2.bytes_of(sk, hist["ref_id"], C.TOKENIZER)
        sections[f"dual{m}"] = stored
    build_info["dual_seconds"] = time.perf_counter() - t0

    payloads = None
    if primary_payload is None:
        t0 = time.perf_counter()
        payloads, info = PR2.build_all(hist, L, lengths, ids)
        build_info["primary_seconds"] = time.perf_counter() - t0
        build_info.update(info)
        primary_payload = payloads[primary_kind]
    sections["primary"] = primary_payload
    out = _finish(hist, sections, lengths, L, primary_kind, build_info, len(vocab))
    out["primary_payloads"] = payloads
    return out


def _finish(hist, sections, lengths, L, primary_kind, build_info, n_vocab):
    header = {
        "format": FORMAT, "version": VERSION,
        "tokenizer": C.TOKENIZER, "tokenizer_regex": C.TOKEN_RE.pattern,
        "path": hist["path"], "ref_id": hist["ref_id"],
        "n_ref": len(hist["reference_tokens"]),
        "versions": len(hist["versions"]),
        "lengths": list(lengths), "L": L, "primary_kind": primary_kind,
        "codec": "qcodec/zstd3", "fallback": "exact source scan",
        "dictionary_tokens": n_vocab,
        "sections": {name: {"bytes": len(blob),
                            "sha256": hashlib.sha256(blob).hexdigest()}
                     for name, blob in sorted(sections.items())},
    }
    # integrity covers the section bodies only, so it stays stable when the
    # header is repacked (per-section digests live in the header itself)
    header["integrity"] = {"sections_sha256": body_digest(sections)}
    blob = pack(header, sections)
    return {"blob": blob,
            "sections": sections,
            "section_bytes": {k: len(v) for k, v in sorted(sections.items())},
            "total_bytes": len(blob),
            "build": build_info,
            "header": header}


def body_digest(sections):
    h = hashlib.sha256()
    for name in sorted(sections):
        h.update(name.encode())
        h.update(b"\0")
        h.update(hashlib.sha256(sections[name]).digest())
    return h.hexdigest()


def pack(header, sections):
    hb = json.dumps(header, sort_keys=True, separators=(",", ":")).encode()
    out = bytearray(MAGIC)
    Q.put_varint(out, VERSION)
    Q.put_varint(out, len(hb))
    out += hb
    Q.put_varint(out, len(sections))
    for name in sorted(sections):
        nb = name.encode()
        Q.put_varint(out, len(nb))
        out += nb
        Q.put_varint(out, len(sections[name]))
        out += sections[name]
    return bytes(out)


# ------------------------------------------------------------------ reader
class Archive:
    """Reader over one archive blob.  Holds no construction-time reference."""

    def __init__(self, header, sections):
        self.header = header
        self.sections = sections
        self.V = header["versions"]
        self.n_ref = header["n_ref"]
        self.lengths = tuple(header["lengths"])
        self.L = header["L"]
        self._tokens = dec_front_coded_tokens(Q.unpack(sections["dict"])[0])
        self._ids = {t: i for i, t in enumerate(self._tokens)}
        self._pos = dec_positions(Q.unpack(sections["refpos"])[0])
        self._dual = {}
        self._primary = None
        self._sources = None
        self._catalog = None
        self.reconstruction_seconds = 0.0

    @classmethod
    def open(cls, blob):
        t0 = time.perf_counter()
        if blob[:4] != MAGIC:
            raise ValueError("bad archive magic")
        i = 4
        ver, i = Q.get_varint(blob, i)
        if ver != VERSION:
            raise ValueError("unsupported archive version %d" % ver)
        hl, i = Q.get_varint(blob, i)
        header = json.loads(blob[i:i + hl].decode())
        i += hl
        n, i = Q.get_varint(blob, i)
        sections = {}
        for _ in range(n):
            nl, i = Q.get_varint(blob, i)
            name = blob[i:i + nl].decode()
            i += nl
            bl, i = Q.get_varint(blob, i)
            data = blob[i:i + bl]
            i += bl
            if len(data) != bl:
                raise ValueError("truncated section %s" % name)
            got = hashlib.sha256(data).hexdigest()
            if got != header["sections"][name]["sha256"]:
                raise ValueError("section digest mismatch: %s" % name)
            sections[name] = data
        if i != len(blob):
            raise ValueError("trailing bytes after archive sections")
        if header.get("integrity", {}).get("sections_sha256") != \
                body_digest(sections):
            raise ValueError("archive body digest mismatch")
        obj = cls(header, sections)
        obj.open_seconds = time.perf_counter() - t0
        obj.open_rss_mb = C.rss_mb()
        return obj

    # -- shared lookups ---------------------------------------------------
    def term_ids(self, phrase):
        out = []
        for t in phrase:
            tid = self._ids.get(t)
            if tid is None:
                return None
            out.append(tid)
        return out

    def ref_occ(self, phrase):
        """Reference starts of ``phrase``; exact via the stored position index."""
        ids = self.term_ids(phrase)
        if ids is None:
            return []
        lists = [self._pos.get(t) for t in ids]
        if any(l is None for l in lists):
            return []
        base = lists[0]
        out = []
        for i in base:
            ok = True
            for j, l in enumerate(lists[1:], 1):
                p = bisect.bisect_left(l, i + j)
                if p == len(l) or l[p] != i + j:
                    ok = False
                    break
            if ok:
                out.append(i)
        return out

    def secondary(self, m):
        if m not in self.lengths:
            return None
        plan = self._dual.get(m)
        if plan is None:
            t0 = time.perf_counter()
            stored = self.sections["dual%d" % m]
            plan, _meta = P2.decode(stored, expect_tokenizer=C.TOKENIZER,
                                    expect_ref_id=self.header["ref_id"])
            self._dual[m] = plan
            self.reconstruction_seconds += time.perf_counter() - t0
        return plan

    def primary(self):
        if self._primary is None:
            t0 = time.perf_counter()
            self._primary = PR2.decode_arm(self.header["primary_kind"],
                                           self.sections["primary"], self.V)
            self.reconstruction_seconds += time.perf_counter() - t0
        return self._primary

    def catalog(self):
        if self._catalog is None:
            self._catalog = json.loads(Q.unpack(self.sections["catalog"])[0])
        return self._catalog

    def sources(self):
        if self._sources is None:
            t0 = time.perf_counter()
            body, _ = Q.unpack(self.sections["sources"])
            i = 0
            n, i = Q.get_varint(body, i)
            out = []
            for _ in range(n):
                ln, i = Q.get_varint(body, i)
                out.append(Q.unpack(body[i:i + ln])[0])
                i += ln
            self._sources = out
            self.reconstruction_seconds += time.perf_counter() - t0
        return self._sources

    # -- query ------------------------------------------------------------
    def normalize(self, text):
        if isinstance(text, str):
            return C.tokenize(text)
        return list(text)

    def counts(self, phrase, stage=None):
        """Exact per-version counts, with per-stage seconds in ``stage``.

        ``phrase`` may be a query string (tokenized and resolved here) or a list
        of tokens.  Normalization is timed into ``stage['parse']``.
        """
        t_parse = time.perf_counter()
        phrase = self.normalize(phrase)
        ids = self.term_ids(phrase)
        parse = time.perf_counter() - t_parse
        if ids is None:
            if stage is not None:
                stage.update(parse=parse, ref=0.0, secondary=0.0, primary=0.0,
                             fallback=0.0, mode="absent")
            return [0] * self.V
        m = len(phrase)
        plan = self.secondary(m)
        if plan is None:
            t0 = time.perf_counter()
            got = self.fallback_counts(phrase)
            if stage is not None:
                stage.update(parse=parse, ref=0.0, secondary=0.0, primary=0.0,
                             fallback=time.perf_counter() - t0, mode="fallback")
            return got
        t0 = time.perf_counter()
        occ = self.ref_occ(phrase)
        t1 = time.perf_counter()
        sec, work = plan.count(occ)
        t2 = time.perf_counter()
        prim = self.primary().counts(ids)
        t3 = time.perf_counter()
        out = [a + b for a, b in zip(sec, prim)]
        if stage is not None:
            stage.update(parse=parse, ref=t1 - t0, secondary=t2 - t1,
                         primary=t3 - t2, combine=time.perf_counter() - t3,
                         work=work, mode="dual")
        return out

    def fallback_counts(self, phrase):
        """Exact source scan: decompress every revision and count occurrences."""
        srcs = self.sources()
        docs = [C.tokenize(raw.decode("utf8", "replace")) for raw in srcs]
        return C.Oracle(docs[:-1]).counts(phrase)

    def rank(self, phrase, domain=None, top_k=10):
        docs = domain if domain is not None else list(range(self.V))
        counts = self.counts(phrase)
        cat = self.catalog()
        lengths = [v["tokens"] for v in cat["versions"]]
        avg = sum(lengths[v] for v in docs) / max(1, len(docs))
        df = sum(1 for v in docs if counts[v])
        idf = __import__("math").log(1 + (len(docs) - df + 0.5) / (df + 0.5))
        k1, b = 1.2, 0.75
        scored = []
        for v in docs:
            tf = counts[v]
            if not tf:
                continue
            dl = lengths[v]
            score = idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / max(1.0, avg)))
            scored.append((-score, v))
        scored.sort()
        return [{"version": v, "commit": cat["versions"][v]["commit"],
                 "tf": counts[v], "score": -s} for s, v in scored[:top_k]]

    def reconstruct_reference_index(self):
        """Measured alternative to storing ``refpos``: rebuild it from sources."""
        t0 = time.perf_counter()
        raw = self.sources()[-1]
        toks = C.tokenize(raw.decode("utf8", "replace"))
        pos = {}
        for i, t in enumerate(toks):
            pos.setdefault(t, []).append(i)
        lists = sorted((self._ids[t], ps) for t, ps in pos.items())
        return {"seconds": time.perf_counter() - t0, "positions": len(toks),
                "bytes_if_stored": len(enc_positions(lists))}
