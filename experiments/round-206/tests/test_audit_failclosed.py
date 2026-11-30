"""Fail-closed tests for the R206 publication audit.

The audit used to print a problem and exit 0. A claim defect therefore could not
fail a CI job. These tests pin the new contract:

    all claims MET/LOCATED            -> exit 0
    a re-derivation disagrees         -> exit 1  (MISMATCH / FAIL / NOT FOUND)
    an input cannot be read or parsed -> exit 2  (ERROR)

Altered inputs are written to a temporary root; the committed evidence files are
never modified by these tests.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import audit  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
REAL_CPYTHON = ROOT / "experiments/round-129/results-cpython.json"


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "ROOT", tmp_path)
    monkeypatch.setattr(audit, "CLAIMS", [])
    return tmp_path


def copy_into(root, rel, source=REAL_CPYTHON):
    dest = root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return dest


def claim_m13():
    audit.recomputed("M13", "CPython snapshot archive", "experiments/round-129/results-cpython.json",
                     "result.policies.snapshot.sqlite_bytes", 9166848)
    return audit.CLAIMS[-1]


def test_the_real_audit_passes_and_its_ledger_is_reconciled():
    assert audit.main(["--out", str(REAL_CPYTHON.parent / "_r237_audit_out.json")]) == 0
    out = json.loads((REAL_CPYTHON.parent / "_r237_audit_out.json").read_text())
    (REAL_CPYTHON.parent / "_r237_audit_out.json").unlink()
    # 36 recomputed + 8 located = 44 claims. research/REPRODUCE.md said 34 until R237;
    # the ledger grew when A16 added M21B and M21C. The raw ledger, not the prose, is the authority.
    assert out["summary"] == {"MET": 36, "LOCATED": 8}
    ids = [c["id"] for c in out["claims"]]
    assert len(ids) == 44 and len(set(ids)) == 44


def test_altered_metric_exits_nonzero(isolated):
    dest = copy_into(isolated, "experiments/round-129/results-cpython.json")
    data = json.loads(dest.read_text())
    data["result"]["policies"]["snapshot"]["sqlite_bytes"] += 1
    dest.write_text(json.dumps(data))
    claim_m13()
    rows = audit.evaluate()
    assert rows[0]["status"] == "MISMATCH"
    assert audit.main(["--root", str(isolated), "--out", str(isolated / "out.json")]) == 1


def test_missing_input_exits_two(isolated):
    claim_m13()  # nothing is copied: the source file does not exist
    rows = audit.evaluate()
    assert rows[0]["status"] == "ERROR"
    assert audit.main(["--root", str(isolated), "--out", str(isolated / "out.json")]) == 2


def test_corrupt_input_exits_two(isolated):
    dest = copy_into(isolated, "experiments/round-129/results-cpython.json")
    dest.write_text('{"round": 129, "result": {')
    claim_m13()
    assert audit.evaluate()[0]["status"] == "ERROR"
    assert audit.main(["--root", str(isolated), "--out", str(isolated / "out.json")]) == 2


def test_missing_located_integer_exits_nonzero(isolated):
    dest = copy_into(isolated, "experiments/round-129/results-cpython.json")
    data = json.loads(dest.read_text())
    data["result"]["policies"]["snapshot"]["sqlite_bytes"] = 1
    dest.write_text(json.dumps(data))
    audit.located("L-test", "an integer that no longer exists", "experiments/round-129/results-cpython.json",
                  9166848)
    assert audit.evaluate()[0]["status"] == "NOT FOUND"
    assert audit.main(["--root", str(isolated), "--out", str(isolated / "out.json")]) == 1


def test_derived_predicate_failure_is_reported_as_fail(isolated):
    copy_into(isolated, "experiments/round-129/results-cpython.json")
    audit.recomputed("P-test", "bounded archive is smaller than snapshot", "experiments/round-129/results-cpython.json",
                     "result.policies", True,
                     derive=lambda d: d["bounded_anchor"]["sqlite_bytes"] > d["snapshot"]["sqlite_bytes"],
                     predicate=True)
    rows = audit.evaluate()
    assert rows[0]["status"] == "FAIL"
    assert audit.main(["--root", str(isolated), "--out", str(isolated / "out.json")]) == 1
