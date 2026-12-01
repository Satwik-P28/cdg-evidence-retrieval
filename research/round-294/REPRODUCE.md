# Reproduction commands (R294)

All commands run from the repository root. The controller must be the only way expensive work is launched, otherwise the ledger is incomplete.

```
python3 -m venv .venv && .venv/bin/pip install zstandard==0.25.0 rapidfuzz numpy
.venv/bin/python experiments/round-294/campaign.py ancestry
.venv/bin/python experiments/round-294/campaign.py controller
.venv/bin/python experiments/round-294/campaign.py baseline
.venv/bin/python experiments/round-294/campaign.py histvocab
.venv/bin/python experiments/round-294/campaign.py containers
.venv/bin/python experiments/round-294/campaign.py positional
.venv/bin/python experiments/round-294/campaign.py dp
.venv/bin/python experiments/round-294/campaign.py sharing
.venv/bin/python experiments/round-294/campaign.py evolve
.venv/bin/python experiments/round-294/campaign.py staged
.venv/bin/python experiments/round-294/campaign.py validate
.venv/bin/python experiments/round-294/campaign.py final-verify
.venv/bin/python experiments/round-294/campaign.py budget
.venv/bin/python experiments/round-294/campaign.py report
.venv/bin/python experiments/round-294/lab294.py
```

Every stage is resumable: it skips its artifact unless `--force` is given, and the controller refuses a launch whose calibrated estimate does not fit the remaining budget. The ledger currently records 1062.138 CPU-s of usage across 2 recorded aborted attempts.

Test-only entry points:

```
python3 experiments/round-294/controller.py            # budget self-test
.venv/bin/python experiments/round-294/manifest.py      # this manifest
```
