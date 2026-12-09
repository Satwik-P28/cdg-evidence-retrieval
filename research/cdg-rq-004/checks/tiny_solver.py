"""Tiny exact solvers and brute-force checks for CDG-RQ-004 Stage 0.

This is not a prototype of any proposed representation.  It is a set of exact
solvers on tiny instances, used only to test three claims of the Stage 0 report:

  C1  the certificate characterization (Theorem 1) agrees with exhaustive
      enumeration of every source consistent with the evidence;
  C2  the windowed dynamic program (Theorem 6) returns the true minimum
      non-occurrence certificate on tiny instances;
  C3  greedy selection is not optimal (Theorem 7), with an explicit witness.

What these checks do NOT support is stated in ``run_checks.py`` and in
``stage0-decision.md``.  In short: they say nothing about real documents, they
do not test any lower bound beyond the counting bound, and they do not test the
joint (two-revision) evidence language at all.

Conventions.  A source is a tuple of token ids over ``SIGMA``.  A phrase is a
non-empty tuple.  ``occ(T, P)`` is the set of start positions of overlapping
occurrences of ``P`` in ``T``.  Evidence is a set of revealed positions ``S``;
the decoder knows ``len(T)`` and the values ``T[i]`` for ``i`` in ``S``.
"""

from __future__ import annotations

from itertools import combinations, product

SIGMA = (0, 1)


# ------------------------------------------------------------------ answers


def occ(T, P):
    """Start positions of overlapping occurrences of ``P`` in ``T``."""
    n, m = len(T), len(P)
    if m == 0:
        raise ValueError("empty phrase")
    return {s for s in range(0, n - m + 1) if tuple(T[s : s + m]) == tuple(P)}


def answers(T, Q):
    """The answer vector of the obligation set ``Q`` on source ``T``."""
    return tuple(tuple(sorted(occ(T, P))) for P in Q)


# ------------------------------------------------------------ sufficiency


def consistent_sources(T, S, sigma=SIGMA):
    """Every source that agrees with ``T`` on the revealed positions ``S``."""
    free = [i for i in range(len(T)) if i not in S]
    for values in product(sigma, repeat=len(free)):
        U = list(T)
        for index, value in zip(free, values):
            U[index] = value
        yield tuple(U)


def sufficient_by_characterization(T, Q, S):
    """Theorem 1: conditions (a) and (b), checked directly."""
    n = len(T)
    for P in Q:
        m = len(P)
        found = occ(T, P)
        for s in found:  # (a) every occurrence is fully revealed
            if any(i not in S for i in range(s, s + m)):
                return False
        for s in range(0, n - m + 1):  # (b) every non-occurrence is blocked
            if s in found:
                continue
            if not any(i in S and T[i] != P[i - s] for i in range(s, s + m)):
                return False
    return True


def sufficient_by_enumeration(T, Q, S, sigma=SIGMA):
    """Ground truth: every consistent source gives the same answer vector."""
    target = answers(T, Q)
    return all(answers(U, Q) == target for U in consistent_sources(T, S, sigma))


# ------------------------------------------------------------- minimisation


def min_certificate_bruteforce(T, Q):
    """Smallest sufficient evidence set, by exhaustive search over subsets."""
    n = len(T)
    for size in range(n + 1):
        for S in combinations(range(n), size):
            candidate = frozenset(S)
            if sufficient_by_characterization(T, Q, candidate):
                return candidate
    return None


def greedy_r1(T, P):
    """Greedy non-occurrence certificate: reveal the position that blocks most.

    Restricted to the R1 case (one phrase, no occurrence).  Ties go to the
    smallest position index.  Returns ``None`` if some start cannot be blocked,
    which cannot happen when the phrase does not occur.
    """
    n, m = len(T), len(P)
    last = n - m
    if last < 0:
        return frozenset()
    uncovered = set(range(last + 1))
    chosen = set()
    while uncovered:
        best_position, best_cover = None, set()
        for i in range(n):
            cover = {
                s
                for s in uncovered
                if max(0, i - m + 1) <= s <= min(i, last) and T[i] != P[i - s]
            }
            if len(cover) > len(best_cover):
                best_position, best_cover = i, cover
        if not best_cover:
            return None
        chosen.add(best_position)
        uncovered -= best_cover
    return frozenset(chosen)


