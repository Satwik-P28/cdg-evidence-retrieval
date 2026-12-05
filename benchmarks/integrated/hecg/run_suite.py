"""HECG development suite: audit, storage, addressing, routing, retrieval.

Run examples::

    python benchmarks/integrated/hecg/run_suite.py --smoke
    python benchmarks/integrated/hecg/run_suite.py --quick --output evidence/hecg
    python benchmarks/integrated/hecg/run_suite.py --output evidence/hecg

The suite measures.  It does not promote its own results: every artifact names
its scope, the corpus digests, the exact command, and the checks that failed or
were not run.  ``results.json`` is the machine receipt; ``RESULTS.md`` is a
human summary generated from the same object.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Mapping

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(HERE))

from cdg.hecg.datasets import (  # noqa: E402
    Corpus,
    EvidenceDocument,
    GoldSpan,
    QueryCase,
    load_families,
    sentence_spans,
)
from cdg.hecg.datasets import cache_root  # noqa: E402
from common import json_dump, sha256_file  # noqa: E402

import addressing  # noqa: E402
import audit  # noqa: E402
import compression  # noqa: E402
import navigation  # noqa: E402
import retrieval  # noqa: E402


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def _version(module: str) -> str:
    try:
        imported = __import__(module)
        return str(getattr(imported, "__version__", "unknown"))
    except Exception:
        return "unavailable"


def _protocol_digest() -> str:
    path = REPO_ROOT / "research" / "hecg-phase1" / "protocol.md"
    return sha256_file(path) if path.exists() else "missing"


def run_manifest(corpora: Mapping[str, Corpus], *, quick: bool, started_ns: int, arguments: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "schema": 2,
        "kind": "hecg-development-run",
        "git_sha": _git_sha(),
        "branch": subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
        ).stdout.strip()
        if (REPO_ROOT / ".git").exists()
        else "unknown",
        "python": sys.version,
        "platform": platform.platform(),
        "zstandard": _version("zstandard"),
        "tiktoken": _version("tiktoken"),
        "protocol_sha256": _protocol_digest(),
        "command": sys.argv,
        "arguments": dict(arguments),
        "started_ns": started_ns,
        "cache_root": str(cache_root()),
        "corpora": {family: corpus.summary() for family, corpus in corpora.items()},
        "quick": quick,
        "claims": {
            "development_only": True,
            "novelty_claim": False,
            "answer_quality_measured": False,
            "reader_model": None,
        },
    }


def synthetic_corpus() -> Corpus:
    import random

    rng = random.Random(20261204)
    topics = {
        "physics": ["quantum", "particle", "energy", "field", "momentum", "photon", "spin", "lattice"],
        "biology": ["cell", "protein", "gene", "enzyme", "membrane", "organism", "signal", "receptor"],
        "history": ["empire", "treaty", "century", "war", "dynasty", "reform", "trade", "frontier"],
        "music": ["jazz", "rhythm", "melody", "harmony", "tempo", "chord", "piano", "ensemble"],
    }
    documents = []
    by_topic: dict[str, list[EvidenceDocument]] = {}
    for index in range(80):
        topic = list(topics)[index % 4]
        words = topics[topic]
        sentences = [
            " ".join(rng.choice(words) for _ in range(10)) + "."
            for _ in range(4)
        ]
        for marker in (topic, f"topic{index % 4}"):
            sentences[0] = sentences[0].replace(topic, marker) if topic in sentences[0] else sentences[0]
        source = "".join(sentences).encode("utf-8")
        evidence_id = hashlib.sha256(source).hexdigest()
        document = EvidenceDocument(
            evidence_id=evidence_id,
            key=f"{topic}/{index}",
            title=f"{topic} {index}",
            source=source,
            family="synthetic",
            spans=sentence_spans(source),
        )
        documents.append(document)
        by_topic.setdefault(topic, []).append(document)
    queries = []
    for index in range(24):
        topic = list(topics)[index % 4]
        document = by_topic[topic][index // 4]
        sentence_start, sentence_end = document.spans[index % len(document.spans)]
        queries.append(
            QueryCase(
                qid=f"q{index}",
                question=document.source[sentence_start:sentence_end].decode("utf-8")[:80],
                gold_docs=(document.evidence_id,),
                gold_spans=(GoldSpan(document.evidence_id, sentence_start, sentence_end, "sentence"),),
                family="synthetic",
                split="fit" if index % 3 else "dev",
            )
        )
    return Corpus(
        name="synthetic HECG smoke corpus",
        family="synthetic",
        url="generated in-process",
        revision="smoke-v1",
        sha256="synthetic",
        license="generated test data",
        documents=documents,
        queries=queries,
        notes={"scope": "smoke test only; not a benchmark result"},
    )


def acceptance(
    compression_results: Mapping[str, Any],
    retrieval_results: Mapping[str, Any],
    addressing_results: Mapping[str, Any],
    navigation_results: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    retrieval_families = retrieval_results.get("families", {})
    storage_rows = []
    for family, data in compression_results.get("families", {}).items():
        baseline_arm = data["arms"].get("independent", {})
        baseline = baseline_arm.get("total_with_index_bytes") or baseline_arm.get("total_bytes")
        baseline_store = baseline_arm.get("total_bytes")
        best_arm, best_reduction, best_store_reduction = None, None, None
        for arm in ("grouped_semantic", "global_semantic", "shared_semantic", "hierarchical_semantic"):
            arm_values = data["arms"].get(arm, {})
            total = arm_values.get("total_with_index_bytes") or arm_values.get("total_bytes")
            if total and baseline:
                reduction = 1.0 - total / baseline
                store_reduction = (
                    1.0 - arm_values["total_bytes"] / baseline_store
                    if arm_values.get("total_bytes") and baseline_store
                    else None
                )
                if best_reduction is None or reduction > best_reduction:
                    best_arm, best_reduction, best_store_reduction = arm, reduction, store_reduction
        full = retrieval_families.get(family, {}).get("full_hecg_storage", {})
        storage_rows.append(
            {
                "family": family,
                "baseline": "independent_zstd19",
                "baseline_bytes": baseline,
                "best_arm": best_arm,
                "best_reduction": best_reduction,
                "best_store_reduction": best_store_reduction,
                "full_hecg_store_bytes": full.get("store_bytes"),
                "full_hecg_address_bytes": full.get("address_model_bytes"),
                "full_hecg_total_bytes": full.get("total_bytes"),
                "full_hecg_reduction_with_index": full.get("reduction_vs_independent_with_index"),
                "target": 0.30,
                "target_met": bool(best_reduction is not None and best_reduction >= 0.30),
            }
        )
    latency_rows = []
    recall_rows = []
    for family, data in retrieval_results.get("families", {}).items():
        if "arms" not in data:
            continue
        baseline = data["arms"]["B_independent"]
        adaptive = data["arms"]["F_adaptive"]
        improvement = (
            1.0 - adaptive["median_latency_ns"] / baseline["median_latency_ns"]
            if baseline["median_latency_ns"]
            else None
        )
        latency_rows.append(
            {
                "family": family,
                "baseline_ns": baseline["median_latency_ns"],
                "candidate_ns": adaptive["median_latency_ns"],
                "improvement": improvement,
                "target": 0.20,
                "target_met": bool(improvement is not None and improvement >= 0.20),
            }
        )
        paired = adaptive.get("vs_B", {}).get("recall_difference", {})
        complete_paired = adaptive.get("vs_B", {}).get("complete_difference", {})
        recall_rows.append(
            {
                "family": family,
                "baseline": baseline["recall_at_k"],
                "candidate": adaptive["recall_at_k"],
                "difference": adaptive["recall_at_k"] - baseline["recall_at_k"],
                "paired_difference": paired,
                "complete_paired_difference": complete_paired,
                "margin": -0.02,
                # A noninferiority claim requires the paired cluster interval
                # to stay above the margin, not just the point estimate.
                "noninferior": bool(
                    adaptive["recall_at_k"] >= baseline["recall_at_k"] - 0.02
                    and paired.get("low") is not None
                    and paired["low"] >= -0.02
                ),
            }
        )
    exact = 0
    for family, data in compression_results.get("families", {}).items():
        for arm, values in data.get("arms", {}).items():
            exact += values.get("verified_documents", 0) or 0
    families = len(storage_rows)
    return {
        "storage": storage_rows,
        "latency": latency_rows,
        "recall": recall_rows,
        "exact_reconstruction_document_checks": exact,
        "families_evaluated": families,
        "targets": {
            # Targets are family-wide claims: a single passing family is not
            # enough. Per-family status stays visible in the rows.
            "storage_reduction_30pct": all(row["target_met"] for row in storage_rows) if storage_rows else False,
            "latency_improvement_20pct": all(row["target_met"] for row in latency_rows) if latency_rows else False,
            "storage_target_by_family": {row["family"]: row["target_met"] for row in storage_rows},
            "latency_target_by_family": {row["family"]: row["target_met"] for row in latency_rows},
            "recall_noninferior": all(row["noninferior"] for row in recall_rows) if recall_rows else False,
            "three_dataset_families": families >= 3,
            "answer_quality": "not measured: no reader model",
        },
        "training_compute": {
            family: {
                model: {
                    "train_seconds": values.get("train_seconds"),
                    "tokens_processed": values.get("tokens_processed"),
                    "flops_estimate": values.get("flops_estimate"),
                    "peak_memory_bytes": values.get("peak_memory_bytes"),
                }
                for model, values in data.get("models", {}).items()
            }
            for family, data in (navigation_results or {"families": {}}).get("families", {}).items()
            if isinstance(data, dict)
        },
        "identifier_tokens": addressing_results.get("summary", {}),
        "negative_findings": _negative_findings(compression_results, retrieval_results),
        "strongest_next_experiment": _next_experiment(compression_results, retrieval_results),
    }


def _negative_findings(compression_results: Mapping[str, Any], retrieval_results: Mapping[str, Any]) -> list[str]:
    findings = []
    for family, data in compression_results.get("families", {}).items():
        baseline = data["arms"].get("independent", {}).get("total_bytes")
        for arm in ("global_semantic", "shared_semantic", "hierarchical_semantic"):
            total = data["arms"].get(arm, {}).get("total_bytes")
            if baseline and total and total >= baseline:
                findings.append(
                    f"{family}/{arm}: {total} bytes >= independent {baseline} bytes (no storage gain)"
                )
    for family, data in retrieval_results.get("families", {}).items():
        if "arms" not in data:
            continue
        baseline = data["arms"]["B_independent"]
        for arm in ("C_lexical_route", "D_semantic_route", "E_learned_route", "F_adaptive"):
            candidate = data["arms"][arm]
            if candidate["recall_at_k"] < baseline["recall_at_k"] - 0.02:
                findings.append(
                    f"{family}/{arm}: recall {candidate['recall_at_k']:.3f} < B {baseline['recall_at_k']:.3f}"
                )
            if candidate["mean_route_recall"] < 0.5:
                findings.append(
                    f"{family}/{arm}: route recall {candidate['mean_route_recall']:.3f} leaves little oracle headroom"
                )
    return findings[:40]


def _next_experiment(compression_results: Mapping[str, Any], retrieval_results: Mapping[str, Any]) -> str:
    rows = [
        row
        for row in (compression_results.get("summary", {}).get("arms", []))
        if row.get("reduction_vs_independent") is not None
    ]
    with_index = [row["reduction_vs_independent_with_index"] for row in rows if row.get("reduction_vs_independent_with_index") is not None]
    store_only = [row["reduction_vs_independent"] for row in rows]
    best_with_index = max(with_index) if with_index else None
    best_store = max(store_only) if store_only else None
    learned = []
    lexical = []
    for data in retrieval_results.get("families", {}).values():
        if "arms" not in data:
            continue
        learned.append(data["arms"]["E_learned_route"]["mean_route_recall"])
        lexical.append(data["arms"]["C_lexical_route"]["mean_route_recall"])
    if best_store is not None and best_store < 0.30:
        route_note = ""
        if learned and lexical and sum(learned) / len(learned) < sum(lexical) / len(lexical):
            route_note = (
                f" Deterministic lexical prefix routing covered {sum(lexical)/len(lexical):.3f} of gold "
                f"documents versus {sum(learned)/len(learned):.3f} for the semantic root router, so replace "
                "the unsupervised semantic roots with learned or lexical prefixes before adding model capacity."
            )
        return (
            "Cross-document reference encoding on near-duplicate clusters is the strongest storage next step: "
            f"the measured best store-only reduction was {best_store:.3f} (with the shared index, "
            f"{best_with_index:.3f}) against independent Zstandard, below the 0.30 target; larger "
            "dictionaries and multi-dictionary grouping both failed to close the gap in development sweeps."
            + route_note
        )
    return (
        "Run a frozen confirmation on a held-out source family with the same code and budgets; the measured "
        "targets were not all met during development, so the next experiment should isolate the strongest "
        "arm rather than add a larger model."
    )


def write_outputs(output: Path, results: dict[str, Any]) -> None:
    json_dump(output / "results.json", results)
    (output / "RESULTS.md").write_text(render_markdown(results), encoding="utf-8")
    (output / "SHA256SUMS").write_text(
        "\n".join(
            f"{sha256_file(path)}  {path.name}"
            for path in sorted(output.glob("*.json"))
        )
        + "\n",
        encoding="utf-8",
    )


def render_markdown(results: Mapping[str, Any]) -> str:
    lines = []
    manifest = results["run_manifest"]
    lines.append("# HECG development results")
    lines.append("")
    lines.append(
        f"Development-only run at `{manifest['git_sha'][:12]}`. No novelty, answer-quality or "
        "held-out confirmation claim. Reader model: none."
    )
    lines.append("")
    lines.append("## Provenance")
    lines.append("")
    lines.append(f"- Protocol SHA-256: `{manifest['protocol_sha256']}`")
    lines.append(f"- Python: `{manifest['python'].splitlines()[0]}`")
    lines.append(f"- zstandard: `{manifest['zstandard']}`, tiktoken: `{manifest['tiktoken']}`")
    lines.append(f"- Quick mode: `{manifest['quick']}`")
    for family, summary in manifest["corpora"].items():
        splits = summary.get("query_splits", {})
        split_text = ", ".join(f"{name} {count}" for name, count in splits.items())
        lines.append(
            f"- {family}: {summary['documents']} documents, {summary['queries']} queries "
            f"({split_text}), revision `{summary['revision']}`, "
            f"SHA-256 `{summary['sha256'][:16]}...`, {summary['license']}"
        )
    lines.append("")
    lines.append("## Storage (Phase 2)")
    lines.append("")
    lines.append("| Family | Independent B + shared BM25 index | Best HECG arm + index | Reduction incl. index | Store-only reduction | Target 30% |")
    lines.append("|---|---:|---|---:|---:|---|")
    for row in results["acceptance"]["storage"]:
        lines.append(
            f"| {row['family']} | {row['baseline_bytes']} | {row['best_arm']} | "
            f"{row['best_reduction'] * 100:.2f}% | "
            f"{(row['best_store_reduction'] or 0) * 100:.2f}% | {row['target_met']} |"
        )
    lines.append("")
    lines.append("Full F storage (hierarchical store + semantic address model + shared BM25):")
    lines.append("")
    lines.append("| Family | F store | F address model | Shared index | F total | Reduction vs B+index |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for row in results["acceptance"]["storage"]:
        f_total = row.get("full_hecg_total_bytes")
        if f_total is None:
            continue
        lines.append(
            f"| {row['family']} | {row['full_hecg_store_bytes']} | {row['full_hecg_address_bytes']} | "
            f"{f_total - row['full_hecg_store_bytes'] - row['full_hecg_address_bytes']} | "
            f"{f_total} | {(row['full_hecg_reduction_with_index'] or 0) * 100:.2f}% |"
        )
    lines.append("")
    lines.append("## Retrieval (Phases 5 and 8)")
    lines.append("")
    lines.append("| Family | n | B recall@10 | F recall@10 | F mean recall delta vs B [95% CI] | B complete | F complete | F complete delta vs B [95% CI] |")
    lines.append("|---|---:|---:|---:|---|---:|---:|---|")
    for family, data in results["retrieval"]["families"].items():
        if "arms" not in data:
            continue
        b, f = data["arms"]["B_independent"], data["arms"]["F_adaptive"]
        paired = f.get("vs_B", {})
        recall_ci = paired.get("recall_difference", {})
        complete_ci = paired.get("complete_difference", {})
        recall_text = (
            f"[{recall_ci['low']:+.3f}, {recall_ci['high']:+.3f}]"
            if recall_ci.get("low") is not None
            else "n/a"
        )
        complete_text = (
            f"[{complete_ci['low']:+.3f}, {complete_ci['high']:+.3f}]"
            if complete_ci.get("low") is not None
            else "n/a"
        )
        lines.append(
            f"| {family} | {f['n_queries']} | {b['recall_at_k']:.3f} | {f['recall_at_k']:.3f} | "
            f"{recall_text} | {b['complete_evidence_recall']:.3f} | "
            f"{f['complete_evidence_recall']:.3f} | {complete_text} |"
        )
    lines.append("")
    lines.append("| Family | B p50 ms | F p50 ms | F latency change | B read bytes | F read bytes | F span-verify bytes | F policy bytes | F fallback |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for family, data in results["retrieval"]["families"].items():
        if "arms" not in data:
            continue
        b, f = data["arms"]["B_independent"], data["arms"]["F_adaptive"]
        change = 1.0 - f["median_latency_ns"] / b["median_latency_ns"]
        b_read = b.get("median_read_bytes", b["median_evidence_bytes"] - b.get("median_span_bytes", 0))
        f_read = f.get("median_read_bytes", f["median_evidence_bytes"] - f.get("median_span_bytes", 0))
        lines.append(
            f"| {family} | {b['median_latency_ns'] / 1e6:.2f} | {f['median_latency_ns'] / 1e6:.2f} | "
            f"{change * 100:.1f}% | {b_read:.0f} | {f_read:.0f} | "
            f"{f.get('median_span_bytes', 0):.0f} | {f['median_policy_bytes']:.0f} | "
            f"{f['fallback_fraction']:.2f} |"
        )
    lines.append("")
    lines.append("Read bytes are decoder payload counters before evaluation-only gold-span re-reads. Policy bytes are framed logical acquisition including unique dictionary closure and document records; these are not physical I/O measurements. Online latency excludes offline gold-span verification.")
    lines.append("")
    lines.append("F guardrails (logical acquisition includes dictionary closure):")
    lines.append("")
    lines.append("| Family | Median policy bytes | Max policy bytes | Byte budget | Max selected | Queries over budget | Dictionary payload bytes |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for family, data in results["retrieval"]["families"].items():
        if "arms" not in data:
            continue
        f = data["arms"]["F_adaptive"]
        lines.append(
            f"| {family} | {f['median_policy_bytes']:.0f} | {f['max_policy_bytes']} | "
            f"{data['policy_budgets']['bytes']} | {f['max_selected']} | {f['queries_over_budget']} | "
            f"{f['median_cold_dictionary_bytes']:.0f} |"
        )
    lines.append("")
    lines.append("## Identifiers (Phase 3)")
    lines.append("")
    lines.append("| Family | Documents | Unique paths | Paths/doc | Collision | Path tokens | Evidence id tokens | Reduction | Refit unchanged |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for family, data in results["addressing"]["families"].items():
        systems = data["systems"]
        codebook = data.get("codebook", {})
        semantic = systems["hierarchical"]["tokens_mean"]
        evidence = systems["evidence_sha256"]["tokens_mean"]
        stability = data.get("stability", {}).get("unchanged_after_refit_fraction")
        documents = data.get("documents", 0)
        unique_paths = codebook.get("unique_paths", systems["hierarchical"].get("unique"))
        lines.append(
            f"| {family} | {documents} | {unique_paths} | {unique_paths / max(1, documents):.3f} | "
            f"{100 * (1 - unique_paths / max(1, documents)):.1f}% | {semantic:.2f} | {evidence:.2f} | "
            f"{100 * (1 - semantic / evidence):.1f}% | {stability if stability is not None else 'n/a'} |"
        )
    lines.append("")
    lines.append("| Family | PQ tokens | PQ unique | RVQ tokens | RVQ unique | Neighbour consistency | Chance |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for family, data in results["addressing"]["families"].items():
        systems = data["systems"]
        neighbour = data.get("codebook", {}).get("neighbourhood", {})
        lines.append(
            f"| {family} | {systems['learned_pq']['tokens_mean']:.2f} | {systems['learned_pq']['unique']} | "
            f"{systems['learned_rvq']['tokens_mean']:.2f} | {systems['learned_rvq']['unique']} | "
            f"{neighbour.get('purity', 0):.3f} | {neighbour.get('chance', 0):.3f} |"
        )
    lines.append("")
    lines.append("The path is a routing bucket, not a unique identifier: report paths per document and the collision rate, not only token length. Neighbour consistency compares neighbours produced by the same embedding, so it is self-consistency rather than ground-truth semantic purity.")
    lines.append("")
    lines.append("## Navigator (Phase 4)")
    lines.append("")
    lines.append("| Family | Model | Top-1 path | Gold leaf R@3 | Train s | Inference us | Tokens | FLOPs |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for family, data in results["navigation"]["families"].items():
        if "models" not in data:
            continue
        for model, values in data["models"].items():
            if values.get("train_seconds") is None:
                continue
            lines.append(
                f"| {family} | {model} | {values.get('top1_path_accuracy', 0):.3f} | "
                f"{values.get('gold_leaf_recall_at_3', 0):.3f} | {values.get('train_seconds', 0):.3f} | "
                f"{values.get('inference_seconds_per_query', 0) * 1e6:.1f} | "
                f"{values.get('tokens_processed', 0)} | {values.get('flops_estimate', 0):.3g} |"
            )
    lines.append("")
    lines.append("## Acceptance")
    lines.append("")
    for name, value in results["acceptance"]["targets"].items():
        lines.append(f"- {name}: `{value}`")
    lines.append(
        f"- Exact reconstruction document checks (same docs across arms, so not unique): "
        f"`{results['acceptance']['exact_reconstruction_document_checks']}`"
    )
    lines.append("")
    lines.append("Negative findings:")
    if results["acceptance"]["negative_findings"]:
        for finding in results["acceptance"]["negative_findings"]:
            lines.append(f"- {finding}")
    else:
        lines.append("- none recorded")
    lines.append("")
    lines.append(f"Strongest next experiment: {results['acceptance']['strongest_next_experiment']}")
    lines.append("")
    lines.append("## Audit findings (Phase 1)")
    lines.append("")
    for finding in results["audit"]["findings"]:
        lines.append(f"- **{finding['id']} ({finding['severity']})**: {finding['finding']} Status: `{finding['status']}`.")
    lines.append("")
    lines.append("## Not measured")
    lines.append("")
    for family, data in results["retrieval"]["families"].items():
        if "not_measured" in data:
            for key, value in data["not_measured"].items():
                lines.append(f"- {family}/{key}: {value}")
    lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--output", default="evidence/hecg")
    parser.add_argument("--report-only", action="store_true")
    parser.add_argument(
        "--phases",
        default="audit,compression,addressing,navigation,retrieval",
        help="comma separated subset",
    )
    args = parser.parse_args()
    started_ns = time.time_ns()
    started = time.perf_counter()
    phases = [phase.strip() for phase in args.phases.split(",") if phase.strip()]
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    if args.report_only:
        results = json.loads((output / "results.json").read_text(encoding="utf-8"))
        results["acceptance"] = acceptance(
            results.get("compression", {"families": {}}),
            results.get("retrieval", {"families": {}}),
            results.get("addressing", {"families": {}}),
            results.get("navigation", {"families": {}}),
        )
        write_outputs(output, results)
        print(f"Regenerated report from {output / 'results.json'}", flush=True)
        return 0

    if args.smoke:
        corpus = synthetic_corpus()
        corpora = {"synthetic": corpus}
        results: dict[str, Any] = {}
        results["compression"] = compression.run(corpora, quick=True)
        results["addressing"] = addressing.run(corpora, quick=True)
        results["navigation"] = navigation.run(corpora, quick=True)
        results["retrieval"] = retrieval.run(corpora, quick=True, repetitions=1)
        results["acceptance"] = acceptance(
            results["compression"], results["retrieval"], results["addressing"], results["navigation"]
        )
        json_dump(output / "smoke.json", results)
        print("HECG smoke passed", flush=True)
        return 0

    limits = (80, 60, 100, 1500) if args.quick else (200, 160, 300, None)
    corpora = load_families(
        hotpot_questions=limits[0],
        musique_questions=limits[1],
        scifact_queries=limits[2],
        scifact_documents=limits[3],
    )
    manifest = run_manifest(
        corpora,
        quick=args.quick,
        started_ns=started_ns,
        arguments={
            "phases": phases,
            "hotpot_questions": limits[0],
            "musique_questions": limits[1],
            "scifact_queries": limits[2],
            "scifact_documents": limits[3],
        },
    )
    results: dict[str, Any] = {"run_manifest": manifest}
    if "audit" in phases:
        print("Phase 1: audit", flush=True)
        results["audit"] = audit.run(quick=args.quick, repo_root=REPO_ROOT)
        json_dump(output / "phase1_audit.json", results["audit"])
    if "compression" in phases:
        print("Phase 2: compression", flush=True)
        results["compression"] = compression.run(corpora, quick=args.quick)
        json_dump(output / "phase2_compression.json", results["compression"])
    if "addressing" in phases:
        print("Phase 3: identifiers", flush=True)
        results["addressing"] = addressing.run(corpora, quick=args.quick)
        json_dump(output / "phase3_identifiers.json", results["addressing"])
    if "navigation" in phases:
        print("Phase 4: navigator", flush=True)
        results["navigation"] = navigation.run(corpora, quick=args.quick)
        json_dump(output / "phase4_navigator.json", results["navigation"])
    if "retrieval" in phases:
        print("Phase 5/8: retrieval", flush=True)
        results["retrieval"] = retrieval.run(corpora, quick=args.quick)
        json_dump(output / "phase5_retrieval.json", results["retrieval"])
    results["acceptance"] = acceptance(
        results.get("compression", {"families": {}}),
        results.get("retrieval", {"families": {}}),
        results.get("addressing", {"families": {}}),
        results.get("navigation", {"families": {}}),
    )
    results["run_manifest"]["finished_ns"] = time.time_ns()
    results["run_manifest"]["wall_seconds"] = time.perf_counter() - started
    write_outputs(output, results)
    print(f"Wrote {output / 'results.json'} in {results['run_manifest']['wall_seconds']:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
