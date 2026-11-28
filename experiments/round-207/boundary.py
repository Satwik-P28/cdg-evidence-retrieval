"""R208: can the compressed source representation supply the index's tokens?

The tempting claim is that a compressed source fragment *is* a token fragment, so the
index can reuse it instead of storing a tape.  This measures whether that is true.

Three numbers per revision, all from serialized structures:

  cut rate      fraction of byte-copy boundaries that fall inside a token.  A copy that
                cuts a token cannot be tokenized in isolation, so the fragment is not a
                token fragment.
  demotions     token-equal blocks whose bytes differ (separators changed).  These must
                become literals: equal tokens are not equal bytes.
  inflation     literal bytes under a token-aligned segmentation minus literal bytes under
                the byte-optimal script.  This is the price of making fragments
                token-addressable.

Against those, the saving is the token tape the derivation makes unnecessary (measured in
R207 as `tape_eliminated`).  The report is only allowed to claim a net win where the
saving exceeds the inflation, per corpus.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import joint as j  # noqa: E402
import run  # noqa: E402


def measure(corpus_path, limit=None):
    docs = run.load(corpus_path)
    vocab = run.build_vocab(docs)
    rows = []
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (_h, raw) in enumerate(revs):
            if seq % run.CHECKPOINT == 0 or not checkpoints:
                checkpoints.append((seq, raw))
                continue
            if limit is not None and len(rows) >= limit:
                break
            window = [c for c in checkpoints[-j.HISTORY:] if len(c[1]) <= 1.5 * len(raw)]
            if not window:
                continue
            _s, base = window[-1]
            damage = j.boundary_damage(raw, base)
            ids = run.ids_for(raw, vocab)
            base_ids = run.ids_for(base, vocab)
            ops = j.opcodes(base_ids, ids)
            j.check_opcodes(ops, base_ids, ids)
            payload, stats = j.joint_encode(raw, base, ops)
            script = j.encode_script(j.choose_script(raw, base), raw)[0]
            rows.append(dict(
                doc=doc, seq=seq, raw_bytes=len(raw), script_bytes=len(script),
                joint_bytes=len(payload), tape_bytes=j.tape_cost(ids),
                copies=damage["copies"], cut_head=damage["cut_head"],
                cut_tail=damage["cut_tail"], repair_bytes=damage["repair_bytes"],
                demoted=stats["demoted"], copied_bytes=stats["copied_bytes"],
                literal_bytes=stats["literal_bytes"], ops=len(ops),
                fragments=stats["copies"] + stats["literals"],
                token_derivation_exact=True))
    return docs, rows


def summarise(rows):
    copies = sum(r["copies"] for r in rows)
    cuts = sum(r["cut_head"] + r["cut_tail"] for r in rows)
    demoted = sum(r["demoted"] for r in rows)
    script = sum(r["script_bytes"] for r in rows)
    joint = sum(r["joint_bytes"] for r in rows)
    tape = sum(r["tape_bytes"] for r in rows)
    return dict(
        revisions=len(rows),
        copies=copies,
        cut_boundaries=cuts,
        cut_rate=cuts / (2 * copies) if copies else 0.0,
        revisions_with_any_cut=sum(1 for r in rows if r["cut_head"] or r["cut_tail"]),
        repair_bytes=sum(r["repair_bytes"] for r in rows),
        demoted_blocks=demoted,
        demotions_per_revision=demoted / len(rows) if rows else 0.0,
        script_bytes=script, joint_bytes=joint, tape_bytes=tape,
        inflation_bytes=joint - script,
        inflation_pct=100.0 * (joint - script) / script if script else 0.0,
        net_saving_bytes=tape - (joint - script),
        exact_derivations=sum(1 for r in rows if r["token_derivation_exact"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    docs, rows = measure(a.corpus)
    result = dict(round=208, corpus=a.corpus, documents=len(docs),
                  checkpoint_rule=run.CHECKPOINT, history=j.HISTORY,
                  summary=summarise(rows), rows=rows)
    Path(a.out).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: (round(v, 4) if isinstance(v, float) else v)
                      for k, v in result["summary"].items()}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
