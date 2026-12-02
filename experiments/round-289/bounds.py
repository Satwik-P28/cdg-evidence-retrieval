"""R289: test the recorded boundary counterexample against the implementation,
re-derive the boundary bound, and search for a tighter one.

Claims under test
-----------------
C4 (CLAIMS.md): `(F-1)(m-1)` with F = copied intervals is false; with
S = maximal segments it holds.

The recorded counterexample is `A="aa"`, `B="aaaa"`, copies `(0,0,2)`,`(0,3,2)`,
`m=2`.  It is checked here against `algebra.valid_decomposition` and
`algebra.crossing_starts` rather than assumed, because the tuple convention
`(ref_start, dest_start, length)` must satisfy `dest_start + length <= n`.

Then:
  * a provable bound is derived per interior boundary: crossing starts lie in
    `(c-m, c)`, so each boundary contributes at most `m-1`;
  * the union bound is sharpened by boundary spacing:
        |X| <= sum_i min(m-1, c_{i+1} - c_i)  <= (S-1)(m-1),
    where c_i are the interior segment boundaries;
  * both forms are tested exhaustively on small instances and by randomised
    differential testing on larger ones, including adjacent copies, overlapping
    reference intervals, insertions, deletions and fragmented scripts.
"""

from __future__ import annotations

import argparse
import itertools
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "round-268"))

import algebra as A  # noqa: E402

OUT = ROOT / "research" / "round-289"


def recorded_counterexample() -> dict:
    tokens = list("aaaa")
    intervals = [(0, 0, 2), (0, 3, 2)]
    phrase = list("aa")
    valid = A.valid_decomposition(intervals, len(tokens))
    seg = A.segments(intervals, len(tokens)) if valid else None
    rec = {
        "A": "aa", "B": "aaaa", "intervals": intervals, "m": 2,
        "valid_decomposition": valid,
        "dest_extent": max(b + l for _a, b, l in intervals),
        "n": len(tokens),
        "segments": [list(s) for s in seg] if seg else None,
        "S_maximal_segments": len(seg) if seg else None,
    }
    if valid:
        xs = A.crossing_starts(tokens, phrase, intervals, len(tokens))
        rec["crossing_starts"] = xs
        rec["count"] = len(xs)
        rec["F_form_bound"] = (len(intervals) - 1) * (len(phrase) - 1)
        rec["S_form_bound"] = (len(seg) - 1) * (len(phrase) - 1)
    return rec


def minimal_valid_counterexample() -> dict:
    """F=1 already falsifies the F-form: a phrase across a literal->copy boundary."""
    tokens = list("xab")          # literal 'x' then a copy of A="ab"
    intervals = [(0, 1, 2)]
    phrase = list("xb")           # straddles the boundary at 1
    seg = A.segments(intervals, len(tokens))
    xs = A.crossing_starts(tokens, phrase, intervals, len(tokens))
    return {
        "A": "ab", "B": "xab", "intervals": intervals, "m": 2,
        "valid_decomposition": A.valid_decomposition(intervals, len(tokens)),
        "segments": [list(s) for s in seg], "S_maximal_segments": len(seg),
        "crossing_starts": xs, "count": len(xs),
        "F_form_bound": (len(intervals) - 1) * (len(phrase) - 1),
        "S_form_bound": (len(seg) - 1) * (len(phrase) - 1),
    }


def spacing_bound(seg_list, m: int) -> int:
    """sum_i min(m-1, c_{i+1}-c_i) over interior boundaries c_i (ascending)."""
    bounds = A.interior_boundaries(seg_list)
    if not bounds:
        return 0
    total = 0
    for i, c in enumerate(bounds):
        nxt = bounds[i + 1] if i + 1 < len(bounds) else c + (m - 1)
        total += min(m - 1, nxt - c)
    return total


def check_instance(tokens, intervals, phrase) -> dict | None:
    n = len(tokens)
    if not A.valid_decomposition(intervals, n):
        return None
    m = len(phrase)
    if m < 1 or m > n:
        return None
    seg = A.segments(intervals, n)
    xs = A.crossing_starts(tokens, phrase, intervals, n)
    simple = (len(seg) - 1) * (m - 1)
    tight = spacing_bound(seg, m)
    f_form = (len(intervals) - 1) * (m - 1)
    return {
        "crossing": len(xs), "S": len(seg), "F": len(intervals), "m": m,
        "simple_ok": len(xs) <= simple, "tight_ok": len(xs) <= tight,
        "f_form_ok": len(xs) <= f_form,
        "simple_slack": simple - len(xs), "tight_slack": tight - len(xs),
    }


