"""R294: exact historical vocabulary and compressed term-lifetime metadata.

Why this module exists
----------------------
Every R251/R293 arm generates query candidates from a *head-revision* document
frequency index (`controls251._head_df_blob`).  That index is a superset filter
only for queries restricted to the head active set.  For an unfiltered
historical query a term that occurs exclusively in an earlier revision is
absent from the head index, so those arms return ``{}`` where the true count is
positive.  R293 measured 240 such mismatches on the git corpus and recorded
them as a semantic finding.

This module supplies the two structures Phase 3 asks for:

* an **exact historical DF index** -- term -> every content id where the term
  occurs anywhere in the archive, which is a sound superset filter for both the
  all-history and the active-set contracts (postings are the ground truth, the
  index only prunes);
* a **compressed term lifetime** -- for each term the maximal runs of versions
  in which it is present, from which first/last appearance, number of runs,
  head presence and historical-only / head-only / deleted-then-reused status are
  derived without scanning.

Term lifetimes are serialised in three interchangeable encodings (runs, bitmap,
delta list) so the container-selection stage can choose per term, and every
encoding is charged.

The vocabulary never filters a query with a head-only statistic: the only
filter used at query time is membership in the term's *historical* document
set, plus an optional explicit ``active`` restriction supplied by the caller.
"""
from __future__ import annotations

import collections
import hashlib

import qcodec as Q
import transport as T

import containers as C

LIFETIME_MODES = ("runs", "bitmap", "deltas")


