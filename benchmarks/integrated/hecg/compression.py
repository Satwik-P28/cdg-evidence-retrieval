"""Phase 2: measured storage comparison of HECG layouts.

Arms share one tokenizer, one document set and one verification procedure.
Every arm is charged its actual serialized bytes (manifest, dictionaries,
compressed payloads) and every store arm is asked to reconstruct every source
byte before its size is accepted.  Update amplification is a separate
micro-benchmark: a 40-document base plus 40 edited versions, measured on the
same arm implementation.
"""

from __future__ import annotations

import hashlib
import statistics
import time
import tracemalloc
from pathlib import Path
from typing import Any, Mapping, Sequence

from cdg.hecg.datasets import Corpus
from cdg.hecg.store import HierarchicalStore, StoreConfig

from common import (
    BM25Index,
    RawPack,
    arm_config,
    bm25_index_bytes,
    build_arm,
    document_bytes_map,
    lexical_group_keys,
    random_group_keys,
    semantic_group_keys,
    sqlite_fts5_bytes,
    zstd_archive,
)

STORE_ARMS = (
    "independent",
    "independent_cdc",
    "grouped_lexical",
    "grouped_semantic",
    "global_semantic",
    "shared_semantic",
    "hierarchical_semantic",
)


def _update_microbenchmark(corpus: Corpus, arm: str, *, documents: int = 40) -> dict[str, Any]:
    selected = sorted(corpus.documents, key=lambda document: hashlib.sha256(document.evidence_id.encode()).hexdigest())[:documents]
    base = [(document.key, document.source, document.family, "v1") for document in selected]
    edits = []
    for document in selected:
        source = document.source
        position = len(source) // 2
        edited = source[:position] + b" incremental-update-probe " + source[position:]
        edits.append((document.key, edited, document.family, "v2"))
    started = time.perf_counter()
    if arm == "raw":
        pack = RawPack.build({document.evidence_id: document.source for document in selected})
        before = pack.total_bytes
        pack2 = RawPack.build(
            {hashlib.sha256(entry[1]).hexdigest(): entry[1] for entry in base + edits}
        )
        after = pack2.total_bytes
    elif arm in STORE_ARMS:
        store = HierarchicalStore.build(base, arm_config(arm))
        before = store.storage_report()["total_bytes"]
        for key, source, family, version in edits:
            store.add(key, source, group_key=family, version=version)
        after = store.storage_report()["total_bytes"]
    elif arm == "zstd_archive":
        before = zstd_archive({document.evidence_id: document.source for document in selected}).total_bytes
        combined = {}
        for entry in base + edits:
            combined[hashlib.sha256(entry[1]).hexdigest()] = entry[1]
        after = zstd_archive(combined).total_bytes
    else:
        raise ValueError(f"unknown arm {arm}")
    seconds = time.perf_counter() - started
    added_source = sum(len(entry[1]) for entry in edits)
    return {
        "base_documents": len(base),
        "added_versions": len(edits),
        "added_source_bytes": added_source,
        "before_bytes": before,
        "after_bytes": after,
        "bytes_delta": after - before,
        "amplification": (after - before) / added_source if added_source else None,
        "seconds": seconds,
    }



