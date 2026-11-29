"""R211: the five R207 arms, re-measured with corrected accounting.

Arms keep R207's definitions.  What changes:

  * the token vocabulary is serialized and charged to every arm, once per archive;
  * correction windows carry exact phrase ids and each arm is charged *its own* phrase
    dictionary — only phrases in windows the arm actually stores enter it.  (Charging a
    dictionary built from every candidate anchor would overcharge by up to the anchor
    fan-out; charging none, as R207 did, hides the cost entirely.)
  * a mixed arm is charged the source structure of its source anchor and the index
    structure of its index anchor;
  * every stored revision is decoded and sha-checked, and every stored window payload is
    decoded and compared with the brute-force delta (R207 only incremented counters);
  * both admission contracts are enforced: logical decoded bytes <= 2.5x and activated
    compressed-frame bytes <= 1.5x;
  * the decode-ratio mean has a stated denominator (all revisions, full frame = 1.0);
  * `tape_eliminated` counts only when the joint record is the stored structure.

Options are computed once per revision and shared across arms, because the fixed
checkpoint schedule makes the candidate set arm-independent.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import core as c  # noqa: E402

CHECKPOINT = 4
ARMS = ("baseline_fixed", "independent", "forced_shared", "joint", "selective",
        "retokenize")
VOCAB = {}


def load(path):
    db = sqlite3.connect(path)
    docs = {}
    for doc, seq, h, raw in db.execute("SELECT doc,seq,sha,raw FROM rev ORDER BY doc,seq"):
        docs.setdefault(doc, []).append((h, bytes(raw)))
    db.close()
    return docs


def tape_bytes(ids):
    if not ids:
        return 0
    out = bytearray()
    last = 0
    for v in ids:
        out += c.zigzag(v - last)
        last = v
    return len(c.C.compress(bytes(out))) + 8


def full_option(raw, ids):
    frame, _ = c.encode_script([("lit", 0, len(raw), 0)], raw)
    tape = tape_bytes(ids)
    return dict(kind="full", jid=None, source=len(frame), index=tape, tape=tape,
                joint=len(frame) + tape, joint_source=len(frame), base=None,
                payload=frame, script_payload=frame, deltas={}, joint_stats={},
                demoted=0, frame_ratio=1.0)


def window_deltas(base_ids, ids, ops):
    out = {}
    for m in range(1, c.L + 1):
        for gram, count in c.window_delta(base_ids, ids, ops, m).items():
            out[(m, gram)] = count
    return out


def delta_option(seq, raw, base, base_ids, ids):
    ops = c.opcodes(base_ids, ids)
    c.check_opcodes(ops, base_ids, ids)
    payload, stats = c.joint_encode(raw, base, ops)
    script, _ = c.encode_script(c.choose_script(raw, base), raw)
    deltas = window_deltas(base_ids, ids, ops)
    return dict(kind="delta", jid=seq, source=len(script), index=None,
                tape=tape_bytes(ids), joint=len(payload) + _delta_value_bytes(deltas),
                joint_source=len(payload), payload=payload, script_payload=script,
                deltas=deltas, base=base, raw_ids=ids, joint_stats=stats,
                demoted=stats["demoted"],
                # activated frames are the frames of OTHER revisions that must be
                # decompressed (here: the anchor's).  The revision's own literal blob is
                # the requested payload, not an activated frame, so it is not counted.
                frame_ratio=c.frame_bytes(base) / (c.frame_bytes(raw) or 1))


def _delta_value_bytes(deltas):
    """Size of a window payload if every phrase already had an id: the floor of the
    index cost.  Used only to rank options before the dictionary is built."""
    n = 0
    for (m, gram), count in deltas.items():
        n += len(c.uvarint(len(gram))) + len(c.zigzag(count))
    return n + 3


def window_cost(deltas, pd, commit):
    """(record bytes, new dictionary bytes) for storing these windows.

    Ids are handed out in first-use order, so the cost is deterministic and the commit
    below assigns the same ids in the same order.
    """
    records = bytearray()
    fresh = []
    fresh_bytes = 0
    for (m, gram), count in deltas.items():
        pid = pd.by_tuple.get(gram)
        if pid is None:
            pid = len(pd.phrases) + len(fresh)
            fresh.append(gram)
            fresh_bytes += (len(c.uvarint(len(gram)))
                            + sum(len(c.uvarint(v)) for v in gram))
        records += c.uvarint(pid) + c.zigzag(count)
    if commit:
        for gram in fresh:
            pd.add(gram)
    return len(c.uvarint(len(deltas))) + len(records), fresh_bytes


def admit(raw, base):
    return bool(raw) and (len(base) + len(raw)) / len(raw) <= c.LOGICAL_LIMIT


def choose(options, policy, pd):
    """(source option, index option, charge, pointers, tag).

    Window cost is evaluated against the arm's current dictionary, so an option whose
    phrases are already known is cheaper than one that would add new ones — which is what
    a real archive pays.
    """
    for opt in options:
        if opt["kind"] == "delta":
            rec, growth = window_cost(opt["deltas"], pd, commit=False)
            opt["records_bytes"] = rec
            opt["dict_growth"] = growth
            # the dictionary bytes an option would add are part of its cost, otherwise
            # an arm can prefer windows and then pay for a dictionary it never priced
            opt["index"] = rec + growth + opt["tape"]
            opt["joint"] = opt["joint_source"] + rec + growth
    deltas = [o for o in options if o["kind"] == "delta"]
    full = next(o for o in options if o["kind"] == "full")
    if policy == "baseline_fixed":
        pick = max(deltas, key=lambda o: o["jid"]) if deltas else full
        pick = min((pick, full), key=lambda o: o["source"] + o["index"])
        return pick, pick, pick["source"] + pick["index"], 1, "baseline_fixed"
    if policy == "independent":
        s = min(options, key=lambda o: o["source"])
        i = min(options, key=lambda o: o["index"])
        ptr = 1 if s["jid"] == i["jid"] else 2
        return s, i, s["source"] + i["index"], ptr, "independent"
    if policy == "forced_shared":
        pick = min(options, key=lambda o: o["source"] + o["index"])
        return pick, pick, pick["source"] + pick["index"], 1, "forced_shared"
    if policy == "joint":
        pick = min(options, key=lambda o: o["joint"])
        return pick, pick, pick["joint"], 1, "joint"
    if policy == "retokenize":
        # E: the byte-optimal source structure and no index structure at all.  Tokens
        # are recovered by decoding the revision and tokenizing the bytes, which is
        # exact by construction because the bytes are the source.
        s = min(options, key=lambda o: o["source"])
        return s, s, s["source"], 1, "retokenize"
    if policy == "selective":
        best = None
        for name in ("independent", "forced_shared", "joint"):
            s, i, cost, ptr, tag = choose(options, name, pd)
            total = cost + c.POINTER * (ptr - 1)
            if best is None or total < best[2]:
                best = (s, i, total, ptr, tag)
        return best
    raise ValueError(policy)


def build(docs):
    revisions = []
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (h, raw) in enumerate(revs):
            ids = c.ids_for(raw, VOCAB)
            if seq % CHECKPOINT == 0 or not checkpoints:
                opt = full_option(raw, ids)
                revisions.append(dict(doc=doc, seq=seq, sha=h, raw=raw, ids=ids,
                                      options=[opt]))
                checkpoints.append((seq, raw, ids))
                continue
            options = []
            for s, base, base_ids in checkpoints[-c.HISTORY:]:
                if not admit(raw, base):
                    continue
                opt = delta_option(s, raw, base, base_ids, ids)
                if opt["frame_ratio"] > c.FRAME_LIMIT:
                    continue
                options.append(opt)
            options.append(full_option(raw, ids))
            revisions.append(dict(doc=doc, seq=seq, sha=h, raw=raw, ids=ids,
                                  options=options))
    return revisions


def run(docs):
    revisions = build(docs)
    vocab_blob = c.serialize_vocab(VOCAB)
    results = {}
    for name in ARMS:
        pd = c.PhraseDict()
        r = dict(name=name, revisions=0, full=0, delta=0, payload_bytes=0,
                 checkpoint_bytes=0, delta_bytes=0, pointers=0, demotions=0,
                 tape_eliminated=0, derived_literal_bytes=0, reconstructions=0,
                 phrase_oracles=0, decode_ratios=[], frame_ratios=[], picks={},
                 window_records=0, decoded_bytes=0, requested_bytes=0,
                 dictionary_growth_bytes=0)
        for rev in revisions:
            r["revisions"] += 1
            s, i, cost, ptr, tag = choose(rev["options"], name, pd)
            if name == "selective":
                r["picks"][tag] = r["picks"].get(tag, 0) + 1
            r["pointers"] += ptr
            charge = c.META + c.POINTER * (ptr - 1)
            joint_stored = tag == "joint"
            retokenize = tag == "retokenize"
            if s["kind"] == "full":
                r["full"] += 1
                r["checkpoint_bytes"] += c.META + s["source"] + s["index"]
                r["decode_ratios"].append(1.0)
                r["frame_ratios"].append(1.0)
                r["requested_bytes"] += len(rev["raw"])
                r["decoded_bytes"] += len(rev["raw"])
                established = b""
            else:
                r["delta"] += 1
                if retokenize:
                    rec = growth = 0
                    tape_charge = 0
                else:
                    rec, growth = window_cost(i["deltas"], pd, commit=True)
                    tape_charge = 0 if joint_stored else i["tape"]
                r["dictionary_growth_bytes"] += growth
                r["delta_bytes"] += charge + s["source"] + rec + tape_charge
                r["demotions"] += s["demoted"]
                r["window_records"] += len(i["deltas"])
                r["decode_ratios"].append((len(s["base"]) + len(rev["raw"]))
                                          / len(rev["raw"]))
                r["frame_ratios"].append(s["frame_ratio"])
                r["requested_bytes"] += len(rev["raw"])
                r["decoded_bytes"] += len(s["base"]) + len(rev["raw"])
                if joint_stored:
                    r["tape_eliminated"] += i["tape"]
                    r["derived_literal_bytes"] += s["joint_stats"].get("literal_bytes", 0)
                established = b"" if retokenize else _encode_deltas(i["deltas"], pd)
            # reconstruction and window verification actually execute
            if s["kind"] == "full":
                got = c.decode_script(s["payload"], b"")
            elif joint_stored:
                got = c.joint_decode(s["payload"], s["base"])
            else:
                got = c.decode_script(s["script_payload"], s["base"])
            if c.sha(got) != rev["sha"]:
                raise ValueError(f"reconstruction mismatch doc={rev['doc']} "
                                 f"seq={rev['seq']} arm={name}")
            r["reconstructions"] += 1
            if retokenize:
                if c.token_bytes(got) != [t for _s, _e, t in c.tokenize(rev["raw"])]:
                    raise ValueError("retokenized stream differs from the source tokens")
                r["retokenized"] = r.get("retokenized", 0) + 1
            if s["kind"] == "delta" and not retokenize:
                back = c.decode_windows(established, pd)
                want = {(len(g), g): v for (m, g), v in i["deltas"].items()}
                if dict(back) != want:
                    raise ValueError("stored window payload disagrees with the delta")
                r["phrase_oracles"] += 1
            # a full frame stores a tape and no windows: there is no phrase oracle to
            # run, so no counter is incremented for it
        r["payload_bytes"] = r["checkpoint_bytes"] + r["delta_bytes"]
        r["vocabulary_bytes"] = len(vocab_blob)
        r["phrase_dictionary_bytes"] = pd.bytes()
        r["phrase_dictionary_stats"] = pd.stats()
        r["total_bytes"] = r["payload_bytes"] + r["vocabulary_bytes"] + \
            r["phrase_dictionary_bytes"]
        r["max_decode_ratio"] = max(r["decode_ratios"])
        r["mean_decode_ratio"] = sum(r["decode_ratios"]) / len(r["decode_ratios"])
        r["max_frame_ratio"] = max(r["frame_ratios"])
        r["mean_frame_ratio"] = sum(r["frame_ratios"]) / len(r["frame_ratios"])
        r["amplification"] = r["decoded_bytes"] / r["requested_bytes"]
        del r["decode_ratios"], r["frame_ratios"], r["decoded_bytes"], r["requested_bytes"]
        results[name] = r
    return results


def _encode_deltas(deltas, pd):
    body = bytearray(c.uvarint(len(deltas)))
    for (m, gram), count in deltas.items():
        body += c.uvarint(pd.by_tuple[gram]) + c.zigzag(count)
    return bytes(body)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    docs = load(a.corpus)
    VOCAB.clear()
    VOCAB.update(c.build_vocab([r for revs in docs.values() for r in revs]))
    results = run(docs)
    base = results["baseline_fixed"]["total_bytes"]
    indep = results["independent"]["total_bytes"]
    for r in results.values():
        r["vs_baseline_pct"] = 100.0 * (r["total_bytes"] - base) / base
        r["vs_independent_pct"] = 100.0 * (r["total_bytes"] - indep) / indep
    out = dict(round=211, corpus=a.corpus, tokenizer="ascii_word_v1",
               checkpoint_rule=CHECKPOINT, history=c.HISTORY, longest_phrase=c.L,
               documents=len(docs), vocabulary_tokens=len(VOCAB),
               vocabulary_bytes=len(c.serialize_vocab(VOCAB)),
               arms=list(results.values()))
    Path(a.out).write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({r["name"]: dict(total=r["total_bytes"],
                                      pct=round(r["vs_baseline_pct"], 3),
                                      payload=r["payload_bytes"],
                                      dict=r["phrase_dictionary_bytes"],
                                      max_dec=round(r["max_decode_ratio"], 2),
                                      max_frame=round(r["max_frame_ratio"], 2))
                      for r in results.values()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