class HistVocab:
    def __init__(self, lifetime_mode="runs"):
        self.lifetime_mode = lifetime_mode
        self.lexicon = {}
        self.postings = {}          # term -> sorted tuple of content ids
        self.one_runs = {}          # term -> [(start_version_index, length), ...]
        self.bytes = collections.Counter()
        self.build_seconds = 0.0
        self.versions = 0

    # ---------------------------------------------------------------- build
    def build(self, corpus, g):
        import time
        t0 = time.perf_counter()
        v_cid = [e["cid"] for e in corpus.events[:g]]
        self.versions = len(v_cid)
        postings = collections.defaultdict(set)
        runs = collections.defaultdict(list)
        for i, cid in enumerate(v_cid):
            for term in set(corpus.tokens_of(cid)):
                postings[term].add(cid)
                rl = runs[term]
                if rl and rl[-1][0] + rl[-1][1] == i:
                    rl[-1] = (rl[-1][0], rl[-1][1] + 1)
                else:
                    rl.append((i, 1))
        terms = sorted(postings)
        self.lexicon = {t: i + 1 for i, t in enumerate(terms)}
        self.postings = {t: tuple(sorted(v)) for t, v in postings.items()}
        self.one_runs = {t: runs[t] for t in terms}
        self.bytes["lexicon"] = len(("\n".join(terms) + "\n").encode("utf8"))
        self.bytes["hist_df"] = len(self.hist_df_blob())
        self.bytes["lifetime"] = len(self.lifetime_blob(self.lifetime_mode))
        self.build_seconds = time.perf_counter() - t0
        return self

    # ------------------------------------------------------- DF index (exact)
    def hist_df_blob(self) -> bytes:
        """Packed term -> content-id lists over the whole archive."""
        recs = {self.lexicon[t]: list(cids) for t, cids in self.postings.items()}
        return Q.pack(T.pack_records(recs))

    def hist_index(self) -> dict:
        return {self.lexicon[t]: set(cids) for t, cids in self.postings.items()}

    def head_df(self, corpus, g) -> dict:
        """Head-only DF, retained *only* to reproduce the R251/R293 defect."""
        head = corpus.active(g)
        out = collections.defaultdict(set)
        for t, cids in self.postings.items():
            tid = self.lexicon[t]
            for cid in cids:
                if cid in head:
                    out[tid].add(cid)
        return out

    # ------------------------------------------------------- term lifetimes
    def lifetime_blob(self, mode="runs") -> bytes:
        out = bytearray()
        Q.put_varint(out, len(self.lexicon))
        if mode == "runs":
            for t in sorted(self.lexicon):
                rl = self.one_runs[t]
                Q.put_varint(out, len(rl))
                prev_end = -1
                for start, ln in rl:
                    Q.put_varint(out, start - prev_end - 1)
                    Q.put_varint(out, ln)
                    prev_end = start + ln - 1
        elif mode == "bitmap":
            for t in sorted(self.lexicon):
                out += self._bitmap_of(t)
        elif mode == "deltas":
            for t in sorted(self.lexicon):
                starts = [s for s, _l in self.one_runs[t]]
                Q.put_varint(out, len(starts))
                prev = -1
                for s in starts:
                    Q.put_varint(out, s - prev - 1)
                    prev = s
        else:
            raise ValueError(mode)
        return bytes(out)

    def _bitmap_of(self, term) -> bytes:
        words = [0] * ((self.versions + 63) // 64)
        for start, ln in self.one_runs[term]:
            for v in range(start, start + ln):
                words[v >> 6] |= 1 << (v & 63)
        return b"".join(w.to_bytes(8, "little") for w in words)

    def lifetime_bytes_by_mode(self) -> dict:
        return {m: len(self.lifetime_blob(m)) for m in LIFETIME_MODES}

    def meta(self, term) -> dict:
        rl = self.one_runs[term]
        v = self.versions
        head_present = any(s + ln == v for s, ln in rl)
        first = rl[0][0] if rl else -1
        last = (rl[-1][0] + rl[-1][1] - 1) if rl else -1
        return {
            "term": term, "df_hist": len(self.postings[term]),
            "runs": len(rl), "first_version": first, "last_version": last,
            "versions_present": sum(ln for _s, ln in rl),
            "head_present": head_present,
            "reappears": len(rl) > 1,
            "historical_only": (not head_present) and last != -1,
            "head_only": head_present and first == v - 1,
            "deleted_then_absent": (not head_present) and rl != [],
        }

    def temporal_document_frequency(self, term) -> list:
        """Per-version presence multiplicity (0/1 for single-document versions)."""
        vec = [0] * self.versions
        for start, ln in self.one_runs[term]:
            for v in range(start, start + ln):
                vec[v] = 1
        return vec

    # ---------------------------------------------------------------- query
    def candidates(self, terms, active=None):
        if any(t not in self.postings for t in terms):
            return set()
        cands = None
        for t in terms:
            s = set(self.postings[t])
            cands = s if cands is None else (cands & s)
            if not cands:
                return set()
        if active is not None:
            cands &= active
        return cands

    # ---------------------------------------------------------------- digest
    def digest(self) -> str:
        h = hashlib.sha256()
        for t in sorted(self.lexicon):
            h.update(t.encode())
            h.update(b"|")
            h.update(",".join(str(c) for c in self.postings[t]).encode())
            h.update(b"|")
            h.update(",".join(f"{s}+{l}" for s, l in self.one_runs[t]).encode())
            h.update(b"\n")
        return h.hexdigest()

    # -------------------------------------------------- compressed lifetime
    def lifetime_container_bytes(self) -> dict:
        """Per-term container choice for the lifetime vector itself (A/B/C/E)."""
        comp = collections.Counter()
        picks = collections.Counter()
        for t in sorted(self.lexicon):
            starts = [s for s, _l in self.one_runs[t]]
            if not starts:
                continue
            kind = C.choose(starts, self.versions, ("singleton", "packed", "bitmap",
                                                    "run", "gapvar", "eliasfano"))
            n = len(C.ENCODERS[kind](starts, self.versions))
            comp[kind] += n
            picks[kind] += 1
        return {"bytes_by_kind": dict(comp), "picks": dict(picks),
                "total": sum(comp.values())}


def attach_historical_index(arm, vocab: HistVocab, charge=True) -> dict:
    """Give an R251/R293 arm the exact historical DF index instead of head_df.

    Only the candidate filter is replaced; the posting kernel, the archive and
    every other charged structure are untouched.  The head index bytes the arm
    had already charged are refunded and the historical index is charged instead,
    so the comparison isolates the semantic repair.
    """
    head_bytes = arm.bytes.get("head_df", 0)
    arm._head_index = vocab.hist_index()
    if charge:
        arm.bytes["head_df"] = 0
        arm.bytes["hist_df"] = vocab.bytes["hist_df"]
        arm.bytes["archive_total"] = (arm.bytes.get("archive_total", 0)
                                      - head_bytes + vocab.bytes["hist_df"])
    return {"head_df_refunded": head_bytes, "hist_df_charged": vocab.bytes["hist_df"]}


def lifetime_summary(vocab: HistVocab, limit=12) -> dict:
    metas = [vocab.meta(t) for t in vocab.lexicon]
    hist_only = [m for m in metas if m["historical_only"]]
    head_only = [m for m in metas if m["head_only"]]
    reappear = [m for m in metas if m["reappears"] and m["head_present"]]
    deleted = [m for m in metas if m["historical_only"]]
    def top(rows, key):
        return sorted(rows, key=lambda r: -r[key])[:limit]
    return {
        "terms": len(metas),
        "historical_only_terms": len(hist_only),
        "head_only_terms": len(head_only),
        "reappearing_terms": len(reappear),
        "missing_at_head_terms": len(deleted),
        "examples": {
            "historical_only": top(hist_only, "df_hist"),
            "head_only": top(head_only, "df_hist"),
            "reappearing": top(reappear, "runs"),
        },
        "lifetime_bytes_by_mode": vocab.lifetime_bytes_by_mode(),
        "lifetime_containers": vocab.lifetime_container_bytes(),
        "built_seconds": round(vocab.build_seconds, 3),
        "digest": vocab.digest()[:16],
    }
