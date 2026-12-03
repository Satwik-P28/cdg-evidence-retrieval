#!/usr/bin/env python3
"""Bounded prospective confirmation pilot; no dependencies or model calls.

One-sided exact binomial test on independent, preregistered paired units.
A win requires strict baseline_ns > minimum_ratio * candidate_ns AND both
outputs passing the frozen correctness oracle. Ties count as nonwins.
Bonferroni across the complete registered family, including failed tests.
This is a test of P(win)>1/2, not mean speedup or a general performance
guarantee. No sequential peeking, pooled pseudoreplicates, or holdout reuse.
The caller must independently establish protocol digest, independence of units,
correctness, data partition, and provenance. Does NOT authorize promotion.
"""
import argparse
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
import unittest

MAX_UNITS = 256
MAX_TESTS = 64

def require(ok, message):
    if not ok:
        raise ValueError(message)

def load_strict(raw):
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, "duplicate JSON field")
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))

def exact_tail(n, wins):
    require(type(n) is int and type(wins) is int and 1 <= n <= MAX_UNITS
            and 0 <= wins <= n, "invalid binomial inputs")
    return Fraction(sum(math.comb(n, j) for j in range(wins, n + 1)), 2**n)

def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names), "unexpected or missing fields")

def identifier(s):
    return type(s) is str and 0 < len(s) <= 128

def rational(s):
    require(type(s) is str and 0 < len(s) <= 32, "use bounded rational strings")
    return Fraction(s)

def ratio_string(x):
    return str(x)

def assess(protocol_raw, expected_sha256, results_raw):
    require(len(protocol_raw) <= 1024*1024 and len(results_raw) <= 16*1024*1024,
            "input exceeds bounded size")
    require(hashlib.sha256(protocol_raw).hexdigest() == expected_sha256,
            "protocol digest mismatch")
    protocol, results = load_strict(protocol_raw), load_strict(results_raw)
    fields(protocol, ("version", "family_id", "alpha", "tests"))
    require(type(protocol["version"]) is int and protocol["version"] == 1
            and identifier(protocol["family_id"]), "unsupported protocol")
    alpha = rational(protocol["alpha"])
    require(0 < alpha <= Fraction(1, 20), "alpha must be in (0, 0.05]")
    tests = protocol["tests"]
    require(type(tests) is list and 1 <= len(tests) <= MAX_TESTS, "invalid family")
    fields(results, ("protocol_sha256", "tests"))
    require(results["protocol_sha256"] == expected_sha256, "results protocol mismatch")
    require(type(results["tests"]) is dict, "invalid result tests")
    cutoff = alpha / len(tests)
    ids, reports = set(), []
    for test in tests:
        fields(test, ("id", "units", "minimum_ratio"))
        tid, units = test["id"], test["units"]
        require(identifier(tid) and tid not in ids, "duplicate/invalid test id")
        ids.add(tid)
        require(type(units) is list and 1 <= len(units) <= MAX_UNITS
                and all(identifier(u) for u in units)
                and len(set(units)) == len(units), "invalid unit list")
        minimum = rational(test["minimum_ratio"])
        require(minimum >= 1, "ratio must be at least one")
        rows = results["tests"].get(tid)
        # Missing/failed tests remain in the family. Never shrink denominator.
        if rows is None:
            reports.append({"id": tid, "status": "INCOMPLETE", "p": "1"})
            continue
        require(type(rows) is list and len(rows) <= len(units), "invalid rows")
        observed = {}
        for row in rows:
            fields(row, ("unit", "baseline_ns", "candidate_ns", "oracle_pass"))
            u = row["unit"]
            require(identifier(u) and u in units and u not in observed, "unexpected/repeated unit")
            require(type(row["oracle_pass"]) is bool, "invalid oracle flag")
            for key in ("baseline_ns", "candidate_ns"):
                require(type(row[key]) is int and 0 < row[key] <= 10**18, "invalid timing")
            observed[u] = row
        if len(observed) != len(units):
            reports.append({"id": tid, "status": "INCOMPLETE", "p": "1"})
            continue
        wins = sum(r["oracle_pass"] and r["baseline_ns"] > minimum*r["candidate_ns"]
                   for r in observed.values())
        p = exact_tail(len(units), wins)
        correctness = all(r["oracle_pass"] for r in observed.values())
        reports.append({"id": tid, "n": len(units), "wins": wins, "p": ratio_string(p),
                        "status": ("PASS_STATISTICAL_SCREEN" if correctness and p <= cutoff
                                   else "FAIL_SCREEN")})
    require(set(results["tests"]) <= ids, "unregistered test")
    return {"family_id": protocol["family_id"], "protocol_sha256": expected_sha256,
            "per_test_alpha": ratio_string(cutoff), "tests": reports,
            "promotion_authorized": False,
            "scope": "fixed independent paired units; no claim of external validation"}

