"""Run the Stage 0 tiny-instance checks and print a report.

Usage::

    cd research/cdg-rq-004/checks && python3 run_checks.py

The output is committed as ``checks-output.txt``.  Every check is exact: it
compares two computations on the same tiny instance, or it searches a finite
space exhaustively.  Nothing here is sampled and nothing is timed.
"""

from __future__ import annotations

from itertools import combinations, product

import tiny_solver as ts


def check_c1_characterization():
    """C1: Theorem 1 agrees with exhaustive enumeration of consistent sources."""
    checks = 0
    failures = []
    for n in range(0, 7):
        for T in ts.all_sources(n):
            for P in ts.all_phrases(3):
                Q = (P,)
                for size in range(n + 1):
                    for S in combinations(range(n), size):
                        S = frozenset(S)
                        by_char = ts.sufficient_by_characterization(T, Q, S)
                        by_enum = ts.sufficient_by_enumeration(T, Q, S)
                        checks += 1
                        if by_char != by_enum:
                            failures.append((T, Q, S, by_char, by_enum))
    return checks, failures


def check_c1b_two_phrases():
    """C1 on two-phrase obligation sets, where obligations interact."""
    checks = 0
    failures = []
    phrases = ts.all_phrases(2)
    for n in range(0, 6):
        for T in ts.all_sources(n):
            for P1, P2 in combinations(phrases, 2):
                Q = (P1, P2)
                for size in range(n + 1):
                    for S in combinations(range(n), size):
                        S = frozenset(S)
                        by_char = ts.sufficient_by_characterization(T, Q, S)
                        by_enum = ts.sufficient_by_enumeration(T, Q, S)
                        checks += 1
                        if by_char != by_enum:
                            failures.append((T, Q, S, by_char, by_enum))
    return checks, failures


def check_c2_dp():
    """C2: the windowed DP equals exhaustive minimisation on tiny instances."""
    checks = 0
    failures = []
    for n in range(1, 8):
        for T in ts.all_sources(n):
            for m in (2, 3):
                for P in product(ts.SIGMA, repeat=m):
                    if ts.occ(T, P):
                        continue
                    optimum = ts.min_certificate_bruteforce(T, (P,))
                    by_dp = ts.dp_min_certificate(T, P)
                    checks += 1
                    if by_dp != len(optimum):
                        failures.append((T, P, by_dp, len(optimum), optimum))
    return checks, failures


def check_c2b_dp_any():
    """C2b: the DP with forced occurrence positions equals brute force."""
    checks = 0
    failures = []
    for n in range(1, 7):
        for T in ts.all_sources(n):
            for m in (1, 2, 3):
                for P in product(ts.SIGMA, repeat=m):
                    optimum = ts.min_certificate_bruteforce(T, (P,))
                    by_dp = ts.dp_min_certificate_any(T, P)
                    checks += 1
                    if by_dp != len(optimum):
                        failures.append((T, P, by_dp, len(optimum), optimum))
    return checks, failures


def check_c4_independence_bound():
    """C4: how often the independence bound (Theorem 6) is tight."""
    checks = 0
    tight = 0
    gaps = []
    for n in range(1, 9):
        for T in ts.all_sources(n):
            for m in (2, 3, 4):
                for P in product(ts.SIGMA, repeat=m):
                    if ts.occ(T, P):
                        continue
                    optimum = len(ts.min_certificate_bruteforce(T, (P,)))
                    bound, windows = ts.max_independent_windows(T, P)
                    checks += 1
                    if bound == optimum:
                        tight += 1
                    else:
                        gaps.append((T, P, bound, optimum, windows))
    return checks, tight, gaps


def check_c3_greedy():
    """C3: find the smallest instance where greedy exceeds the optimum."""
    for n in range(1, 9):
        for T in ts.all_sources(n):
            for m in (2, 3, 4):
                for P in product(ts.SIGMA, repeat=m):
                    if ts.occ(T, P):
                        continue
                    optimum = ts.min_certificate_bruteforce(T, (P,))
                    greedy = ts.greedy_r1(T, P)
                    if greedy is not None and len(greedy) > len(optimum):
                        return (T, P, greedy, optimum)
    return None


