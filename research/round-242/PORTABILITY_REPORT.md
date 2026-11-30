# PORTABILITY_REPORT.md — R242

Raw evidence: `raw/portability.json`, `logs/portability.log`. Artifact pipeline:
`artifact/scripts/build_extensions.sh` and `experiments/round-242/reference/*`.

## 1. Procedure

A clean copy was produced from the committed tree, not from the working directory:

```
mkdir /tmp/r242-clean && git archive HEAD | tar -x -C /tmp/r242-clean
cd /tmp/r242-clean
python3 -m venv .venv
.venv/bin/pip install zstandard==0.25.0
PYTHON=.venv/bin/python bash artifact/scripts/build_extensions.sh
.venv/bin/python experiments/round-242/reference/gen_histories.py --out /tmp/fix242.json
.venv/bin/python experiments/round-242/reference/production_histories.py \
    --histories /tmp/fix242.json --extension artifact/build/cdgfts.so --out /tmp/prod242.json
node experiments/round-242/reference/reference_v2.mjs \
    /tmp/fix242.json /tmp/prod242.json /tmp/ref242.json
```

The copy has no `.git`, no virtual environment, no prebuilt extension and no corpora.

## 2. Results

| step | exit | result |
|---|---:|---|
| extraction | 0 | committed tree only |
| venv + `zstandard==0.25.0` | 0 | lockfile version |
| build extensions | 0 | both `.so` rebuilt from the vendored SQLite amalgamation |
| generate histories | 0 | 100 histories, 954 revisions, 1,367,238 B source |
| production run | 0 | 954 ledger entries, 1,354 receipts |
| Node reference | 0 | `VERDICT PASS failures=0` |

Digests:

* `cdgfts.so` development `6e432d94…53a9b4`; clean extraction `6e432d94…53a9b4` —
  **byte-identical**.
* `cdgbp.so` development `96ce3e05…a1850a`; clean extraction `96ce3e05…a1850a` —
  **byte-identical**.
* fixture `ac5e9718…8ec1`; production `00e199ef…b97f`; reference `ff2c8f09…1282`.
* The clean-extraction reference file is byte-identical to the development file
  (`ff2c8f09…1282`), including all counts:
  954 ledger entries, 2,308 prefix comparisons, 1,354 receipt comparisons, 1,354
  ranking comparisons, 954 source decodes, 200 negative controls, 0 failures.

This establishes that the deterministic part of the artifact — extension bytes, fixture,
production receipts and the independent comparison — reproduces in a directory with no
repository metadata and no inherited absolute paths.

## 3. What this does not establish

* Same host, same Ubuntu release, same gcc 13.3.0 and same Python 3.12.3. It is not a
  second distribution, compiler or architecture.
* No Docker daemon and no root, so no container build.
* The clean copy contains only committed files. Uncommitted changes are not covered;
  the archive was taken after the freeze commits.
* CI: `.github/workflows/cdg-r242.yml` is written and will run the fail-closed verifier
  and the reference pipeline on GitHub-hosted runners, but **no run was observed** in
  this environment. No CI conclusion is claimed. L19 stays incomplete until a run
  conclusion is retrieved.

## 4. Comparison with R240

R240 ran a similar extraction on a host that had a JVM and no Docker. Its extension and
fixture digests matched its development build. R242 repeats the determinism result on
this host with a different reference (prefix, receipts, ranking, frames) and adds the
byte-identical reference output. Neither round has a second OS or architecture.
