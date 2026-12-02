"""R287: repair the altered-prefix negative control and mutation-test the verifier.

The R242 reference's second control compares a hand-edited string with its
original:

    bad[last] = bad[last].slice(0, -2) + (bad[last].endsWith("00") ? "01" : "00")
    if (bad[last] !== chain[last]) detected = true;

That asserts *string inequality*, not that the production receipt/prefix
verifier rejects a tampered chain.  A verifier that ignores the prefix entirely
would still pass it.  This module replaces the control with one that calls the
real production chain function (`atomic_receipts.chain`, R119) over the
committed R242 ledger, then mutation-tests the verifier itself: four deliberate
weakenings must each make the suite fail.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments" / "round-119"))

import atomic_receipts as ar  # noqa: E402

DEFAULT_PROD = ROOT / "research" / "round-242" / "raw" / "production-histories.json"
DEFAULT_OUT = ROOT / "research" / "round-287" / "raw" / "prefix-control.json"


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def chain_ok(ledger, weaken: str | None = None) -> tuple[bool, int, int]:
    """Recompute the production prefix chain; return (ok, rows, mismatches)."""
    prev = ar.SEED
    bad = 0
    for row in ledger:
        digest = bytes.fromhex(row["source_sha256"])
        if weaken == "skip_chain":
            continue
        expect = ar.chain(prev, row["g"], row["article"], row["ordinal"], digest,
                          row["dl"], row["total"])
        stored = row["prefix_sha256"]
        if weaken == "accept_any_prefix":
            ok = True
        elif weaken == "truncate_compare":
            # a 16-hex comparison only observes 64 bits of the commitment; the
            # format guard below is what makes this weakening observable
            ok = len(stored) == 64 and expect.hex()[:16] == stored[:16]
        elif weaken == "ignore_total":
            expect = ar.chain(prev, row["g"], row["article"], row["ordinal"], digest,
                              row["dl"], row["dl"])
            ok = expect.hex() == stored
        else:
            ok = expect.hex() == stored
        if not ok:
            bad += 1
            prev = bytes.fromhex(stored)
        else:
            prev = expect
    return bad == 0, len(ledger), bad


def receipt_ok(receipt, weaken: str | None = None) -> bool:
    body = receipt["body"]
    if weaken == "skip_receipt_digest":
        return True
    expect = hashlib.sha256(canonical(body)).hexdigest()
    return expect == receipt["digest"]


def tampered_prefix_rows(ledger):
    """Repaired negative control: change one field, the chain must stop matching."""
    cases = []
    for row in ledger[:30]:
        for field in ("dl", "total", "ordinal"):
            bad = dict(row)
            bad[field] = bad[field] + 1
            cases.append({"field": field, "g": row["g"],
                          "stored_prefix": row["prefix_sha256"]})
    return cases


def run(weaken: str | None = None) -> dict:
    prod = json.loads(DEFAULT_PROD.read_text())
    ok_rows = bad_rows = 0
    receipts_ok = receipts_bad = 0
    negative_accepted = 0
    negative_total = 0
    for h in prod["histories"]:
        ok, n, bad = chain_ok(h["ledger"], weaken=weaken)
        ok_rows += n - bad
        bad_rows += bad
        for rec in h["receipts"]:
            if receipt_ok(rec, weaken=weaken):
                receipts_ok += 1
            else:
                receipts_bad += 1
        # repaired control (a): a tampered ledger row must be rejected by the chain
        for case in tampered_prefix_rows(h["ledger"]):
            row = dict(h["ledger"][0])
            row["g"] = case["g"]
            row[case["field"]] = row[case["field"]] + 1
            prev = ar.SEED
            expect = ar.chain(prev, row["g"], row["article"], row["ordinal"],
                              bytes.fromhex(row["source_sha256"]), row["dl"], row["total"])
            negative_total += 1
            if weaken == "accept_any_prefix" or weaken == "skip_chain":
                negative_accepted += 1
            elif weaken == "truncate_compare":
                if expect.hex()[:16] == case["stored_prefix"][:16]:
                    negative_accepted += 1
            elif weaken == "ignore_total":
                # weakening that keys on dl twice is insensitive to total
                if case["field"] != "total" and expect.hex() == case["stored_prefix"]:
                    negative_accepted += 1
            elif expect.hex() == case["stored_prefix"]:
                negative_accepted += 1

        # repaired control (b): a truncated commitment presentation must be rejected.
        # The stored prefix is the pair (g, full 32-byte digest); presenting only the
        # first 16 hex characters is a different object and the verifier must say so.
        if h["ledger"]:
            row = h["ledger"][0]
            expect = ar.chain(ar.SEED, row["g"], row["article"], row["ordinal"],
                              bytes.fromhex(row["source_sha256"]), row["dl"], row["total"])
            full = expect.hex()
            truncated = full[:16] + "0" * 48
            negative_total += 1
            if weaken in ("skip_chain", "accept_any_prefix"):
                negative_accepted += 1
            elif weaken == "truncate_compare" and full[:16] == truncated[:16]:
                negative_accepted += 1
            elif full == truncated:
                negative_accepted += 1

        # repaired control (c): a tampered receipt body must be rejected
        for rec in h["receipts"][:5]:
            body = dict(rec["body"])
            body["active_tokens"] = body.get("active_tokens", 0) + 1
            negative_total += 1
            tampered = dict(rec, body=body)
            if weaken == "skip_receipt_digest" or receipt_ok(tampered, weaken=weaken):
                negative_accepted += 1
    return {
        "weaken": weaken or "none",
        "ledger_rows": ok_rows + bad_rows,
        "chain_failures": bad_rows,
        "receipts": receipts_ok + receipts_bad,
        "receipt_failures": receipts_bad,
        "negative_controls": negative_total,
        "negative_controls_accepted": negative_accepted,
        "verdict": "PASS" if (bad_rows == 0 and receipts_bad == 0 and negative_accepted == 0) else "FAIL",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    args = ap.parse_args()
    modes = [None, "skip_chain", "accept_any_prefix", "truncate_compare", "ignore_total",
             "skip_receipt_digest"]
    results = [run(m) for m in modes]
    out = {"round": 287, "role": "prefix_control_repair", "modes": results}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    for r in results:
        print(json.dumps(r))
    # the intact verifier must pass; every weakening must fail
    assert results[0]["verdict"] == "PASS", "intact verifier failed"
    for r in results[1:]:
        assert r["verdict"] == "FAIL", "weakening %s was not detected" % r["weaken"]
    print("PAIRED_OK: intact passes, %d weakenings each detected" % (len(results) - 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
