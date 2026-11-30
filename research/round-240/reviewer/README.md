# R240 reviewer artifact — quick start

This directory is a **reviewer package**, not a certification. It contains three run
targets, the expected outputs of each, and an unexecuted CI definition. Human
reproduction status is **PENDING**: no unaffiliated person has run it yet, and the
extraction test in `../raw/extraction-test.json` is an automated run by the project's
own agent, not a human reproduction.

## 0. Requirements

* Linux x86-64, Python 3.12, gcc, git, ~500 MiB free disk for the smoke target.
* `node` ≥ 22 only for the independent reference (skip it and the smoke target says
  `SKIP`, it does not fail).
* Network only for the representative target (one public clone, ~40 MiB) and
  `pip install zstandard==0.25.0`.

```bash
python3 -m venv .venv && .venv/bin/pip install zstandard==0.25.0
```

## 1. Smoke target — about 3 minutes

```bash
PYTHON=$PWD/.venv/bin/python bash research/round-240/reviewer/run_smoke.sh
```

Expected output (last lines):

```
PASS fixture digest 3f3b260a750995bca68ca3a3bc2a4d4e43b3efec986811a13fbcf449a802c939
PASS reference agreement
PASS one known defect reported
PASS >=29 controls detected
SMOKE PASS
```

It rebuilds `artifact/build/cdgfts.so` from source (expect
`6e432d94b5e9a9bff48307a7deec865e8f6d34394965595c8da429e04f53a9b4`), regenerates the
fixture, runs the production archive, runs the Node reference, compares them on
P1–P13, and runs the adversarial controls. A `FAIL_WITH_DEFECTS` verdict from the
adversarial stage is **expected** — one control (`nan_score`) exposes a real defect in
the frozen comparator; see `../ADVERSARIAL_VALIDATION_REPORT.md` §2.

## 2. Representative target — about 15 minutes

```bash
PYTHON=$PWD/.venv/bin/python bash research/round-240/reviewer/run_representative.sh
```

Clones `rust-lang/book` at its pinned commit, archives it with the frozen policy, and
checks complete-archive reduction, exact reconstruction, ranking agreement, receipts and
the 2.5× decode bound. Expected: `REPRESENTATIVE PASS` with a ~34–35% reduction on 421
revisions. The reference value from R240 is
`raw/generalization-rustbook.json` (2,899,968 B from 4,456,448 B, 34.93%).

## 3. Full target

Follow `../REPRODUCE.md` end to end (25–40 min of acquisition plus about 2 h of
experiments). Raw files land in `research/round-240/raw/`; every one has a committed
twin from this round, so `sha256sum research/round-240/raw/*` should reproduce the
committed digests except where the file records timings.

## 4. Adversarial guide

Read `../ADVERSARIAL_VALIDATION_REPORT.md` first. Then try to break it yourself:

* feed the comparator a result whose scores are `NaN` — it is accepted today
  (documented defect); `adversarial.py`'s `strict_verify` rejects it;
* swap two equal-scored hits — P10 should fail;
* change one byte of a stored source — P11 should fail;
* edit a receipt body without recomputing its digest — P12 should fail;
* mark a query as rejected in one system only — P1 should fail.

A control that does not fail is a finding, not a pass. Report it as such.

## 5. What is not in this package

* Corpora (not redistributable; acquisition is scripted and pin-checked).
* A full TimIR service run (needs MariaDB + MonetDB + Docker).
* Any independent human review. This file does not stand in for one, and no reviewer
  identity, signature or affiliation is implied anywhere in `research/round-240/`.
* Conference anonymity guidance. Check the venue's supplemental-artifact rules and the
  current anonymity policy before distributing this package publicly; R240 does not
  assert compliance.
