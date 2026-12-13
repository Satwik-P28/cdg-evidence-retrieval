#!/usr/bin/env python3
"""CDG-EXP-002: every cost the opt-in flag displaces.

Reports, from commands run here:

* start-up: import cost of the candidate module against the default module,
  measured in fresh interpreters;
* engine open: ``Engine(...)`` alone, and with the harness install (closure
  build plus one instance attribute), on the same store, alternating;
* per-query allocation: traced Python memory allocated by one
  ``tokenize_phrase`` call for each arm, plus the size of the translate table
  the candidate builds per call;
* the table the candidate builds and keeps: cached code-point categories after
  all 30 revisions and all 61 queries, against the default module's byte-length
  cache, both in fresh interpreters with ``tracemalloc``;
* the harness's own footprint: the engine instance dictionary.

Nothing here is a timing claim about the query path; that is
``profile_tokenizer.py``.

Usage:
    python research/cdg-exp-002/displaced_costs.py
"""

from __future__ import annotations

import json
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmarks" / "integrated"))

from cdg import Engine, Scope, tokenizer  # noqa: E402
from cdg import tokenizer_fast  # noqa: E402
from harness import install  # noqa: E402
from load_corpus import load_corpus  # noqa: E402

NOW = time.perf_counter_ns
OUT = HERE / "results" / "displaced_costs.json"


def subprocess_json(code: str) -> dict:
    completed = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip())
    return json.loads(completed.stdout)


def import_cost() -> dict:
    """Fresh-interpreter import cost: default module, then the candidate on top.

    The second number is the marginal start-up the flag adds, because
    ``cdg.tokenizer_fast`` imports ``cdg.tokenizer``.  Each sample is a new
    process, so nothing is warm.
    """
    code = (
        "import json, time\n"
        "started = time.perf_counter_ns()\n"
        "import cdg.tokenizer\n"
        "first = time.perf_counter_ns() - started\n"
        "started = time.perf_counter_ns()\n"
        "import cdg.tokenizer_fast\n"
        "second = time.perf_counter_ns() - started\n"
        "print(json.dumps({'default_ns': first, 'marginal_ns': second}))\n"
    )
    samples = [subprocess_json(code) for _ in range(9)]
    default = [row["default_ns"] for row in samples]
    marginal = [row["marginal_ns"] for row in samples]
    return {
        "default_module": {
            "median_us": statistics.median(default) / 1000.0,
            "min_us": min(default) / 1000.0,
            "max_us": max(default) / 1000.0,
        },
        "candidate_marginal": {
            "median_us": statistics.median(marginal) / 1000.0,
            "min_us": min(marginal) / 1000.0,
            "max_us": max(marginal) / 1000.0,
        },
        "fresh_processes": len(samples),
    }


CACHE_SNIPPET = """
import json, sys, tracemalloc
sys.path.insert(0, {here!r})
sys.path.insert(0, {root!r})
sys.path.insert(0, {bench!r})
from load_corpus import load_corpus
from cdg import tokenizer
from cdg import tokenizer_fast
corpus, _manifest = load_corpus()
tracemalloc.start()
before = tracemalloc.get_traced_memory()[0]
for revision in corpus.revisions:
    tokenizer_fast.token_texts(revision.source)
for phrase in corpus.queries:
    tokenizer_fast.tokenize_phrase(phrase)
current, peak = tracemalloc.get_traced_memory()
candidate = {{
    "entries": tokenizer_fast.cache_entries(),
    "traced_current_bytes": current - before,
    "traced_peak_bytes": peak - before,
}}
tracemalloc.stop()
tracemalloc.start()
before = tracemalloc.get_traced_memory()[0]
for revision in corpus.revisions:
    tokenizer.token_texts(revision.source)
for phrase in corpus.queries:
    tokenizer.tokenize_phrase(phrase)
current, peak = tracemalloc.get_traced_memory()
default = {{
    "entries": len(tokenizer._BYTE_LEN_CACHE),
    "traced_current_bytes": current - before,
    "traced_peak_bytes": peak - before,
}}
tracemalloc.stop()
print(json.dumps({{"candidate": candidate, "default": default}}))
"""


def table_memory() -> dict:
    code = CACHE_SNIPPET.format(
        here=str(HERE),
        root=str(ROOT),
        bench=str(ROOT / "benchmarks" / "integrated"),
    )
    return subprocess_json(code)


