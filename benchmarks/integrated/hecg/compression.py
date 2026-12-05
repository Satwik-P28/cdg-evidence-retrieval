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



def _exact_candidate_probe(corpus: Corpus) -> dict[str, Any]:
    """Exact postings-union baseline, NOT block-max pruning or production integration."""
    import json
    import random
    from common import tokens_of
    docs = document_bytes_map(corpus)
    index = BM25Index(docs)
    start = time.perf_counter_ns()
    postings = {}
    for doc_id, counter in index.counts.items():
        for term in counter:
            postings.setdefault(term, []).append(doc_id)
    build_ns = time.perf_counter_ns() - start
    def candidate_search(query, k):
        candidates = set()
        for term in set(tokens_of(query)):
            candidates.update(postings.get(term, ()))
        scored = [(d, index.score(query, d)) for d in candidates]
        scored.sort(key=lambda x: (-x[1], x[0]))
        # The reference includes zero-score documents in lexicographic order.
        # BM25 contributions are nonnegative, and present terms have positive IDF.
        if len(scored) < k:
            for d in index.doc_ids:
                if d not in candidates:
                    scored.append((d, 0.0))
                    if len(scored) >= k:
                        break
        return scored[:k], len(candidates)
    queries = [(q.qid, q.question) for q in corpus.queries[:32]]
    controls = [("", 10), ("unlikelyzzzztermzzzz", 10), ("the", 1), ("the", len(docs)+1)]
    for query, k in controls:
        assert candidate_search(query, k)[0] == index.search(query, k)
    rows = []
    order = [(i, rep) for i in range(len(queries)) for rep in range(3)]
    random.Random(20261205).shuffle(order)
    for ordinal, (i, rep) in enumerate(order):
        qid, q = queries[i]
        if ordinal % 2:
            t = time.perf_counter_ns(); fast, count = candidate_search(q, 10); fast_ns = time.perf_counter_ns()-t
            t = time.perf_counter_ns(); ref = index.search(q, 10); ref_ns = time.perf_counter_ns()-t
        else:
            t = time.perf_counter_ns(); ref = index.search(q, 10); ref_ns = time.perf_counter_ns()-t
            t = time.perf_counter_ns(); fast, count = candidate_search(q, 10); fast_ns = time.perf_counter_ns()-t
        if fast != ref:
            raise ValueError("ordered exact postings candidate search mismatch")
        rows.append({"qid": qid, "rep": rep, "reference_ns": ref_ns, "candidate_ns": fast_ns,
                     "scored_documents": count})
    summary = {"queries": len(queries), "paired_runs": len(rows), "controls": len(controls),
               "documents": len(docs), "index_build_ns": build_ns,
               "extra_postings_json_bytes": len(json.dumps(postings, separators=(",", ":"), sort_keys=True).encode()),
               "median_reference_ns": statistics.median(r["reference_ns"] for r in rows) if rows else None,
               "median_candidate_ns": statistics.median(r["candidate_ns"] for r in rows) if rows else None,
               "median_scored_documents": statistics.median(r["scored_documents"] for r in rows) if rows else None}
    return {"scope": "development in-memory lexical scoring only; no disk IO, evidence-read or quality improvement claim",
            "summary": summary, "paired_rows": rows}