def exhaustive(max_len: int, alphabet: int = 2) -> dict:
    stats = {"instances": 0, "simple_violations": 0, "tight_violations": 0,
             "f_form_violations": 0, "tight_strictly_better": 0, "simple_strictly_better": 0}
    alpha = "ab"[:alphabet]
    for n in range(1, max_len + 1):
        for B in itertools.product(alpha, repeat=n):
            tokens = list(B)
            Aref = tokens[: max(1, n // 2)]
            occ = A.occurrences(Aref, Aref[-1:])
            # all decompositions with one or two copies built from matching spans
            for l1 in range(1, n + 1):
                for b1 in range(0, n - l1 + 1):
                    for a1 in range(0, len(Aref) - l1 + 1):
                        if Aref[a1:a1 + l1] != tokens[b1:b1 + l1]:
                            continue
                        ivs = [(a1, b1, l1)]
                        cand = [ivs]
                        for l2 in range(1, n + 1):
                            for b2 in range(b1 + l1, n - l2 + 1):
                                for a2 in range(0, len(Aref) - l2 + 1):
                                    if Aref[a2:a2 + l2] == tokens[b2:b2 + l2]:
                                        cand.append([(a1, b1, l1), (a2, b2, l2)])
                        for iv in cand:
                            for m in range(1, min(4, n) + 1):
                                for ph in set(map(tuple, itertools.product(alpha, repeat=m))):
                                    r = check_instance(tokens, iv, list(ph))
                                    if r is None:
                                        continue
                                    stats["instances"] += 1
                                    if not r["simple_ok"]:
                                        stats["simple_violations"] += 1
                                    if not r["tight_ok"]:
                                        stats["tight_violations"] += 1
                                    if not r["f_form_ok"]:
                                        stats["f_form_violations"] += 1
                                    if r["tight_slack"] < r["simple_slack"]:
                                        stats["tight_strictly_better"] += 1
                                    if r["simple_slack"] < r["tight_slack"]:
                                        stats["simple_strictly_better"] += 1
    return stats


def randomised(trials: int, seed: int = 289) -> dict:
    rng = random.Random(seed)
    alpha = "abc"
    stats = {"instances": 0, "simple_violations": 0, "tight_violations": 0,
             "f_form_violations": 0, "tight_strictly_better": 0}
    worst = None
    for _ in range(trials):
        n = rng.randint(2, 40)
        ref = [rng.choice(alpha) for _ in range(rng.randint(1, 20))]
        tokens = []
        intervals = []
        while len(tokens) < n:
            if ref and rng.random() < 0.65:
                l = rng.randint(1, min(len(ref), n - len(tokens)))
                a = rng.randint(0, len(ref) - l)
                intervals.append((a, len(tokens), l))
                tokens.extend(ref[a:a + l])
            else:
                tokens.append(rng.choice(alpha))
        # only keep monotone, valid scripts
        if not A.valid_decomposition(intervals, len(tokens)):
            continue
        m = rng.randint(1, min(5, len(tokens)))
        start = rng.randint(0, max(0, len(tokens) - m))
        ph = tokens[start:start + m]
        r = check_instance(tokens, intervals, ph)
        if r is None:
            continue
        stats["instances"] += 1
        if not r["simple_ok"]:
            stats["simple_violations"] += 1
        if not r["tight_ok"]:
            stats["tight_violations"] += 1
        if not r["f_form_ok"]:
            stats["f_form_violations"] += 1
        if r["tight_slack"] < r["simple_slack"]:
            stats["tight_strictly_better"] += 1
            if worst is None or r["tight_slack"] < worst["tight_slack"]:
                worst = dict(r, tokens="".join(tokens), intervals=intervals, phrase="".join(ph))
    stats["worst_tight_case"] = worst
    return stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-len", type=int, default=7)
    ap.add_argument("--trials", type=int, default=4000)
    ap.add_argument("--out", default=str(OUT / "raw" / "bounds.json"))
    args = ap.parse_args()

    rec = recorded_counterexample()
    minimal = minimal_valid_counterexample()
    ex = exhaustive(args.max_len)
    rnd = randomised(args.trials)
    out = {
        "round": 289,
        "recorded_counterexample": rec,
        "recorded_counterexample_valid": rec["valid_decomposition"],
        "minimal_valid_counterexample": minimal,
        "exhaustive": ex,
        "randomised": rnd,
        "bound_forms": {
            "simple": "|X| <= (S-1)(m-1), S = maximal segments (copy or literal)",
            "tightened": "|X| <= sum_i min(m-1, c_{i+1}-c_i) over interior boundaries c_i",
            "falsified": "(F-1)(m-1) with F = copied intervals (omits literal boundaries)",
        },
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({"recorded": rec, "minimal": minimal}, indent=2))
    print("exhaustive", json.dumps(ex))
    print("randomised", json.dumps({k: v for k, v in rnd.items() if k != "worst_tight_case"}))
    ok = (ex["simple_violations"] == 0 and ex["tight_violations"] == 0
          and rnd["simple_violations"] == 0 and rnd["tight_violations"] == 0)
    print("BOUNDS_OK" if ok else "BOUND_VIOLATION")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
