"""R209: is adaptive representation selection worth learning?

Two questions, both answered by enumeration rather than by fitting.

A. Separability.  Under a fixed checkpoint schedule the cost of each revision depends
   only on that revision and its anchors, so choosing the cheapest representation per
   revision is not a heuristic — it is the exact optimum of the additive objective.  This
   is checked by brute force over the four representations for a sample of revisions.
   If it holds, no learned selector can beat the rule on this objective, and the honest
   recommendation is to keep the rule.

B. Schedules.  The checkpoint schedule is the one part that does couple revisions: making
   a revision a checkpoint costs its full frame and tape now and may save bytes for later
   revisions.  For documents short enough to enumerate, every schedule is tried and
   compared with the fixed every-fourth rule, which bounds what an adaptive *schedule*
   could still win.

Nothing here is fitted.  There is no training split, no classifier, and no claim that a
model would help; the point is to test whether one could.
"""
import argparse
import itertools
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import joint as j  # noqa: E402
import run  # noqa: E402


def separability(docs, vocab, sample=60):
    """Brute force the representation choice for individual revisions."""
    checked = mismatches = 0
    for doc, revs in sorted(docs.items()):
        checkpoints = []
        for seq, (_h, raw) in enumerate(revs):
            ids = run.ids_for(raw, vocab)
            if seq % run.CHECKPOINT == 0 or not checkpoints:
                checkpoints.append((seq, raw, ids))
                continue
            if checked >= sample:
                return dict(checked=checked, mismatches=mismatches)
            window = [c for c in checkpoints[-j.HISTORY:] if len(c[1]) <= 1.5 * len(raw)]
            options = [run.delta_option(s, raw, b, bi, vocab) for s, b, bi in window]
            options.append(run.full_option(raw, ids))
            # both sides charge the pointer, otherwise this compares different things
            rule_opt, rule_cost, rule_ptr, _ = run.choose(options, "selective")
            rule = rule_cost + j.POINTER * (rule_ptr - 1)
            cand = [run.choose(options, p) for p in
                    ("independent", "forced_shared", "joint")]
            brute = min(c[1] + j.POINTER * (c[2] - 1) for c in cand)
            checked += 1
            if rule != brute:
                mismatches += 1
    return dict(checked=checked, mismatches=mismatches)


def schedules(k):
    """Every checkpoint subset that contains the first revision."""
    for mask in range(1 << max(0, k - 1)):
        yield {0} | {i + 1 for i in range(k - 1) if mask >> i & 1}


def schedule_search(docs, vocab, max_revisions=6, max_docs=12):
    rows = []
    for doc, revs in sorted(docs.items()):
        if len(revs) > max_revisions or len(rows) >= max_docs:
            continue
        single = {doc: revs}
        fixed = run.run_arm("selective", single, vocab)["total_bytes"]
        best, best_sched = None, None
        for sched in schedules(len(revs)):
            cost = run.run_arm("selective", single, vocab, {doc: sched})["total_bytes"]
            if best is None or cost < best:
                best, best_sched = cost, sorted(sched)
        rows.append(dict(doc=doc, revisions=len(revs), fixed_bytes=fixed,
                         best_bytes=best, best_schedule=best_sched,
                         gain_bytes=fixed - best,
                         gain_pct=100.0 * (fixed - best) / fixed if fixed else 0.0))
    total_fixed = sum(r["fixed_bytes"] for r in rows)
    total_best = sum(r["best_bytes"] for r in rows)
    return dict(documents=len(rows), fixed_bytes=total_fixed, best_bytes=total_best,
                gain_bytes=total_fixed - total_best,
                gain_pct=100.0 * (total_fixed - total_best) / total_fixed
                if total_fixed else 0.0,
                rows=rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    docs = run.load(a.corpus)
    vocab = run.build_vocab(docs)
    sep = separability(docs, vocab)
    sched = schedule_search(docs, vocab)
    result = dict(round=209, corpus=a.corpus, separability=sep, schedules=sched)
    Path(a.out).write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    print(json.dumps(dict(separability=sep,
                          documents=sched["documents"],
                          schedule_gain_bytes=sched["gain_bytes"],
                          schedule_gain_pct=round(sched["gain_pct"], 3))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
