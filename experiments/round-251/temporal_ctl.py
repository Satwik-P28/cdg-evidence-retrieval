"""R251 Phase A: corrected temporal accounting for positional text snapshots.

R249 compared five layouts but gave compression to the correction layouts only, and
measured reconstruction cost for the final version only.  This module fixes both:

* every layout uses :mod:`qcodec`'s single codec, level and framing, so the only
  difference is the representation decision;
* every version is materialised and byte-compared, and the bytes read and the
  decompressor output are summed over *all* historical versions, together with the
  dependency depth each one pays;
* content-addressing charges its content keys, references charge their base
  pointer, dictionaries are charged once for the whole corpus, and bounded layouts
  fall back to an independent snapshot when a correction is larger than the
  snapshot it would replace or when a chain exceeds a read budget.

The unit is a version's positional representation, in two flavours:

``residue``  modular occupancy certificates (``13+19``, term mode, exact if tf<=8)
             exactly as R249 stored them.
``exact``    gap-coded exact position lists, one record per term.

The version blob is a *keyed* snapshot: sorted term ids with their records.  A
real archive stores per-term records, so a term insertion must not shift every
later record; R249's plain concatenation did, which inflated byte-level deltas.
"""
import collections

import qcodec as Q

LAYOUTS = ("full-raw", "full-comp", "dedup-raw", "dedup-comp", "xor-comp",
           "sparse-comp", "dict-comp", "ckpt", "record-delta")


# ---------------------------------------------------------------- representations
def records_of(toks, representation, mods, selection, term_ids):
    """Return ``{term: record_bytes}`` for one version."""
    pos = collections.defaultdict(list)
    for p, t in enumerate(toks):
        pos[t].append(p)
    out = {}
    for t, ps in pos.items():
        tid = term_ids[t]
        if representation == "residue":
            import rq_core as C
            if selection(len(ps)) == C.EXACT:
                body = C.encode_exact(ps)
            else:
                body = C.bitmask(ps, mods).to_bytes(C.mask_bytes(mods), "little")
        elif representation == "exact":
            body = _gap_varint(ps)
        else:
            raise ValueError(representation)
        out[tid] = body
    return out


def _gap_varint(ps):
    out = bytearray()
    last = 0
    for p in ps:
        Q.put_varint(out, p - last)
        last = p
    return bytes(out)


def snapshot_blob(records):
    """Keyed serialization: sorted term ids, per-record lengths, records."""
    out = bytearray()
    Q.put_varint(out, len(records))
    ids = sorted(records)
    prev = 0
    for tid in ids:
        Q.put_varint(out, tid - prev)
        prev = tid
        Q.put_varint(out, len(records[tid]))
    for tid in ids:
        out += records[tid]
    return bytes(out)


def parse_snapshot(body):
    n, i = Q.get_varint(body, 0)
    ids = []
    lens = []
    prev = 0
    for _ in range(n):
        d, i = Q.get_varint(body, i)
        prev += d
        ids.append(prev)
        ln, i = Q.get_varint(body, i)
        lens.append(ln)
    recs = {}
    for tid, ln in zip(ids, lens):
        if i + ln > len(body):
            raise ValueError("snapshot overflow")
        recs[tid] = body[i:i + ln]
        i += ln
    if i != len(body):
        raise ValueError("snapshot length mismatch")
    return recs


# ---------------------------------------------------------------- byte-level diffs
def xor_bytes(a, b):
    if len(a) != len(b):
        return None
    return bytes(x ^ y for x, y in zip(a, b))


def sparse_diff(a, b):
    if len(a) != len(b):
        return None
    out = bytearray()
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            Q.put_varint(out, i)
            out.append(y)
    return bytes(out)


def sparse_apply(base, diff):
    out = bytearray(base)
    i = 0
    while i < len(diff):
        p, i = Q.get_varint(diff, i)
        if p >= len(out) or i >= len(diff):
            raise ValueError("sparse correction overflow")
        out[p] = diff[i]
        i += 1
    return bytes(out)