def _impact_accumulation_probe(corpus: Corpus) -> dict[str, Any]:
    """Precompute exact BM25 contributions; measure full added index cost."""
    import heapq
    import json
    import random
    import zstandard as zstd
    from common import tokens_of
    index = BM25Index(document_bytes_map(corpus))
    start = time.perf_counter_ns()
    impacts = {}
    for ordinal, doc_id in enumerate(index.doc_ids):
        norm = 1.2 * (0.25 + 0.75 * index.lengths[doc_id] / index.avg)
        for term, tf in index.counts[doc_id].items():
            value = index.idf[term] * tf * 2.2 / (tf + norm)
            impacts.setdefault(term, []).append((ordinal, value))
    build_ns = time.perf_counter_ns() - start
    packed = json.dumps({"ids": index.doc_ids, "impacts": impacts}, separators=(",", ":"), sort_keys=True).encode()
    stored = zstd.ZstdCompressor(level=19, write_checksum=True).compress(packed)
    assert zstd.ZstdDecompressor().decompress(stored) == packed

    # Exact binary representation: fixed-width float64 (no quantization),
    # gap-coded ordinals, UTF-8 term lengths, and all document identifiers.
    import struct
    import io
    def put_varint(out, value):
        while value >= 128:
            out.write(bytes([(value & 127) | 128]))
            value >>= 7
        out.write(bytes([value]))

    def get_varint(inp):
        value = shift = 0
        for _ in range(10):
            b = inp.read(1)
            if not b:
                raise ValueError("truncated varint")
            value |= (b[0] & 127) << shift
            if not b[0] & 128:
                return value
            shift += 7
        raise ValueError("oversized varint")

    def put_text(out, value):
        data = value.encode("utf-8")
        put_varint(out, len(data))
        out.write(data)

    def get_text(inp):
        n = get_varint(inp)
        data = inp.read(n)
        if len(data) != n:
            raise ValueError("truncated text")
        return data.decode("utf-8")

    t = time.perf_counter_ns()
    buf = io.BytesIO()
    buf.write(b"IMP1")
    put_varint(buf, len(index.doc_ids))
    for doc_id in index.doc_ids:
        put_text(buf, doc_id)
    put_varint(buf, len(impacts))
    for term, entries in sorted(impacts.items()):
        put_text(buf, term)
        put_varint(buf, len(entries))
        prev = 0
        for ordinal, impact in entries:
            put_varint(buf, ordinal - prev)
            buf.write(struct.pack("<d", impact))
            prev = ordinal
    binary = buf.getvalue()
    binary_zstd = zstd.ZstdCompressor(level=19, write_checksum=True).compress(binary)
    encode_ns = time.perf_counter_ns() - t
    t = time.perf_counter_ns()
    inp = io.BytesIO(zstd.ZstdDecompressor().decompress(binary_zstd))
    assert inp.read(4) == b"IMP1"
    decoded_ids = [get_text(inp) for _ in range(get_varint(inp))]
    decoded = {}
    for _ in range(get_varint(inp)):
        term = get_text(inp)
        prev = 0
        entries = []
        for _ in range(get_varint(inp)):
            prev += get_varint(inp)
            entries.append((prev, struct.unpack("<d", inp.read(8))[0]))
        decoded[term] = entries
    assert inp.read(1) == b""
    assert decoded_ids == index.doc_ids and decoded == impacts
    decode_ns = time.perf_counter_ns() - t
    # Query the reconstructed index, not the original dictionary.
    impacts = decoded

    def search(query, k):
        if k <= 0:
            return []
        scores = {}
        # Preserve the reference's term traversal and floating-point addition order.
        for term in set(tokens_of(query)):
            for ordinal, impact in impacts.get(term, ()):
                scores[ordinal] = scores.get(ordinal, 0.0) + impact
        top = heapq.nsmallest(k, scores.items(), key=lambda x: (-x[1], x[0]))
        if len(top) < k:
            for ordinal in range(len(index.doc_ids)):
                if ordinal not in scores:
                    top.append((ordinal, 0.0))
                    if len(top) >= k:
                        break
        return [(index.doc_ids[i], score) for i, score in top]

    controls = [("", 10), ("unlikelyzzzztermzzzz", 10), ("the", 1),
                ("the the and of", 10), ("the", len(index.doc_ids)+1), ("the", 0)]
    for query, k in controls:
        assert search(query, k) == index.search(query, k)
    queries = [(q.qid, q.question) for q in corpus.queries[:32]]
    order = [(i, rep) for i in range(len(queries)) for rep in range(3)]
    random.Random(20261206).shuffle(order)
    rows = []
    for ordinal, (i, rep) in enumerate(order):
        qid, query = queries[i]
        methods = [("reference", index.search), ("impact", search)]
        if ordinal % 2:
            methods.reverse()
        timings, outputs = {}, {}
        for label, method in methods:
            t = time.perf_counter_ns()
            outputs[label] = method(query, 10)
            timings[label] = time.perf_counter_ns() - t
        if outputs["reference"] != outputs["impact"]:
            raise ValueError("impact accumulation differs from exact reference")
        rows.append({"qid": qid, "rep": rep, **timings})
    summary = {"queries": len(queries), "paired_runs": len(rows), "controls": len(controls),
               "build_ns": build_ns, "index_raw_bytes": len(packed), "index_zstd_bytes": len(stored),
               "binary_raw_bytes": len(binary), "binary_zstd_bytes": len(binary_zstd),
               "binary_encode_ns": encode_ns, "binary_decode_ns": decode_ns,
               "median_reference_ns": statistics.median(r["reference"] for r in rows) if rows else None,
               "median_impact_ns": statistics.median(r["impact"] for r in rows) if rows else None}
    return {"scope": "development exact BM25 scoring; no I/O, update or end-to-end claim",
            "summary": summary, "paired_rows": rows}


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
        print(f"  {family} physical layout: " + str({k: v["total_bytes"] for k, v in family_result["physical_layout_ablation"]["arms"].items()}), flush=True)
        family_result["exact_candidate_probe"] = _exact_candidate_probe(corpus)
        print(f"  {family} exact candidate probe: " + str(family_result["exact_candidate_probe"]["summary"]), flush=True)
        family_result["impact_accumulation_probe"] = _impact_accumulation_probe(corpus)
        print(f"  {family} impact accumulation: " + str(family_result["impact_accumulation_probe"]["summary"]), flush=True)
        from codec_portfolio import run as run_codec_portfolio
        family_result["independent_codec_portfolio"] = run_codec_portfolio(corpus, quick=quick)
        print(f"  {family} independent codec portfolio: " +
              str({name: {k: value[k] for k in ("serialized_bytes", "mean_acquisition_bytes",
                  "median_verified_decode_ns", "storage_reduction_vs_zstd19",
                  "acquisition_reduction_vs_zstd19", "codec_counts")}
                   for name, value in family_result["independent_codec_portfolio"]["summary"].items()}),
              flush=True)
        from factorized_index import run as run_factorized_index
        factorized = run_factorized_index(corpus, quick=quick)
        family_result["factorized_index"] = factorized
        impact_bytes = family_result["impact_accumulation_probe"]["summary"]["binary_zstd_bytes"]
        for values in factorized["variants"].values():
            values["reduction_vs_binary_impact_index"] = 1-values["serialized_bytes"]/impact_bytes
        print(f"  {family} factorized exact index: " +
              str({key: value for key,value in factorized.items() if key!="rows"}), flush=True)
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
