"""Compositional tokenization: exactness on adversarial fragmentations.

Every test compares the composed token stream against re-tokenizing the concatenation,
which is the definition the mechanism claims to satisfy without doing it.
"""
import random
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import composition as k  # noqa: E402


def stream(raw):
    return [t[2] for t in k.tokenize(raw)]


def check(fragments):
    assert k.compose(fragments) == b"".join(fragments)
    assert k.compose_tokens(fragments) == stream(b"".join(fragments))
    return k.compose_tokens(fragments)


@pytest.mark.parametrize("fragments", [
    [b"alpha beta", b" gamma"],
    [b"alp", b"ha bet", b"a gam", b"ma"],
    [b"", b"alpha", b"", b"beta", b""],
    [b"...", b"alpha", b"---", b"beta", b";;"],
    [b"alpha", b"beta", b"gamma"],
    [b"alpha   ", b"   beta"],
    [b"a", b"b", b"c", b"d"],
    [b"under_score", b"_and_more"],
    [b"\xff\xfe", b"alpha", b"\x80beta"],
    [b"x" * 50],
    [b"   ", b"\n\t", b"--"],
    [b"alpha", b"", b"--", b"", b"beta"],
])
def test_exact_on_edge_cases(fragments):
    check(fragments)


def test_a_token_crossing_many_boundaries_is_one_token():
    fragments = [b"al", b"ph", b"a", b"be", b"ta"]
    toks = check(fragments)
    assert toks == [b"alphabeta"]


def test_separator_only_fragment_breaks_the_token():
    toks = check([b"al", b"--", b"pha"])
    assert toks == [b"al", b"pha"]


def test_empty_fragments_do_not_break_adjacency():
    toks = check([b"al", b"", b"", b"pha"])
    assert toks == [b"alpha"]


def test_repeated_fragments():
    fragments = [b"alpha "] * 20
    toks = check(fragments)
    assert toks == [b"alpha"] * 20


def test_random_fragmentations_are_exact():
    rng = random.Random(214)
    alphabet = b"abcXYZ019_ .,;-\n\t"
    for _ in range(300):
        raw = bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, 80)))
        cuts = sorted(rng.randrange(0, len(raw) + 1) for _ in range(rng.randrange(0, 6)))
        fragments, at = [], 0
        for c in cuts:
            fragments.append(raw[at:c])
            at = c
        fragments.append(raw[at:])
        check(fragments)


def test_associativity_over_random_groupings():
    rng = random.Random(215)
    alphabet = b"abcXYZ019_ .,;-\n\t"
    for _ in range(200):
        raw = bytes(rng.choice(alphabet) for _ in range(rng.randrange(1, 60)))
        cuts = sorted(rng.randrange(0, len(raw) + 1) for _ in range(rng.randrange(1, 5)))
        fragments, at = [], 0
        for c in cuts:
            fragments.append(raw[at:c])
            at = c
        fragments.append(raw[at:])
        flat = k.compose_tokens(fragments)
        # group the fragments into super-fragments and compose again
        grouped, i = [], 0
        while i < len(fragments):
            n = rng.randrange(1, 4)
            grouped.append(b"".join(fragments[i:i + n]))
            i += n
        assert k.compose_tokens(grouped) == flat
        # composing the composed bytes of each group is the same stream
        assert k.compose_tokens([k.compose(fragments[:2]), k.compose(fragments[2:])]) == flat


def test_measure_reuse_counts_only_boundary_merges():
    fragments = [b"alpha bet", b"a gamma"]
    stored = [k.tokenize(fragments[0]), k.tokenize(fragments[1])]
    got = k.measure_reuse(fragments, stored)
    assert got["stored_tokens"] == 4
    assert got["composed_tokens"] == 3
    assert got["tokens_reused"] == 2 and got["boundary_repaired_tokens"] == 2
    fragments = [b"alp", b"ha"]
    got = k.measure_reuse(fragments, [k.tokenize(fragments[0]), k.tokenize(fragments[1])])
    assert got["stored_tokens"] == 2 and got["composed_tokens"] == 1
    assert got["tokens_reused"] == 0 and got["boundary_repaired_tokens"] == 2


def test_measure_reuse_rejects_a_wrong_stream():
    with pytest.raises(ValueError):
        k.measure_reuse([b"alpha"], [[(0, 5, b"wrong")]])