def xor_apply(base, diff):
    if len(base) != len(diff):
        raise ValueError("xor length mismatch")
    return bytes(x ^ y for x, y in zip(base, diff))


# ---------------------------------------------------------------- layouts
class Layout:
    """One temporal layout over a version series.

    ``encode`` returns ``(records, store, dictionary_owner)`` where each record is
    ``dict(kind, body, base=None)`` in version order.  ``body`` is already framed.
    """

    NAME_BYTES = 1          # kind flag, charged in every layout
    LEN_BYTES = 2           # varint length, charged in every layout
    REF_BYTES = 2           # base reference, charged where a layout has one
    KEY_BYTES = 8           # content key for a content-addressed store

    def __init__(self, name, codec=None, checkpoint=4, max_depth=8, read_budget=None):
        self.name = name
        self.codec = codec or Q
        self.checkpoint = checkpoint
        self.max_depth = max_depth
        self.read_budget = read_budget

    # -- encoding ---------------------------------------------------------
    def encode(self, blobs, records):
        n = len(blobs)
        recs = []
        store = []
        if self.name == "full-raw":
            for b in blobs:
                recs.append(dict(kind="full", body=self.codec.pack_raw(b)))
        elif self.name == "full-comp":
            for b in blobs:
                recs.append(dict(kind="full", body=self.codec.pack(b)))
        elif self.name in ("dedup-raw", "dedup-comp"):
            seen = {}
            for b in blobs:
                idx = seen.get(b)
                if idx is None:
                    idx = len(store)
                    seen[b] = idx
                    body = (self.codec.pack_raw(b) if self.name == "dedup-raw"
                            else self.codec.pack(b))
                    store.append(dict(key=_key(b), body=body))
                recs.append(dict(kind="ref", idx=idx))
        elif self.name == "dict-comp":
            for b in blobs:
                recs.append(dict(kind="full", body=self.codec.pack(b)))
        elif self.name == "xor-comp":
            for i, b in enumerate(blobs):
                if i == 0:
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                    continue
                d = xor_bytes(blobs[i - 1], b)
                if d is None:
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                else:
                    recs.append(dict(kind="xor", base=i - 1, body=self.codec.pack(d)))
        elif self.name == "sparse-comp":
            for i, b in enumerate(blobs):
                if i == 0:
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                    continue
                d = sparse_diff(blobs[i - 1], b)
                if d is None:
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                else:
                    recs.append(dict(kind="sparse", base=i - 1, body=self.codec.pack(d)))
        elif self.name == "ckpt":
            for i, b in enumerate(blobs):
                if i == 0 or i % self.checkpoint == 0:
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                    continue
                d = sparse_diff(blobs[i - 1], b)
                if d is None or not self._delta_pays(d, b, i, recs):
                    recs.append(dict(kind="full", body=self.codec.pack(b)))
                else:
                    recs.append(dict(kind="sparse", base=i - 1, body=self.codec.pack(d)))
        elif self.name == "record-delta":
            # Keyed record-level corrections: only changed, added and deleted term
            # records are stored, so a term insertion does not shift other records.
            prev = None
            for i, rec in enumerate(records):
                blob = blobs[i]
                if prev is None:
                    recs.append(dict(kind="full", body=self.codec.pack(blob)))
                else:
                    d = _record_delta(prev, rec)
                    if d is None:
                        recs.append(dict(kind="full", body=self.codec.pack(blob)))
                    else:
                        recs.append(dict(kind="rdelta", base=i - 1,
                                         body=self.codec.pack(d)))
                prev = rec
        else:
            raise ValueError(self.name)
        return recs, store

    def _delta_pays(self, delta, blob, i, recs):
        """Bounded policy: keep the snapshot instead of a costly correction."""
        if len(delta) >= len(blob):
            return False
        chain = 1
        j = i - 1
        while j >= 0 and recs[j]["kind"] != "full":
            chain += 1
            j -= 1
        if chain > self.max_depth:
            return False
        if self.read_budget is not None:
            cost = len(delta) + self.NAME_BYTES + self.LEN_BYTES + self.REF_BYTES
            j = i - 1
            while j >= 0:
                cost += len(recs[j]["body"]) + self.LEN_BYTES
                if recs[j]["kind"] == "full":
                    break
                cost += self.NAME_BYTES + self.REF_BYTES
                j -= 1
            if cost > self.read_budget:
                return False
        return True

    # -- decoding ---------------------------------------------------------
    def materialize(self, recs, store, i):
        """Return ``(blob, bytes_read, decompressor_output, depth)``."""
        rec = recs[i]
        kind = rec["kind"]
        rb = 0
        dec = 0
        depth = 0
        if kind == "full":
            body, d = self.codec.unpack(rec["body"])
            return body, len(rec["body"]) + self.LEN_BYTES, d, 0
        if kind == "ref":
            item = store[rec["idx"]]
            body, d = self.codec.unpack(item["body"])
            return (body, len(item["body"]) + self.LEN_BYTES + self.REF_BYTES +
                    self.KEY_BYTES, d, 0)
        chain = []
        j = i
        while True:
            r = recs[j]
            chain.append(r)
            if r["kind"] == "full":
                break
            if j == 0:
                raise ValueError("correction chain without a base")
            j -= 1
        base, d = self.codec.unpack(chain[-1]["body"])
        rb += len(chain[-1]["body"]) + self.LEN_BYTES + self.NAME_BYTES
        dec += d
        if chain[0]["kind"] == "rdelta":
            # record-level chain: apply each delta onto the base record map
            cur = parse_snapshot(base)
            for r in list(reversed(chain))[1:]:
                dbody, d2 = self.codec.unpack(r["body"])
                rb += len(r["body"]) + self.LEN_BYTES + self.NAME_BYTES + self.REF_BYTES
                dec += d2
                depth += 1
                cur = _record_delta_apply(cur, dbody)
            return snapshot_blob(cur), rb, dec, depth
        for r in list(reversed(chain))[1:]:
            dbody, d2 = self.codec.unpack(r["body"])
            rb += len(r["body"]) + self.LEN_BYTES + self.NAME_BYTES + self.REF_BYTES
            dec += d2
            depth += 1
            base = (xor_apply(base, dbody) if r["kind"] == "xor"
                    else sparse_apply(base, dbody))
        return base, rb, dec, depth

    # -- accounting -------------------------------------------------------
    def archive_bytes(self, recs, store):
        total = 0
        for r in recs:
            total += self.NAME_BYTES + self.LEN_BYTES
            if r["kind"] == "ref":
                total += self.REF_BYTES + self.KEY_BYTES
            elif "body" in r:
                total += len(r["body"])
            if r["kind"] in ("xor", "sparse", "rdelta"):
                total += self.REF_BYTES
        for item in store:
            total += len(item["body"]) + self.KEY_BYTES
        return total


