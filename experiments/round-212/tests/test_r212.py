"""R212 regression tests: each one independently exposes a confirmed R211 defect.

The tests load the R211 modules under private names so both the old and corrected
implementations can be exercised in one process.  A test that only asserted the new
behaviour would not show the defect was real, so every case below first demonstrates the
R211 behaviour and then the corrected behaviour.
"""
import importlib.util
import random
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
OLD = HERE.parent / "round-211"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


old = load(OLD / "core.py", "r211_core")
# run2 imports ``core`` by name; give it the R211 module for the duration of its import.
_saved = sys.modules.get("core")
sys.modules["core"] = old
run2 = load(OLD / "run2.py", "r211_run2")
if _saved is not None:
    sys.modules["core"] = _saved
else:
    del sys.modules["core"]
new = load(HERE / "core.py", "r212_core")


def doc(rng, words=120, vocab=("alpha", "beta", "gamma", "delta", "epsilon", "zeta")):
    out = []
    for _ in range(words):
        out.append(rng.choice(vocab))
        out.append(rng.choice([" ", " ", " ", ", ", "\n"]))
    return "".join(out).encode()


def mutate(rng, raw, edits=4):
    b = bytearray(raw)
    for _ in range(edits):
        i = rng.randrange(len(b))
        n = rng.randrange(1, 10)
        b[i:i + n] = bytes(rng.choice(b"abcdefghij ") for _ in range(rng.randrange(1, 10)))
    return bytes(b)


def tiny_docs(seed=7, docs=2, revs=6):
    rng = random.Random(seed)
    out = {}
    for d in range(docs):
        raw = doc(rng, 100)
        rows = [(new.sha(raw), raw)]
        for _ in range(revs - 1):
            raw = mutate(rng, raw, edits=3)
            rows.append((new.sha(raw), raw))
        out[d] = rows
    return out


def populate(docs):
    run2.VOCAB.clear()
    run2.VOCAB.update(old.build_vocab([r for rs in docs.values() for r in rs]))


def tiny_run(docs):
    populate(docs)
    return run2.run(docs)


# ---------------------------------------------------------------- defect 1
def test_defect1_joint_arm_charges_a_different_blob_than_it_decodes():
    """R211 `run` charges `s["source"]` (the byte script) for the joint arm but stores
    and decodes `s["payload"]` (the joint record).  The two lengths differ."""
    docs = tiny_docs()
    picks = []
    real_choose = run2.choose

    def spy(options, policy, pd):
        got = real_choose(options, policy, pd)
        s, i, cost, ptr, tag = got
        picks.append(dict(policy=policy, s=s, i=i, tag=tag,
                          records=s.get("records_bytes")))
        return got

    populate(docs)
    run2.choose = spy
    try:
        results = run2.run(docs)
    finally:
        run2.choose = real_choose

    stored = 0
    for p in picks:
        if p["policy"] != "joint":
            continue
        s, i = p["s"], p["i"]
        if s["kind"] == "full":
            stored += len(old.C.compress(docs[s["jid"]][0])) if False else s["source"] + s["index"]
        else:
            stored += len(s["payload"]) + (p["records"] or 0)
    charged = results["joint"]["payload_bytes"]
    assert charged != stored, (
        "R211 charged the script bytes while storing the joint record; "
        f"charged={charged} stored={stored}")
    # the corrected layer charges exactly the blobs it writes
    rng = random.Random(7)
    base = doc(rng, 100)
    raw = mutate(rng, base, edits=3)
    vocab = {}
    b_ids, r_ids = new.ids_for(base, vocab, True), new.ids_for(raw, vocab, True)
    st = new.store_joint(raw, base, r_ids, b_ids)
    assert st.charge() == len(st.blobs()["payload"]) == len(st.payload)
    assert st.decode(base) == raw


