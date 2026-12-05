"""Integrity gate for a finished HECG development run.

This verifier checks that the run actually happened, that its artifacts match
their digests, that every phase produced the required fields, and that no
reader-quality number was fabricated.  It deliberately does **not** check the
research targets: a green verifier means "these measurements are internally
consistent", never "the hypothesis succeeded".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(condition: bool, message: str, failures: list[str]) -> None:
    if not condition:
        failures.append(message)


def verify(results_path: Path) -> list[str]:
    failures: list[str] = []
    payload: dict[str, Any] = json.loads(results_path.read_text(encoding="utf-8"))
    manifest = payload.get("run_manifest", {})
    check(manifest.get("kind") == "hecg-development-run", "missing run manifest", failures)
    check(bool(manifest.get("git_sha")), "missing commit SHA", failures)
    check(bool(manifest.get("protocol_sha256")), "missing protocol digest", failures)
    protocol = REPO_ROOT / "research" / "hecg-phase1" / "protocol.md"
    check(protocol.exists(), "protocol.md missing", failures)
    if protocol.exists():
        check(
            manifest.get("protocol_sha256") == digest(protocol),
            "protocol digest does not match the repository",
            failures,
        )
    expected_sha = os.environ.get("GITHUB_SHA")
    if expected_sha:
        check(manifest.get("git_sha") == expected_sha, "run commit differs from GITHUB_SHA", failures)

    corpora = manifest.get("corpora", {})
    check(len(corpora) >= 3, f"expected >=3 source families, found {len(corpora)}", failures)
    for family, summary in corpora.items():
        check(summary.get("documents", 0) > 0, f"{family}: no documents", failures)
        check(summary.get("queries", 0) > 0, f"{family}: no queries", failures)
        check(bool(summary.get("revision")), f"{family}: missing revision", failures)
        check(bool(summary.get("license")), f"{family}: missing license", failures)
        check(bool(summary.get("sha256")), f"{family}: missing source digest", failures)

    compression = payload.get("compression", {})
    check(bool(compression.get("families")), "phase 2 produced no families", failures)
    for family, data in compression.get("families", {}).items():
        arms = data.get("arms", {})
        for required in ("raw", "independent", "independent_cdc", "grouped_lexical", "hierarchical_semantic"):
            check(required in arms, f"{family}: missing storage arm {required}", failures)
        check(
            isinstance(data.get("shared_retrieval_index", {}).get("zstd_bytes"), int)
            and data["shared_retrieval_index"]["zstd_bytes"] > 0,
            f"{family}: shared retrieval index not charged",
            failures,
        )
        for arm, values in arms.items():
            check(isinstance(values.get("total_bytes"), int) and values["total_bytes"] > 0,
                  f"{family}/{arm}: invalid byte count", failures)
            check(values.get("error") is None, f"{family}/{arm}: recorded error", failures)
            if arm in ("raw", "independent", "grouped_semantic", "global_semantic", "shared_semantic", "hierarchical_semantic"):
                check(values.get("total_with_index_bytes", 0) > values["total_bytes"],
                      f"{family}/{arm}: retrieval index not included in total", failures)
        verified = max(
            (values.get("verified_documents", 0) for values in arms.values()),
            default=0,
        )
        check(verified > 0, f"{family}: no exact reconstruction", failures)
        check(
            arms.get("independent", {}).get("verified_documents", 0) > 0,
            f"{family}: independent store did not verify its documents",
            failures,
        )

    addressing = payload.get("addressing", {})
    for family, data in addressing.get("families", {}).items():
        systems = data.get("systems", {})
        for required in ("random", "lexical", "hierarchical", "evidence_sha256"):
            check(required in systems, f"{family}: missing identifier system {required}", failures)
        check(
            systems.get("hierarchical", {}).get("tokens_mean", 0) > 0,
            f"{family}: semantic identifier length unmeasured",
            failures,
        )

    navigation = payload.get("navigation", {})
    for family, data in navigation.get("families", {}).items():
        models = data.get("models", {})
        check(bool(models), f"{family}: no navigator trained", failures)
        for model, values in models.items():
            if model == "majority":
                continue
            check(values.get("train_seconds", 0) > 0, f"{family}/{model}: missing training time", failures)
            check(values.get("inference_seconds_per_query", 0) > 0,
                  f"{family}/{model}: missing inference time", failures)
            check(values.get("tokens_processed", 0) > 0,
                  f"{family}/{model}: missing token count", failures)

    retrieval = payload.get("retrieval", {})
    for family, data in retrieval.get("families", {}).items():
        arms = data.get("arms", {})
        for required in ("A_raw", "B_independent", "C_lexical_route", "D_semantic_route",
                         "E_learned_route", "F_adaptive"):
            check(required in arms, f"{family}: missing retrieval arm {required}", failures)
        for arm, values in arms.items():
            recall = values.get("recall_at_k")
            check(isinstance(recall, (int, float)) and 0.0 <= recall <= 1.0,
                  f"{family}/{arm}: recall outside [0,1]", failures)
        adaptive = arms.get("F_adaptive", {})
        budgets = data.get("policy_budgets", {})
        check(bool(data.get("acquisition_scope")), f"{family}: missing logical cost contract", failures)
        check(adaptive.get("n_queries", 0) > 0, f"{family}: no adaptive requests", failures)
        check(adaptive.get("median_logical_bytes") is not None
              and adaptive.get("median_logical_bytes") == adaptive.get("median_policy_bytes"),
              f"{family}: median logical/policy parity mismatch", failures)
        check(adaptive.get("max_evidence_bytes") is not None
              and adaptive.get("max_evidence_bytes") == adaptive.get("max_policy_bytes"),
              f"{family}: maximum logical/policy parity mismatch", failures)
        check(adaptive.get("max_policy_bytes") is not None
              and adaptive["max_policy_bytes"] <= budgets.get("bytes", -1),
              f"{family}: byte cap violated", failures)
        check(adaptive.get("max_policy_tokens") is not None
              and adaptive["max_policy_tokens"] <= budgets.get("tokens", -1),
              f"{family}: token cap violated", failures)
        check(adaptive.get("queries_over_budget") == 0,
              f"{family}: over-budget queries", failures)
        check(bool(data.get("not_measured")), f"{family}: no explicit not-measured block", failures)

    sums = results_path.parent / "SHA256SUMS"
    if sums.exists():
        for line in sums.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            expected, _, name = line.partition("  ")
            artifact = results_path.parent / name
            check(artifact.exists(), f"missing artifact {name}", failures)
            if artifact.exists():
                check(digest(artifact) == expected, f"digest mismatch for {name}", failures)

    check(payload.get("acceptance", {}).get("targets", {}).get("answer_quality") == "not measured: no reader model",
          "answer quality must be explicitly not measured", failures)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="evidence/hecg/results.json")
    args = parser.parse_args()
    path = Path(args.results)
    if not path.exists():
        print(f"missing results: {path}", file=sys.stderr)
        return 2
    failures = verify(path)
    if failures:
        print("HECG receipt verification FAILED:")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("HECG receipt verification passed: artifacts are internally consistent.")
    print("This does NOT verify the research hypothesis; inspect RESULTS.md and the targets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
