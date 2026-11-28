"""Correctness tests for the R207/R208 joint representation.

Each test is an adversarial case for a specific way the mechanism could be wrong:
a script that loses bytes, a windowed delta that misses a phrase, a token-aligned copy
that assumes equal tokens mean equal bytes, a fragment whose tokenization depends on
context, or an arm that claims a saving it did not make.
"""
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))

import joint as j  # noqa: E402
import run  # noqa: E402


def doc(rng, words=120):
    vocab = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]
    out = []
    for _ in range(words):
        out.append(rng.choice(vocab))
        out.append(rng.choice([" ", " ", " ", ", ", "; ", "\n"]))
    return "".join(out).encode()


def mutate(rng, raw, edits=6):
    b = bytearray(raw)
    for _ in range(edits):
        i = rng.randrange(len(b))
        n = rng.randrange(1, 12)
        b[i:i + n] = bytes(rng.choice(b"abcdefghij ") for _ in range(rng.randrange(1, 12)))
    return bytes(b)


def ids(raw, vocab):
    out = []
    for _, _, t in j.tokenize(raw):
        if t not in vocab:
            vocab[t] = len(vocab)
        out.append(vocab[t])
    return out


def test_script_reconstructs_every_pair():
    rng = random.Random(207)
    for _ in range(60):
        base = doc(rng)
        raw = mutate(rng, base)
        ops = j.choose_script(raw, base)
        assert j.apply_script(ops, raw, base) == raw
        payload, _ = j.encode_script(ops, raw)
        assert j.decode_script(payload, base) == raw


def test_full_frame_roundtrip():
    rng = random.Random(208)
    raw = doc(rng)
    payload, _ = j.encode_script([("lit", 0, len(raw), 0)], raw)
    assert j.decode_script(payload, b"") == raw


def test_window_delta_matches_brute_force():
    """The windowed delta must equal the full multiset difference for every m <= 8."""
    rng = random.Random(209)
    vocab = {}
    for _ in range(40):
        base = doc(rng, 80)
        raw = mutate(rng, base, edits=rng.randrange(1, 10))
        a, b = ids(base, vocab), ids(raw, vocab)
        ops = j.opcodes(a, b)
        j.check_opcodes(ops, a, b)
        for m in range(1, j.L + 1):
            delta = j.window_delta(a, b, ops, m)
            j.verify_delta(delta, a, b, m)          # raises on any mismatch
            got = dict(j.gram_counts(a, m))
            for gram, c in delta.items():
                got[gram] = got.get(gram, 0) + c
            want = dict(j.gram_counts(b, m))
            assert {k: v for k, v in got.items() if v} == {k: v for k, v in want.items() if v}
            # the delta must encode deletions, not only insertions
            assert any(c < 0 for c in delta.values())


def test_phrase_crossing_edit_boundary_is_counted():
    """A phrase that exists only across an insertion must appear in the delta."""
    vocab = {}
    a = ids(b"new york city council", vocab)
    b = ids(b"new york transit city council", vocab)
    ops = j.opcodes(a, b)
    j.check_opcodes(ops, a, b)
    for m in range(1, 5):
        delta = j.window_delta(a, b, ops, m)
        j.verify_delta(delta, a, b, m)
    grams = {tuple(k): v for k, v in j.window_delta(a, b, ops, 3).items()}
    assert grams[(vocab[b"york"], vocab[b"transit"], vocab[b"city"])] == 1


def test_joint_record_reconstructs_and_derives_ids():
    rng = random.Random(210)
    vocab = {}
    for _ in range(30):
        base = doc(rng, 70)
        raw = mutate(rng, base, edits=rng.randrange(1, 6))
        a, b = ids(base, vocab), ids(raw, vocab)
        ops = j.opcodes(a, b)
        j.check_opcodes(ops, a, b)
        payload, stats = j.joint_encode(raw, base, ops)
        assert j.joint_decode(payload, base) == raw
        assert j.joint_ids(payload, base, a, b) == b
        assert stats["bytes"] == len(payload)


def test_equal_tokens_with_different_separators_are_demoted():
    """Token equality is not byte equality: the block must become a literal."""
    vocab = {}
    base = b"alpha,beta gamma"
    raw = b"alpha;beta  gamma"
    a, b = ids(base, vocab), ids(raw, vocab)
    assert a == b                                  # identical token stream
    ops = j.opcodes(a, b)
    payload, stats = j.joint_encode(raw, base, ops)
    assert j.joint_decode(payload, base) == raw
    assert stats["demoted"] >= 1
    assert stats["copies"] == 0


