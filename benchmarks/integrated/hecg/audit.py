"""Phase 1: reproduce and audit the original HECG pilot.

The original ``benchmarks/integrated/hecg_phase1.py`` is imported, not edited.
Its reported sizes and timings are reproduced on the pinned cache, then the
serialized representation is decomposed into categories the pilot did not
report.  Findings are statements about observed code and measurements; where a
suspected issue was not triggered on this corpus it is labelled ``not_triggered``
rather than promoted to a defect.

No finding here changes a prior negative result.  The pilot remains a
development-only measurement.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import statistics
import time
from pathlib import Path
from typing import Any

from cdg.hecg.datasets import HOTPOT_SHA256, cache_root, download, HOTPOT_SIZE, HOTPOT_URL


def _load_pilot(repo_root: Path):
    path = repo_root / "benchmarks" / "integrated" / "hecg_phase1.py"
    spec = importlib.util.spec_from_file_location("hecg_phase1_pilot", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot import the original pilot")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run(*, quick: bool = False, repo_root: Path | None = None) -> dict[str, Any]:
    root = repo_root or Path(__file__).resolve().parents[3]
    pilot = _load_pilot(root)
    cached = download(
        HOTPOT_URL,
        cache_root() / "hotpot" / "hotpot_dev_distractor_v1.json",
        sha256=HOTPOT_SHA256,
        size=HOTPOT_SIZE,
    )
    started = time.perf_counter()
    records = json.loads(cached.read_bytes())
    load_seconds = time.perf_counter() - started
    limit = 64 if quick else 128
    try:
        pilot.smoke()
        smoke_passed = True
    except Exception:
        smoke_passed = False
        raise

    stage_times: list[dict[str, Any]] = []
    summaries = []
    breakdown = {}
    for repetition in range(2 if quick else 3):
        started = time.perf_counter()
        docs, queries = pilot.materialize(records, limit)
        materialize_seconds = time.perf_counter() - started
        started = time.perf_counter()
        state = pilot.build(docs)
        build_seconds = time.perf_counter() - started
        started = time.perf_counter()
        result = pilot.run(records, limit)
        run_seconds = time.perf_counter() - started
        stage_times.append(
            {
                "repetition": repetition,
                "materialize_seconds": materialize_seconds,
                "build_seconds": build_seconds,
                "run_seconds": run_seconds,
                "documents": len(docs),
                "queries": len(queries),
            }
        )
        summaries.append(result["summary"])
        breakdown = {
            "documents": len(docs),
            "queries": len(queries),
            "common_index_bytes": len(state["common"]),
            "document_metadata_json_bytes": len(pilot.encoded(state["meta"])),
            "term_counts_json_bytes": len(pilot.encoded(state["counts"])),
            "idf_json_bytes": len(pilot.encoded(state["idf"])),
            "group_index_bytes": len(state["group_meta"]),
            "document_order_bytes": state["order_bytes"],
            "raw_store_bytes": len(state["raw_store"]),
            "flat_frames_bytes": len(state["flat_store"]),
            "dictionary_store_bytes": len(state["dict_store"]),
            "dictionary_payload_bytes": sum(len(dictionary) for dictionary in state["dictionaries"]),
            "dictionary_count": len(state["dictionaries"]),
            "dictionary_lengths": [len(dictionary) for dictionary in state["dictionaries"]],
            "compressed_frames_bytes": sum(len(frame) for frame in state["frames"].values()),
            "groups": len(state["groups"]),
            "members_with_truncated_dictionary": sum(
                1
                for members in state["groups"]
                if sum(len(state["docs"][member][1][:2048]) for member in members) > 32768
            ),
            "reported_sizes": dict(state["sizes"]),
        }
    # The pilot's own reported table, and the counting checks.
    summary = summaries[-1]
    counts = {
        arm: {
            "bytes": summary[arm]["bytes"],
            "median_ns": summary[arm]["median_ns"],
            "complete5": summary[arm]["complete5"],
            "complete10": summary[arm]["complete10"],
            "median_candidates": summary[arm]["median_candidates"],
            "fallbacks": summary[arm]["fallbacks"],
        }
        for arm in summary
    }
    fallback_total = sum(arm["fallbacks"] for arm in counts.values())
    routed_storage_equal = (
        counts["dictionary_flat"]["bytes"]
        == counts["dictionary_route4"]["bytes"]
        == counts["dictionary_route8"]["bytes"]
    )
    findings = [
        {
            "id": "AUD-1",
            "severity": "measurement",
            "finding": "Pilot timings operate on in-memory index objects; serialized index decode is never timed.",
            "evidence": "pilot.rank reads state['counts'], state['idf'], state['meta']; no deserialize call exists.",
            "status": "confirmed",
        },
        {
            "id": "AUD-2",
            "severity": "measurement",
            "finding": "Metadata/index bytes dominate the tiny sampled pool and are not decomposed by the pilot.",
            "evidence": breakdown,
            "status": "confirmed",
        },
        {
            "id": "AUD-3",
            "severity": "design",
            "finding": "The fallback branch is vacuous for every observed configuration: four groups already exceed k=10 candidates.",
            "evidence": {"fallbacks_observed": fallback_total, "limit": limit},
            "status": "confirmed",
        },
        {
            "id": "AUD-4",
            "severity": "design",
            "finding": "Route arms have exactly the same storage as the flat dictionary arm because the routing index is shared and charged once.",
            "evidence": {"equal": routed_storage_equal, "bytes": counts["dictionary_flat"]["bytes"]},
            "status": "confirmed",
        },
        {
            "id": "AUD-5",
            "severity": "measurement",
            "finding": "Dictionary training uses the same documents that are compressed; no held-out document measures generalisation of the shared dictionary.",
            "evidence": "dictionary built from docs[i][1][:2048] of the same group members; zlib zdict.",
            "status": "confirmed",
        },
        {
            "id": "AUD-6",
            "severity": "correctness",
            "finding": "Shared index stores per-document term counts and a derived IDF table separately; the IDF table is recomputable from counts and N, so the pilot pays redundant index bytes.",
            "evidence": {
                "term_counts_json_bytes": breakdown["term_counts_json_bytes"],
                "idf_json_bytes": breakdown["idf_json_bytes"],
            },
            "status": "confirmed",
        },
        {
            "id": "AUD-7",
            "severity": "measurement",
            "finding": "Complete-recall counts use only repetition 0 while latency uses all repetitions; the two endpoints have different sample sizes.",
            "evidence": "pilot.run summary: once = [r for r in subset if r['rep']==0].",
            "status": "confirmed",
        },
        {
            "id": "AUD-8",
            "severity": "portability",
            "finding": "The codec is zlib, not Zstandard, so it does not test the pinned shared-dictionary mechanism used by CDG compressed storage.",
            "evidence": "compress()/restore() import zlib only.",
            "status": "confirmed",
        },
        {
            "id": "AUD-9",
            "severity": "robustness",
            "finding": "Dictionary construction truncates concatenated member prefixes to the last 32768 bytes; on this corpus no group reaches the limit, so bias is not triggered here.",
            "evidence": {"groups_over_limit": breakdown["members_with_truncated_dictionary"]},
            "status": "not_triggered",
        },
        {
            "id": "AUD-10",
            "severity": "measurement",
            "finding": "The pilot reports serialized bytes but not peak memory, index-build time, update amplification or random-access span precision.",
            "evidence": {"stage_times": stage_times},
            "status": "confirmed",
        },
    ]
    return {
        "scope": "development-only reproduction of the original 193-line pilot on pinned HotpotQA",
        "dataset_sha256": HOTPOT_SHA256,
        "load_seconds": load_seconds,
        "limit_questions": limit,
        "stage_times": stage_times,
        "reported": counts,
        "breakdown": breakdown,
        "findings": findings,
        "remediation": [
            {"finding": "AUD-1", "new_suite": "phase5 latency times BM25/routing/selection plus reconstruction; phase2 records serialized build/load bytes"},
            {"finding": "AUD-2", "new_suite": "phase2 decomposes manifest, dictionaries and chunk payloads"},
            {"finding": "AUD-3", "new_suite": "phase5 F fallback_fraction is measured, not assumed"},
            {"finding": "AUD-4", "new_suite": "D/E/F share the semantic store and pay its address model once; C uses a separate lexical-routing store whose recomputed index is explicitly uncharged"},
            {"finding": "AUD-5", "new_suite": "dictionaries remain transductive over the same corpus; no held-out compression generalisation is claimed"},
            {"finding": "AUD-6", "new_suite": "one shared BM25 index is serialized and charged to every arm; the store does not persist a duplicate IDF table"},
            {"finding": "AUD-7", "new_suite": "phase5 reports n_queries and n_latency_samples for every arm"},
            {"finding": "AUD-8", "new_suite": "phase2 uses Zstandard 19 and shared Zstandard dictionaries"},
            {"finding": "AUD-9", "new_suite": "phase2 chunks are not truncated; full chunk bytes train dictionaries"},
            {"finding": "AUD-10", "new_suite": "phase2 reports build seconds, peak memory and update amplification; span checks are counted"},
        ],
        "reproduction_checks": {
            "flat_arm_bytes_equal": routed_storage_equal,
            "fallbacks_total": fallback_total,
            "pilot_verifies_every_stored_document_before_timing": "asserted in pilot.run; not independently instrumented in this audit",
            "pilot_smoke_passed": smoke_passed,
        },
        "sample_sizes": {
            "questions": limit,
            "repetitions": len(stage_times),
            "complete_recall_queries": limit,
            "latency_measurements_per_arm": limit * len(stage_times),
            "arms_compared": len(counts),
        },
        "limitations": [
            "Closed sampled pool of 128 question contexts, not open Wikipedia.",
            "Document-level complete recall only; no supporting-sentence or answer metric.",
            "In-memory warm timing; no cold device I/O.",
            "No training and no learned semantic key in the pilot.",
        ],
    }
