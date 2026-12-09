"""Independent brute-force oracle for CDG-RQ-003.

Deliberately separate from ``sbc.py``: it imports nothing from the algorithm,
does no indexing, and counts overlapping occurrences by inspecting every start.
"""

from __future__ import annotations


def count_occurrences(sequence, phrase) -> int:
    """Number of starts ``s`` with ``sequence[s:s+len(phrase)] == phrase``."""
    tokens = tuple(sequence)
    target = tuple(phrase)
    m = len(target)
    if m == 0:
        raise ValueError("an empty phrase has no defined occurrence count")
    if m > len(tokens):
        return 0
    total = 0
    for start in range(len(tokens) - m + 1):
        if tokens[start : start + m] == target:
            total += 1
    return total


def count_difference(old, new, phrase) -> int:
    """Exact ``C_new(P) - C_old(P)`` for one phrase."""
    return count_occurrences(new, phrase) - count_occurrences(old, phrase)


def count_occurrences_fast(sequence, phrase) -> int:
    """Second independent implementation, used only by the Stage 2 harness.

    The brute force above inspects every start in Python; this one delegates the
    scan to ``str.find``.  They are cross-checked in ``test_sbc.py``.  Stage 1's
    exhaustive sweep always uses the brute force.
    """
    target = "".join(map(chr, tuple(phrase)))
    if not target:
        raise ValueError("an empty phrase has no defined occurrence count")
    haystack = "".join(map(chr, tuple(sequence)))
    total = 0
    start = 0
    find = haystack.find
    while True:
        index = find(target, start)
        if index < 0:
            return total
        total += 1
        start = index + 1


def count_difference_fast(old, new, phrase) -> int:
    return count_occurrences_fast(new, phrase) - count_occurrences_fast(old, phrase)


def all_occurrences(sequence, phrase) -> list[int]:
    """Start positions of every overlapping occurrence (diagnostics only)."""
    tokens = tuple(sequence)
    target = tuple(phrase)
    m = len(target)
    if m == 0:
        raise ValueError("an empty phrase has no defined occurrence count")
    return [
        start
        for start in range(max(0, len(tokens) - m + 1))
        if tokens[start : start + m] == target
    ]