def _dp_cover(T, P, pre_covered, allowed, need):
    """Exact minimum extra positions to block every start in ``need``.

    State: the set of starts already covered inside the active window
    ``[i-m+1, i-1]``.  A start in ``need`` leaves the window at step ``i`` and
    must be covered by then, because no later position can block it.
    ``pre_covered`` starts are covered for free (they are forced by an
    occurrence), and only positions in ``allowed`` may be chosen.
    """
    n, m = len(T), len(P)
    last = n - m
    if last < 0:
        return 0
    infinity = float("inf")
    dp = {frozenset(): 0}
    for i in range(n):
        low = i - m + 1
        nxt = {}
        for covered, cost in dp.items():
            for take in ((0, 1) if i in allowed else (0,)):
                new = set(covered)
                for s in range(max(0, low), min(i, last) + 1):
                    if s in pre_covered:
                        new.add(s)
                    elif take and T[i] != P[i - s]:
                        new.add(s)
                if 0 <= low <= last and low in need and low not in new:
                    continue  # start `low` can never be blocked again
                new = frozenset(s for s in new if s >= low + 1)
                total = cost + take
                if total < nxt.get(new, infinity):
                    nxt[new] = total
        dp = nxt
        if not dp:
            return None
    # Every start s is validated at step s + m - 1, which is at most
    # n - 1 because s <= last = n - m.  So no start is left to check here.
    best = min(dp.values())
    return None if best == infinity else best


def dp_min_certificate(T, P):
    """Theorem 7, case R1: exact minimum certificate, phrase does not occur."""
    if occ(T, P):
        raise ValueError("the phrase occurs; use dp_min_certificate_any")
    need = frozenset(range(0, len(T) - len(P) + 1))
    return _dp_cover(T, P, frozenset(), set(range(len(T))), need)


def dp_min_certificate_any(T, P):
    """Theorem 7, case R1': exact minimum certificate, occurrences allowed.

    Every position of every occurrence is forced (Theorem 5).  Those positions
    are counted once, and the starts they already block are free; the DP then
    blocks the remaining starts.
    """
    n, m = len(T), len(P)
    last = n - m
    if last < 0:
        return 0
    forced = set()
    for s in occ(T, P):
        forced.update(range(s, s + m))
    blocked = set()
    for i in forced:
        for s in range(max(0, i - m + 1), min(i, last) + 1):
            if T[i] != P[i - s]:
                blocked.add(s)
    need = frozenset(range(0, last + 1)) - frozenset(occ(T, P))
    extra = _dp_cover(T, P, frozenset(blocked), set(range(n)) - forced, need)
    if extra is None:
        return None
    return len(forced) + extra


# ------------------------------------------------------------------ helpers


def max_independent_windows(T, P):
    """Largest window set that no single position blocks twice (Theorem 6).

    Returns ``(size, windows)``.  Brute force over subsets of starts, so it is
    only usable on tiny instances.
    """
    n, m = len(T), len(P)
    last = n - m
    if last < 0:
        return 0, ()
    starts = list(range(last + 1))

    def blocks(i, s):
        return max(0, i - m + 1) <= s <= min(i, last) and T[i] != P[i - s]

    for size in range(len(starts), -1, -1):
        for W in combinations(starts, size):
            if all(sum(1 for s in W if blocks(i, s)) <= 1 for i in range(n)):
                return size, W
    return 0, ()


def all_sources(n, sigma=SIGMA):
    return list(product(sigma, repeat=n))


def all_phrases(max_length, sigma=SIGMA):
    out = []
    for m in range(1, max_length + 1):
        out.extend(product(sigma, repeat=m))
    return out