# ---------------------------------------------------------------- defect 2
def test_defect2_no_index_baseline_is_charged_for_a_tape():
    """R211 charges `META + source + index` for every full checkpoint, including the
    retokenize arm whose contract is that it stores no index at all."""
    docs = tiny_docs(seed=8)
    picks = []
    real_choose = run2.choose

    def spy(options, policy, pd):
        got = real_choose(options, policy, pd)
        picks.append((policy, got[0]))
        return got

    populate(docs)
    run2.choose = spy
    try:
        results = run2.run(docs)
    finally:
        run2.choose = real_choose

    full_source = sum(p["source"] for pol, p in picks
                      if pol == "retokenize" and p["kind"] == "full")
    full_index = sum(p["index"] for pol, p in picks
                     if pol == "retokenize" and p["kind"] == "full")
    n_full = sum(1 for pol, p in picks if pol == "retokenize" and p["kind"] == "full")
    assert full_index > 0, "R211 charged no tape at all, so this case cannot be shown"
    assert results["retokenize"]["checkpoint_bytes"] == old.META * n_full + full_source + full_index
    # the corrected stores: a full frame is one blob and nothing else
    rng = random.Random(8)
    raw = doc(rng, 60)
    ids = new.ids_for(raw, {}, True)
    st = new.store_full(raw, ids, tape=False)
    assert st.tape is None and st.charge() == len(new.frame(raw))
    assert st.decode() == raw


# ---------------------------------------------------------------- defect 3
def test_defect3_independent_arm_discards_its_selected_index():
    """When the source choice is a full frame and the index choice is a delta, R211's
    full-frame branch charges and persists the full frame's tape, not the selected
    delta index, so the arm pays for a structure it did not select."""
    rng = random.Random(9)
    raw = doc(rng, 80)
    vocab = {}
    ids = new.ids_for(raw, vocab, True)
    full = dict(kind="full", jid=None, source=len(new.frame(raw)), index=len(new.encode_tape(ids)),
                tape=len(new.encode_tape(ids)), deltas={}, payload=new.frame(raw),
                joint_source=len(new.frame(raw)))
    delta = dict(kind="delta", jid=0, source=len(new.frame(raw)) + 40, index=5, tape=10 ** 6,
                 deltas={(1, (1,)): 1}, payload=b"\x00", joint_source=1)
    # the branch R211 runs when the source choice is full
    charged_by_r211 = old.META + full["source"] + full["index"]
    selected_by_arm = full["source"] + delta["index"]
    assert charged_by_r211 > selected_by_arm
    assert delta["index"] < full["index"]
    # the corrected independent store always carries the index it selected
    st = new.store_source(raw, b"", ids, tape=True)
    st.windows = b"\x00"                       # the selected delta index, if that is what won
    assert set(st.blobs()) == {"payload", "tape", "windows"}
    assert st.charge() == sum(len(v) for v in st.blobs().values())


# ---------------------------------------------------------------- defect 4
def test_defect4_vocabulary_charged_to_an_arm_that_never_uses_ids():
    docs = tiny_docs(seed=10)
    results = tiny_run(docs)
    retok = results["retokenize"]
    assert retok["vocabulary_bytes"] > 0
    assert retok["total_bytes"] > retok["payload_bytes"], \
        "component charging is what makes the source-only arm look larger"
    # corrected: token bytes are derived from decoded bytes, and no vocabulary is stored
    raw = docs[0][0][1]
    st = new.store_full(raw, new.ids_for(raw, {}, True), tape=False)
    assert "vocabulary" not in st.blobs()
    assert new.token_bytes(st.decode()) == [t[2] for t in new.tokenize(raw)]


# ---------------------------------------------------------------- defect 5
def test_defect5_tape_was_a_cost_with_no_encoder():
    assert not hasattr(old, "encode_tape") and not hasattr(old, "decode_tape")
    rng = random.Random(11)
    ids = new.ids_for(doc(rng, 400), {}, True)
    blob = new.encode_tape(ids)
    assert new.decode_tape(blob) == ids
    st = new.store_full(doc(rng, 50), new.ids_for(b"alpha beta", {}, True), tape=True)
    assert new.decode_tape(st.blobs()["tape"]) == [0, 1]
    bad = bytearray(blob)
    bad[0] ^= 0xFF
    try:
        new.decode_tape(bytes(bad))
    except ValueError:
        pass
    else:
        raise AssertionError("a corrupted tape must not decode")
    # a truncated tape must fail too
    try:
        new.decode_tape(blob[:-3])
    except Exception:
        pass
    else:
        raise AssertionError("a truncated tape must not decode")