def _physical_layout_ablation(corpus: Corpus, *, quick: bool) -> dict[str, Any]:
    """Bounded, transductive development only; not a frozen confirmation."""
    limit = 64 if quick else 256
    docs = sorted(corpus.documents, key=lambda d: hashlib.sha256(d.evidence_id.encode()).hexdigest())[:limit]
    bundles = [(d.key, d.source, d.family, d.version or "") for d in docs]
    # Same source set and level for every arm; charge serialized representation.
    configs = [("whole_plain", StoreConfig(chunking="whole", dict_mode="none", level=19, max_delta_depth=0))]
    for size in (1024, 4096, 8192, 32768):
        configs.append((f"whole_global_{size}", StoreConfig(chunking="whole", dict_mode="group",
            group_size=10**9, leaf_dict_bytes=size, level=19, max_delta_depth=0)))
    for chunk in (256, 1024, 4096):
        configs.append((f"cdc_plain_{chunk}", StoreConfig(chunking="cdc", average_chunk=chunk,
            dict_mode="none", level=19, max_delta_depth=0)))
    rows = {}
    for label, config in configs:
        started = time.perf_counter()
        store = HierarchicalStore.build(bundles, config)
        report = store.storage_report()
        verification = store.verify(deep=True)
        if verification["documents_verified"] != len({d.evidence_id for d in docs}):
            raise ValueError("physical layout ablation failed exact coverage")
        rows[label] = {"config": config.as_dict(), "total_bytes": report["total_bytes"],
            "dictionary_bytes": report.get("dictionary_bytes"), "manifest_bytes": report.get("manifest_bytes"),
            "chunk_bytes": report.get("chunk_bytes"), "verified_documents": verification["documents_verified"],
            "build_and_verify_seconds": time.perf_counter() - started}
    baseline = rows["whole_plain"]["total_bytes"]
    for row in rows.values():
        row["reduction_vs_whole_plain"] = 1 - row["total_bytes"] / baseline
    return {"scope": "exploratory same-corpus fit; storage only; no holdout or promotion",
            "source_ids": [d.evidence_id for d in docs], "arms": rows}