def allocation_profile(corpus) -> dict:
    """Traced bytes allocated by one call, per query, for both arms."""

    def measure(function, phrase):
        tracemalloc.start()
        tracemalloc.reset_peak()
        before = tracemalloc.get_traced_memory()[0]
        result = function(phrase)
        current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return current - before, peak - before, len(result)

    default_bytes = []
    candidate_bytes = []
    default_peak = []
    candidate_peak = []
    table_entries = []
    table_bytes = []
    for phrase in corpus.queries:
        current, peak, _size = measure(tokenizer.tokenize_phrase, phrase)
        default_bytes.append(current)
        default_peak.append(peak)
        current, peak, _size = measure(tokenizer_fast.tokenize_phrase, phrase)
        candidate_bytes.append(current)
        candidate_peak.append(peak)
        separators = {
            ord(ch): " " for ch in set(phrase) if not tokenizer_fast._is_word(ch)
        }
        table_entries.append(len(separators))
        table_bytes.append(sys.getsizeof(separators))
    return {
        "queries": len(corpus.queries),
        "default_bytes_per_call_median": statistics.median(default_bytes),
        "candidate_bytes_per_call_median": statistics.median(candidate_bytes),
        "default_bytes_per_call_mean": statistics.fmean(default_bytes),
        "candidate_bytes_per_call_mean": statistics.fmean(candidate_bytes),
        "default_peak_bytes_median": statistics.median(default_peak),
        "candidate_peak_bytes_median": statistics.median(candidate_peak),
        "translate_table_entries_median": statistics.median(table_entries),
        "translate_table_entries_max": max(table_entries),
        "translate_table_bytes_median": statistics.median(table_bytes),
        "translate_table_bytes_max": max(table_bytes),
    }


def engine_construction(corpus) -> dict:
    """Open cost is untouched; the harness adds one instance attribute."""

    with tempfile.TemporaryDirectory(prefix="cdg-exp002-cost-") as temporary:
        root = Path(temporary)
        builder = Engine(root, write=True, source_mode="cdc", source_frame_size=4096)
        for revision in corpus.revisions:
            builder.add_revision(revision.document_id, revision.revision_id, revision.source)
        builder.commit_generation()
        builder.close()

        plain_ns = []
        installed_ns = []
        engines = []
        for index in range(15):
            if index % 2 == 0:
                started = NOW()
                plain = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
                plain_ns.append(NOW() - started)
                started = NOW()
                swapped = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
                install(swapped, tokenizer_fast.tokenize_phrase)
                installed_ns.append(NOW() - started)
            else:
                started = NOW()
                swapped = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
                install(swapped, tokenizer_fast.tokenize_phrase)
                installed_ns.append(NOW() - started)
                started = NOW()
                plain = Engine(root, write=False, source_mode="cdc", source_frame_size=4096)
                plain_ns.append(NOW() - started)
            engines.extend([plain, swapped])

        plain = engines[0]
        swapped = engines[1]
        # Both engines must answer identically before the open cost is quoted.
        mismatches = 0
        for phrase in corpus.queries:
            if (
                plain.count_phrase(phrase, Scope.active()).total_count
                != swapped.count_phrase(phrase, Scope.active()).total_count
            ):
                mismatches += 1
        plain_dict = sys.getsizeof(plain.__dict__)
        swapped_dict = sys.getsizeof(swapped.__dict__)
        for engine in engines:
            engine.close()
    return {
        "definition": (
            "Engine(...) open plus, in the second arm, the harness install "
            "(closure build + one instance attribute)"
        ),
        "plain_median_us": statistics.median(plain_ns) / 1000.0,
        "installed_median_us": statistics.median(installed_ns) / 1000.0,
        "delta_median_us": (
            statistics.median(installed_ns) - statistics.median(plain_ns)
        ) / 1000.0,
        "plain_min_us": min(plain_ns) / 1000.0,
        "installed_min_us": min(installed_ns) / 1000.0,
        "repeats": len(plain_ns),
        "answer_mismatches": mismatches,
        "engine_attribute_count_plain": len(plain.__dict__),
        "engine_attribute_count_installed": len(swapped.__dict__),
        "engine_dict_bytes_plain": plain_dict,
        "engine_dict_bytes_installed": swapped_dict,
        "engine_dict_delta_bytes": swapped_dict - plain_dict,
    }


def main() -> int:
    corpus, manifest = load_corpus()
    result = {
        "corpus_file_sha256": manifest["corpus_file_sha256"],
        "startup_import": import_cost(),
        "engine_construction": engine_construction(corpus),
        "per_query_allocation": allocation_profile(corpus),
        "tokenizer_tables": table_memory(),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