def _key(blob):
    import hashlib
    return hashlib.blake2b(blob, digest_size=8).digest()


# ---------------------------------------------------------------- record deltas
def _record_delta(prev, cur):
    """Changed/added/deleted term records between two versions.

    Frame: varint n_changed, then per changed record (term-id delta, length); then
    varint n_deleted, then term-id deltas.  Returns ``None`` when the version is so
    different that a snapshot is cheaper.
    """
    changed = [t for t in cur if prev.get(t) != cur[t]]
    deleted = sorted(t for t in prev if t not in cur)
    if not changed and not deleted:
        return b"\x00\x00"
    if len(changed) * 3 > len(cur):
        return None
    out = bytearray()
    Q.put_varint(out, len(changed))
    prev_tid = 0
    for tid in sorted(changed):
        Q.put_varint(out, tid - prev_tid)
        prev_tid = tid
        Q.put_varint(out, len(cur[tid]))
    for tid in sorted(changed):
        out += cur[tid]
    Q.put_varint(out, len(deleted))
    prev_tid = 0
    for tid in deleted:
        Q.put_varint(out, tid - prev_tid)
        prev_tid = tid
    return bytes(out)


def _record_delta_apply(prev, delta):
    cur = dict(prev)
    n, i = Q.get_varint(delta, 0)
    ids = []
    lens = []
    prev_tid = 0
    for _ in range(n):
        d, i = Q.get_varint(delta, i)
        prev_tid += d
        ids.append(prev_tid)
        ln, i = Q.get_varint(delta, i)
        lens.append(ln)
    for tid, ln in zip(ids, lens):
        if i + ln > len(delta):
            raise ValueError("record delta overflow")
        cur[tid] = delta[i:i + ln]
        i += ln
    m, i = Q.get_varint(delta, i)
    prev_tid = 0
    for _ in range(m):
        d, i = Q.get_varint(delta, i)
        prev_tid += d
        cur.pop(prev_tid, None)
    if i != len(delta):
        raise ValueError("record delta length mismatch")
    return cur


