# Independent review handoff — status: PENDING

No unaffiliated person has executed this artifact. Every run recorded in
`validation/evidence/` was produced by the same automated tooling that produced
the original results, on the same machine, by the same agent. That is an
**automated re-execution**, not independent reproduction, and it must not be
reported as independent validation or used to certify an ACM badge.

This file is the handoff. A reviewer who is not the implementer should be able to
follow it without help, and their failures are as informative as their successes.

## What the reviewer is asked to do

1. **Run it cold first.** Take the artifact (tarball or commit) on a machine of
   your own, follow `artifact/README.md` only, and write down every point where
   you needed to look at another file, guess, or intervene. Do not ask the author
   for hints until you have a written list.
2. **Record the environment** you used (OS, Python, SQLite version and compile
   options, Git, compiler). The evidence files record these per run; compare.
3. **Execute, in this order**: `make smoke` → `make audit` → `make
   reviewer-archive` → `make reproduce-small` → `make reproduce-all`.
   `make reproduce-all` is expected to exit **3** with six cohorts matched and AP
   not executed. An exit 0 there would mean the AP cohort was faked or skipped
   silently, and is a finding.
4. **Check three numbers yourself**, from raw JSON, without trusting the report:
   Flask complete archive for `marginal_revision` = 3,383,025 B; Django = 6,834,858 B;
   audit summary `{"MET": 36, "LOCATED": 8}`.
5. **Try to break it.** At minimum: corrupt one byte of `experiments/round-206/results-flaskdocs.json`
   and confirm `audit.py` exits nonzero; delete one cohort file and confirm
   `verify_evidence.py` exits nonzero; tamper with one arm's
   `receipt_commitments_sha256` and confirm it is reported.
6. **Sign your own report** at the end of this file, with your name, affiliation,
   date, the environment you used, the commands you ran, what failed, and what you
   could not check. If you are not willing to be named, say so and the review stays
   unattributed — but it still cannot be used as an ACM independent-reproduction
   claim.

## What the reviewer must not be asked to accept

* That the AP/NewsEdits cohort re-ran. It did not.
* That TimIR, MonetDB, Lucene or WikECD were re-executed. They were not.
* That the container image builds. It was never built here.
* That any timing is a confidence interval. The numbers are descriptive.
* That AI agents can substitute for a reviewer. They cannot, and this artifact does
  not pretend otherwise.

## Known friction points (so they are not mistaken for reviewer error)

* `*.so` files are gitignored; build them with `make -f artifact/Makefile extensions`.
  If you instead point `CDG_FTS_EXTENSION` at a missing file, you will see
  `cdgfts.so.so: cannot open shared object file` — that is an unbuilt extension,
  not a data problem.
* Django's default branch has moved past the pin. Use `git switch --detach c896b3e5…`.
* R160's result JSON contains a field named `manifest_sha256` that is a prefix-set
  manifest, not the dataset manifest. The dataset manifest is asserted inside the
  run; `validation/verify_reproduction.py --corpora <dir>` recomputes it.
* Firewalls: `make reproduce-*` clones GitHub. `make smoke`/`make audit` are offline.

## Reviewer report (to be completed by the reviewer, not the author)

```
Reviewer name:
Affiliation:
Date:
Artifact commit / tarball SHA-256:
Environment (OS, Python, SQLite, Git, compiler):

Commands run and exit codes:
  make smoke                 ->
  make audit                 ->
  make reproduce-small       ->
  make reproduce-all         ->

Numbers independently checked:
  Flask marginal_revision complete bytes:
  Django marginal_revision complete bytes:
  audit summary:

Failures / interventions (in your own words):

What you could not verify:

Signature:
```

**Status: PENDING — no human reviewer has executed this artifact.**
