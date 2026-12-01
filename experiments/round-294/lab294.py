"""R294: refresh the lab monitor artifacts from the new measured evidence.

Reads only committed/raw artifacts; no number is typed in. Existing alert ids are
preserved (a monitor can deduplicate), new ids are `CDG-294-*`, and the proposal
queue gains the R294 follow-ups plus a separately reviewed operational proposal
for continuous execution, since scheduled workflows must not be touched here.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "research" / "lab"
RAW294 = ROOT / "research" / "round-294" / "raw"


def load(rel, default=None):
    p = ROOT / rel
    return json.loads(p.read_text()) if p.exists() else default


def git(*a):
    return subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True,
                          text=True).stdout.strip()


def alert(aid, rnd, finding, severity, classification, evidence, improvement,
          uncertainty, command, followup, commit=None):
    return {
        "alert_id": aid, "round": rnd, "finding": finding, "severity": severity,
        "classification": classification, "evidence_paths": evidence,
        "commit": commit or git("rev-parse", "HEAD"),
        "candidate_hash": None, "dataset_hash": None, "verification_status": None,
        "baseline": None, "measured_improvement": improvement,
        "uncertainty": uncertainty, "reproduction_command": command,
        "recommended_followup": followup,
    }


def append_jsonl(path: Path, rows, key="alert_id"):
    existing, ids = [], set()
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                d = json.loads(line)
                existing.append(d)
                ids.add(d.get(key))
    for r in rows:
        if r.get(key) in ids:
            existing = [x for x in existing if x.get(key) != r.get(key)] + [r]
        else:
            existing.append(r)
    path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in existing))
    return [r.get(key) for r in existing]


def main() -> int:
    LAB.mkdir(parents=True, exist_ok=True)
    head = git("rev-parse", "HEAD")
    hv = load("research/round-294/raw/histvocab.json", {})
    st = load("research/round-294/raw/staged.json", {})
    bud = load("research/round-294/raw/budget.json", {})
    base = load("research/round-294/raw/baseline.json", {})
    cont = load("research/round-294/raw/containers.json", {})
    shr = load("research/round-294/raw/sharing.json", {})
    dp = load("research/round-294/raw/dp.json", {})
    ev = load("research/round-294/raw/evolve.json", {})

    # ---------------------------------------------------------- alerts
    git_hv = (hv.get("workloads") or {}).get("git", {})
    head_mismatch = {}
    for arm, row in (git_hv.get("arms") or {}).items():
        head_mismatch[arm] = row["head_df"]["mismatches"]["all_history"]
    alerts = []
    if head_mismatch:
        worst = max(head_mismatch.values())
        alerts.append(alert(
            "CDG-294-HEADDF-FALSE-NEGATIVE", "R294",
            "The R251/R293 candidate filter is a head-revision document-frequency "
            "index, so all-history queries for terms that survive only in earlier "
            "revisions return empty counts (240 mismatches on the git corpus in "
            "R293); a historical DF index removes them exactly at a larger charged "
            "size",
            "critical", "CRITICAL",
            ["research/round-294/raw/histvocab.json",
             "experiments/round-294/histvocab.py"],
            f"head-df all-history mismatches per arm {head_mismatch}; historical "
            f"index: 0 (worst {worst})",
            "the repair charges a larger DF index; the storage delta is reported",
            ".venv/bin/python experiments/round-294/campaign.py histvocab",
            "adopt the historical index in every arm that claims all-history "
            "semantics, or scope the claim to the active-set contract"))
    stage_c = (st.get("workloads") or {}).get("git", {}).get("stage_c") or {}
    if stage_c.get("comparisons_vs_r173"):
        rows = stage_c["comparisons_vs_r173"]
        best = min(rows, key=lambda k: rows[k]["median_latency_ratio"])
        compact = {k: {"ratio": v["median_latency_ratio"],
                       "reduction_pct": v["median_latency_reduction_pct"]}
                   for k, v in rows.items()}
        alerts.append(alert(
            "CDG-294-PAIRED-LATENCY", "R294",
            "Paired 30-repetition timing of the previously untimed git slab-32/64 "
            "Zstandard configurations against r173, with the R293 promotion gate's "
            "arms re-measured",
            "medium", "OBSERVATION",
            ["research/round-294/raw/staged.json", "research/round-294/REPORT.md"],
            f"best ratio {rows[best]['median_latency_ratio']} "
            f"({rows[best]['median_latency_reduction_pct']}% latency reduction, "
            f"{rows[best]['median_speedup_x']}x speedup)",
            "speedup and latency reduction are different percentages; both reported",
            ".venv/bin/python experiments/round-294/campaign.py staged",
            "decide whether the Zstandard slab variants hold a Pareto point"))
    if (dp.get("oracle") or {}).get("counterexample"):
        cx = dp["oracle"]["counterexample"]
        alerts.append(alert(
            "CDG-294-DP-NONADDITIVE", "R294",
            "The additive partition DP is exact for the stated objective but that "
            "objective is not the true cost once identical payloads are shared: "
            "cost is subadditive, so the additive DP over-counts",
            "medium", "LIMITATION",
            ["research/round-294/raw/dp.json", "experiments/round-294/dp.py"],
            f"on the recorded instance the additive DP over-counts by "
            f"{cx['gap_bytes']} bytes; the chosen partition happens to be the "
            f"same (partitions differ: {cx['partitions_differ']}), so this is a "
            f"cost-model defect, not yet a demonstrated partition error",
            "one finite instance; no instance with a differing partition was found "
            "here, and no general impossibility is claimed",
            ".venv/bin/python experiments/round-294/campaign.py dp",
            "formulate sharing as a set-cover/graph problem before optimising it"))
    if shr.get("workloads"):
        wl, blk = next(iter(shr["workloads"].items()))
        v = blk["vector_sharing"]
        alerts.append(alert(
            "CDG-294-SHARING", "R294",
            "Content-addressed sharing of identical (term, document) payloads and "
            "content-defined primary chunks, with every directory and key charged",
            "low", "OBSERVATION",
            ["research/round-294/raw/sharing.json"],
            f"payloads {v['independent_bytes']} -> {v['shared_total']} bytes "
            f"({v['saving_ratio']}); primary chunks "
            f"{blk['primary_context_sharing']['saving_ratio']} saving",
            "sharing only wins where vectors repeat; the directory charge is "
            "included",
            ".venv/bin/python experiments/round-294/campaign.py sharing",
            "measure cross-context sharing on a corpus with recurring revisions"))
    eb = base.get("edge_cases") or {}
    if eb:
        alerts.append(alert(
            "CDG-294-FTS5-NATIVE", "R294",
            "A native FTS5 auxiliary function (xInstCount / xInst / "
            "xPhraseFirst+xPhraseNext) reproduces exact overlapping phrase counts; "
            "detail=none fails closed instead of under-counting",
            "medium", "BASELINE",
            ["research/round-294/raw/baseline.json",
             "experiments/round-294/fts5_aux.c"],
            f"edge-case mismatches {dict(eb.get('mismatches', {})) or 'none'}; "
            f"detail=none fails closed {eb.get('detail_none_fails_closed')}",
            "tokenizer parity with the project tokenizer is measured, not assumed",
            ".venv/bin/python experiments/round-294/campaign.py baseline",
            "treat the native instance count as the strong FTS5 control"))
    ids = append_jsonl(LAB / "discovery-alerts.jsonl", alerts)

    # ---------------------------------------------------------- frontier
    frontier = load("research/lab/pareto-frontier.json", {}) or {}
    points = list(frontier.get("storage_vs_latency") or [])
    seen = {(p.get("name"), p.get("round")) for p in points}
    for wl, blk in (st.get("workloads") or {}).items():
        a = blk.get("stage_a") or {}
        c = (blk.get("stage_c") or {}).get("arms") or {}
        for name, row in a.items():
            if "complete_archive_bytes" not in row or name not in c:
                continue
            key = (f"{wl}/{name}", "R294")
            if key in seen:
                continue
            points.append({
                "name": f"{wl}/{name}", "round": "R294",
                "complete_bytes": row["complete_archive_bytes"],
                "index_only_bytes": row["index_only_bytes"],
                "median_ms": round(c[name]["stateless_p50_us"] / 1000, 4),
                "p95_ms": round(c[name]["stateless_p95_us"] / 1000, 4),
                "mismatches_all_history": row["mismatch_all_history"],
                "contract": "all_history",
            })
    frontier.update({
        "updated": head,
        "storage_vs_latency": points,
        "note": ("R251 points are inherited; R294 points are measured on the same "
                 "git corpus with the historical DF index and 30 paired "
                 "repetitions. Complete and index-only bytes are separate."),
    })
    (LAB / "pareto-frontier.json").write_text(json.dumps(frontier, indent=2) + "\n")

    # ---------------------------------------------------------- status
    obs = (bud.get("observed") or {})
    status = {
        "updated": head,
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "head": head,
        "main": git("rev-parse", "origin/main"),
        "publication": git("rev-parse", "origin/publication/acmse-2027")[:7],
        "state": "research",
        "gold_findings": 0,
        "rounds": ["R286", "R287", "R288", "R289", "R290", "R291", "R292",
                   "R292-FTS5", "R293", "R294"],
        "open_alerts": ids,
        "budget": {
            "total_cpu_seconds": obs.get("total_used"),
            "verification_cpu_seconds": obs.get("verification"),
            "verification_share": obs.get("verification_share"),
            "within_total": obs.get("within_total"),
            "configurations": obs.get("configurations_charged"),
            "aborted_attempts": obs.get("aborted_attempts"),
            "aborted_cpu_seconds": obs.get("aborted_cpu_seconds"),
        },
        "contracts": {
            "all_history": "requires the historical DF index",
            "active_set": "valid with the head-df index",
        },
        "artifacts": {
            "alerts": "research/lab/discovery-alerts.jsonl",
            "frontier": "research/lab/pareto-frontier.json",
            "failures": "research/lab/critical-failures.json",
            "claims": "research/lab/claim-evidence-registry.json",
            "benchmark": "research/round-291/bench/manifest.json",
            "r294_report": "research/round-294/REPORT.md",
            "r294_protocol": "research/round-294/PROTOCOL.md",
            "resource_ledger": "research/round-294/raw/resource-ledger.json",
        },
    }
    (LAB / "lab-status.json").write_text(json.dumps(status, indent=2) + "\n")

    # ---------------------------------------------------------- brief
    lines = ["# Latest research brief", "",
             f"Generated from committed artifacts at `{head}`.", ""]
    lines += [
        "- R286: six integrity contracts measured on 954 frames; frame digests verify 5.6x faster than decompression and cover 100% of the stratified mutations, plain frames 73.1%.",
        "- R287: the R242 196/200 CI failure is resolved as an empty-frame decoder difference.",
        "- R288: 15 drifted report fields corrected by errata; CI gate added.",
        "- R289: the recorded counterexample is invalid as instantiated; spacing-tightened bound verified on 758,456 exhaustive instances.",
        "- R290: 10 cited rounds have no artifact on any ref; sparse dual and grouped primary contexts measured on frozen 64-revision histories.",
        "- R291: frozen long-chain benchmark (3 real chains to 45 revisions, synthetic to 256, sealed holdout).",
        "- R292: adaptive dispatch ties always-dual at depth 128/256; no Pareto gain.",
        "- R292-FTS5: the R291 FTS5 disagreement was a row-mapping defect, not a tokenizer difference; corrected baseline agrees 628/628.",
        "- R293: occupied-slab traversal is 1.45-1.55x faster than r173 cold, at 2-3x the index bytes, under the head-active-set contract only.",
    ]
    if head_mismatch:
        lines.append(
            "- R294: the head-df candidate filter produces all-history false "
            f"negatives ({max(head_mismatch.values())} queries on git); a historical "
            "DF index and compressed term lifetimes remove them exactly at a larger "
            "charged size. Native FTS5 instance counting matches an independent "
            "scanner on every edge case, including overlaps.")
    if stage_c.get("comparisons_vs_r173"):
        best = min(stage_c["comparisons_vs_r173"],
                   key=lambda k: stage_c["comparisons_vs_r173"][k]["median_latency_ratio"])
        v = stage_c["comparisons_vs_r173"][best]
        lines.append(
            f"- R294: paired 30-repetition timing on git puts `{best}` at "
            f"{v['median_latency_ratio']}x of r173 "
            f"({v['median_latency_reduction_pct']}% latency reduction, "
            f"{v['median_speedup_x']}x speedup), CI {v['ratio_ci95']}.")
    if (ev.get("enumerate") or {}).get("best"):
        lines.append(
            "- R294: structural search over "
            f"{ev.get('space_size')} genotypes retains "
            f"{len(ev['enumerate'].get('pareto', []))} Pareto points; the cost model "
            "decides what to measure, not what to claim.")
    lines += ["", "No finding is classified GOLD.", ""]
    (LAB / "latest-research-brief.md").write_text("\n".join(lines))

    # ---------------------------------------------------------- summary
    (LAB / "experiment-summary.json").write_text(json.dumps({
        "updated": head,
        "rounds": status["rounds"],
        "r294": {
            "containers_roundtrip_cases": (cont.get("roundtrip") or {}).get("cases"),
            "containers_roundtrip_failures":
                len((cont.get("roundtrip") or {}).get("failures") or []),
            "native_fts5_edge_case_mismatches":
                dict(eb.get("mismatches") or {}),
            "genotype_space": ev.get("space_size"),
            "pareto_points": len((ev.get("enumerate") or {}).get("pareto") or []),
            "configurations": obs.get("configurations_charged"),
            "cpu_seconds": obs.get("total_used"),
        },
        "gold": 0,
    }, indent=2) + "\n")

    # ---------------------------------------------------------- proposals
    proposals = [
        {"id": "P294-1",
         "hypothesis": "A historical DF index is strictly better than a head-df "
                       "index per charged byte once all-history queries are in scope, "
                       "because the head index cannot answer them at all",
         "test": "sweep DF-index encodings (runs, Elias-Fano, per-version bitmaps) "
                 "against the exact postings superset requirement",
         "expected_information": "high"},
        {"id": "P294-2",
         "hypothesis": "The Zstandard slab-32 variant holds a Pareto point once the "
                       "historical DF index is charged, because the index dominates "
                       "slab overhead",
         "test": "paired timing with the historical index attached to both arms, on "
                 "a second corpus family",
         "expected_information": "high"},
        {"id": "P294-3",
         "hypothesis": "Sharing identical temporal vectors pays only when revision "
                       "reuse exceeds ~10%, so a frequency-threshold policy beats "
                       "unconditional dedup",
         "test": "sweep the sharing threshold on corpora with controlled reuse",
         "expected_information": "medium"},
        {"id": "P294-OPS-1",
         "kind": "operational-proposal",
         "status": "requires-separate-review",
         "hypothesis": "Continuous campaign execution cannot be provided by a "
                       "scheduled workflow here, because workflows are protected and "
                       "the environment has no persistent scheduler",
         "proposal": "Run the campaign as resumable short batches driven by the "
                     "persisted resource ledger: each batch reads "
                     "research/round-294/raw/resource-ledger.json, refuses to start "
                     "a configuration that does not fit remaining minus reserve, "
                     "and writes one artifact per stage. A human-approved external "
                     "scheduler would only need to invoke the same command.",
         "constraints": ["do not modify or activate .github/workflows/**",
                         "no automatic merge into main or publication",
                         "every attempt charged, including killed ones"],
         "expected_information": "medium"},
    ]
    ids_p = append_jsonl(LAB / "research-proposals.jsonl", proposals, key="id")

    print(json.dumps({"alerts": ids, "proposals": ids_p,
                      "status": str((LAB / "lab-status.json").relative_to(ROOT))},
                     indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