def verify_witness(T, P, greedy, optimum):
    """Re-check the witness with both sufficiency tests."""
    Q = (P,)
    rows = []
    for name, S in (("greedy", greedy), ("optimum", optimum)):
        rows.append(
            (
                name,
                sorted(S),
                len(S),
                ts.sufficient_by_characterization(T, Q, S),
                ts.sufficient_by_enumeration(T, Q, S),
            )
        )
    return rows


def main() -> int:
    print("CDG-RQ-004 Stage 0 tiny-instance checks")
    print("=" * 60)

    checks, failures = check_c1_characterization()
    print(f"C1  Theorem 1 vs exhaustive source enumeration, one phrase")
    print(f"    instances checked: {checks}")
    print(f"    disagreements:     {len(failures)}")
    if failures:
        print(f"    first failure:     {failures[0]}")
    print(f"    result:            {'PASS' if not failures else 'FAIL'}")

    checks, failures = check_c1b_two_phrases()
    print(f"C1b Theorem 1 vs exhaustive source enumeration, two phrases")
    print(f"    instances checked: {checks}")
    print(f"    disagreements:     {len(failures)}")
    if failures:
        print(f"    first failure:     {failures[0]}")
    print(f"    result:            {'PASS' if not failures else 'FAIL'}")

    checks, failures = check_c2_dp()
    print(f"C2  Windowed DP vs exhaustive minimisation (R1, no occurrence)")
    print(f"    instances checked: {checks}")
    print(f"    disagreements:     {len(failures)}")
    if failures:
        print(f"    first failure:     {failures[0]}")
    print(f"    result:            {'PASS' if not failures else 'FAIL'}")

    checks, failures = check_c2b_dp_any()
    print(f"C2b Windowed DP with forced positions vs exhaustive minimisation")
    print(f"    instances checked: {checks}")
    print(f"    disagreements:     {len(failures)}")
    if failures:
        print(f"    first failure:     {failures[0]}")
    print(f"    result:            {'PASS' if not failures else 'FAIL'}")

    checks, tight, gaps = check_c4_independence_bound()
    print(f"C4  Independence bound (Theorem 6) vs exact optimum")
    print(f"    instances checked: {checks}")
    print(f"    bound is tight:    {tight}")
    print(f"    bound is below:    {len(gaps)}")
    if gaps:
        T, P, bound, optimum, windows = gaps[0]
        print(
            f"    first gap:         T = {list(T)}, P = {list(P)}, "
            f"bound {bound} (windows {list(windows)}), optimum {optimum}"
        )
    print("    result:            BOUND IS NOT TIGHT IN GENERAL" if gaps else "    result:            TIGHT ON ALL CHECKED")

    witness = check_c3_greedy()
    print(f"C3  Greedy vs optimum (R1, no occurrence)")
    if witness is None:
        print("    no counterexample found up to n = 8")
        print("    result:            NO WITNESS")
    else:
        T, P, greedy, optimum = witness
        print(f"    smallest witness:  T = {list(T)}, P = {list(P)}")
        for name, chosen, size, by_char, by_enum in verify_witness(
            T, P, greedy, optimum
        ):
            print(
                f"    {name:<8} positions {chosen} size {size} "
                f"sufficient(char)={by_char} sufficient(enum)={by_enum}"
            )
        print(f"    greedy is {len(greedy) - len(optimum)} position(s) worse")
        print("    result:            COUNTEREXAMPLE FOUND")

    print("=" * 60)
    print("Scope: tiny binary instances only.  These checks support Theorem 1")
    print("and Theorem 7 on the checked ranges, exhibit one witness for")
    print("Theorem 8, and measure how often the Theorem 6 bound is tight.  They")
    print("do not support any lower bound beyond the counting bound, and they do")
    print("not test the joint two-revision evidence language.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