# ---------------------------------------------------------------- evaluation
def evaluate_series(blobs, records, layouts, codec=None):
    """Evaluate every layout on one version series; verify all versions."""
    out = {}
    for layout in layouts:
        try:
            recs, store = layout.encode(blobs, records)
        except ValueError as exc:
            out[layout.name] = dict(error=str(exc), reconstruct_ok=False)
            continue
        ok = True
        total_read = 0
        total_dec = 0
        reads = []
        depths = []
        for i in range(len(blobs)):
            got, rb, dec, depth = layout.materialize(recs, store, i)
            total_read += rb
            total_dec += dec
            reads.append(rb)
            depths.append(depth)
            if got != blobs[i]:
                ok = False
                break
        out[layout.name] = dict(
            archive_bytes=layout.archive_bytes(recs, store),
            reconstruct_ok=ok,
            versions=len(blobs),
            mean_read_bytes=round(total_read / max(1, len(blobs)), 2),
            max_read_bytes=max(reads) if reads else 0,
            total_read_bytes=total_read,
            total_decompressed_bytes=total_dec,
            max_depth=max(depths) if depths else 0,
            mean_depth=round(sum(depths) / max(1, len(depths)), 3),
        )
    return out


def evaluate_corpus(series_by_article, records_by_article, layouts):
    """Aggregate layout totals over every article chain in a corpus."""
    totals = collections.defaultdict(lambda: collections.Counter())
    ok = collections.defaultdict(lambda: True)
    per_layout_versions = collections.Counter()
    for article, blobs in series_by_article.items():
        res = evaluate_series(blobs, records_by_article[article], layouts)
        for name, r in res.items():
            t = totals[name]
            t["series"] += 1
            if not r.get("reconstruct_ok"):
                ok[name] = False
                t["failures"] += 1
                continue
            t["archive_bytes"] += r["archive_bytes"]
            t["versions"] += r["versions"]
            t["total_read_bytes"] += r["total_read_bytes"]
            t["total_decompressed_bytes"] += r["total_decompressed_bytes"]
            t["max_read_bytes"] = max(t["max_read_bytes"], r["max_read_bytes"])
            t["max_depth"] = max(t["max_depth"], r["max_depth"])
            per_layout_versions[name] += r["versions"]
    out = {}
    for name, t in totals.items():
        v = max(1, t["versions"])
        out[name] = dict(
            reconstruct_ok=ok[name],
            archive_bytes=t["archive_bytes"],
            versions=t["versions"],
            series=t["series"],
            mean_read_bytes=round(t["total_read_bytes"] / v, 2),
            max_read_bytes=t["max_read_bytes"],
            total_read_bytes=t["total_read_bytes"],
            total_decompressed_bytes=t["total_decompressed_bytes"],
            max_depth=t["max_depth"],
        )
    return out


def relative(totals, base="full-comp"):
    ref = max(1, totals.get(base, {}).get("archive_bytes", 0))
    return {k: round(v["archive_bytes"] / ref, 4) for k, v in totals.items()
            if v.get("archive_bytes")}
