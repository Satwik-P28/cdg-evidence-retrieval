"""Pinned public corpora with bounded acquisition and exact evidence spans.

Only pinned, licensed public sources are used.  Every artifact records the
retrieval URL, the upstream revision or object digest and the SHA-256 of the
bytes actually read.  Raw data never enters the repository: the cache defaults
to ``/tmp/hecg-cache`` (override with ``HECG_DATA_DIR``).

Three independent source families are implemented:

``hotpotqa``
    HotpotQA distractor development mirror at revision
    ``7e54db4656209750ff487f6fdf8e39a66dba136b`` (61,065,698 bytes, SHA-256
    ``e3da074d...``).  Licence: CC BY-SA 4.0.
``musique``
    MuSiQue answerable development split at revision
    ``c8f4f8c9465fb69d31a8eae894c3fd509c4ca321`` (30,439,728 bytes, SHA-256
    ``15fa6379...``).  Licence: CC BY 4.0.
``scifact``
    BEIR SciFact archive (2,816,079 bytes, SHA-256 ``536e1444...``), the
    canonical BEIR distribution.  Licence: CC BY 4.0.

``git-history`` is a fourth, temporal family read from the local repository at a
pinned commit; it is used for update amplification and delta measurements, not
for answer quality.

Sentence spans are exact byte intervals in the stored source.  HotpotQA has
gold sentence indices, so its spans are true supporting-sentence spans.
MuSiQue and SciFact annotate paragraphs/abstracts only; their gold spans are
labelled ``paragraph`` and ``abstract`` respectively and are never reported as
sentence-level recall.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

HOTPOT_URL = (
    "https://huggingface.co/datasets/namlh2004/hotpotqa/resolve/"
    "7e54db4656209750ff487f6fdf8e39a66dba136b/hotpot_dev_distractor_v1.json"
)
HOTPOT_SHA256 = "e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8"
HOTPOT_SIZE = 61065698
HOTPOT_REVISION = "7e54db4656209750ff487f6fdf8e39a66dba136b"

MUSIQUE_URL = (
    "https://huggingface.co/datasets/dgslibisey/MuSiQue/resolve/"
    "c8f4f8c9465fb69d31a8eae894c3fd509c4ca321/musique_ans_v1.0_dev.jsonl"
)
MUSIQUE_SHA256 = "15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b"
MUSIQUE_SIZE = 30439728
MUSIQUE_REVISION = "c8f4f8c9465fb69d31a8eae894c3fd509c4ca321"

SCIFACT_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"
SCIFACT_SHA256 = "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165"
SCIFACT_SIZE = 2816079
SCIFACT_REVISION = "beir-scifact-2021-04-20"

SPLITS = ("fit", "dev", "confirmation")


def cache_root() -> Path:
    root = Path(os.environ.get("HECG_DATA_DIR", "/tmp/hecg-cache"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url: str, path: Path, *, sha256: str | None = None, size: int | None = None) -> Path:
    if path.exists():
        if sha256 is not None and sha256_file(path) != sha256:
            raise ValueError(f"cached file {path} failed digest verification")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".part")
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(url, timeout=120) as response, open(temporary, "wb") as handle:
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            total += len(block)
            if size is not None and total > size:
                raise ValueError("download exceeded the declared size")
            digest.update(block)
            handle.write(block)
    if sha256 is not None and digest.hexdigest() != sha256:
        temporary.unlink(missing_ok=True)
        raise ValueError(f"download digest mismatch: {digest.hexdigest()}")
    if size is not None and total != size:
        temporary.unlink(missing_ok=True)
        raise ValueError(f"download size mismatch: {total} != {size}")
    temporary.rename(path)
    return path


@dataclass(frozen=True)
class EvidenceDocument:
    evidence_id: str
    key: str
    title: str
    source: bytes
    family: str
    version: str = ""
    spans: tuple[tuple[int, int], ...] = ()

    def as_tuple(self) -> tuple[str, bytes, str, str]:
        return (self.key, self.source, self.family, self.version)


@dataclass(frozen=True)
class GoldSpan:
    evidence_id: str
    start: int
    end: int
    granularity: str


@dataclass
class QueryCase:
    qid: str
    question: str
    gold_docs: tuple[str, ...]
    gold_spans: tuple[GoldSpan, ...]
    family: str
    split: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "qid": self.qid,
            "question": self.question,
            "gold_docs": list(self.gold_docs),
            "gold_spans": [span.__dict__ for span in self.gold_spans],
            "family": self.family,
            "split": self.split,
        }


@dataclass
class Corpus:
    name: str
    family: str
    url: str
    revision: str
    sha256: str
    license: str
    documents: list[EvidenceDocument]
    queries: list[QueryCase]
    notes: dict[str, Any] = field(default_factory=dict)

    def bundles(self) -> list[tuple[str, bytes, str, str]]:
        return [document.as_tuple() for document in self.documents]

    def document_map(self) -> dict[str, EvidenceDocument]:
        return {document.evidence_id: document for document in self.documents}

    def split_queries(self) -> dict[str, list[QueryCase]]:
        out: dict[str, list[QueryCase]] = {split: [] for split in SPLITS}
        for query in self.queries:
            out[query.split].append(query)
        return out

    def summary(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "family": self.family,
            "url": self.url,
            "revision": self.revision,
            "sha256": self.sha256,
            "license": self.license,
            "documents": len(self.documents),
            "queries": len(self.queries),
            "query_splits": {
                split: sum(1 for query in self.queries if query.split == split)
                for split in SPLITS
            },
            "sentence_level_gold": sum(
                1 for query in self.queries if any(span.granularity == "sentence" for span in query.gold_spans)
            ),
            "notes": self.notes,
        }


def _split_for(qid: str) -> str:
    bucket = int(hashlib.sha256(qid.encode("utf-8")).hexdigest()[:8], 16) % 100
    if bucket < 60:
        return "fit"
    if bucket < 80:
        return "dev"
    return "confirmation"


def sentence_spans(source: bytes) -> tuple[tuple[int, int], ...]:
    """Exact byte spans of a simple sentence split; never rewrites source."""
    text = source.decode("utf-8", errors="strict")
    spans: list[tuple[int, int]] = []
    start = 0
    for match in re.finditer(r"(?<=[.!?])\s+", text):
        end = match.start()
        if end > start:
            spans.append((len(text[:start].encode("utf-8")), len(text[:end].encode("utf-8"))))
        start = match.end()
    if start < len(text):
        spans.append((len(text[:start].encode("utf-8")), len(text.encode("utf-8"))))
    return tuple(spans)


def _document_key(title: str, source: bytes) -> str:
    return f"{title}::{hashlib.sha256(source).hexdigest()[:12]}"


def load_hotpotqa(
    *, limit_questions: int = 240, include_splits: Sequence[str] = ("fit", "dev"), cache: Path | None = None
) -> Corpus:
    root = cache or cache_root()
    path = download(
        HOTPOT_URL,
        root / "hotpot" / "hotpot_dev_distractor_v1.json",
        sha256=HOTPOT_SHA256,
        size=HOTPOT_SIZE,
    )
    records = json.loads(path.read_bytes())
    ordered = sorted(records, key=lambda record: hashlib.sha256(str(record["_id"]).encode()).hexdigest())
    docs: dict[str, EvidenceDocument] = {}
    queries: list[QueryCase] = []
    for record in ordered:
        if len(queries) >= limit_questions:
            break
        split = _split_for(str(record["_id"]))
        if split not in include_splits:
            continue
        context: dict[str, EvidenceDocument] = {}
        spans: dict[str, tuple[tuple[int, int], ...]] = {}
        for title, sentences in record["context"]:
            source = "".join(sentences).encode("utf-8")
            evidence_id = hashlib.sha256(source).hexdigest()
            key = _document_key(title, source)
            offsets = []
            cursor = 0
            for sentence in sentences:
                length = len(sentence.encode("utf-8"))
                offsets.append((cursor, cursor + length))
                cursor += length
            document = EvidenceDocument(
                evidence_id=evidence_id,
                key=key,
                title=title,
                source=source,
                family="hotpotqa",
                spans=tuple(offsets),
            )
            context[title] = document
            spans[title] = tuple(offsets)
            docs.setdefault(evidence_id, document)
        gold_docs: list[str] = []
        gold_spans: list[GoldSpan] = []
        valid = True
        for title, sentence_index in record["supporting_facts"]:
            document = context.get(title)
            if document is None or not 0 <= int(sentence_index) < len(spans[title]):
                valid = False
                break
            start, end = spans[title][int(sentence_index)]
            gold_docs.append(document.evidence_id)
            gold_spans.append(GoldSpan(document.evidence_id, start, end, "sentence"))
        if not valid or not gold_docs:
            continue
        queries.append(
            QueryCase(
                qid=str(record["_id"]),
                question=str(record["question"]),
                gold_docs=tuple(dict.fromkeys(gold_docs)),
                gold_spans=tuple(gold_spans),
                family="hotpotqa",
                split=split,
            )
        )
    return Corpus(
        name="HotpotQA distractor development",
        family="hotpotqa",
        url=HOTPOT_URL,
        revision=HOTPOT_REVISION,
        sha256=HOTPOT_SHA256,
        license="CC BY-SA 4.0",
        documents=sorted(docs.values(), key=lambda document: document.evidence_id),
        queries=queries,
        notes={
            "scope": "closed pool of sampled question contexts; not open Wikipedia",
            "gold": "supporting-fact sentences as exact byte spans",
            "selection": "first N questions in fixed SHA-256 question-id order",
        },
    )


def load_musique(
    *, limit_questions: int = 240, include_splits: Sequence[str] = ("fit", "dev"), cache: Path | None = None
) -> Corpus:
    root = cache or cache_root()
    path = download(
        MUSIQUE_URL,
        root / "musique" / "musique_ans_v1.0_dev.jsonl",
        sha256=MUSIQUE_SHA256,
        size=MUSIQUE_SIZE,
    )
    records = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                records.append(json.loads(line))
    ordered = sorted(records, key=lambda record: hashlib.sha256(str(record["id"]).encode()).hexdigest())
    docs: dict[str, EvidenceDocument] = {}
    queries: list[QueryCase] = []
    for record in ordered:
        if len(queries) >= limit_questions:
            break
        split = _split_for(str(record["id"]))
        if split not in include_splits:
            continue
        context: dict[str, EvidenceDocument] = {}
        for paragraph in record.get("paragraphs", []):
            source = str(paragraph["paragraph_text"]).encode("utf-8")
            evidence_id = hashlib.sha256(source).hexdigest()
            key = _document_key(str(paragraph["title"]), source)
            document = EvidenceDocument(
                evidence_id=evidence_id,
                key=key,
                title=str(paragraph["title"]),
                source=source,
                family="musique",
                spans=((0, len(source)),),
            )
            context[key] = document
            docs.setdefault(evidence_id, document)
        supporting = [
            paragraph
            for paragraph in record.get("paragraphs", [])
            if paragraph.get("is_supporting")
        ]
        gold = []
        for paragraph in supporting:
            source = str(paragraph["paragraph_text"]).encode("utf-8")
            evidence_id = hashlib.sha256(source).hexdigest()
            gold.append(evidence_id)
        if not gold:
            continue
        gold_spans = tuple(GoldSpan(doc, 0, len(docs[doc].source), "paragraph") for doc in dict.fromkeys(gold))
        queries.append(
            QueryCase(
                qid=str(record["id"]),
                question=str(record["question"]),
                gold_docs=tuple(dict.fromkeys(gold)),
                gold_spans=gold_spans,
                family="musique",
                split=split,
            )
        )
    return Corpus(
        name="MuSiQue answerable development",
        family="musique",
        url=MUSIQUE_URL,
        revision=MUSIQUE_REVISION,
        sha256=MUSIQUE_SHA256,
        license="CC BY 4.0",
        documents=sorted(docs.values(), key=lambda document: document.evidence_id),
        queries=queries,
        notes={
            "scope": "closed pool of sampled dev question paragraphs",
            "gold": "supporting paragraphs as whole-paragraph spans (not sentence level)",
            "selection": "first N questions in fixed SHA-256 question-id order",
        },
    )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def load_scifact(
    *,
    limit_documents: int | None = None,
    limit_queries: int = 300,
    include_splits: Sequence[str] = ("fit", "dev"),
    cache: Path | None = None,
) -> Corpus:
    root = cache or cache_root()
    archive = download(
        SCIFACT_URL, root / "scifact" / "scifact.zip", sha256=SCIFACT_SHA256, size=SCIFACT_SIZE
    )
    extracted = root / "scifact" / "scifact"
    marker = extracted / "corpus.jsonl"
    if not marker.exists():
        if extracted.exists():
            shutil.rmtree(extracted)
        with zipfile.ZipFile(archive) as handle:
            handle.extractall(root / "scifact")
    corpus_rows = _read_jsonl(extracted / "corpus.jsonl")
    corpora: dict[str, EvidenceDocument] = {}
    for row in corpus_rows[: limit_documents or len(corpus_rows)]:
        text = str(row.get("text", ""))
        title = str(row.get("title", ""))
        source = (title + "\n" + text).encode("utf-8")
        evidence_id = hashlib.sha256(source).hexdigest()
        corpora[evidence_id] = EvidenceDocument(
            evidence_id=evidence_id,
            key=_document_key(title or str(row["_id"]), source),
            title=title,
            source=source,
            family="scifact",
            spans=(tuple(sentence_spans(str(text).encode("utf-8"))) or ((0, len(source)),)),
        )
    queries_rows = _read_jsonl(extracted / "queries.jsonl")
    qrels: dict[str, set[str]] = {}
    with open(extracted / "qrels" / "test.tsv", "r", encoding="utf-8") as handle:
        next(handle, None)
        for line in handle:
            parts = line.strip().split("\t")
            if len(parts) >= 3 and parts[2].strip() not in ("0", ""):
                qrels.setdefault(parts[0], set()).add(parts[1])
    id_to_doc = {
        str(row["_id"]): hashlib.sha256((str(row.get("title", "")) + "\n" + str(row.get("text", ""))).encode("utf-8")).hexdigest()
        for row in corpus_rows
    }
    queries: list[QueryCase] = []
    for row in sorted(queries_rows, key=lambda item: hashlib.sha256(str(item["_id"]).encode()).hexdigest()):
        if len(queries) >= limit_queries:
            break
        split = _split_for(str(row["_id"]))
        if split not in include_splits:
            continue
        gold = sorted(
            {
                id_to_doc[doc_id]
                for doc_id in qrels.get(str(row["_id"]), set())
                if doc_id in id_to_doc and id_to_doc[doc_id] in corpora
            }
        )
        if not gold:
            continue
        queries.append(
            QueryCase(
                qid=str(row["_id"]),
                question=str(row["text"]),
                gold_docs=tuple(gold),
                gold_spans=tuple(GoldSpan(doc, 0, len(corpora[doc].source), "abstract") for doc in gold),
                family="scifact",
                split=split,
            )
        )
    return Corpus(
        name="BEIR SciFact",
        family="scifact",
        url=SCIFACT_URL,
        revision=SCIFACT_REVISION,
        sha256=SCIFACT_SHA256,
        license="CC BY 4.0",
        documents=sorted(corpora.values(), key=lambda document: document.evidence_id),
        queries=queries,
        notes={
            "scope": "title + abstract corpus; test qrels; deterministic question-id order",
            "gold": "qrels-positive documents as whole-abstract spans (no sentence annotation in BEIR)",
            "selection": "first N test queries in fixed SHA-256 query-id order",
        },
    )


def load_git_versions(
    repo: Path,
    paths: Sequence[str],
    *,
    commit: str = "HEAD",
    max_versions: int = 5,
    max_bytes: int = 2_000_000,
) -> Corpus:
    """Versioned documents from one repository at pinned revisions."""
    resolved = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", commit],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    documents: list[EvidenceDocument] = []
    total = 0
    for path in paths:
        history = subprocess.run(
            ["git", "-C", str(repo), "log", "--format=%H", "-n", str(max_versions), resolved, "--", path],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split()
        for version, revision in enumerate(history):
            try:
                source = subprocess.run(
                    ["git", "-C", str(repo), "show", f"{revision}:{path}"],
                    check=True,
                    capture_output=True,
                ).stdout
            except subprocess.CalledProcessError:
                continue
            if total + len(source) > max_bytes:
                break
            total += len(source)
            evidence_id = hashlib.sha256(source).hexdigest()
            documents.append(
                EvidenceDocument(
                    evidence_id=evidence_id,
                    key=path,
                    title=path,
                    source=source,
                    family="git-history",
                    version=f"{revision[:12]}:{version}",
                    spans=sentence_spans(source) if b" " in source else ((0, len(source)),),
                )
            )
    return Corpus(
        name="Repository history",
        family="git-history",
        url="local git repository",
        revision=resolved,
        sha256=resolved,
        license="repository licence",
        documents=documents,
        queries=[],
        notes={
            "scope": f"last {max_versions} versions of {len(paths)} paths at {resolved[:12]}",
            "gold": "none; temporal storage family, not a QA benchmark",
        },
    )


def phrase_queries(
    documents: Sequence[EvidenceDocument], *, per_document: int = 1, seed: int = 20261204
) -> list[QueryCase]:
    """Deterministic phrase queries with exact spans (temporal families only).

    This is an auto-generated retrieval probe, never presented as a natural
    question or an answer-quality benchmark.
    """
    import random

    rng = random.Random(seed)
    queries: list[QueryCase] = []
    for document in documents:
        spans = document.spans or ((0, len(document.source)),)
        for _ in range(per_document):
            start, end = spans[rng.randrange(len(spans))]
            span_text = document.source[start:end].decode("utf-8", errors="ignore").strip()
            words = [word for word in re.split(r"\s+", span_text) if word][:8]
            if not words:
                continue
            phrase = " ".join(words)
            queries.append(
                QueryCase(
                    qid=f"phrase::{document.evidence_id[:12]}::{start}",
                    question=phrase,
                    gold_docs=(document.evidence_id,),
                    gold_spans=(GoldSpan(document.evidence_id, start, end, "phrase-span"),),
                    family=document.family,
                    split=_split_for(document.evidence_id + str(start)),
                )
            )
    return queries


def load_families(
    *,
    data_root: Path | None = None,
    hotpot_questions: int = 240,
    musique_questions: int = 240,
    scifact_queries: int = 300,
    scifact_documents: int | None = None,
    include_git: bool = False,
    repo: Path | None = None,
    git_paths: Sequence[str] = ("README.md", "research/hecg-phase1/protocol.md"),
    include_splits: Sequence[str] = ("fit", "dev"),
) -> dict[str, Corpus]:
    corpora: dict[str, Corpus] = {}
    corpora["hotpotqa"] = load_hotpotqa(
        limit_questions=hotpot_questions, include_splits=include_splits, cache=data_root
    )
    corpora["musique"] = load_musique(
        limit_questions=musique_questions, include_splits=include_splits, cache=data_root
    )
    corpora["scifact"] = load_scifact(
        limit_documents=scifact_documents,
        limit_queries=scifact_queries,
        include_splits=include_splits,
        cache=data_root,
    )
    if include_git:
        repository = repo or Path(__file__).resolve().parents[2]
        temporal = load_git_versions(repository, git_paths, commit="HEAD")
        temporal.queries = phrase_queries(temporal.documents)
        corpora["git-history"] = temporal
    return corpora
