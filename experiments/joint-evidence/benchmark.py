#!/usr/bin/env python3
"""Phase 0.1 driver: synthetic workload families, development pilots, CSV, plot.

What this runs
--------------
1. 1,000 seeded synthetic instances over five controlled workload families
   (200 each), plus a one-factor-at-a-time sweep of evidence co-access
   correlation, source redundancy and storage budget for the plot.
2. A development-only pilot on real annotated evidence: QASPER 0.3 dev and
   HotpotQA distractor dev, both already used by earlier CDG rounds and
   therefore development data, never hold-out confirmation.
3. An exhaustive-versus-integer-programming validation arm, plus a larger
   ILP-only scale arm.

Outputs land next to this script: ``oracle_headroom.csv`` (the deliverable),
``headroom_vs_factors.svg``, ``results.json`` and ``validation.json``; the pilot
writes ``pilot_qasper.csv`` and ``pilot_hotpotqa.csv``.

Boundaries
----------
Numbers are annotation coverage under a declared compression/read/update cost
model with real Zstandard frame bytes.  They are not latency, not device I/O,
not semantic entailment and not generated-answer quality.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
for extra in (
    ROOT,
    HERE,
    HERE.parent / "round-33",
    HERE.parent / "round-34",
    HERE.parent / "round-96",
    HERE.parent / "round-54",
):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import candidate_layouts as cl  # noqa: E402
import oracle  # noqa: E402
import selection_lab  # noqa: E402

FAMILIES = ("uniform", "clustered", "redundant", "mixed", "paper_like")
PRESETS = {
    "uniform": dict(rho=0.0, redundancy=0.0, hot_documents=6, carrier_style="uniform"),
    "clustered": dict(rho=0.9, redundancy=0.0, hot_documents=2, carrier_style="adjacent"),
    "redundant": dict(rho=0.25, redundancy=0.6, hot_documents=3, carrier_style="spread"),
    "mixed": dict(rho=0.5, redundancy=0.3, hot_documents=3, carrier_style="spread"),
    "paper_like": dict(rho=0.7, redundancy=0.15, hot_documents=2, carrier_style="section"),
}
DEFAULT_BUDGETS = (1.0, 1.1, 1.25, 1.5, 2.0)
PRIMARY_BUDGET = oracle.PRIMARY_BUDGET_FACTOR
SWEEP_SEEDS = 6
LABEL_NOISE = 0.15

CSV_FIELDS = [
    "instance_id",
    "family",
    "sweep",
    "documents",
    "candidates",
    "queries",
    "facets",
    "rho",
    "redundancy",
    "budget_factor",
    "layouts_enumerated",
    "layouts_feasible",
    "storage_min_bytes",
    "J_independent",
    "J_joint",
    "headroom",
    "independent_rule",
    "independent_layout",
    "joint_layout",
    "storage_independent",
    "storage_joint",
    "J_joint_conventional",
    "joint_conventional_layout",
    "headroom_conventional",
    "incremental_coaccess",
    "J_r33_exact",
    "J_r33_greedy",
    "J_r34_repair",
    "J_r34_observed",
    "J_strong_sequential",
    "headroom_vs_r33_greedy",
    "headroom_vs_r34_repair",
    "headroom_vs_strong_sequential",
    "witness_complete_r33_exact",
    "witness_complete_r33_greedy",
    "witness_complete_r34_repair",
    "witness_complete_r34_observed",
    "witness_complete_strong_sequential",
    "witness_total",
]

# --------------------------------------------------------------------------- #
# Synthetic workload generation
# --------------------------------------------------------------------------- #

_VOCAB = tuple(f"tok{index:03d}" for index in range(420))
_WEIGHTS = tuple(1.0 / (rank + 1) ** 0.95 for rank in range(len(_VOCAB)))


def _words(rng: random.Random, count: int) -> list[str]:
    return rng.choices(_VOCAB, weights=_WEIGHTS, k=count)


def _sentence(rng: random.Random, pool: list[bytes], reuse: float) -> bytes:
    if pool and rng.random() < reuse:
        return rng.choice(pool)
    body = " ".join(_words(rng, rng.randint(6, 13)))
    return body.encode("utf-8") + b"."


def _paragraph(rng: random.Random, pool: list[bytes], reuse: float, short: bool) -> bytes:
    # Paragraph scale matches real scientific/encyclopedic prose (~0.4-0.9 KB);
    # whole-document frames are then several KiB, so frame-boundary decisions are
    # a real physical choice instead of collapsing to one frame per document.
    sentences = 1 if short else rng.randint(4, 7)
    return b" ".join(_sentence(rng, pool, reuse) for _ in range(sentences))


def build_instance(
    seed: int,
    family: str,
    *,
    rho: float | None = None,
    redundancy: float | None = None,
    n_docs: int = 6,
    paragraphs_per_doc: int = 12,
    n_queries: int = 6,
    n_facets: int = 10,
    sweep: str = "main",
) -> cl.Instance:
    """One seeded synthetic workload: documents, paragraphs, facets and queries."""
    preset = PRESETS[family]
    rho = preset["rho"] if rho is None else float(rho)
    redundancy = preset["redundancy"] if redundancy is None else float(redundancy)
    rng = random.Random((seed << 8) ^ (FAMILIES.index(family) << 4) ^ int(sweep != "main"))

    sentence_pool: list[bytes] = []
    texts: list[bytes] = []
    slots: list[tuple[int, int]] = []  # (document index, paragraph index)
    for document in range(n_docs):
        for paragraph in range(paragraphs_per_doc):
            short = family == "paper_like" and paragraph == 0
            donors = [t for t in texts if t != texts[-1]] if texts else []
            if donors and rng.random() < redundancy:
                # Exact duplicate: content-addressed sharing can help.
                text = rng.choice(donors)
            elif texts and rng.random() < redundancy / 2:
                donor = rng.choice(texts)
                parts = donor.split(b". ")
                if len(parts) > 1:
                    parts[rng.randrange(len(parts))] = _sentence(rng, sentence_pool, 0.0).rstrip(b".")
                    text = b". ".join(parts)
                else:  # pragma: no cover - single-sentence donors
                    text = _paragraph(rng, sentence_pool, 0.0, short)
            else:
                text = _paragraph(rng, sentence_pool, 0.25 if family == "paper_like" else 0.1, short)
            if text not in sentence_pool and len(text) < 400:
                sentence_pool.append(text)
            texts.append(text)
            slots.append((document, paragraph))

    hot_documents = list(range(preset["hot_documents"]))
    facet_slots: dict[int, list[tuple[int, int]]] = {facet: [] for facet in range(n_facets)}
    for facet in range(n_facets):
        carriers = 2 if rng.random() < 0.35 else 1
        for _ in range(carriers):
            document = rng.choice(hot_documents if preset["carrier_style"] != "uniform" else range(n_docs))
            if preset["carrier_style"] in ("adjacent", "section"):
                base = rng.randrange(paragraphs_per_doc)
                paragraph = min(paragraphs_per_doc - 1, base + rng.randrange(2))
            else:
                paragraph = rng.randrange(paragraphs_per_doc)
            facet_slots[facet].append((document, paragraph))

    slot_facets: dict[tuple[int, int], set[int]] = {slot: set() for slot in slots}
    for facet, carriers in facet_slots.items():
        for slot in carriers:
            slot_facets[slot].add(facet)

    documents: list[cl.Document] = []
    candidates: list[cl.Candidate] = []
    for document in range(n_docs):
        chunks: list[bytes] = []
        spans: list[tuple[int, int]] = []
        cursor = 0
        for paragraph in range(paragraphs_per_doc):
            body = texts[document * paragraphs_per_doc + paragraph]
            spans.append((cursor, cursor + len(body)))
            chunks.append(body)
            cursor += len(body) + 1
        text = b"\n".join(chunks) + b"\n"
        document_id = f"doc{document}"
        documents.append(cl.Document(document_id, text))
        for paragraph, (start, end) in enumerate(spans):
            candidates.append(
                cl.Candidate(
                    candidate_id=f"{document_id}p{paragraph}",
                    document_id=document_id,
                    start=start,
                    end=end,
                    facets=frozenset(slot_facets[(document, paragraph)]),
                )
            )

    hot_facets = sorted(
        {
            facet
            for facet, carriers in facet_slots.items()
            if any(document in hot_documents for document, _ in carriers)
        }
    )
    queries: list[cl.Query] = []
    for index in range(n_queries):
        size = rng.choice([3, 4, 5])
        if rng.random() < rho and len(hot_facets) >= size:
            required = frozenset(rng.sample(hot_facets, size))
        else:
            required = frozenset(rng.sample(range(n_facets), size))
        queries.append(cl.Query(f"q{index}", required))

    # The identifier must distinguish swept factor values, not just the sweep
    # kind: five rho cells share one (family, seed, "rho") triple otherwise.
    tag = sweep if sweep == "main" else f"{sweep}{rho if sweep == 'rho' else redundancy:.2f}"
    return cl.Instance(
        instance_id=f"{family}-{seed:05d}-{tag}",
        family=family,
        documents=tuple(documents),
        candidates=tuple(candidates),
        queries=tuple(queries),
        parameters={
            "rho": rho,
            "redundancy": redundancy,
            "sweep": sweep,
            "seed": seed,
            "label_noise": LABEL_NOISE,
        },
    )


def synthetic_workload(sweep: bool = True, seeds_per_family: int = 200) -> list[cl.Instance]:
    instances = [
        build_instance(seed, family)
        for family in FAMILIES
        for seed in range(seeds_per_family)
    ]
    if sweep:
        for family in FAMILIES:
            for rho in (0.0, 0.25, 0.5, 0.75, 1.0):
                for seed in range(SWEEP_SEEDS):
                    instances.append(
                        build_instance(10000 + seed, family, rho=rho, sweep="rho")
                    )
            for redundancy in (0.0, 0.3, 0.6):
                for seed in range(SWEEP_SEEDS):
                    instances.append(
                        build_instance(20000 + seed, family, redundancy=redundancy, sweep="redundancy")
                    )
    return instances


# --------------------------------------------------------------------------- #
# Development pilots on real annotated evidence
# --------------------------------------------------------------------------- #


def _cache_path(name: str) -> Path:
    directory = Path(tempfile.gettempdir()) / "cdg-joint-evidence"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / name


PROVENANCE_PATH = HERE / "corpus-provenance.json"


def load_corpus_provenance() -> dict:
    return json.loads(PROVENANCE_PATH.read_text())


_PROVENANCE = load_corpus_provenance()
QASPER_DEV_MEMBER_SHA256 = _PROVENANCE["qasper"]["dev_member_sha256"]
QASPER_DEV_CONTENT_SHA256 = _PROVENANCE["qasper"]["parsed_content_sha256"]
HOTPOTQA_DEV_CONTENT_SHA256 = _PROVENANCE["hotpotqa"]["parsed_content_sha256"]


def _canonical_digest(payload) -> str:
    """Digest of a cached corpus payload, so a cache hit is verifiable."""
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def payload_is_authentic(payload, content_key: str, pinned_content_sha256: str) -> bool:
    """Accept a cache hit only if its content matches an independently pinned digest.

    The pinned digest lives in version-controlled ``corpus-provenance.json``, not
    in the cache file, so rewriting a payload and recomputing its *self-recorded*
    digest does not authenticate it.
    """
    if not isinstance(payload, dict):
        return False
    content = payload.get(content_key)
    if content is None:
        return False
    return _canonical_digest(content) == pinned_content_sha256


def _hash_sample(rows, salt: str, size: int, key) -> list:
    order = sorted(rows, key=lambda row: hashlib.sha256(f"{salt}|{key(row)}".encode()).hexdigest())
    return order[:size]


def qasper_instances(sample: int = 60) -> tuple[list[cl.Instance], dict]:
    """QASPER 0.3 dev: one workload per article, gold-evidence facets per question."""
    from qasper_source_probe import EXPECTED_SHA, article_paragraphs, answer_evidences, fetch, normalize, questions

    cache = _cache_path("qasper-dev.json")
    audit: dict = {
        "articles_seen": 0,
        "articles_used": 0,
        "questions_seen": 0,
        "questions_used": 0,
        "questions_with_unmatched_evidence": 0,
        "answers_seen": 0,
        "unmatched_evidence_strings": 0,
        "witness_definition": (
            "union of matched annotated evidence across the retained answers of each "
            "question; this is not equivalent to one sufficient human-annotated witness"
        ),
        "cache_authentication": (
            "a cached payload is used only if the pinned tar digest, the pinned dev-member "
            "digest and the independently pinned parsed-content digest "
            "(corpus-provenance.json) all match; the payload's self-recorded digest is not "
            "trusted, and the tar itself is not re-downloaded on a verified cache hit"
        ),
        "cache_rebuilt": False,
    }
    payload = None
    if cache.exists():
        try:
            cached = json.loads(cache.read_text())
        except json.JSONDecodeError:
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("sha256") == EXPECTED_SHA
            and cached.get("member") == QASPER_DEV_MEMBER_SHA256
            and payload_is_authentic(cached, "dev", QASPER_DEV_CONTENT_SHA256)
        ):
            payload = cached
    if payload is None:
        audit["cache_rebuilt"] = True
        members = fetch()
        member_sha = members["dev"]["sha256"]
        if member_sha is None:  # pragma: no cover - defensive
            raise AssertionError("QASPER dev member digest missing")
        if member_sha != QASPER_DEV_MEMBER_SHA256:
            raise AssertionError(
                f"QASPER dev member {member_sha} does not match the pinned {QASPER_DEV_MEMBER_SHA256}"
            )
        payload = {
            "sha256": EXPECTED_SHA,
            "member": member_sha,
            "content_sha256": _canonical_digest(members["dev"]["data"]),
            "dev": members["dev"]["data"],
        }
        cache.write_text(json.dumps(payload))
    articles = payload["dev"]

    salt = "CDG-R156-JOINT-EVIDENCE-QASPER-v1"
    ordered = _hash_sample(sorted(articles), salt, len(articles), key=lambda pid: pid)
    instances: list[cl.Instance] = []
    for pid in ordered:
        if len(instances) >= sample:
            break
        audit["articles_seen"] += 1
        article = articles[pid]
        paragraphs = article_paragraphs(article)
        if not paragraphs:
            continue
        index_of = {}
        for position, paragraph in enumerate(paragraphs):
            index_of.setdefault(normalize(paragraph["text"]), position)
        gold_per_question: list[tuple[str, set[int]]] = []
        for item in questions(article):
            audit["questions_seen"] += 1
            matched: set[int] = set()
            unmatched_here = 0
            for answer in item["answers"]:
                audit["answers_seen"] += 1
                for texts in answer_evidences(answer):
                    for text in texts:
                        key = normalize(text)
                        if not key or key.startswith("FLOAT SELECTED"):
                            continue
                        position = index_of.get(key)
                        if position is None:
                            audit["unmatched_evidence_strings"] += 1
                            unmatched_here += 1
                        else:
                            matched.add(position)
            if unmatched_here:
                audit["questions_with_unmatched_evidence"] += 1
            if matched:
                gold_per_question.append((item["question_id"], matched))
        if not gold_per_question:
            continue
        gold_positions = sorted({position for _, matched in gold_per_question for position in matched})
        facet_of = {position: index for index, position in enumerate(gold_positions)}

        chunks = [paragraph["text"].encode("utf-8") for paragraph in paragraphs]
        text = b"\n".join(chunks) + b"\n"
        documents = (cl.Document("paper", text),)
        candidates: list[cl.Candidate] = []
        cursor = 0
        for position, chunk in enumerate(chunks):
            facets = frozenset({facet_of[position]}) if position in facet_of else frozenset()
            candidates.append(
                cl.Candidate(
                    candidate_id=f"p{position}",
                    document_id="paper",
                    start=cursor,
                    end=cursor + len(chunk),
                    facets=facets,
                )
            )
            cursor += len(chunk) + 1
        queries = tuple(
            cl.Query(f"q{index}", frozenset(facet_of[p] for p in matched))
            for index, (_qid, matched) in enumerate(gold_per_question)
        )
        instances.append(
            cl.Instance(
                instance_id=f"qasper-{pid[:12]}",
                family="qasper",
                documents=documents,
                candidates=tuple(candidates),
                queries=queries,
                parameters={
                    "rho": None,
                    "redundancy": None,
                    "sweep": "pilot",
                    "dataset": "qasper",
                    "article": pid,
                    "paragraphs": len(paragraphs),
                    "gold_paragraphs": len(gold_positions),
                },
            )
        )
        audit["articles_used"] += 1
        audit["questions_used"] += len(gold_per_question)
    audit["source_sha256"] = payload["sha256"]
    audit["dev_member_sha256"] = payload["member"]
    audit["content_sha256"] = payload.get("content_sha256")
    return instances, audit


def hotpotqa_instances(sample: int = 60) -> tuple[list[cl.Instance], dict]:
    """HotpotQA distractor dev: one workload per question, supporting-sentence facets."""
    from heldout_dev import EXPECTED_SIZE, SHA256

    cache = _cache_path("hotpotqa-dev.json")
    rows = None
    cache_rebuilt = False
    if cache.exists():
        try:
            cached = json.loads(cache.read_text())
        except json.JSONDecodeError:
            cached = None
        if (
            isinstance(cached, dict)
            and cached.get("source_sha256") == SHA256
            and payload_is_authentic(cached, "rows", HOTPOTQA_DEV_CONTENT_SHA256)
        ):
            rows = cached["rows"]
    if rows is None:
        cache_rebuilt = True
        from urllib.request import Request, urlopen

        from heldout_dev import URL

        with urlopen(Request(URL, headers={"User-Agent": "CDG-research-replication/1.0"}), timeout=300) as stream:
            blob = stream.read()
        if len(blob) != EXPECTED_SIZE or hashlib.sha256(blob).hexdigest() != SHA256:
            raise ValueError("HotpotQA dev SHA-256 lock failed; refusing to evaluate")
        rows = json.loads(blob)
        cache.write_text(
            json.dumps(
                {
                    "source_sha256": SHA256,
                    "content_sha256": _canonical_digest(rows),
                    "rows": rows,
                }
            )
        )

    salt = "CDG-R156-JOINT-EVIDENCE-HOTPOT-v1"
    ordered = _hash_sample(sorted(rows, key=lambda r: str(r["_id"])), salt, len(rows), key=lambda r: str(r["_id"]))
    instances: list[cl.Instance] = []
    audit = {
        "rows_seen": 0,
        "rows_used": 0,
        "excluded_missing_support": 0,
        "cache_rebuilt": cache_rebuilt,
        "cache_authentication": (
            "a cached payload is used only if the pinned source SHA-256 and the independently "
            "pinned parsed-content digest (corpus-provenance.json) both match; the payload's "
            "self-recorded digest is not trusted"
        ),
    }
    for row in ordered:
        if len(instances) >= sample:
            break
        audit["rows_seen"] += 1
        context = {title: sentences for title, sentences in row["context"]}
        fault = False
        for title, sentence_id in row["supporting_facts"]:
            if title not in context or not isinstance(sentence_id, int) or sentence_id >= len(context[title]):
                fault = True
                break
        if fault:
            audit["excluded_missing_support"] += 1
            continue

        titles = [title for title, _ in row["context"]]
        facet_of = {key: index for index, key in enumerate(map(tuple, row["supporting_facts"]))}
        documents: list[cl.Document] = []
        candidates: list[cl.Candidate] = []
        for position, title in enumerate(titles):
            # Candidate granularity follows the annotation unit: HotpotQA labels
            # supporting *sentences*, so a sentence is the atomic evidence set
            # element.  One candidate per whole paragraph would make every layout
            # physically identical and leave the comparison uninformative.
            sentences = [sentence.encode("utf-8") for sentence in context[title]]
            body = b"\n".join(sentences) + b"\n"
            document_id = f"d{position}"
            documents.append(cl.Document(document_id, body))
            cursor = 0
            for sentence_id, sentence in enumerate(sentences):
                key = (title, sentence_id)
                candidates.append(
                    cl.Candidate(
                        candidate_id=f"d{position}s{sentence_id}",
                        document_id=document_id,
                        start=cursor,
                        end=cursor + len(sentence),
                        facets=frozenset({facet_of[key]}) if key in facet_of else frozenset(),
                    )
                )
                cursor += len(sentence) + 1
        required = frozenset(facet_of[tuple(pair)] for pair in row["supporting_facts"])
        instances.append(
            cl.Instance(
                instance_id=f"hotpot-{str(row['_id'])[:12]}",
                family="hotpotqa",
                documents=tuple(documents),
                candidates=tuple(candidates),
                queries=(cl.Query("q0", required),),
                parameters={
                    "rho": None,
                    "redundancy": None,
                    "sweep": "pilot",
                    "dataset": "hotpotqa",
                    "documents": len(titles),
                },
            )
        )
        audit["rows_used"] += 1
    audit["source_sha256"] = SHA256
    return instances, audit


# --------------------------------------------------------------------------- #
# CSV, summary, plot
# --------------------------------------------------------------------------- #


def write_rows(rows: list[dict], path: Path, append: bool = False) -> None:
    mode = "a" if append and path.exists() else "w"
    with path.open(mode, newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, extrasaction="raise")
        if mode == "w":
            writer.writeheader()
        for row in rows:
            writer.writerow({field: row[field] for field in CSV_FIELDS})


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="") as handle:
        return list(csv.DictReader(handle))


def _float(row: dict, field: str) -> float:
    return float(row[field])


def summarize(rows: list[dict], sweep_filter: str = "main") -> dict:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        if row["sweep"] != sweep_filter:
            continue
        grouped.setdefault(row["family"], []).append(row)
    out: dict[str, dict] = {}
    for family, items in sorted(grouped.items()):
        primary = [r for r in items if abs(_float(r, "budget_factor") - PRIMARY_BUDGET) < 1e-9]
        if not primary:
            primary = items
        headroom = [_float(r, "headroom") for r in primary]
        out[family] = {
            "n_instances": len(primary),
            "mean_headroom": round(statistics.mean(headroom), 6),
            "median_headroom": round(statistics.median(headroom), 6),
            "max_headroom": round(max(headroom), 6),
            "share_positive_headroom": round(sum(h > 1e-9 for h in headroom) / len(headroom), 4),
            "mean_headroom_conventional_layouts": round(
                statistics.mean(_float(r, "headroom_conventional") for r in primary), 6
            ),
            "mean_headroom_vs_r33_greedy": round(
                statistics.mean(_float(r, "headroom_vs_r33_greedy") for r in primary), 6
            ),
            "mean_headroom_vs_r34_repair": round(
                statistics.mean(_float(r, "headroom_vs_r34_repair") for r in primary), 6
            ),
            "mean_headroom_vs_strong_sequential": round(
                statistics.mean(_float(r, "headroom_vs_strong_sequential") for r in primary), 6
            ),
            "mean_witness_complete_r34_repair": round(
                statistics.mean(_float(r, "witness_complete_r34_repair") for r in primary)
                / statistics.mean(_float(r, "witness_total") for r in primary),
                4,
            ),
            "mean_storage_ratio_joint_over_independent": round(
                statistics.mean(_float(r, "storage_joint") / _float(r, "storage_independent") for r in primary),
                4,
            ),
            "joint_layout_counts": _counts(primary, "joint_layout"),
        }
    curve: dict[str, dict] = {}
    for factor in DEFAULT_BUDGETS:
        subset = [
            r
            for r in rows
            if r["sweep"] == sweep_filter and abs(_float(r, "budget_factor") - factor) < 1e-9
        ]
        if subset:
            curve[str(factor)] = {
                "n": len(subset),
                "mean_headroom": round(statistics.mean(_float(r, "headroom") for r in subset), 6),
                "median_headroom": round(statistics.median(_float(r, "headroom") for r in subset), 6),
            }
    return {"families": out, "budget_curve": curve, "rows": len(rows)}


def _counts(rows: list[dict], field: str) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row[field]] = counts.get(row[field], 0) + 1
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))


_COLORS = {
    "uniform": "#1f77b4",
    "clustered": "#d62728",
    "redundant": "#2ca02c",
    "mixed": "#9467bd",
    "paper_like": "#ff7f0e",
    "qasper": "#17becf",
    "hotpotqa": "#8c564b",
}


def write_svg(rows: list[dict], path: Path) -> dict:
    """Three panels: headroom against co-access correlation, redundancy, budget."""
    def series(panel: str) -> dict[str, list[tuple[float, float]]]:
        data: dict[str, dict[float, list[float]]] = {}
        for row in rows:
            if panel == "budget":
                if row["sweep"] != "main":
                    continue
                x = _float(row, "budget_factor")
            elif panel == "rho":
                if row["sweep"] != "rho" or row["rho"] in ("", "None"):
                    continue
                x = _float(row, "rho")
            else:
                if row["sweep"] != "redundancy" or row["redundancy"] in ("", "None"):
                    continue
                x = _float(row, "redundancy")
            data.setdefault(row["family"], {}).setdefault(x, []).append(_float(row, "headroom"))
        return {
            family: sorted((x, 100.0 * statistics.mean(values)) for x, values in points.items())
            for family, points in sorted(data.items())
        }

    panels = [
        ("rho", "evidence co-access correlation", "rho"),
        ("redundancy", "source redundancy", "redundancy"),
        ("budget", "storage budget (x storage-min)", "budget factor"),
    ]
    rendered = {name: series(name) for name, _, _ in panels}
    peak = max(
        [value for panel in rendered.values() for points in panel.values() for _, value in points] + [1.0]
    )
    y_max = max(3.0, math.ceil(peak / 5.0) * 5.0 + 3.0)
    width, height = 1180, 420
    panel_w, panel_h = 330, 280
    left0, top0 = 60, 70
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        '<text x="20" y="32" font-family="Helvetica,Arial" font-size="17" font-weight="bold">'
        "Round 156 / Phase 0.1: joint-optimization headroom H</text>",
        '<text x="20" y="52" font-family="Helvetica,Arial" font-size="11" fill="#555">'
        "H = (J_independent - J_joint) / J_independent, exact acquisition both sides, gold-informed oracle. "
        "Dashed line = 10% falsification gate.</text>",
    ]
    for index, (panel, title, xlabel) in enumerate(panels):
        x0 = left0 + index * (panel_w + 20)
        y0 = top0
        parts.append(
            f'<rect x="{x0}" y="{y0}" width="{panel_w}" height="{panel_h}" fill="#fbfbfb" stroke="#dddddd"/>'
        )
        parts.append(
            f'<text x="{x0}" y="{y0 - 10}" font-family="Helvetica,Arial" font-size="12" font-weight="bold">{title}</text>'
        )
        for tick in range(0, int(y_max) + 1, 5):
            y = y0 + panel_h - panel_h * tick / y_max
            parts.append(
                f'<line x1="{x0}" y1="{y:.1f}" x2="{x0 + panel_w}" y2="{y:.1f}" stroke="#eeeeee"/>'
            )
            parts.append(
                f'<text x="{x0 - 6}" y="{y + 3:.1f}" font-family="Helvetica,Arial" font-size="9" '
                f'text-anchor="end" fill="#666">{tick}%</text>'
            )
        gate_y = y0 + panel_h - panel_h * 10.0 / y_max
        parts.append(
            f'<line x1="{x0}" y1="{gate_y:.1f}" x2="{x0 + panel_w}" y2="{gate_y:.1f}" '
            'stroke="#999" stroke-dasharray="4 3"/>'
        )
        points = rendered[panel]
        xs = sorted({x for series_points in points.values() for x, _ in series_points})
        if not xs:
            parts.append(
                f'<text x="{x0 + 12}" y="{y0 + 24}" font-family="Helvetica,Arial" font-size="10" fill="#999">'
                "no data</text>"
            )
            continue
        x_min, x_max = min(xs), max(xs)
        for x_value in xs:
            x = x0 + 28 + (panel_w - 44) * ((x_value - x_min) / (x_max - x_min) if x_max > x_min else 0.5)
            parts.append(
                f'<text x="{x:.1f}" y="{y0 + panel_h + 14}" font-family="Helvetica,Arial" font-size="9" '
                f'text-anchor="middle" fill="#666">{x_value:g}</text>'
            )
        parts.append(
            f'<text x="{x0 + panel_w / 2:.1f}" y="{y0 + panel_h + 30}" font-family="Helvetica,Arial" '
            f'font-size="10" text-anchor="middle" fill="#444">{xlabel}</text>'
        )
        parts.append(
            f'<text x="14" y="{y0 + panel_h / 2:.1f}" font-family="Helvetica,Arial" font-size="10" '
            f'text-anchor="middle" fill="#444" transform="rotate(-90 14 {y0 + panel_h / 2:.1f})">headroom</text>'
        )
        for family, series_points in points.items():
            colour = _COLORS.get(family, "#333333")
            coords = []
            for x_value, value in series_points:
                x = x0 + 28 + (panel_w - 44) * ((x_value - x_min) / (x_max - x_min) if x_max > x_min else 0.5)
                y = y0 + panel_h - panel_h * max(0.0, value) / y_max
                coords.append(f"{x:.1f},{y:.1f}")
            parts.append(
                f'<polyline points="{" ".join(coords)}" fill="none" stroke="{colour}" stroke-width="1.8"/>'
            )
            for point in coords:
                x, y = point.split(",")
                parts.append(f'<circle cx="{x}" cy="{y}" r="2.4" fill="{colour}"/>')

    legend_y = height - 24
    for index, family in enumerate(FAMILIES + ("qasper", "hotpotqa")):
        x = 24 + index * 128
        colour = _COLORS.get(family, "#333333")
        parts.append(f'<line x1="{x}" y1="{legend_y}" x2="{x + 18}" y2="{legend_y}" stroke="{colour}" stroke-width="2"/>')
        parts.append(
            f'<text x="{x + 24}" y="{legend_y + 4}" font-family="Helvetica,Arial" font-size="10" fill="#333">{family}</text>'
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n")
    return {"path": path.name, "panels": [name for name, _, _ in panels], "y_max": y_max}


# --------------------------------------------------------------------------- #
# Validation arms
# --------------------------------------------------------------------------- #


def validate_exhaustive_vs_ilp(seeds: int = 20) -> dict:
    protocol = oracle.load_protocol()
    weights = oracle.Weights.from_protocol(protocol)
    problems = 0
    disagreements = 0
    max_difference = 0.0
    examples: list[dict] = []
    for family in FAMILIES:
        for seed in range(seeds):
            instance = build_instance(seed, family, n_docs=3, paragraphs_per_doc=3, n_queries=4, n_facets=6)
            for layout in cl.enumerate_layouts(instance).values():
                for query in instance.queries:
                    problem, _ids = oracle.selection_problem(
                        instance, layout, query.required, weights
                    )
                    if not oracle._problem_is_feasible(problem):
                        continue
                    exhaustive = oracle.solve_exhaustive(problem)
                    integer = oracle.solve_ilp(problem)
                    problems += 1
                    if exhaustive is None or integer is None:
                        disagreements += 1
                        continue
                    left = float(selection_lab.cost(problem, exhaustive))
                    right = float(selection_lab.cost(problem, integer))
                    difference = abs(left - right)
                    max_difference = max(max_difference, difference)
                    if difference > 1e-6:
                        disagreements += 1
                        if len(examples) < 5:
                            examples.append(
                                {
                                    "family": family,
                                    "seed": seed,
                                    "layout": layout.name,
                                    "query": query.query_id,
                                    "exhaustive_cost": round(left, 6),
                                    "ilp_cost": round(right, 6),
                                }
                            )
    return {
        "problems": problems,
        "disagreements": disagreements,
        "max_absolute_cost_difference": max_difference,
        "examples": examples,
    }


def validate_scale(seeds: int = 4) -> dict:
    """ILP arm beyond the exhaustive range: full (unrestricted) candidate pools."""
    protocol = oracle.load_protocol()
    weights = oracle.Weights.from_protocol(protocol)
    checked = 0
    beyond = 0
    largest = 0
    for family in FAMILIES:
        for seed in range(seeds):
            instance = build_instance(
                500 + seed, family, n_docs=8, paragraphs_per_doc=5, n_queries=4, n_facets=12
            )
            for layout in cl.enumerate_layouts(instance).values():
                for query in instance.queries:
                    # No relevance restriction here: the point is to solve problems
                    # the exhaustive path is not allowed to touch.
                    problem, _ids = oracle.selection_problem(
                        instance, layout, query.required, weights, restrict_to_relevant=False
                    )
                    if not oracle._problem_is_feasible(problem):
                        continue
                    largest = max(largest, len(problem.candidates))
                    if len(problem.candidates) <= oracle.EXHAUSTIVE_LIMIT:
                        continue
                    selected = oracle.solve_ilp(problem)
                    if selected is None:
                        raise AssertionError("ILP returned nothing for a feasible problem")
                    if not problem.required <= selection_lab.covered(problem, selected):
                        raise AssertionError("ILP solution left a required facet uncovered")
                    checked += 1
                    beyond += 1
    return {
        "ilp_only_problems": checked,
        "problems_beyond_exhaustive_limit": beyond,
        "largest_candidate_pool": largest,
        "exhaustive_limit": oracle.EXHAUSTIVE_LIMIT,
    }


def budget_admission(seeds: int = 3) -> dict:
    """Does each budget factor really admit every enumerated layout?

    The protocol calls factor 2.0 the unconstrained operating point.  That is a
    claim about the enumerated set, so it is measured rather than asserted: if
    any layout exceeds ``factor * conventional storage_min`` the factor is a cap.
    """
    out: dict[str, dict] = {}
    for factor in DEFAULT_BUDGETS:
        instances = 0
        admitting = 0
        excluded = 0
        for family in FAMILIES:
            for seed in range(seeds):
                instance = build_instance(seed, family)
                layouts = cl.enumerate_layouts(instance)
                conventional = [
                    layout for layout in layouts.values()
                    if layout.family != "evidence_coaccess_group"
                ]
                cap = factor * min(layout.storage_bytes for layout in conventional)
                missing = [
                    name for name, layout in layouts.items() if layout.storage_bytes > cap + 1e-9
                ]
                instances += 1
                excluded += len(missing)
                admitting += int(not missing)
        out[str(factor)] = {
            "instances": instances,
            "instances_admitting_every_layout": admitting,
            "layouts_excluded_total": excluded,
            "admits_every_enumerated_layout": admitting == instances,
        }
    return out


def validate_layouts(seeds: int = 3) -> dict:
    """Reconstruction plus real FrameSourceStore byte and read accounting."""
    report: dict = {"reconstruction": 0, "store_modes": []}
    with tempfile.TemporaryDirectory(prefix="cdg-r156-layouts-") as temporary:
        for seed in range(seeds):
            for family in FAMILIES:
                instance = build_instance(seed, family, n_docs=3, paragraphs_per_doc=3, n_queries=3, n_facets=6)
                layouts = cl.enumerate_layouts(instance)
                for layout in layouts.values():
                    cl.verify_reconstruction(layout, instance)
                    report["reconstruction"] += 1
                for name in ("independent_zstd", "fixed_4096", "cdc_1024"):
                    layout = layouts[name]
                    root = Path(temporary) / f"{instance.instance_id}-{name}"
                    outcome = cl.verify_with_store(layout, instance, root)
                    report["store_modes"].append(
                        {"layout": name, "instance": instance.instance_id, **outcome}
                    )
    mismatches = [
        row for row in report["store_modes"] if row["store_bytes"] != row["modelled_bytes"]
    ]
    report["store_byte_mismatches"] = len(mismatches)
    report["store_checks"] = len(report["store_modes"])
    return report


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #


def weight_sensitivity(seeds: int = 12) -> dict:
    """Declared one-factor-at-a-time sweep of the objective's exchange rates."""
    protocol = oracle.load_protocol()
    base = oracle.Weights.from_protocol(protocol)
    variants = []
    for read in (0.5, 1.0, 2.0):
        for update in (0.0, 3.0, 10.0):
            variants.append((read, update))
    out: dict = {}
    instances = [
        (family, build_instance(seed, family))
        for family in FAMILIES
        for seed in range(seeds)
    ]
    for read, update in variants:
        weights = oracle.Weights(base.storage, update, base.token, read)
        per_family: dict[str, list[float]] = {family: [] for family in FAMILIES}
        for family, instance in instances:
            rows = oracle.evaluate_instance(
                instance, protocol, weights, budget_factors=(PRIMARY_BUDGET,)
            )
            per_family[family].append(rows[0]["headroom"])
        out[f"read={read:g},update={update:g}"] = {
            family: round(statistics.mean(values), 6)
            for family, values in per_family.items()
        }
        out[f"read={read:g},update={update:g}"]["overall"] = round(
            statistics.mean(value for values in per_family.values() for value in values), 6
        )
    return {"variants": out, "seeds_per_family": seeds}


