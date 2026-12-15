"""Stage 2 benchmark for CDG-RQ-003 (frozen matrix; see protocol.json).

Arms A, B, C, D, E, E2 and F all implement the same contract and all receive
the same pre-computed verified alignment.  Every phrase is checked against an
independent oracle before any timing is used.

Outputs: ``measurements.csv`` (one row per instance and arm),
``results.json`` (pooled aggregates and the gate evaluation),
``environment.json``, ``input-manifest.json``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import time
import tracemalloc
import unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for path in (HERE, ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

import baselines  # noqa: E402
import oracle  # noqa: E402
import sbc as sbc_module  # noqa: E402

BASE_COMMIT = "1e2f829ebe1905972258d2da5fcac18565fe992c"
BASE_TREE = "aa02cc53d1a3c3f5abc5ad3b91c022bbb0c8d094"

# ---------------------------------------------------------------- frozen setup

ARMS = ("A", "B", "C", "D", "E", "E2", "F")
CONTROL_CANDIDATES = ("C", "D", "E", "E2")
VOCAB = 512
ZIPF_ALPHA = 1.1
ZIPF_WEIGHTS = [1.0 / (k + 1) ** ZIPF_ALPHA for k in range(VOCAB)]
VOCAB_RANGE = list(range(VOCAB))
LENGTHS = (4096, 16384)
DENSITIES = (0.001, 0.01, 0.05, 0.20)
EDIT_TYPES = ("insert", "delete", "replace", "mixed")
SEEDS = (11, 23, 37, 53, 71)
L_VALUES = (4, 8, 16)
PHRASES_PER_INSTANCE = 128
TIMING_REPS = 5
GIT_PATHS = ("cdg/temporal.py", "cdg/model.py", "cdg/oracle.py")
REPORT_PAIRS = (
    ("experiments/round-42/inputs/round24.md", "experiments/round-42/inputs/round25.md"),
    ("experiments/round-42/inputs/round25.md", "experiments/round-42/inputs/round26.md"),
    ("experiments/round-42/inputs/round26.md", "experiments/round-42/inputs/round27.md"),
    ("experiments/round-42/inputs/round27.md", "experiments/round-42/inputs/round28.md"),
)
WORD = re.compile(r"[a-z0-9]+")


# ------------------------------------------------------------------- data side


def synth_pair(seed: int, length: int, density: float, edit_type: str):
    """zipf_edit_v1: base stream, per-position edit sites, exact edit script."""
    rng = random.Random(seed)
    base = rng.choices(VOCAB_RANGE, weights=ZIPF_WEIGHTS, k=length)
    edit_rng = random.Random(seed * 1000003 + 17)
    old: list[int] = []
    new: list[int] = []
    regions: list[sbc_module.Region] = []
    run_ref_start = 0
    run_new_start = 0
    run_length = 0

    def flush() -> None:
        nonlocal run_length
        if run_length > 0:
            regions.append(
                sbc_module.Region(run_ref_start, run_ref_start + run_length, run_new_start)
            )
        run_length = 0

    for token in base:
        if edit_rng.random() < density:
            kind = edit_type
            if edit_type == "mixed":
                kind = edit_rng.choice(("insert", "delete", "replace"))
            flush()
            if kind == "insert":
                new.append(edit_rng.choices(VOCAB_RANGE, weights=ZIPF_WEIGHTS, k=1)[0])
            elif kind == "delete":
                old.append(token)
            else:
                old.append(token)
                replacement = edit_rng.choices(VOCAB_RANGE, weights=ZIPF_WEIGHTS, k=1)[0]
                while replacement == token:
                    replacement = edit_rng.choices(VOCAB_RANGE, weights=ZIPF_WEIGHTS, k=1)[0]
                new.append(replacement)
            run_ref_start = len(old)
            run_new_start = len(new)
        else:
            if run_length == 0:
                run_ref_start = len(old)
                run_new_start = len(new)
            old.append(token)
            new.append(token)
            run_length += 1
    flush()
    return tuple(old), tuple(new), tuple(regions)


def sample_phrases(old, new, L: int, seed: int) -> list[tuple[int, ...]]:
    """sample_phrases_v1: deterministic draws from both revisions."""
    rng = random.Random(seed * 7919 + 1)
    phrases: list[tuple[int, ...]] = []
    for _ in range(PHRASES_PER_INSTANCE):
        if not old and not new:
            phrases.append((0,))
            continue
        while True:
            side = old if rng.random() < 0.5 else new
            if not side:
                continue
            length = rng.randint(1, L)
            if length > len(side):
                continue
            start = rng.randrange(0, len(side) - length + 1)
            phrases.append(tuple(side[start : start + length]))
            break
    return phrases


def tokenize(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text).casefold())


def encode_pair(old_tokens, new_tokens):
    vocabulary: dict[str, int] = {}
    old_ids = []
    for token in old_tokens:
        if token not in vocabulary:
            vocabulary[token] = len(vocabulary)
        old_ids.append(vocabulary[token])
    new_ids = []
    for token in new_tokens:
        if token not in vocabulary:
            vocabulary[token] = len(vocabulary)
        new_ids.append(vocabulary[token])
    return tuple(old_ids), tuple(new_ids)


def file_digest(path: str) -> dict:
    with open(path, "rb") as handle:
        payload = handle.read()
    return {"path": path, "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}


def git_show(commit: str, path: str) -> str:
    return subprocess.run(
        ["git", "-C", ROOT, "show", f"{commit}:{path}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def git_history(path: str, depth: int = 3) -> list[str]:
    out = subprocess.run(
        ["git", "-C", ROOT, "log", "--format=%H", f"-{depth}", BASE_COMMIT, "--", path],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    return out


# ------------------------------------------------------------------ instances


def synthetic_instances(limit: int | None):
    count = 0
    for L in L_VALUES:
        for density in DENSITIES:
            for edit_type in EDIT_TYPES:
                for length in LENGTHS:
                    for seed in SEEDS:
                        old, new, regions = synth_pair(seed, length, density, edit_type)
                        yield {
                            "instance_id": f"synth-L{L}-d{density}-{edit_type}-n{length}-s{seed}",
                            "family": "synth",
                            "old": old,
                            "new": new,
                            "regions": regions,
                            "L": L,
                            "phrases": sample_phrases(old, new, L, seed),
                            "meta": {
                                "density": density,
                                "edit_type": edit_type,
                                "requested_length": length,
                                "seed": seed,
                            },
                        }
                        count += 1
                        if limit and count >= limit:
                            return


def committed_instances(limit: int | None, manifest: list | None = None):
    count = 0
    pairs = []
    for old_path, new_path in REPORT_PAIRS:
        old_text = open(os.path.join(ROOT, old_path), encoding="utf-8").read()
        new_text = open(os.path.join(ROOT, new_path), encoding="utf-8").read()
        pairs.append(
            {
                "pair_id": f"reports-{os.path.basename(old_path)}-{os.path.basename(new_path)}",
                "old_tokens": tokenize(old_text),
                "new_tokens": tokenize(new_text),
                "source": {"old": file_digest(os.path.join(ROOT, old_path)),
                           "new": file_digest(os.path.join(ROOT, new_path))},
            }
        )
    git_pairs = []
    for path in GIT_PATHS:
        revisions = git_history(path)
        if len(revisions) < 2:
            continue
        for index in range(min(2, len(revisions) - 1)):
            new_commit = revisions[index]
            old_commit = revisions[index + 1]
            old_tokens = tokenize(git_show(old_commit, path))
            new_tokens = tokenize(git_show(new_commit, path))
            if len(old_tokens) > 32768 or len(new_tokens) > 32768:
                continue
            git_pairs.append(
                {
                    "pair_id": f"git-{os.path.basename(path)}-{old_commit[:8]}-{new_commit[:8]}",
                    "old_tokens": old_tokens,
                    "new_tokens": new_tokens,
                    "source": {"path": path, "old_commit": old_commit, "new_commit": new_commit},
                }
            )
    if manifest is not None:
        manifest.extend(item["source"] for item in pairs)
        manifest.extend(item["source"] for item in git_pairs)
    for pair in pairs + git_pairs:
        old, new = encode_pair(pair.pop("old_tokens"), pair.pop("new_tokens"))
        for L in L_VALUES:
            yield {
                "instance_id": f"{pair['pair_id']}-L{L}",
                "family": "reports" if pair["pair_id"].startswith("reports") else "git",
                "old": old,
                "new": new,
                "regions": None,  # difflib, computed lazily
                "L": L,
                "phrases": sample_phrases(old, new, L, 424242),
                "meta": {"source": pair["source"]},
            }
            count += 1
            if limit and count >= limit:
                return


# ---------------------------------------------------------------------- timed


def time_queries(arm, phrases, reps: int) -> tuple[float, float]:
    """Median and p90 wall time of one **whole batch** of ``len(phrases)`` queries.

    The returned number is the cost of the entire batch (128 queries by
    default), not a per-query cost.  Correction B1: the 2026-12-09 frozen run
    multiplied this batch total by ``PHRASES_PER_INSTANCE`` again when it formed
    ``w128_s``, so it charged 128 batches (16,384 queries) to a 128-query
    budget.  The recorded ``measurements.csv`` keeps that column unchanged as
    evidence; ``corrected-analysis.json`` recomputes the value from the recorded
    components.
    """
    times = []
    for _ in range(reps):
        start = time.perf_counter()
        for phrase in phrases:
            arm.query(phrase)
        times.append(time.perf_counter() - start)
    times.sort()
    return statistics.median(times), times[max(0, int(round(0.9 * (len(times) - 1))))]


def run_instance(instance, reps: int, rows: list[dict]) -> None:
    old, new = instance["old"], instance["new"]
    L = instance["L"]
    # Correction B2: the two families are charged different alignment work.
    # The synthetic generator emits an exact edit script, so only the cheap
    # token-by-token *verification* is timed for it; the committed-text
    # families have no edit script, so full ``difflib`` alignment construction
    # is timed for them.  ``alignment_s`` is therefore an asymmetric charge and
    # the synthetic and committed pools must not be compared on it.
    if instance["regions"] is None:
        start = time.perf_counter()
        regions = sbc_module.alignment_difflib(old, new)
        alignment_seconds = time.perf_counter() - start
        alignment_mode = "difflib_computed"
    else:
        start = time.perf_counter()
        regions = sbc_module.verify_alignment(old, new, instance["regions"])
        alignment_seconds = time.perf_counter() - start
        alignment_mode = "verified_from_generator"
    phrases = instance["phrases"]
    truth = [oracle.count_difference_fast(old, new, phrase) for phrase in phrases]
    for name in ARMS:
        start = time.perf_counter()
        arm = baselines.build_arm(name, old, new, regions, L)
        build_seconds = time.perf_counter() - start
        mismatches = 0
        for phrase, expected in zip(phrases, truth):
            if arm.query(phrase) != expected:
                mismatches += 1
        batch_median, batch_p90 = time_queries(arm, phrases, reps)
        # Amendment 1: the memory probe rebuild is also timed, and construction
        # time is the better of the two passes.  This is a noise reduction on a
        # shared host, applied before the frozen run, not a result change.
        tracemalloc.start()
        second_start = time.perf_counter()
        baselines.build_arm(name, old, new, regions, L)
        second_build = time.perf_counter() - second_start
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        build_seconds = min(build_seconds, second_build)
        stats = arm.stats()
        rows.append(
            {
                "instance_id": instance["instance_id"],
                "family": instance["family"],
                "L": L,
                "n_old": len(old),
                "n_new": len(new),
                "regions": len(regions),
                "density": instance["meta"].get("density", ""),
                "edit_type": instance["meta"].get("edit_type", ""),
                "requested_length": instance["meta"].get("requested_length", ""),
                "seed": instance["meta"].get("seed", ""),
                "arm": name,
                "alignment_mode": alignment_mode,
                "alignment_s": alignment_seconds,
                "build_s": build_seconds,
                # Column name kept from the frozen run; the value is the median
                # wall time of one full 128-phrase batch, not one query.
                "query_median_s": batch_median,
                "query_p90_s": batch_p90,
                # Correction B1: the frozen run wrote
                # ``+ PHRASES_PER_INSTANCE * median`` here, which multiplied an
                # already-batched total by 128 again.  W(128) is one build plus
                # one 128-phrase batch.
                "w128_s": alignment_seconds + build_seconds + batch_median,
                "mismatches": mismatches,
                "materialized_tokens": stats["materialized_tokens"],
                "stored_tokens": stats["stored_tokens"],
                "serialized_bytes": stats["serialized_bytes"],
                "affected_starts": stats["affected_starts"],
                "processed": stats["processed"],
                "nodes": stats["nodes"],
                "cancellation_rate": round(stats["cancellation_rate"], 6),
                "peak_build_mem_bytes": peak,
            }
        )
        print(
            f"{instance['instance_id']:<44} arm {name:<2} "
            f"build={build_seconds*1000:8.2f}ms batch={batch_median*1000:8.3f}ms "
            f"bytes={stats['serialized_bytes']:>9} tok={stats['materialized_tokens']:>9} "
            f"miss={mismatches}",
            flush=True,
        )


# ---------------------------------------------------------------- aggregates


def w_of(row) -> float:
    """Corrected W(128): shared alignment + build + one 128-phrase batch.

    Computed from the recorded component columns, so the inflated ``w128_s``
    column of the frozen CSV is never read.  Correction B1.
    """
    return row["alignment_s"] + row["build_s"] + row["query_median_s"]


def pooled(rows, family=None, arms=ARMS, L=None):
    table = {}
    for row in rows:
        if family is not None and row["family"] != family:
            continue
        if L is not None and row["L"] != L:
            continue
        key = row["arm"]
        entry = table.setdefault(
            key,
            {
                "instances": 0,
                "build_s": 0.0,
                "query_median_s": 0.0,
                "w128_s": 0.0,
                "serialized_bytes": 0,
                "materialized_tokens": 0,
                "stored_tokens": 0,
                "mismatches": 0,
                "processed": 0,
                "peak_build_mem_bytes": 0,
            },
        )
        entry["instances"] += 1
        # ``build_s`` here is build plus the (asymmetric) alignment charge; see
        # the note in ``run_instance``.  Correction B2.
        entry["build_s"] += row["build_s"] + row["alignment_s"]
        entry["query_median_s"] += row["query_median_s"]
        entry["w128_s"] += w_of(row)  # Correction B1
        entry["serialized_bytes"] += row["serialized_bytes"]
        entry["materialized_tokens"] += row["materialized_tokens"]
        entry["stored_tokens"] += row["stored_tokens"]
        entry["mismatches"] += row["mismatches"]
        entry["processed"] += row["processed"]
        entry["peak_build_mem_bytes"] = max(
            entry["peak_build_mem_bytes"], row["peak_build_mem_bytes"]
        )
    return table


def per_instance_ratios(rows, control: str):
    index = {}
    for row in rows:
        if row["family"] != "synth":
            continue
        index.setdefault(row["instance_id"], {})[row["arm"]] = row
    ratios = []
    for instance_id, arms in index.items():
        if "F" not in arms or control not in arms:
            continue
        f_cost = w_of(arms["F"])
        ratios.append(w_of(arms[control]) / f_cost if f_cost else 0.0)
    ratios.sort()
    return ratios


def evaluate(rows) -> dict:
    synth = pooled(rows, family="synth")
    control = min(CONTROL_CANDIDATES, key=lambda arm: synth[arm]["w128_s"])
    f = synth["F"]
    c = synth[control]
    ratios = per_instance_ratios(rows, control)
    bytes_reduction = 1 - f["serialized_bytes"] / c["serialized_bytes"]
    token_reduction = 1 - f["materialized_tokens"] / c["materialized_tokens"]
    speedup_pooled = c["w128_s"] / f["w128_s"]
    speedup_median = statistics.median(ratios) if ratios else 0.0
    families = {}
    for family in ("reports", "git"):
        table = pooled(rows, family=family)
        if not table:
            families[family] = {"available": False}
            continue
        local_control = min(CONTROL_CANDIDATES, key=lambda arm: table[arm]["w128_s"])
        families[family] = {
            "available": True,
            "pooled": table,
            "strongest_control": local_control,
            "f_vs_local_control": {
                "bytes_reduction": 1
                - table["F"]["serialized_bytes"] / table[local_control]["serialized_bytes"],
                "token_reduction": 1
                - table["F"]["materialized_tokens"] / table[local_control]["materialized_tokens"],
                "w128_speedup": table[local_control]["w128_s"] / table["F"]["w128_s"],
            },
        }
    mismatches = sum(row["mismatches"] for row in rows)
    gates = {
        "G2_correctness": {"pass": mismatches == 0, "mismatches": mismatches},
        "G4_bytes": {"pass": bytes_reduction >= 0.20, "reduction": bytes_reduction},
        "G5_tokens": {"pass": token_reduction >= 0.25, "reduction": token_reduction},
        "G6_speed": {
            "pass": speedup_median >= 1.25,
            "pooled_speedup": speedup_pooled,
            "median_speedup": speedup_median,
            "instances": len(ratios),
        },
    }
    return {
        "synthetic_pooled": synth,
        "strongest_control": control,
        "f_vs_control": {
            "bytes_reduction": bytes_reduction,
            "token_reduction": token_reduction,
            "w128_speedup_pooled": speedup_pooled,
            "w128_speedup_median": speedup_median,
        },
        "families": families,
        "gates_measured_here": gates,
    }


def environment() -> dict:
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "git_base_commit": BASE_COMMIT,
        "git_base_tree": BASE_TREE,
        "cwd": os.getcwd(),
        "matrix": {
            "L": list(L_VALUES),
            "densities": list(DENSITIES),
            "edit_types": list(EDIT_TYPES),
            "lengths": list(LENGTHS),
            "seeds": list(SEEDS),
            "phrases_per_instance": PHRASES_PER_INSTANCE,
            "timing_reps": TIMING_REPS,
            "arms": list(ARMS),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=HERE)
    parser.add_argument("--reps", type=int, default=TIMING_REPS)
    parser.add_argument("--limit", type=int, default=0, help="debug smoke run only")
    parser.add_argument("--families", default="synth,reports,git")
    args = parser.parse_args()
    families = {name.strip() for name in args.families.split(",") if name.strip()}

    started = time.time()
    rows: list[dict] = []
    manifest = {"frozen_rules": {
        "base_commit": BASE_COMMIT,
        "base_tree": BASE_TREE,
        "git_paths": list(GIT_PATHS),
        "revision_rule": "three most recent commits at or before the base commit that touch the path, paired oldest to newest",
        "report_pairs": [list(pair) for pair in REPORT_PAIRS],
        "tokenizer": "cdg-word-v1 (NFKC casefold, [a-z0-9]+)",
        "synthetic_generator": "zipf_edit_v1",
        "phrase_sampler": "sample_phrases_v1",
    }, "inputs": []}

    if "synth" in families:
        for instance in synthetic_instances(args.limit or None):
            run_instance(instance, args.reps, rows)
    if "reports" in families or "git" in families:
        inputs: list = []
        for instance in committed_instances(args.limit or None, inputs):
            if instance["family"] not in families:
                continue
            run_instance(instance, args.reps, rows)
        manifest["inputs"] = inputs

    os.makedirs(args.out_dir, exist_ok=True)
    csv_path = os.path.join(args.out_dir, "measurements.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    analysis = evaluate(rows)
    # Correction B6: this is wall-clock elapsed time on a shared host, not CPU
    # time.  The frozen results.json field ``cpu_seconds`` is the same quantity
    # under a wrong name.
    analysis["elapsed_seconds"] = time.time() - started
    analysis["elapsed_label"] = "wall-clock seconds on a shared host, not CPU time"
    analysis["rows"] = len(rows)
    with open(os.path.join(args.out_dir, "results.json"), "w", encoding="utf-8") as handle:
        json.dump(analysis, handle, indent=2, sort_keys=True)
    with open(os.path.join(args.out_dir, "environment.json"), "w", encoding="utf-8") as handle:
        json.dump(environment(), handle, indent=2, sort_keys=True)
    with open(os.path.join(args.out_dir, "input-manifest.json"), "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2, sort_keys=True)
    print(json.dumps(analysis["gates_measured_here"], indent=2, sort_keys=True))
    print(f"elapsed_s={analysis['elapsed_seconds']:.1f} (wall clock) rows={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
