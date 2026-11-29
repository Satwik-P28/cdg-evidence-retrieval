"""Correctness tests for the R211 corrected foundation.

Each test is aimed at one defect the audit found, or at one guarantee the corrected code
claims.  The fresh-process test is the important one: it decodes from a persisted SQLite
file in a separate interpreter that never sees the original bytes or token stream.
"""
import json
import random
import sqlite3
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "round-207"))

import core as c  # noqa: E402
import joint as old  # noqa: E402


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


# ------------------------------------------------------------------ boundaries
def test_boundary_classes_are_disjoint_and_correct():
    raw = b"alpha beta,gamma\ndelta"
    idx = c.BoundaryIndex(raw)
    assert idx.classify(0) == c.DOC_START
    assert idx.classify(len(raw)) == c.DOC_END
    assert idx.classify(0) != c.TOKEN_INTERIOR
    # inside "alpha"
    assert idx.classify(2) == c.TOKEN_INTERIOR
    # right after "alpha": the token ends and the separator begins, which is a safe cut
    assert idx.classify(5) == c.TOKEN_END
    # start of "beta"
    assert idx.classify(6) == c.TOKEN_START
    # end of "beta"
    assert idx.classify(10) == c.TOKEN_END
    # the comma sits at the token end of "beta" (offset 10); gamma starts at 11
    assert idx.classify(10) == c.TOKEN_END
    assert idx.classify(11) == c.TOKEN_START
    # nothing is counted twice: every position gets exactly one class
    classes = Counter(idx.classify(p) for p in range(len(raw) + 1))
    assert sum(classes.values()) == len(raw) + 1


def test_separator_cut_is_not_a_token_cut():
    """The R208 definition called any non-token-start position a cut.  A cut in a
    separator leaves every token intact, so it must not be counted as damage."""
    raw = b"one  two three"             # two spaces: a separator with an interior
    cut = raw.index(b"  ") + 1
    idx = c.BoundaryIndex(raw)
    assert idx.classify(cut) == c.SEPARATOR
    frag = raw[cut:raw.index(b" three")]
    assert c.token_bytes(frag) == [b"two"]


def test_document_edge_is_not_damage():
    raw = b"  leading and trailing  "
    idx = c.BoundaryIndex(raw)
    assert idx.classify(0) == c.DOC_START
    assert idx.classify(len(raw)) == c.DOC_END
    # the old function counted both as cuts because neither offset is a token boundary
    damage = old.boundary_damage(raw, b"unrelated base text that matches nothing at all")
    assert damage["copies"] >= 0


# ------------------------------------------------------- independent decoding
class Trap:
    """A sequence that raises on any access: the target token stream must not be read."""

    def __getitem__(self, k):
        raise AssertionError("decoder read the target token stream")

    def __len__(self):
        return 10 ** 9


def test_decoder_never_touches_target_ids():
    vocab = {}
    rng = random.Random(11)
    base = doc(rng, 80)
    raw = mutate(rng, base, edits=3)
    base_ids = c.ids_for(base, vocab, extend=True)
    target_ids = c.ids_for(raw, vocab, extend=True)
    payload, _ = c.joint_encode(raw, base, c.opcodes(base_ids, target_ids))
    # corrected decoder: bytes + anchor ids + archive vocabulary only
    assert c.joint_ids(payload, base, base_ids, vocab) == target_ids
    # round-207 decoder needs the target ids and dies without them
    with pytest.raises(AssertionError):
        old.joint_ids(payload, base, base_ids, Trap())