def test_byte_copy_can_cut_a_token_and_needs_context():
    """A byte fragment is not a token fragment; repairing it costs context bytes."""
    base = b"the quick brown fox jumps over the lazy dog"
    raw = b"the quick brown cat jumps over the lazy dog"
    damage = j.boundary_damage(raw, base)
    assert damage["copies"] >= 1
    # tokenizing an interior fragment in isolation must be shown to differ, or the
    # damage report must be zero for it; either way it is measured, not assumed
    frag_start = raw.index(b"uick")
    assert j.token_bytes(raw[frag_start:frag_start + 6]) != \
        [t[2] for t in j.tokenize(raw) if t[0] <= frag_start < t[1]]


def test_independent_arm_charges_two_pointers_when_anchors_differ():
    opts = [
        dict(kind="delta", jid=0, source=100, index=90, joint=150),
        dict(kind="delta", jid=1, source=80, index=200, joint=190),
        dict(kind="full", jid=None, source=400, index=400, joint=400),
    ]
    anchor, cost, pointers, agree = run.choose(opts, "independent")
    # anchor 1 is cheaper for the source (80), anchor 0 for the index (90)
    assert anchor["jid"] == 1 and pointers == 2 and agree is False
    assert cost == 80 + 90


def test_forced_shared_never_counts_aligned_ids_as_storage():
    """forced_shared stores the tape, so it must report zero eliminated bytes."""
    docs = {0: [(j.sha(b"alpha beta gamma delta epsilon"), b"alpha beta gamma delta epsilon"),
                (j.sha(b"alpha beta zeta delta epsilon"), b"alpha beta zeta delta epsilon"),
                (j.sha(b"alpha beta zeta theta epsilon"), b"alpha beta zeta theta epsilon")]}
    vocab = run.build_vocab(docs)
    forced = run.run_arm("forced_shared", docs, vocab)
    assert forced["tape_eliminated"] == 0


def test_decode_contract_is_enforced_not_hoped_for():
    """An anchor 100x the revision must never be usable: the archive promises 2.5x."""
    small = b"tiny revision"
    big = b"a much larger checkpoint " * 200
    assert len(big) > 1.5 * len(small)
    # the small revision sits at seq 1, so its only candidate anchor is the huge
    # checkpoint at seq 0
    docs = {0: [(j.sha(big), big), (j.sha(small), small), (j.sha(big), big),
                (j.sha(big), big), (j.sha(big), big)]}
    vocab = run.build_vocab(docs)
    arm = run.run_arm("independent", docs, vocab)
    assert arm["max_decode_ratio"] <= 2.5
    assert arm["inadmissible_anchors"] >= 1


def test_selective_is_never_more_expensive_than_each_arm():
    docs = {}
    rng = random.Random(211)
    raw = doc(rng, 200)
    revs = [(j.sha(raw), raw)]
    for _ in range(9):
        raw = mutate(rng, raw, edits=4)
        revs.append((j.sha(raw), raw))
    docs[0] = revs
    vocab = run.build_vocab(docs)
    totals = {name: run.run_arm(name, docs, vocab)["total_bytes"]
              for name in ("independent", "forced_shared", "joint", "selective")}
    assert totals["selective"] <= min(totals["independent"], totals["forced_shared"],
                                      totals["joint"])


def test_reconstruction_and_oracles_run_on_every_revision():
    """The exactness checks are exhaustive: one reconstruction and one phrase oracle per
    revision, in every arm, with no sampling."""
    rng = random.Random(212)
    raw = doc(rng, 150)
    revs = [(j.sha(raw), raw)]
    for _ in range(7):
        raw = mutate(rng, raw, edits=3)
        revs.append((j.sha(raw), raw))
    docs = {0: revs}
    vocab = run.build_vocab(docs)
    for name in ("baseline_fixed", "independent", "forced_shared", "joint", "selective"):
        arm = run.run_arm(name, docs, vocab)
        assert arm["reconstructions"] == arm["revisions"] == len(revs)
        assert arm["phrase_oracles"] == len(revs)
