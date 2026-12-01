"""R286 unit tests: each contract must catch its own class and miss the others.

Run: .venv/bin/python experiments/round-286/test_integrity.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import integrity as I  # noqa: E402

checks = 0
failures = []


def check(name, cond):
    global checks
    checks += 1
    if not cond:
        failures.append(name)


def main() -> int:
    raw = b"the quick brown fox jumps over the lazy dog" * 4
    frame = I.compress(raw, None, checksum=False)
    chk = I.compress(raw, None, checksum=True)
    src = I.sha256(raw)

    check("plain frame decodes", I.decode(frame, None) == raw)
    check("checksum frame decodes", I.decode(chk, None) == raw)
    check("checksum adds bytes", len(chk) == len(frame) + 4)

    # a valid frame for different content
    other = I.compress(b"a different payload with the same shape!", None, checksum=False)
    check("replace payload", I.decode(other, None) != raw)

    # contract behaviour: frame_only accepts a different valid frame; source digest rejects
    check("frame_only accepts substitution",
          I.verify_frame_only(other, len(I.decode(other, None)), src, I.sha256(other), None))
    check("source_digest rejects substitution",
          not I.verify_source_digest(other, len(I.decode(other, None)), src, I.sha256(other), None))
    check("frame_digest rejects substitution",
          not I.verify_frame_digest(other, len(I.decode(other, None)), src, I.sha256(frame), None))

    # the core R286 finding: a *valid* frame for different content of the same
    # length is accepted by a decode-and-length verifier and rejected only by the
    # stored source digest.  This is the class the declared R242 control misses.
    alt_raw = raw[:-1] + b"X"
    alt = I.compress(alt_raw, None, checksum=False)
    check("substitution keeps the length", len(I.decode(alt, None)) == len(raw))
    check("frame_only accepts equal-length substitution",
          I.verify_frame_only(alt, len(raw), src, I.sha256(alt), None))
    check("source_digest rejects equal-length substitution",
          not I.verify_source_digest(alt, len(raw), src, I.sha256(alt), None))

    # a corrupted compressed representation is caught by the decoder itself
    bad = bytearray(chk)
    bad[3] ^= 0xFF
    try:
        I.decode(bytes(bad), None)
        corrupted_rejected = False
    except Exception:
        corrupted_rejected = True
    check("corrupt magic is rejected by the decoder", corrupted_rejected)

    # the manifest binds *sequence*, not dict key order (keys are sorted)
    check("manifest root is key-order insensitive",
          I.manifest_root([{"g": 1, "n": 1}]) == I.manifest_root([{"n": 1, "g": 1}]))
    check("manifest root detects reorder",
          I.manifest_root([{"g": 1}, {"g": 2}]) != I.manifest_root([{"g": 2}, {"g": 1}]))
    check("manifest root binds receipts",
          I.manifest_root([{"g": 1}], ["a"]) != I.manifest_root([{"g": 1}], ["b"]))

    print("checks=%d failures=%d" % (checks, len(failures)))
    for f in failures:
        print("FAIL", f)
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
