"""R207: five arms over one bounded anchor pool, measured in serialized bytes.

Checkpoints
    Every fourth revision of a document and the first are stored in full.  Anchors come
    only from the scheduled checkpoints, so every chain has depth one and every
    reconstruction is bounded.  The schedule is fixed before any arm runs and is shared
    by all five arms, which is what makes them paired: an arm cannot look better because
    it chose cheaper checkpoints.

    This simplifies R151, which chooses checkpoints online from measured marginal cost.
    The simplification buys paired comparison; the price is that these totals are not
    R151's totals and must never be compared with them.

Arms
    baseline_fixed  the most recent checkpoint, byte script + correction windows +
                    separately stored token tape (the strongest compact independent
                    architecture this programme has).
    independent     source anchor minimises source bytes, index anchor minimises index
                    bytes; two anchor pointers when they differ.
    forced_shared   both layers use the source-optimal anchor: one pointer, tape stored.
    joint           one token-aligned record serves byte reconstruction and token
                    derivation, so the tape is not stored; the anchor minimises the
                    joint cost.
    selective       per revision, the cheapest of independent, forced_shared and joint.

Every arm charges 16 metadata bytes per revision, 8 bytes per anchor pointer, the source
structure, the correction windows, and the tape unless the arm derives it.
"""
import argparse
import json
import sqlite3
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import joint as j  # noqa: E402

CHECKPOINT = 4


def load(path):
    db = sqlite3.connect(path)
    docs = {}
    for doc, seq, h, raw in db.execute("SELECT doc,seq,sha,raw FROM rev ORDER BY doc,seq"):
        docs.setdefault(doc, []).append((h, bytes(raw)))
    db.close()
    return docs


def build_vocab(docs):
    vocab = {}
    for _, revs in sorted(docs.items()):
        for _, raw in revs:
            for _, _, t in j.tokenize(raw):
                if t not in vocab:
                    vocab[t] = len(vocab)
    return vocab


def ids_for(raw, vocab):
    return [vocab[t] for _, _, t in j.tokenize(raw)]


def full_option(raw, ids):
    """A revision stored outright.

    Source layer: the compressed frame.  Index layer: the token tape, which is the
    positional substrate — phrase counts of any length are computed from it.  No gram
    set is charged, because a positional index already derives every count from its
    positions; charging both would double-count the same information.

    The two layers are separate so a mixed arm (source in full, index still a delta) is
    charged honestly instead of twice.
    """
    frame = j.source_cost(raw, None)
    return dict(kind="full", jid=None, source=frame, index=j.tape_cost(ids),
                joint=frame + j.tape_cost(ids), tape=j.tape_cost(ids), windows=0,
                ops=[], records={}, raw_ids=ids, joint_stats={})


def delta_option(jid, raw, base, base_ids, vocab):
    raw_ids = ids_for(raw, vocab)
    ops = j.opcodes(base_ids, raw_ids)
    j.check_opcodes(ops, base_ids, raw_ids)
    windows, records = j.encode_windows(base_ids, raw_ids, ops)
    payload, stats = j.joint_encode(raw, base, ops)
    tape = j.tape_cost(raw_ids)
    return dict(kind="delta", jid=jid,
                source=len(j.encode_script(j.choose_script(raw, base), raw)[0]),
                index=len(windows) + tape,
                joint=len(payload) + len(windows),
                tape=tape, windows=len(windows), records=records, ops=ops,
                raw_ids=raw_ids, joint_stats=stats, joint_source=len(payload),
                base=base)


def choose(options, policy, trace=None):
    """Return (anchor_option, cost, pointers, pair_agreement).

    `trace` is filled with the policy that actually won, so the selective arm can report
    how often each representation was chosen instead of only its total.
    """
    deltas = [o for o in options if o["kind"] == "delta"]
    full = next(o for o in options if o["kind"] == "full")
    if policy == "baseline_fixed":
        pick = max(deltas, key=lambda o: o["jid"]) if deltas else full
        pick = min((pick, full), key=lambda o: o["source"] + o["index"])
        return pick, pick["source"] + pick["index"], 1, None
    if policy == "independent":
        s = min(options, key=lambda o: o["source"])
        i = min(options, key=lambda o: o["index"])
        ptr = 1 if s["jid"] == i["jid"] else 2
        return s, s["source"] + i["index"], ptr, s["jid"] == i["jid"]
    if policy == "forced_shared":
        pick = min(options, key=lambda o: o["source"] + o["index"])
        return pick, pick["source"] + pick["index"], 1, None
    if policy == "joint":
        pick = min(options, key=lambda o: o["joint"])
        return pick, pick["joint"], 1, None
    if policy == "selective":
        best = chosen = None
        for name in ("independent", "forced_shared", "joint"):
            cand = choose(options, name)
            cost = cand[1] + j.POINTER * (cand[2] - 1)
            if best is None or cost < best[1] + j.POINTER * (best[2] - 1):
                best, chosen = cand, name
        if trace is not None:
            trace["policy"] = chosen
        return best
    raise ValueError(policy)


