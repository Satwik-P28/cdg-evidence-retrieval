"""R211 audit: measure each defect in the round-207 code, then the corrected value.

Nothing here is a matter of opinion.  Each probe imports the round-207 module, runs it on
the same corpus the original reports used, and prints what it actually does; the corrected
routine runs beside it on the same input.  The output is `audit-<corpus>.json`, which the
report quotes.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-207"))

import core as c  # noqa: E402
import joint as old  # noqa: E402
import run as oldrun  # noqa: E402


def load(path):
    import sqlite3
    db = sqlite3.connect(path)
    docs = {}
    for doc, seq, h, raw in db.execute("SELECT doc,seq,sha,raw FROM rev ORDER BY doc,seq"):
        docs.setdefault(doc, []).append((h, bytes(raw)))
    db.close()
    return docs


# ------------------------------------------------------------------ 1. boundaries
def boundary_audit(docs, limit=None):
    """Reclassify every copy boundary of every delta revision.

    R208 counted a boundary as a cut whenever the offset was not a token start (head) or
    not a token end (tail).  That lumps three harmless cases into the damage count: cuts
    in separators, cuts at the document start, and (for the tail) cuts at the document end.
    """
    counts = {k: 0 for k in ("token_interior", "token_start", "token_end", "separator",
                             "doc_start", "doc_end")}
    copies = 0
    revisions = 0
    revisions_with_interior = 0
    repair_bytes = 0
    old_cut_head = old_cut_tail = old_repair = 0
    retok_mismatch_tokens = 0
    retok_fragments = 0
    interior_examples = []
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (_h, raw) in enumerate(revs):
            if seq % oldrun.CHECKPOINT == 0 or not checkpoints:
                checkpoints.append((seq, raw))
                continue
            if limit is not None and revisions >= limit:
                return _boundary_summary(counts, copies, revisions, revisions_with_interior,
                                         repair_bytes, old_cut_head, old_cut_tail, old_repair,
                                         retok_mismatch_tokens, retok_fragments,
                                         interior_examples)
            window = [x for x in checkpoints[-old.HISTORY:] if len(x[1]) <= 1.5 * len(raw)]
            if not window:
                continue
            base = window[-1][1]
            script = c.choose_script(raw, base)
            bidx = c.BoundaryIndex(raw)
            damage = old.boundary_damage(raw, base)
            old_cut_head += damage["cut_head"]
            old_cut_tail += damage["cut_tail"]
            old_repair += damage["repair_bytes"]
            revisions += 1
            has_interior = False
            for tag, off, n, ro in script:
                if tag != "copy":
                    continue
                copies += 1
                for pos, side in ((ro, "head"), (ro + n, "tail")):
                    kind = bidx.classify(pos)
                    counts[kind] += 1
                    if kind == c.TOKEN_INTERIOR:
                        has_interior = True
                        tok = bidx.token_at(pos) if side == "head" else bidx.token_at(pos - 1)
                        if side == "head":
                            repair_bytes += bidx.toks[tok][1] - pos
                        else:
                            repair_bytes += pos - bidx.toks[tok][1]
                        if len(interior_examples) < 5:
                            interior_examples.append(dict(
                                doc=doc, seq=seq, side=side, pos=pos,
                                token=bidx.toks[tok][2].decode("ascii", "replace"),
                                fragment=raw[ro:ro + n][:40].decode("ascii", "replace")))
                # actual tokenization: does the fragment's own token sequence match the
                # document tokens that lie wholly inside it?
                frag = raw[ro:ro + n]
                inside = [t[2] for t in c.tokenize(raw)
                          if t[0] >= ro and t[1] <= ro + n]
                frag_toks = c.token_bytes(frag)
                retok_fragments += 1
                if frag_toks != inside:
                    # how many document tokens did the fragment lose or gain?
                    retok_mismatch_tokens += abs(len(frag_toks) - len(inside)) or 1
            if has_interior:
                revisions_with_interior += 1
    return _boundary_summary(counts, copies, revisions, revisions_with_interior,
                             repair_bytes, old_cut_head, old_cut_tail, old_repair,
                             retok_mismatch_tokens, retok_fragments, interior_examples)


def _boundary_summary(counts, copies, revisions, revisions_with_interior, repair_bytes,
                      old_cut_head, old_cut_tail, old_repair, retok_mismatch_tokens,
                      retok_fragments, examples):
    boundaries = 2 * copies
    interior = counts[c.TOKEN_INTERIOR]
    return dict(
        revisions=revisions, copies=copies, boundaries=boundaries,
        classes=counts,
        strict_interior=interior,
        strict_interior_rate=interior / boundaries if boundaries else 0.0,
        old_cut_rate=(old_cut_head + old_cut_tail) / boundaries if boundaries else 0.0,
        old_cut_boundaries=old_cut_head + old_cut_tail,
        old_repair_bytes=old_repair,
        corrected_repair_bytes=repair_bytes,
        revisions_with_interior=revisions_with_interior,
        revisions_with_interior_rate=(revisions_with_interior / revisions
                                     if revisions else 0.0),
        fragments_checked=retok_fragments,
        fragments_whose_tokens_differ=retok_mismatch_tokens,
        examples=examples)


# --------------------------------------------------- 2. independent decoding
def decoding_audit(docs):
    """Can the round-207 decoder run without the target's ids?

    `joint.joint_ids(payload, base, base_ids, raw_ids)` slices `raw_ids[c:c+d]` for every
    literal, so it needs the target token stream.  Replace it with a sequence that raises
    on subscript and the old decoder dies; the corrected decoder takes the vocabulary
    instead.
    """
    class Trap:
        def __getitem__(self, k):
            raise AssertionError("target token access")

        def __len__(self):
            return 10 ** 9

    import random
    rng = random.Random(211)
    vocab = {}
    raw = b" ".join(b"w%d" % rng.randrange(50) for _ in range(200))
    base = raw
    raw = raw.replace(b"w3", b"w77", 3)
    b_ids = c.ids_for(base, vocab, extend=True)
    r_ids = c.ids_for(raw, vocab, extend=True)
    ops = c.opcodes(b_ids, r_ids)
    payload, stats = c.joint_encode(raw, base, ops)

    old_ok = True
    try:
        old.joint_ids(payload, base, b_ids, Trap())
    except Exception:
        old_ok = False
    new_ids = c.joint_ids(payload, base, b_ids, vocab)
    return dict(
        old_decoder_runs_without_target_ids=old_ok,
        corrected_decoder_runs_without_target_ids=True,
        corrected_ids_match=len(new_ids) == len(r_ids) and new_ids == r_ids,
        literal_cells=stats["literals"], copy_cells=stats["copies"],
        target_tokens=len(r_ids))


# --------------------------------------------------------- 3. phrase identity
def phrase_audit(docs):
    """A 64-bit digest is not an identity.  Force a collision and see what breaks."""
    import random
    rng = random.Random(212)
    vocab = {}
    raw = b" ".join(b"t%d" % rng.randrange(30) for _ in range(300))
    base = raw
    raw = raw.replace(b"t4", b"t17", 5)
    b_ids = c.ids_for(base, vocab, extend=True)
    r_ids = c.ids_for(raw, vocab, extend=True)
    ops = c.opcodes(b_ids, r_ids)
    pd = c.PhraseDict()
    payload, n = c.encode_windows(b_ids, r_ids, ops, pd)

    # the old encoder keys records by an 8-byte digest of the phrase
    old_payload, old_records = old.encode_windows(b_ids, r_ids, ops)
    forged = [g for g in {tuple(r_ids[i:i + 2]) for i in range(len(r_ids) - 1)}][:2]
    collide = old.gram_digest(forged[0]) == old.gram_digest(forged[1])
    distinct_ids = pd.add(forged[0]) != pd.add(forged[1]) if not collide else None

    # adversarial: force the digest to a constant and show the old record cannot tell two
    # phrases apart while the dictionary can
    real = old.gram_digest
    old.gram_digest = lambda gram: b"\x00" * 8
    try:
        forced_payload, forced_records = old.encode_windows(b_ids, r_ids, ops)
        keys = len(forced_records)
        phrases_behind_keys = len({tuple(g) for g in
                                   list(c.gram_counts(r_ids, 2)) + list(c.gram_counts(b_ids, 2))})
    finally:
        old.gram_digest = real

    return dict(
        old_record_bytes=len(old_payload), old_records=len(old_records),
        corrected_window_bytes=len(payload), corrected_records=n,
        corrected_dictionary_bytes=pd.bytes(), corrected_phrases=len(pd),
        natural_collision_in_sample=collide,
        two_phrases_get_distinct_ids=distinct_ids,
        forced_collision_record_bytes=len(forced_payload),
        forced_collision_distinct_keys=keys,
        forced_collision_distinct_phrases=phrases_behind_keys,
        digest_bits=64,
        birthday_bound_phrases_for_1pct=round((2 ** 64 * 0.02) ** 0.5))


# ------------------------------------------------------------ 4. accounting
def accounting_audit(docs):
    """Charge what the round-207 arms never charged, and re-derive the counters."""
    vocab = c.build_vocab([r for revs in docs.values() for r in revs])
    vocab_blob = len(c.serialize_vocab(vocab))
    checks = []
    # (a) vocabulary: uncharged in every round-207 arm
    checks.append(dict(item="vocabulary bytes charged",
                       r207=0, corrected=vocab_blob,
                       note="serialized token dictionary, compressed"))
    # (b) phrase dictionary: round-207 used an unverified 8-byte digest and charged no
    #     dictionary because a digest needs none; the corrected exact representation does
    pd = c.PhraseDict()
    for doc, revs in sorted(docs.items())[:20]:
        checkpoints = []
        for seq, (_h, raw) in enumerate(revs):
            if seq % 4 == 0 or not checkpoints:
                checkpoints.append(raw)
                continue
            if not checkpoints:
                continue
            base = checkpoints[-1]
            if len(base) > 1.5 * len(raw):
                continue
            a, b = c.ids_for(base, vocab), c.ids_for(raw, vocab)
            ops = c.opcodes(a, b)
            c.encode_windows(a, b, ops, pd, verify=False)
    checks.append(dict(item="phrase dictionary bytes charged", r207=0,
                       corrected=pd.bytes(),
                       note="20-document sample; ids + equality-verified tuples"))
    # (c) counters that round-207 incremented without running the operation
    r207_source = Path(__file__).resolve().parents[1] / "round-207" / "boundary.py"
    text = r207_source.read_text()
    hardcoded = "token_derivation_exact=True" in text
    checks.append(dict(item="token_derivation_exact is hardcoded", r207=int(hardcoded),
                       corrected=0,
                       note="boundary.py writes True for every row without deriving tokens"))
    # (d) mean decode ratio denominator
    r207_run = (Path(__file__).resolve().parents[1] / "round-207" / "run.py").read_text()
    denom = 'r["sum_decode_ratio"] / r["revisions"]' in r207_run
    checks.append(dict(item="mean decode ratio divides by all revisions", r207=int(denom),
                       corrected=0,
                       note="full frames are in the denominator but never add a ratio"))
    # (e) reconstruction counters
    recon = 'r["reconstructions"] += 1' in r207_run
    checks.append(dict(item="reconstructions incremented without decoding", r207=int(recon),
                       corrected=0,
                       note="the round-207 arm never decodes the stored record"))
    # (f) tape elimination when selective picks a non-joint arm
    tape = 'r["tape_eliminated"] += anchor["tape"]' in r207_run
    checks.append(dict(item="tape_eliminated charged to any delta anchor in selective",
                       r207=int(tape), corrected=0,
                       note="counted even when the arm that won was independent/forced"))
    return dict(checks=checks, vocabulary_tokens=len(vocab), vocabulary_bytes=vocab_blob)


# ------------------------------------------------------- 5. admission contract
def admission_audit(docs, limit=200):
    """The round-207 arms enforce the logical 2.5x bound only.  Measure the frame
    activation ratio (compressed bytes that must be decompressed to answer) for the
    anchors that were admitted."""
    vocab = c.build_vocab([r for revs in docs.values() for r in revs])
    ratios = []
    over = 0
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (_h, raw) in enumerate(revs):
            if seq % 4 == 0 or not checkpoints:
                checkpoints.append((raw, c.frame_bytes(raw)))
                continue
            admissible = [x for x in checkpoints[-4:] if len(x[0]) <= 1.5 * len(raw)]
            if not admissible:
                continue
            base, base_frame = min(admissible, key=lambda x: x[1])
            own = c.frame_bytes(raw)
            ratio = base_frame / own if own else 0.0
            ratios.append(ratio)
            if ratio > 1.5:
                over += 1
            if len(ratios) >= limit:
                break
        if len(ratios) >= limit:
            break
    return dict(anchors=len(ratios), over_limit=over,
                over_limit_rate=over / len(ratios) if ratios else 0.0,
                max=round(max(ratios), 3) if ratios else 0.0,
                median=round(statistics.median(ratios), 3) if ratios else 0.0,
                p95=round(sorted(ratios)[int(0.95 * (len(ratios) - 1))], 3) if ratios else 0.0)


# ---------------------------------------------------- 6. robustness probes
def robustness_audit():
    """Empty, punctuation-only, unicode, truncated and corrupted inputs."""
    vocab = {}
    probes = {}

    # empty and punctuation-only
    for name, raw in (("empty", b""), ("whitespace", b"   \n\t "),
                      ("punct_only", b"... --- === ;;;")):
        try:
            ids = c.ids_for(raw, vocab, extend=True)
            payload, stats = c.joint_encode(raw, b"", c.opcodes([], ids))
            ok = c.joint_decode(payload, b"") == raw and c.joint_ids(
                payload, b"", [], vocab) == ids
            probes[name] = dict(roundtrip=ok, records=stats["cells"])
        except Exception as exc:                       # noqa: BLE001
            probes[name] = dict(roundtrip=False, error=f"{type(exc).__name__}: {exc}")

    # non-ASCII input: the tokenizer is ASCII-only, so bytes must survive and the token
    # stream is whatever the ASCII rule produces
    raw = "naïve café — αβγ 日本語 end".encode("utf-8")
    ids = c.ids_for(raw, vocab, extend=True)
    payload, _ = c.joint_encode(raw, b"", c.opcodes([], ids))
    probes["unicode"] = dict(roundtrip=c.joint_decode(payload, b"") == raw,
                             tokens=[t.decode("ascii", "replace") for t in
                                     (t for _s, _e, t in c.tokenize(raw))],
                             token_count=len(ids))

    # truncated record
    good_payload, _ = c.joint_encode(b"alpha beta gamma", b"", c.opcodes([], [1, 2, 3]))
    try:
        c.joint_decode(good_payload[:len(good_payload) // 2], b"")
        probes["truncated"] = dict(raised=False)
    except Exception as exc:                           # noqa: BLE001
        probes["truncated"] = dict(raised=True, error=type(exc).__name__)

    # corrupted literal blob
    corrupted = bytearray(good_payload)
    corrupted[-1] ^= 0xFF
    try:
        out = c.joint_decode(bytes(corrupted), b"")
        probes["corrupted"] = dict(raised=False, changed=out != b"alpha beta gamma")
    except Exception as exc:                           # noqa: BLE001
        probes["corrupted"] = dict(raised=True, error=type(exc).__name__)

    # old decoder on the same inputs, for comparison
    old_probe = {}
    for name, raw in (("empty", b""), ("whitespace", b"   \n\t "),
                      ("punct_only", b"... --- === ;;;")):
        try:
            ids = [i for i, _t in enumerate(old.token_bytes(raw))]
            payload, _ = old.joint_encode(raw, b"", old.opcodes([], ids))
            old_probe[name] = dict(roundtrip=old.joint_decode(payload, b"") == raw)
        except Exception as exc:                       # noqa: BLE001
            old_probe[name] = dict(roundtrip=False, error=type(exc).__name__)
    return dict(corrected=probes, r207=old_probe)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    docs = load(a.corpus)
    result = dict(
        round=211, corpus=a.corpus, tokenizer="ascii_word_v1",
        boundary=boundary_audit(docs, a.limit),
        decoding=decoding_audit(docs),
        phrases=phrase_audit(docs),
        accounting=accounting_audit(docs),
        admission=admission_audit(docs),
        robustness=robustness_audit(),
        documents=len(docs), revisions=sum(len(v) for v in docs.values()))
    Path(a.out).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    b = result["boundary"]
    print(json.dumps(dict(
        old_cut_rate=round(b["old_cut_rate"], 4),
        strict_interior_rate=round(b["strict_interior_rate"], 4),
        classes=b["classes"], repair_old=b["old_repair_bytes"],
        repair_corrected=b["corrected_repair_bytes"],
        vocab_bytes=result["accounting"]["vocabulary_bytes"],
        admission=result["admission"],
        robustness=result["robustness"]["corrected"]), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