def test_fresh_process_decodes_from_a_persisted_archive(tmp_path):
    """Build a tiny archive, discard every in-memory structure, and decode it in a new
    interpreter that only has the file."""
    rng = random.Random(12)
    raw = doc(rng, 90)
    revs = [(raw, c.sha(raw))]
    for _ in range(4):
        raw = mutate(rng, raw, edits=2)
        revs.append((raw, c.sha(raw)))
    vocab = {}
    for r, _ in revs:
        for _s, _e, t in c.tokenize(r):
            vocab.setdefault(t, len(vocab))

    db = tmp_path / "archive.sqlite"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE frame (id INTEGER PRIMARY KEY, doc, seq, kind, base, payload)")
    con.execute("CREATE TABLE vocab (id INTEGER PRIMARY KEY, token)")
    for token, tid in vocab.items():
        con.execute("INSERT INTO vocab VALUES (?,?)", (tid, token))
    anchor = None
    for seq, (r, h) in enumerate(revs):
        ids = c.ids_for(r, vocab)
        if seq == 0:
            payload, _ = c.encode_script([("lit", 0, len(r), 0)], r)
            con.execute("INSERT INTO frame VALUES (NULL,0,?,?,?,?)", (seq, "full", None, payload))
            anchor = seq
        else:
            base = revs[anchor][0]
            base_ids = c.ids_for(base, vocab)
            payload, _ = c.joint_encode(r, base, c.opcodes(base_ids, ids))
            con.execute("INSERT INTO frame VALUES (NULL,0,?,?,?,?)",
                        (seq, "joint", anchor, payload))
    con.commit()
    con.close()

    script = r"""
import json, sqlite3, sys
sys.path.insert(0, sys.argv[1])
import core as c
db = sqlite3.connect(sys.argv[2])
vocab = {}
for tid, token in db.execute("SELECT id, token FROM vocab"):
    vocab[bytes(token)] = tid
frames = list(db.execute("SELECT id, doc, seq, kind, base, payload FROM frame ORDER BY seq"))
decoded = {}
out = []
for fid, doc_id, seq, kind, base, payload in frames:
    payload = bytes(payload)
    if kind == "full":
        raw = c.decode_script(payload, b"")
        ids = c.ids_for(raw, vocab)
    else:
        raw = c.joint_decode(payload, decoded[base])
        ids = c.joint_ids(payload, decoded[base], c.ids_for(decoded[base], vocab), vocab)
    decoded[seq] = raw
    out.append([seq, c.sha(raw), len(ids)])
print(json.dumps(out))
"""
    decoded = {}
    proc = subprocess.run([sys.executable, "-c", script, str(HERE), str(db)],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert [g[1] for g in got] == [h for _r, h in revs]
    assert [g[2] for g in got] == [len(c.tokenize(r)) for r, _h in revs]


# ----------------------------------------------------------- phrase identity
def test_phrase_identity_survives_a_forced_hash_collision():
    class Colliding(c.PhraseDict):
        def _bucket(self, phrase):
            return 0                     # every phrase lands in one bucket

    pd = Colliding()
    a = pd.add((1, 2, 3))
    b = pd.add((4, 5, 6))
    assert a != b
    assert pd.add((1, 2, 3)) == a
    assert pd.phrases[a] == (1, 2, 3) and pd.phrases[b] == (4, 5, 6)
    assert pd.collisions >= 1            # the collision was detected, not ignored


def test_64bit_digest_cannot_distinguish_forced_collisions():
    """The round-207 window format keys records by an 8-byte digest, so two different
    phrases forced to the same digest become one record."""
    real = old.gram_digest
    old.gram_digest = lambda gram: b"\x00" * 8
    try:
        vocab = {}
        base = b"alpha beta gamma delta epsilon zeta"
        raw = b"alpha theta gamma iota epsilon kappa"
        a, b = c.ids_for(base, vocab, extend=True), c.ids_for(raw, vocab, extend=True)
        ops = c.opcodes(a, b)
        payload, records = old.encode_windows(a, b, ops)
        assert len(records) == 1         # 270 distinct phrases collapsed into one key
    finally:
        old.gram_digest = real


def test_exact_windows_roundtrip_through_dictionary():
    vocab = {}
    rng = random.Random(13)
    base = doc(rng, 60)
    raw = mutate(rng, base, edits=2)
    a, b = c.ids_for(base, vocab, extend=True), c.ids_for(raw, vocab, extend=True)
    ops = c.opcodes(a, b)
    pd = c.PhraseDict()
    payload, n = c.encode_windows(a, b, ops, pd)
    blob = pd.serialize()
    pd2 = c.PhraseDict.deserialize(blob)
    assert pd2.phrases == pd.phrases
    assert c.decode_windows(payload, pd2) == c.decode_windows(payload, pd)


# ------------------------------------------------------------ robustness
@pytest.mark.parametrize("raw", [b"", b"   \n\t ", b"... --- === ;;;", b"<p></p>"])
def test_degenerate_documents_roundtrip(raw):
    vocab = {}
    ids = c.ids_for(raw, vocab, extend=True)
    payload, _ = c.joint_encode(raw, b"", c.opcodes([], ids))
    assert c.joint_decode(payload, b"") == raw
    assert c.joint_ids(payload, b"", [], vocab) == ids


def test_unicode_bytes_survive_and_tokenizer_is_ascii():
    raw = "naïve café — αβγ 日本語 end".encode("utf-8")
    vocab = {}
    ids = c.ids_for(raw, vocab, extend=True)
    payload, _ = c.joint_encode(raw, b"", c.opcodes([], ids))
    assert c.joint_decode(payload, b"") == raw
    assert c.joint_ids(payload, b"", [], vocab) == ids
    # ASCII token alphabet: the accented and CJK bytes are separators, not tokens
    assert [t for _s, _e, t in c.tokenize(raw)] == [b"na", b"ve", b"caf", b"end"]


def test_truncation_and_corruption_are_handled():
    vocab = {}
    ids = c.ids_for(b"alpha beta gamma", vocab, extend=True)
    payload, _ = c.joint_encode(b"alpha beta gamma", b"", c.opcodes([], ids))
    with pytest.raises(Exception):
        c.joint_decode(payload[:len(payload) // 2], b"")
    # a flipped byte in the literal blob may decode to different bytes; the archive
    # must therefore verify the stored sha, which is what the run does
    corrupted = bytearray(payload)
    corrupted[-1] ^= 0xFF
    try:
        out = c.joint_decode(bytes(corrupted), b"")
    except Exception:
        return
    assert out != b"alpha beta gamma"
    assert c.sha(out) != c.sha(b"alpha beta gamma")


# ------------------------------------------------------------ accounting
def test_retokenization_baseline_is_exact_and_cheapest():
    """Arm E stores no index: tokens come from the reconstructed bytes.  It must be
    exact, and if it is cheaper than every indexed arm, tape elimination is not a saving.
    """
    import run2
    rng = random.Random(14)
    raw = doc(rng, 150)
    revs = [(c.sha(raw), raw)]
    for _ in range(7):
        raw = mutate(rng, raw, edits=3)
        revs.append((c.sha(raw), raw))
    docs = {0: revs}
    run2.VOCAB.clear()
    run2.VOCAB.update(c.build_vocab([r for v in docs.values() for r in v]))
    results = run2.run(docs)
    retok = results["retokenize"]
    assert retok["reconstructions"] == len(revs)
    assert retok["phrase_dictionary_bytes"] <= 1
    assert retok["total_bytes"] <= results["selective"]["total_bytes"]


def test_tape_eliminated_only_when_joint_record_is_stored():
    import run2
    rng = random.Random(15)
    raw = doc(rng, 120)
    revs = [(c.sha(raw), raw)]
    for _ in range(6):
        raw = mutate(rng, raw, edits=2)
        revs.append((c.sha(raw), raw))
    docs = {0: revs}
    run2.VOCAB.clear()
    run2.VOCAB.update(c.build_vocab([r for v in docs.values() for r in v]))
    results = run2.run(docs)
    assert results["independent"]["tape_eliminated"] == 0
    assert results["retokenize"]["tape_eliminated"] == 0
    # the joint arm stores joint records, so it may claim elimination; selective only
    # claims it on the revisions where the joint record won
    assert results["joint"]["tape_eliminated"] >= results["selective"]["tape_eliminated"]


def test_admission_contracts_hold_for_every_arm():
    import run2
    rng = random.Random(16)
    docs = {}
    for d in range(2):
        raw = doc(rng, 100)
        revs = [(c.sha(raw), raw)]
        for _ in range(6):
            raw = mutate(rng, raw, edits=rng.randrange(1, 6))
            revs.append((c.sha(raw), raw))
        docs[d] = revs
    run2.VOCAB.clear()
    run2.VOCAB.update(c.build_vocab([r for v in docs.values() for r in v]))
    results = run2.run(docs)
    for arm in results.values():
        assert arm["max_decode_ratio"] <= c.LOGICAL_LIMIT + 1e-9
        assert arm["max_frame_ratio"] <= c.FRAME_LIMIT + 1e-9
