"""Adversarial cases against _check_revision_source_binding at ae079181."""
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

from cdg import Engine, Scope
from cdg.errors import CorruptionError

PHRASE = "green"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def build(factory, compact=False):
    base = Path(tempfile.mkdtemp(prefix="atk-"))
    root = base / "engine"
    engine = Engine(root, write=True, compact_shared=compact, shared_index=compact)
    for doc, rev, data in factory:
        engine.add_revision(doc, rev, data)
    engine.commit_generation()
    return base, root


def rebind(root, rev_id, digest):
    path = root / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    hits = 0
    for document in manifest["documents"].values():
        for record in document["revisions"]:
            if record["revision_id"] == rev_id:
                record["source_sha256"] = digest
                hits += 1
    assert hits == 1, hits
    path.write_text(
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def attempt(name, base, root, probe=None):
    try:
        reader = Engine(root, write=False)
    except Exception as exc:  # noqa: BLE001
        print(f"{name}: REJECTED {type(exc).__name__}: {exc}")
        return
    detail = ""
    if probe is not None:
        try:
            detail = probe(reader)
        except Exception as exc:  # noqa: BLE001
            detail = f"probe raised {type(exc).__name__}: {exc}"
    print(f"{name}: OPEN OK {detail}")
    reader.close()


A1 = b"red green blue green"
B1 = b"green green"
SAME_SHAPE = b"xxx green yyyy green"   # 4 tokens, identical byte spans to A1
A2 = b"blue red"

# case 1: same token count, different spans (the PR's own case)
base, root = build([("alpha", "a1", A1), ("beta", "b1", B1), ("gamma", "g1", b"green green green green")])
rebind(root, "a1", sha(b"green green green green"))
attempt("count-mismatch / spans-differ", base, root)

# case 2: same token count AND same spans, different token text
base, root = build([("alpha", "a1", A1), ("beta", "b1", SAME_SHAPE)])
rebind(root, "a1", sha(SAME_SHAPE))
attempt(
    "same-count, same-spans, different bytes",
    base,
    root,
    lambda r: [
        (m.revision_id, tuple(m.byte_spans), [r.source_bytes(m.source_sha256)[s:e] for s, e in m.byte_spans])
        for m in r.find_matches("red", Scope.active(generation=1))
    ],
)

# case 3: rebind a live revision to a zero-token (whitespace-only) source
base, root = build([("alpha", "a1", A1), ("beta", "b1", b"   \n\t ")])
rebind(root, "a1", sha(b"   \n\t "))
attempt("rebind to zero-token source", base, root)

# case 4: two revisions share one source legitimately, then open
base, root = build([("alpha", "a1", A1), ("beta", "b1", A1)])
attempt("legit: two revisions share one source", base, root)

# case 5: rebind where only frame bytes are absent (frame file deleted)
base, root = build([("alpha", "a1", A1), ("beta", "b1", B1)])
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
frame = None
for document in manifest["documents"].values():
    for record in document["revisions"]:
        if record["revision_id"] == "a1":
            frame = record["frame_sha256"]
(root / "frames" / frame[:2] / f"{frame}.bin").unlink()
attempt("frame file deleted, manifest unchanged", base, root)

# case 6: tokenizer fingerprint edited to another identity
base, root = build([("alpha", "a1", A1)])
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
manifest["tokenizer"] = "cdg-word-v1/unicode-14.0.0"
(root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")), encoding="utf-8")
attempt("recorded tokenizer differs", base, root)

# case 7: source referenced but removed from store
base, root = build([("alpha", "a1", A1)])
pack = root / "sources.pack"
raw = pack.read_bytes()
(root / "manifest.json").read_text(encoding="utf-8")
pack.write_bytes(b"CDGSRC1\n")
attempt("source missing from store", base, root)

# case 8: deleted (tombstone) record given a source digest
base, root = build([("alpha", "a1", A1)])
writer = Engine(root, write=True)
writer.add_deletion("alpha", "gone")
writer.commit_generation()
writer.close()
manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
for document in manifest["documents"].values():
    for record in document["revisions"]:
        if record["revision_id"] == "gone":
            record["source_sha256"] = sha(A1)
            record["frame_sha256"] = sha(A1)
(root / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, separators=(",", ":")), encoding="utf-8")
attempt("tombstone given source/frame", base, root)

# case 9: compact (no frame) revision rebound to another source with equal token count
for doc_count in (2, 6):
    texts = [("doc%d" % i, "r%d" % i, (b"alpha beta gamma delta epsilon " * 40) + bytes([65 + i]) * 200) for i in range(doc_count)]
    base, root = build(texts, compact=True)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    compact = []
    for document in manifest["documents"].values():
        for record in document["revisions"]:
            if record["frame_sha256"] is None:
                compact.append((record["revision_id"], record["source_sha256"], record["n_tokens"]))
    print(f"compact-mode doc_count={doc_count}: compact records={compact}")
    if compact and doc_count >= 2:
        victim = compact[0]
        other = [
            (rev, digest)
            for rev, digest, n in compact[1:]
            if n == victim[2] and digest != victim[1]
        ]
        if other:
            rebind(root, victim[0], other[0][1])
            attempt(
                f"compact revision rebound (doc_count={doc_count})",
                base,
                root,
                lambda r: [
                    (m.revision_id, tuple(m.byte_spans)[:3])
                    for m in r.find_matches("alpha", Scope.active(generation=1))
                ],
            )
