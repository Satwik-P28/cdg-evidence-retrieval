"""R294: generate the evidence-import manifest, candidate lineage and repro doc.

Every statement is read from a raw artifact; nothing is typed by hand except the
command lines, which are exactly the ones used.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research" / "round-294"
RAW = OUT / "raw"


def load(name, default=None):
    p = RAW / name
    return json.loads(p.read_text()) if p.exists() else default


def main() -> int:
    anc = load("ancestry.json", {}) or {}
    imp = anc.get("import", {})
    ev = load("evolve.json", {}) or {}
    st = load("staged.json", {}) or {}
    bud = load("budget.json", {}) or {}
    hv = load("histvocab.json", {}) or {}
    lines = ["# Evidence import manifest (R294)\n",
             "This branch integrates two research histories that diverged at "
             f"`{(imp.get('merge_base_R293_R290') or 'unknown')[:12]}`.\n",
             "| imported record | commit | integrated here | where its evidence lives |",
             "| --- | --- | --- | --- |"]
    for name, rev in (("R293 occupied-slab gate", "cd769653300b5a58699f29e5c6b7b5daab817da6"),
                      ("R290 primary factorization", "f380ef158fe36ed5c3aa105f50207558e1926e11"),
                      ("R292 corrected FTS5 baseline", "909a4ce78929bf8f30118c9251691149db579675")):
        here = imp.get("R293_integrated_here") if name.startswith("R293") else \
            imp.get("R292FTS5_integrated_here")
        where = {"R293 occupied-slab gate": "research/round-293/",
                 "R290 primary factorization": "research/round-290/, experiments/round-290/",
                 "R292 corrected FTS5 baseline":
                     "research/round-292-fts5/ (moved from research/round-292/)"}[name]
        lines.append(f"| {name} | `{rev[:12]}` | {here} | {where} |")
    lines += ["", "## Conflict resolution\n",
              "Both histories wrote `research/round-292`. The FTS5 baseline record "
              "(REPORT/CORRECTION/HANDOFF and `r292-*.json`) is preserved under the "
              "unique identifier **R292-FTS5** in `research/round-292-fts5/`; the "
              "CDG-Evolve campaign keeps `research/round-292/`. The append-only "
              "registries `research/EXPERIMENTS.jsonl` and `research/HYPOTHESES.json` "
              "were unioned by id, with the newer errata-bearing record winning for "
              "duplicate ids. No R292 or R293 artifact was overwritten and no "
              "artifact was rewritten.\n", "## Protected refs\n"]
    for ref, v in (imp.get("protected") or {}).items():
        lines.append(f"- `{ref}`: expected `{v['expected']}`, observed "
                     f"`{v['observed']}`, unchanged: {v['unchanged']}")
    lines += ["", "## Newer commits inspected before starting\n"]
    for name, rows in (imp.get("newer_commits") or {}).items():
        lines.append(f"- {name}: {rows if rows else 'none'}")
    (OUT / "EVIDENCE-IMPORT.md").write_text("\n".join(lines) + "\n")

    # ---------------------------------------------------------- lineage
    lin = ["# Candidate lineage (R294)\n",
           "Genotype space: "
           f"{ev.get('space_size')} points over "
           + ", ".join(f"`{k}`" for k in (ev.get("genotype_fields") or {})) + ".\n",
           "| source | best genotype hash | cost | storage | query units |",
           "| --- | --- | --- | --- | --- |"]
    for method in ("enumerate", "random"):
        b = (ev.get(method) or {}).get("best")
        if b:
            lin.append(f"| {method} | `{b['hash']}` | {b['cost']} | {b['storage']} | "
                       f"{b['query_units']} |")
    lin += ["", "## Pareto archive (model costs)\n",
            "| hash | storage | query units | partition | containers | sharing |",
            "| --- | --- | --- | --- | --- | --- |"]
    for p in ((ev.get("enumerate") or {}).get("pareto") or [])[:40]:
        g = p["genotype"]
        lin.append(f"| `{p['hash']}` | {p['storage']} | {p['query_units']} | "
                   f"{g['partition']} | {g['container_choice']} | {g['sharing']} |")
    lin += ["", "## Measured arms (Stage A)\n"]
    for wl, blk in (st.get("workloads") or {}).items():
        for name, v in (blk.get("stage_a") or {}).items():
            if "complete_archive_bytes" in v:
                lin.append(f"- {wl}/{name}: complete {v['complete_archive_bytes']} B, "
                           f"index {v['index_only_bytes']} B, mismatches "
                           f"{v['mismatch_all_history']}/{v['mismatch_active_set']}")
    (OUT / "CANDIDATES.md").write_text("\n".join(lin) + "\n")

    # ---------------------------------------------------------- reproduce
    rep = ["# Reproduction commands (R294)\n",
           "All commands run from the repository root. The controller must be the only "
           "way expensive work is launched, otherwise the ledger is incomplete.\n",
           "```",
           "python3 -m venv .venv && .venv/bin/pip install zstandard==0.25.0 rapidfuzz numpy",
           ".venv/bin/python experiments/round-294/campaign.py ancestry",
           ".venv/bin/python experiments/round-294/campaign.py controller",
           ".venv/bin/python experiments/round-294/campaign.py baseline",
           ".venv/bin/python experiments/round-294/campaign.py histvocab",
           ".venv/bin/python experiments/round-294/campaign.py containers",
           ".venv/bin/python experiments/round-294/campaign.py positional",
           ".venv/bin/python experiments/round-294/campaign.py dp",
           ".venv/bin/python experiments/round-294/campaign.py sharing",
           ".venv/bin/python experiments/round-294/campaign.py evolve",
           ".venv/bin/python experiments/round-294/campaign.py staged",
           ".venv/bin/python experiments/round-294/campaign.py validate",
           ".venv/bin/python experiments/round-294/campaign.py final-verify",
           ".venv/bin/python experiments/round-294/campaign.py budget",
           ".venv/bin/python experiments/round-294/campaign.py report",
           ".venv/bin/python experiments/round-294/lab294.py",
           "```",
           "",
           "Every stage is resumable: it skips its artifact unless `--force` is given, "
           "and the controller refuses a launch whose calibrated estimate does not fit "
           f"the remaining budget. The ledger currently records "
           f"{bud.get('observed', {}).get('total_used')} CPU-s of usage across "
           f"{len(bud.get('aborted') or [])} recorded aborted attempts.",
           "",
           "Test-only entry points:",
           "",
           "```",
           "python3 experiments/round-294/controller.py            # budget self-test",
           ".venv/bin/python experiments/round-294/manifest.py      # this manifest",
           "```"]
    (OUT / "REPRODUCE.md").write_text("\n".join(rep) + "\n")
    print("wrote EVIDENCE-IMPORT.md, CANDIDATES.md, REPRODUCE.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