class Controls(unittest.TestCase):
    def fixture(self, n=8, count=1):
        units = [str(i) for i in range(n)]
        p = {"version": 1, "family_id": "control", "alpha": "1/20",
             "tests": [{"id": str(j), "units": units, "minimum_ratio": "11/10"}
                       for j in range(count)]}
        r = {"tests": {str(j): [{"unit": u, "baseline_ns": 120,
                                 "candidate_ns": 100, "oracle_pass": True} for u in units]
                       for j in range(count)}}
        return p, r
    def run_fixture(self, p, r):
        raw = json.dumps(p).encode()
        digest = hashlib.sha256(raw).hexdigest()
        r["protocol_sha256"] = digest
        return assess(raw, digest, json.dumps(r).encode())
    def test_positive_and_tie(self):
        p, r = self.fixture()
        self.assertEqual(self.run_fixture(p,r)["tests"][0]["status"], "PASS_STATISTICAL_SCREEN")
        for row in r["tests"]["0"]:
            row["baseline_ns"] = 110
        self.assertEqual(self.run_fixture(p,r)["tests"][0]["wins"], 0)
    def test_oracle_failure(self):
        p, r = self.fixture()
        r["tests"]["0"][0]["oracle_pass"] = False
        self.assertEqual(self.run_fixture(p,r)["tests"][0]["status"], "FAIL_SCREEN")
    def test_missing_family_member_and_partial(self):
        p,r = self.fixture(n=5,count=2)
        del r["tests"]["1"]
        out = self.run_fixture(p,r)
        self.assertEqual(out["per_test_alpha"], "1/40")
        self.assertEqual([v["status"] for v in out["tests"]], ["FAIL_SCREEN","INCOMPLETE"])
        r["tests"]["0"].pop()
        self.assertEqual(self.run_fixture(p,r)["tests"][0]["status"], "INCOMPLETE")
    def test_invalid(self):
        p,r = self.fixture()
        r["tests"]["0"][0]["unit"] = r["tests"]["0"][1]["unit"]
        with self.assertRaises(ValueError):
            self.run_fixture(p,r)
        with self.assertRaises(ValueError):
            assess(b"{}", "0"*64, b"{}")
        with self.assertRaises(ValueError):
            load_strict(b'{"a":1,"a":2}')
    def test_exact_null_size(self):
        for n in range(1, 17):
            for cutoff in (Fraction(1,20), Fraction(1,40), Fraction(1,100)):
                mass = sum(Fraction(math.comb(n,k),2**n) for k in range(n+1)
                           if exact_tail(n,k) <= cutoff)
                self.assertLessEqual(mass,cutoff)
    def test_scope(self):
        p,r = self.fixture()
        self.assertFalse(self.run_fixture(p,r)["promotion_authorized"])

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--protocol", type=Path)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    if args.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Controls)).wasSuccessful() else 1
    if not all((args.protocol, args.expected_sha256, args.results)):
        parser.error("need protocol, externally pinned expected SHA-256, and results")
    print(json.dumps(assess(args.protocol.read_bytes(), args.expected_sha256,
                            args.results.read_bytes()), indent=2, sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