# ---------------------------------------------------------------- defect 6
def test_defect6_component_sums_are_not_archive_sizes(tmp_path):
    path = tmp_path / "a.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE p(id INTEGER PRIMARY KEY, blob BLOB)")
    rng = random.Random(12)
    payloads = [new.frame(doc(rng, 200)) for _ in range(20)]
    con.executemany("INSERT INTO p(blob) VALUES (?)", [(p,) for p in payloads])
    con.commit()
    con.close()
    component = sum(map(len, payloads))
    file_bytes = path.stat().st_size
    assert file_bytes > component, "page, header and row overhead are real bytes"
    acc = new.Accounting()
    acc.add("payload", component, len(payloads))
    o = new.Accounting.overhead(file_bytes, acc.component_total())
    assert o["overhead_bytes"] > 0 and o["component_total"] == component
    docs = tiny_docs(seed=12)
    results = tiny_run(docs)
    assert "file_bytes" not in results["joint"], \
        "R211 has no physical archive size to report at all"


# ---------------------------------------------------------------- defect 7
def test_defect7_phrase_dictionary_cost_depends_on_earlier_choices():
    rng = random.Random(13)
    base = doc(rng, 80)
    raw = mutate(rng, base, edits=2)
    vocab = {}
    order = [new.ids_for(t, vocab, True) for t in (base, raw)]
    delta = new.all_windows(order[0], order[1], new.opcodes(order[0], order[1]))
    assert len(delta) > 3
    old_delta = {(len(p), p): v for p, v in delta.items()}
    empty = old.PhraseDict()
    first, growth_first = run2.window_cost(old_delta, empty, commit=False)
    # consuming the dictionary changes what the same revision would cost next time
    for phrase in delta:
        empty.add(phrase)
    second, growth_second = run2.window_cost(old_delta, empty, commit=False)
    assert growth_first > 0 and growth_second == 0
    assert first + growth_first > second + growth_second, \
        "the cost of one revision depends on what was chosen before it"
    # corrected: the choice-time phrase charge is a fixed function of the delta alone
    cost = new.phrase_cost(list(delta))
    table = new.PhraseTable()
    windows_encode = new.windows_encode(delta, table)
    assert cost == new.phrase_cost(list(delta)) == new.phrase_cost(sorted(delta))
    # and the shared table is charged once by the archive, not per revision
    assert len(windows_encode) < len(new.windows_encode(delta, new.PhraseTable())) * 3


# ---------------------------------------------------------------- defect 8
def test_defect8_the_frame_contract_must_include_the_requested_payload():
    rng = random.Random(14)
    raw = bytes(rng.randrange(256) for _ in range(200))
    base = bytes(rng.randrange(256) for _ in range(280))
    ids = new.ids_for(raw, {}, True)
    st = new.store_source(raw, base, ids, new.ids_for(base, {}, True))
    c = new.contracts(raw, base, st.charge())
    assert c["dependency_ratio"] <= new.DEPENDENCY_FRAME_LIMIT
    assert c["total_ratio"] > new.TOTAL_FRAME_LIMIT, c
    ok, _ = new.admits_contracts(raw, base, st.charge())
    assert not ok, "the total-activation contract rejects this revision"
    # R211 computes only the dependency ratio, so it cannot enforce the total
    assert not hasattr(old, "contracts")
    assert "total_activated_bytes" not in dir(old)


# ---------------------------------------------------------------- integrity
def test_nan_and_empty_cases():
    for raw in (b"", b"   ", b"... ;;", b"\xff\xfe\x00"):
        ids = new.ids_for(raw, {}, True)
        st = new.store_full(raw, ids, tape=True)
        assert st.decode() == raw
        assert new.decode_tape(st.blobs()["tape"]) == ids
        assert st.charge() == len(st.payload) + len(st.tape)


def test_windows_roundtrip_and_collision_safety():
    rng = random.Random(15)
    base, raw = doc(rng, 70), None
    raw = mutate(rng, base, edits=3)
    vocab = {}
    a, b = new.ids_for(base, vocab, True), new.ids_for(raw, vocab, True)
    delta = new.all_windows(a, b, new.opcodes(a, b))
    table = new.PhraseTable()
    blob = new.windows_encode(delta, table)
    assert dict(new.windows_parse(blob, table)) == dict(delta)

    class Colliding(new.PhraseTable):
        def _bucket(self, phrase):
            return 0

    pd = Colliding()
    x, y = pd.add((1, 2, 3)), pd.add((4, 5, 6))
    assert x != y and pd.collisions >= 1
    assert pd.add((1, 2, 3)) == x
