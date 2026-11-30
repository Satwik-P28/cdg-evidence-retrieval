"""Fail-closed tests for the frozen cohort manifest and the receipt digest sets.

Six four-arm receipt sets (R160 CPython/BIPs/Git/Kubernetes and R206 Django/Flask)
must each agree across arms; the AP cohort adds a two-arm set. A missing corpus
file, a changed dataset digest or a single altered arm digest must exit nonzero.
"""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "validation"))
import verify_evidence as ve  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
FILES = [
    "experiments/round-160/results-cpython.json",
    "experiments/round-160/results-bips.json",
    "experiments/round-160/results-gitdocs.json",
    "experiments/round-160/results-k8sdocs.json",
    "experiments/round-206/results-djangodocs.json",
    "experiments/round-206/results-flaskdocs.json",
    "experiments/round-148/results-74364.json",
    "experiments/round-151/results-74364.json",
    "experiments/round-159/results-74364.json",
    "experiments/round-129/results-cpython.json",
    "experiments/round-129/results-bips.json",
    "experiments/round-132/results-gitdocs-800-132.json",
    "experiments/round-132/results-k8sdocs-800-132.json",
]


@pytest.fixture
def mirrored(tmp_path, monkeypatch):
    for rel in FILES:
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    (tmp_path / "validation").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "validation/cohort_manifest.json",
                    tmp_path / "validation/cohort_manifest.json")
    monkeypatch.setattr(ve, "ROOT", tmp_path)
    monkeypatch.setattr(ve, "FREEZE", tmp_path / "validation/cohort_manifest.json")
    return tmp_path


def test_frozen_state_verifies(mirrored):
    assert ve.main([]) == 0


def test_altered_receipt_digest_in_one_arm_fails(mirrored):
    path = mirrored / "experiments/round-160/results-cpython.json"
    d = json.loads(path.read_text())
    d["policies"]["bounded_anchor" if "bounded_anchor" in d["policies"] else "marginal_revision"][
        "receipt_commitments_sha256"] = "0" * 64
    path.write_text(json.dumps(d))
    assert ve.main([]) == 1


def test_altered_dataset_manifest_fails(mirrored):
    path = mirrored / "experiments/round-206/results-flaskdocs.json"
    d = json.loads(path.read_text())
    d["manifest_sha256"] = "f" * 64
    path.write_text(json.dumps(d))
    assert ve.main([]) == 1


def test_missing_cohort_file_fails(mirrored):
    (mirrored / "experiments/round-160/results-k8sdocs.json").unlink()
    assert ve.main([]) == 1


def test_missing_freeze_file_fails(mirrored):
    (mirrored / "validation/cohort_manifest.json").unlink()
    assert ve.main([]) == 2
