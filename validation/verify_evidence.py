"""Freeze and verify the seven-cohort input/plan digests and the six receipt sets.

The manuscript makes claims over seven cohorts. Six of them are Git histories and
one is the derived NewsEdits/AP workload. Each cohort has an *input identity*
(the dataset manifest digest the harness asserts before measuring anything) and,
for six of the seven, a *query-plan digest*. Each corpus also has one receipt
commitment digest per evaluated arm; all four arms in a corpus must produce the
same digest, and the six corpora give six distinct sets.

`--freeze` writes validation/cohort_manifest.json from the committed result
files. The default mode re-derives the same values from the working tree and
fails (nonzero) on any drift, missing file, or arm-level receipt disagreement.
Freezing is a one-time act: the frozen file is what the audit protects, and no
historical result JSON is modified by either mode.

One reconciliation is recorded rather than hidden. The R160 result files carry a
field named `manifest_sha256` that is *not* the dataset manifest digest: the
arm loop rebinds the local name `manifest` to a prefix-set manifest, so the last
value written is a receipt-prefix digest. The dataset manifest is asserted
inside `real_histories.run` against the frozen R129/R132 digest before any arm
is built. The frozen cohort manifest therefore records the asserted dataset
digest and keeps the result-file field separate.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FREEZE = ROOT / "validation" / "cohort_manifest.json"

# cohort -> (result file, frozen dataset-manifest file or None, key path)
COHORTS = {
    "cpython": dict(result="experiments/round-160/results-cpython.json",
                    dataset_source="experiments/round-129/results-cpython.json",
                    revisions=355, documents=80, pin="60403a5409ff2c3f3b07dd2ca91a7a3e096839c7",
                    repo="python/cpython", license="PSF-2.0"),
    "bips": dict(result="experiments/round-160/results-bips.json",
                 dataset_source="experiments/round-129/results-bips.json",
                 revisions=395, documents=80, pin="0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814",
                 repo="bitcoin/bips", license="per-BIP declarations"),
    "gitdocs": dict(result="experiments/round-160/results-gitdocs.json",
                    dataset_source="experiments/round-132/results-gitdocs-800-132.json",
                    revisions=667, documents=160, pin="777489f9e09c8d0dd6b12f9d90de6376330577a2",
                    repo="git/git", license="GPL-2.0 (upstream COPYING)"),
    "k8sdocs": dict(result="experiments/round-160/results-k8sdocs.json",
                    dataset_source="experiments/round-132/results-k8sdocs-800-132.json",
                    revisions=378, documents=141, pin="cd5dc586db87bc80666a54ce7ba113e19b062b91",
                    repo="kubernetes/website", license="CC-BY-4.0 docs / Apache-2.0 code"),
    "djangodocs": dict(result="experiments/round-206/results-djangodocs.json",
                       dataset_source=None,
                       revisions=621, documents=159, pin="c896b3e536e55ca6cf55515b236ba11cfda072b0",
                       repo="django/django", license="BSD-3-Clause"),
    "flaskdocs": dict(result="experiments/round-206/results-flaskdocs.json",
                      dataset_source=None,
                      revisions=609, documents=38, pin="49943b5a94413a530761350f04e896f76e8d620e",
                      repo="pallets/flask", license="BSD-3-Clause"),
    "ap-74364": dict(result="experiments/round-148/results-74364.json",
                     dataset_source=None,
                     revisions=74364, documents=12841, pin="NewsEdits AP split_sentences (derived text)",
                     repo="NewsEdits", license="research use; derived sentence text, not news bytes"),
}

ARMS_KEY = {"cpython": "policies", "bips": "policies", "gitdocs": "policies",
            "k8sdocs": "policies", "djangodocs": "integrated", "flaskdocs": "integrated"}


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def commit_of(rel):
    p = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", rel],
                       capture_output=True, text=True)
    return p.stdout.strip() or None


def load(rel):
    path = ROOT / rel
    if not path.exists():
        raise FileNotFoundError(rel)
    return json.loads(path.read_text())


def state():
    cohorts, receipts, problems = {}, {}, []
    for name, spec in COHORTS.items():
        rel = spec["result"]
        try:
            d = load(rel)
        except Exception as e:
            problems.append(f"{name}: cannot read {rel}: {type(e).__name__}: {e}")
            continue
        if spec["dataset_source"]:
            ds = load(spec["dataset_source"])
            dataset = ds["manifest_sha256"]
        else:
            dataset = d["manifest_sha256"]
        entry = dict(
            result_file=rel,
            result_file_sha256=sha256_file(ROOT / rel),
            result_file_commit=commit_of(rel),
            repo=spec["repo"], pin=spec["pin"], license=spec["license"],
            revisions=d.get("revisions"), documents=spec["documents"],
            dataset_manifest_sha256=dataset,
            dataset_manifest_source=spec["dataset_source"] or rel,
            query_plan_sha256=d.get("query_plan_sha256"),
            cutoffs=d.get("cutoffs"),
            recorded_manifest_field=d.get("manifest_sha256"),
        )
        if spec["dataset_source"]:
            entry["note"] = ("result-file manifest_sha256 is a prefix-set manifest rebound inside the "
                             "arm loop; the dataset digest here is the value asserted before measurement")
        if entry["revisions"] != spec["revisions"]:
            problems.append(f"{name}: revisions {entry['revisions']} != frozen {spec['revisions']}")
        cohorts[name] = entry

        arms = d.get(ARMS_KEY.get(name, "policies"))
        if arms:
            digests = {arm: a.get("receipt_commitments_sha256") for arm, a in arms.items()}
            uniq = set(v for v in digests.values() if v)
            if len(uniq) != 1:
                problems.append(f"{name}: receipt digests differ across arms: {digests}")
            receipts[name] = dict(arms=digests, digest=(uniq.pop() if len(uniq) == 1 else None))
    # the nested AP cohort shares the full-cohort manifest and receipt set
    if "ap-74364" in cohorts:
        for extra in ("experiments/round-151/results-74364.json",
                      "experiments/round-159/results-74364.json"):
            d = load(extra)
            if d.get("manifest_sha256") != cohorts["ap-74364"]["dataset_manifest_sha256"]:
                problems.append(f"{extra}: manifest {d.get('manifest_sha256')} != frozen AP manifest")
    return dict(cohorts=cohorts, receipts=receipts, problems=problems)


def main(argv=None):
    p = argparse.ArgumentParser(description="freeze/verify cohort manifests and receipt sets")
    p.add_argument("--freeze", action="store_true", help="write validation/cohort_manifest.json")
    p.add_argument("--json", action="store_true", help="print the computed state")
    a = p.parse_args(argv)

    s = state()
    missing_plans = [n for n, c in s["cohorts"].items() if not c["query_plan_sha256"]]
    if a.freeze:
        doc = dict(
            generated_utc=__import__("datetime").datetime.now(
                __import__("datetime").timezone.utc).isoformat(timespec="seconds"),
            generated_from_commit=subprocess.run(
                ["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True
            ).stdout.strip(),
            purpose=("frozen input/plan identities for the seven evaluated cohorts and the six "
                     "receipt commitment sets; verify_evidence.py fails on any later drift"),
            cohorts=s["cohorts"], receipts=s["receipts"],
            notes=[
                "No historical result JSON was edited to produce this file.",
                "Six of seven cohorts carry a committed query-plan digest; the AP cohort records "
                "its manifest only, because rounds 148/151/159 never wrote a plan digest.",
            ],
        )
        FREEZE.write_text(json.dumps(doc, indent=2) + "\n")
        print(json.dumps(dict(frozen=str(FREEZE.relative_to(ROOT)),
                              cohorts=len(s["cohorts"]), receipts=len(s["receipts"]),
                              problems=s["problems"], cohorts_without_plan=missing_plans)))
        return 0 if not s["problems"] else 1

    if not FREEZE.exists():
        print("VERIFY_FAIL no frozen cohort manifest; run with --freeze once", file=sys.stderr)
        return 2
    frozen = json.loads(FREEZE.read_text())
    problems = list(s["problems"])
    for name, want in frozen["cohorts"].items():
        got = s["cohorts"].get(name)
        if got is None:
            problems.append(f"{name}: missing from working tree")
            continue
        for key in ("dataset_manifest_sha256", "query_plan_sha256", "revisions", "pin"):
            if got[key] != want[key]:
                problems.append(f"{name}.{key}: {got[key]!r} != frozen {want[key]!r}")
    for name, want in frozen["receipts"].items():
        got = s["receipts"].get(name)
        if got is None:
            problems.append(f"receipt set {name}: missing")
        elif got["digest"] != want["digest"] or set(got["arms"]) != set(want["arms"]):
            problems.append(f"receipt set {name}: changed")
    if a.json:
        print(json.dumps(s, indent=2))
    print(json.dumps(dict(cohorts=len(frozen["cohorts"]), receipts=len(frozen["receipts"]),
                          problems=problems,
                          cohorts_without_plan=missing_plans)))
    if problems:
        for x in problems:
            print("VERIFY_ISSUE", x)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