def _merge_results(path: Path, payload: dict) -> dict:
    existing = {}
    if path.exists():
        try:
            existing = json.loads(path.read_text())
        except json.JSONDecodeError:  # pragma: no cover - corrupt scratch file
            existing = {}
    existing.update(payload)
    path.write_text(json.dumps(existing, indent=2, sort_keys=True) + "\n")
    return existing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=HERE)
    parser.add_argument("--families", default=",".join(FAMILIES))
    parser.add_argument("--seeds-per-family", type=int, default=200)
    parser.add_argument(
        "--instances", type=int, default=0, help="total synthetic instances, split evenly across families"
    )
    parser.add_argument("--budgets", default=",".join(str(b) for b in DEFAULT_BUDGETS))
    parser.add_argument("--append", action="store_true")
    parser.add_argument("--skip-sweep", action="store_true")
    parser.add_argument("--plot-only", action="store_true")
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--pilot-sample", type=int, default=60)
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--quick", action="store_true", help="tiny smoke run for tests")
    args = parser.parse_args()

    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    protocol = oracle.load_protocol()
    protocol_sha = hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest()
    weights = oracle.Weights.from_protocol(protocol)
    budgets = tuple(float(item) for item in args.budgets.split(",") if item)

    payload: dict = {
        "round": 156,
        "phase": "0.1",
        "protocol_sha256": protocol_sha,
        "weights": vars(weights),
        "label_noise": LABEL_NOISE,
        "primary_budget_factor": PRIMARY_BUDGET,
    }

    if args.sensitivity:
        payload["weight_sensitivity"] = weight_sensitivity(2 if args.quick else 12)
        _merge_results(out / "results.json", payload)
        print(json.dumps(payload["weight_sensitivity"], indent=2))
        return

    if args.validate or args.quick:
        payload["validation"] = {
            "exhaustive_vs_ilp": validate_exhaustive_vs_ilp(2 if args.quick else 20),
            "scale": validate_scale(1 if args.quick else 4),
            "layouts": validate_layouts(1 if args.quick else 3),
            "budget_admission": budget_admission(1 if args.quick else 3),
        }

    if args.plot_only:
        csv_path = out / "oracle_headroom.csv"
        rows = read_rows(csv_path)
        payload["summary"] = summarize(rows)
        payload["plot"] = write_svg(rows, out / "headroom_vs_factors.svg")
        _merge_results(out / "results.json", payload)
        print(json.dumps({"rows": len(rows), "plot": payload["plot"]["path"]}, indent=2))
        return

    families = tuple(item for item in args.families.split(",") if item)
    instances: list[cl.Instance] = []
    if args.pilot:
        started = time.perf_counter()
        qasper, qasper_audit = qasper_instances(args.pilot_sample)
        hotpot, hotpot_audit = hotpotqa_instances(args.pilot_sample)
        payload["pilot"] = {"audit": {"qasper": qasper_audit, "hotpotqa": hotpot_audit}}
        for name, items in (("qasper", qasper), ("hotpotqa", hotpot)):
            rows: list[dict] = []
            for instance in items:
                rows.extend(
                    oracle.evaluate_instance(
                        instance, protocol, weights, budget_factors=budgets, label_noise=LABEL_NOISE
                    )
                )
            write_rows(rows, out / f"pilot_{name}.csv")
            payload.setdefault("pilot", {})[name] = summarize(rows, sweep_filter="pilot")
            payload["pilot"][name]["elapsed_wall_s"] = round(time.perf_counter() - started, 3)
        _merge_results(out / "results.json", payload)
        print(json.dumps(payload["pilot"], indent=2)[:4000])
        return

    if args.instances:
        seeds = args.instances // max(1, len(families))
        if seeds * len(families) != args.instances:
            raise SystemExit("--instances must divide evenly across the selected families")
    else:
        seeds = 2 if args.quick else args.seeds_per_family
    for family in families:
        if family not in PRESETS:
            raise ValueError(f"unknown family: {family}")
        for seed in range(seeds):
            instances.append(build_instance(seed, family))
    if not args.skip_sweep and not args.quick:
        instances.extend(synthetic_workload(sweep=True, seeds_per_family=0))

    started = time.perf_counter()
    rows: list[dict] = []
    for instance in instances:
        rows.extend(
            oracle.evaluate_instance(
                instance, protocol, weights, budget_factors=budgets, label_noise=LABEL_NOISE
            )
        )
    elapsed = time.perf_counter() - started
    csv_path = out / "oracle_headroom.csv"
    write_rows(rows, csv_path, append=args.append)
    payload["run"] = {
        "instances": len(instances),
        "rows": len(rows),
        "elapsed_wall_s": round(elapsed, 3),
        "seconds_per_instance": round(elapsed / max(1, len(instances)), 4),
        "families": list(families),
        "seeds_per_family": seeds,
        "budgets": list(budgets),
        "sweep": not args.skip_sweep,
    }
    if not args.append:
        stored = read_rows(csv_path)
        payload["summary"] = summarize(stored)
        payload["plot"] = write_svg(stored, out / "headroom_vs_factors.svg")
    _merge_results(out / "results.json", payload)
    if "summary" in payload:
        print(json.dumps({"summary": payload["summary"], "run": payload["run"]}, indent=2))


if __name__ == "__main__":
    main()