def run(
    corpora: Mapping[str, Corpus],
    *,
    quick: bool = False,
    max_sentence_queries: int = 20,
) -> dict[str, Any]:
    results: dict[str, Any] = {"scope": "development-tier storage measurement", "families": {}}
    for family, corpus in corpora.items():
        if not corpus.documents:
            continue
        documents = document_bytes_map(corpus)
        index_stats = bm25_index_bytes(documents)
        semantic_keys, semantic_info = semantic_group_keys(corpus)
        lexical_keys = lexical_group_keys(corpus)
        random_keys = random_group_keys(corpus)
        family_result: dict[str, Any] = {
            "documents": len(corpus.documents),
            "logical_bytes": sum(len(source) for source in documents.values()),
            "semantic_groups": semantic_info,
            "shared_retrieval_index": index_stats,
            "arms": {},
        }
        arms: list[tuple[str, Mapping[str, str] | None]] = [
            ("raw", None),
            ("independent", None),
            ("independent_cdc", None),
            ("grouped_lexical", lexical_keys),
            ("grouped_semantic", semantic_keys),
            ("global_semantic", semantic_keys),
            ("shared_semantic", semantic_keys),
            ("hierarchical_semantic", semantic_keys),
        ]
        for arm_name, groups in arms:
            built = build_arm(arm_name, corpus, groups)
            arm_result: dict[str, Any] = {
                "total_bytes": built.report.get("total_bytes"),
                "retrieval_index_bytes": index_stats["zstd_bytes"],
                "total_with_index_bytes": (built.report.get("total_bytes") or 0) + index_stats["zstd_bytes"],
                "build_seconds": built.build_seconds,
                "peak_memory_bytes": built.peak_memory_bytes,
            }
            if built.store is not None:
                arm_result.update(
                    {
                        key: built.report.get(key)
                        for key in (
                            "manifest_bytes",
                            "manifest_raw_bytes",
                            "pack_bytes",
                            "dictionary_bytes",
                            "chunk_bytes",
                            "overhead_fraction",
                            "compression_ratio",
                            "chunk_count",
                            "dictionary_count",
                            "group_count",
                            "delta_documents",
                            "max_dictionary_depth",
                        )
                    }
                )
                verification = built.store.verify(deep=True)
                arm_result["verified_documents"] = verification["documents_verified"]
                arm_result["max_decompression_depth"] = verification["max_decompression_depth"]
                # Random-access span verification for real gold spans.
                checks = 0
                span_bytes = 0
                decompressed = 0
                for query in corpus.queries[:max_sentence_queries]:
                    for span in query.gold_spans[:2]:
                        record = built.store.docs.get(span.evidence_id)
                        if record is None or span.end > record.length:
                            continue
                        expected = documents[span.evidence_id][span.start : span.end]
                        built.store.reset_read_stats()
                        result = built.store.read_range(span.evidence_id, span.start, span.end)
                        if result["bytes"] != expected:
                            raise ValueError("span reconstruction mismatch")
                        checks += 1
                        span_bytes += built.store.last_read_bytes
                        decompressed += built.store.last_decompressed_bytes
                arm_result["span_checks"] = checks
                arm_result["span_compressed_bytes"] = span_bytes
                arm_result["span_decompressed_bytes"] = decompressed
            else:
                arm_result["verified_documents"] = 0
            arm_result["update_microbenchmark"] = _update_microbenchmark(corpus, arm_name)
            family_result["arms"][arm_name] = arm_result
            print(f"  {family} {arm_name}: {arm_result.get('total_bytes')} bytes", flush=True)
        # Strong non-store baselines.
        archive = zstd_archive(documents)
        family_result["arms"]["zstd_archive"] = {
            "total_bytes": archive.total_bytes,
            "chunk_bytes": archive.chunk_bytes,
            "manifest_bytes": archive.manifest_bytes,
            "random_access": False,
        }
        fts = sqlite_fts5_bytes(documents)
        family_result["arms"]["sqlite_fts5"] = {
            "total_bytes": fts["total_bytes"],
            "page_size": fts["page_size"],
            "page_count": fts["page_count"],
            "random_access": True,
        }
        baseline = family_result["arms"]["independent"]["total_bytes"]
        baseline_with_index = family_result["arms"]["independent"]["total_with_index_bytes"]
        archive_bytes = family_result["arms"]["zstd_archive"]["total_bytes"]
        fts_bytes = family_result["arms"]["sqlite_fts5"]["total_bytes"]
        strongest_random_access = min(baseline_with_index, fts_bytes)
        for arm_name, arm in family_result["arms"].items():
            total = arm.get("total_bytes")
            if total and (arm_name == "raw" or arm_name in STORE_ARMS):
                total_with_index = total + index_stats["zstd_bytes"]
                arm["ratio_vs_independent"] = baseline / total
                arm["reduction_vs_independent"] = 1.0 - total / baseline
                arm["reduction_vs_independent_with_index"] = 1.0 - total_with_index / baseline_with_index
                arm["ratio_vs_strongest_random_access"] = strongest_random_access / total_with_index
                arm["reduction_vs_strongest_random_access"] = 1.0 - total_with_index / strongest_random_access
                arm["ratio_vs_zstd_archive"] = archive_bytes / total
        family_result["baselines"] = {
            "independent_bytes": baseline,
            "independent_with_index_bytes": baseline_with_index,
            "sqlite_fts5_bytes": fts_bytes,
            "zstd_archive_bytes": archive_bytes,
            "strongest_random_access_bytes": strongest_random_access,
        }
        family_result["physical_layout_ablation"] = _physical_layout_ablation(corpus, quick=quick)
        results["families"][family] = family_result
    # Acceptance-facing summary, reported whether or not targets are met.
    reductions = []
    for family, data in results["families"].items():
        for arm in ("grouped_semantic", "global_semantic", "shared_semantic", "hierarchical_semantic"):
            values = data["arms"].get(arm, {})
            value = values.get("reduction_vs_independent")
            with_index = values.get("reduction_vs_independent_with_index")
            if value is not None:
                reductions.append((family, arm, value, with_index))
    results["summary"] = {
        "target_storage_reduction": 0.30,
        "max_reduction_vs_independent": max((value for _, _, value, _ in reductions), default=None),
        "max_reduction_with_index": max((value for _, _, _, value in reductions if value is not None), default=None),
        "arms": [
            {
                "family": family,
                "arm": arm,
                "reduction_vs_independent": value,
                "reduction_vs_independent_with_index": with_index,
            }
            for family, arm, value, with_index in reductions
        ],
        "negative_or_zero_reductions": [
            {
                "family": family,
                "arm": arm,
                "reduction_vs_independent": value,
                "reduction_vs_independent_with_index": with_index,
            }
            for family, arm, value, with_index in reductions
            if value is None or value <= 0
        ],
    }
    return results