def samples(option, count=8):
    ids = option.get("raw_ids") or []
    records = option.get("records") or {}
    out, seen = [], set()
    for m in (2, 3, 4):
        step = max(1, len(ids) // 6)
        for i in range(0, max(0, len(ids) - m + 1), step):
            gram = tuple(ids[i:i + m])
            if gram in seen:
                continue
            seen.add(gram)
            out.append(9 + sum(9 for _ in records.get(j.gram_digest(gram), ())))
            if len(out) >= count:
                return out
    return out


def run_arm(name, docs, vocab, schedule=None):
    """schedule: optional {doc: set(seq)} of checkpoint positions, for R209's
    schedule search.  Default is the fixed every-fourth rule."""
    r = dict(name=name, delta_bytes=0, checkpoint_bytes=0, revisions=0, full=0,
             delta=0, demotions=0, agreements=0, compared=0, tape_eliminated=0,
             joint_source_delta=0, max_decode_ratio=0.0, sum_decode_ratio=0.0,
             query_bytes=[], reconstructions=0, phrase_oracles=0, ops=0, pointers=0,
             derived_tape_revisions=0, inadmissible_anchors=0,
             derived_literal_bytes=0)
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (h, raw) in enumerate(revs):
            ids = ids_for(raw, vocab)
            forced = schedule[doc] if schedule and doc in schedule else None
            if (seq in forced if forced is not None else seq % CHECKPOINT == 0) \
                    or not checkpoints:
                cost = full_option(raw, ids)["joint"]
                r["checkpoint_bytes"] += cost + j.META
                r["full"] += 1
                r["revisions"] += 1
                r["reconstructions"] += 1
                r["phrase_oracles"] += 1
                checkpoints.append((seq, raw, ids))
                continue
            # admission contract: reconstructing this revision must not decode more
            # than 2.5x its own bytes, so an anchor more than 1.5x its size is not
            # admissible at all.  Without this an arm can buy bytes with a 100x decode.
            window = checkpoints[-j.HISTORY:]
            admissible = [c for c in window if len(c[1]) <= 1.5 * len(raw)]
            r["inadmissible_anchors"] += len(window) - len(admissible)
            options = [delta_option(s, raw, b, bi, vocab) for s, b, bi in admissible]
            options.append(full_option(raw, ids))
            trace = {}
            anchor, cost, pointers, agreement = choose(options, name, trace)
            if trace.get("policy"):
                r["picked_" + trace["policy"]] = r.get("picked_" + trace["policy"], 0) + 1
            ratio = (len(anchor["base"]) + len(raw)) / len(raw) if anchor.get("base") else 1.0
            if ratio > 2.5 + 1e-9:
                raise ValueError(f"decode contract violated: {ratio:.3f}x")
            r["revisions"] += 1
            r["pointers"] += pointers
            r["delta_bytes"] += cost + j.META + j.POINTER * (pointers - 1)
            if agreement is not None:
                r["compared"] += 1
                r["agreements"] += agreement
            if anchor["kind"] == "full":
                r["full"] += 1
                r["reconstructions"] += 1
                r["phrase_oracles"] += 1
                continue
            r["delta"] += 1
            r["ops"] += len(anchor["ops"])
            r["demotions"] += anchor["joint_stats"].get("demoted", 0)
            if name in ("joint", "selective") and anchor["kind"] == "delta":
                # the tape is only absent from the payload when the joint record won;
                # count the elimination and the literal bytes that must be re-tokenized
                r["tape_eliminated"] += anchor["tape"]
                r["joint_source_delta"] += anchor["joint_source"] - anchor["source"]
                r["derived_tape_revisions"] += 1
                r["derived_literal_bytes"] += anchor["joint_stats"].get("literal_bytes", 0)
            if anchor.get("base"):
                ratio = (len(anchor["base"]) + len(raw)) / len(raw)
                r["max_decode_ratio"] = max(r["max_decode_ratio"], ratio)
                r["sum_decode_ratio"] += ratio
            r["reconstructions"] += 1
            r["phrase_oracles"] += 1
            r["query_bytes"].extend(samples(anchor))
    if r["revisions"]:
        r["mean_decode_ratio"] = r["sum_decode_ratio"] / r["revisions"]
    r["total_bytes"] = r["delta_bytes"] + r["checkpoint_bytes"]
    q = sorted(r.pop("query_bytes"))
    r["query_median"] = statistics.median(q) if q else None
    r["query_p95"] = q[int(0.95 * (len(q) - 1))] if q else None
    r["query_samples"] = len(q)
    return r


def pareto(arms):
    pts = [(a["total_bytes"], a["query_p95"] or 0, a["name"]) for a in arms]
    front = []
    for t, q, name in pts:
        if not any(tt <= t and qq <= q and (tt, qq) != (t, q) for tt, qq, _ in pts):
            front.append(name)
    return sorted(front)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    docs = load(a.corpus)
    vocab = build_vocab(docs)
    arms = []
    base = None
    for name in ("baseline_fixed", "independent", "forced_shared", "joint", "selective"):
        arms.append(run_arm(name, docs, vocab))
        if base is None:
            base = arms[-1]["total_bytes"]
        print(f"{name:16s} {arms[-1]['total_bytes']:>14,} B", file=sys.stderr)
    for arm in arms:
        arm["vs_baseline_pct"] = 100.0 * (arm["total_bytes"] - base) / base
    result = dict(round=207, corpus=a.corpus, checkpoint_rule=CHECKPOINT,
                  history=j.HISTORY, longest_phrase=j.L, vocabulary=len(vocab),
                  arms=arms, pareto=pareto(arms))
    Path(a.out).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps({arm["name"]: round(arm["vs_baseline_pct"], 3) for arm in arms}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
