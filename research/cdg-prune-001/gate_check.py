#!/usr/bin/env python3
"""CDG-PRUNE-001 gate check: enumerate a finite state space and test the rule.

The prior-art gate (``PRIOR-ART.md``) stops the task.  This script does not
implement a candidate pruner.  It checks the two statements the gate makes
about generation intervals:

1. the interval rule ``[gen(r), gen(successor(r)))`` keeps exactly the live
   revisions of the active scope, for every state and generation enumerated;
2. the same rule is not the correct rule for ``all_history``, and a half-line
   rule is;
3. the members of one metadata class can have different per-revision answers,
   so no rule that reads only generation metadata can skip a live frame and
   stay exact.  The check compares every class member against every other
   member; it does not compare queries of one member against each other.

The enumeration is exhaustive over the declared finite space: two documents,
each with one of 40 commit plans (four sources, one or two revisions, the two
revisions in one generation or split over two, and an optional deletion), all
generation layouts those plans induce, and four queries.  It is not a sample.
The general claim is proved in ``PRIOR-ART.md`` §5; this script exhibits the
witness and counts the pruned frames.

It writes no timing and makes no performance claim.
"""

from __future__ import annotations

import itertools
import json
import platform
import sys
import tempfile
import shutil
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from cdg import Engine, Scope  # noqa: E402

SOURCES = ("a", "b", "ab", "ba")
QUERIES = ("a", "b", "ab", "ba")
DOCUMENTS = ("d0", "d1")


def plans() -> list[tuple[tuple[int, str | None], ...]]:
    """Every commit plan for one document inside the declared bounds."""
    out: list[tuple[tuple[int, str | None], ...]] = []
    for source in SOURCES:
        out.append(((1, source),))
    for first, second in itertools.product(SOURCES, repeat=2):
        out.append(((1, first), (1, second)))
        out.append(((1, first), (2, second)))
    for source in SOURCES:
        out.append(((1, source), (2, None)))
    return out


def commit_plan(engine: Engine, plan_a, plan_b) -> list[int]:
    """Apply both plans in generation order; return the committed generations."""
    generations: list[int] = []
    for generation in (1, 2):
        pending = False
        for document, plan in zip(DOCUMENTS, (plan_a, plan_b)):
            for index, (placed, source) in enumerate(plan):
                if placed != generation:
                    continue
                revision_id = f"r{index}"
                if source is None:
                    engine.add_deletion(document, revision_id)
                else:
                    engine.add_revision(document, revision_id, source.encode())
                pending = True
        if pending:
            generations.append(engine.commit_generation())
    return generations


def interval_kept(engine: Engine, generation: int) -> list[dict]:
    """The active-scope interval rule, independent of ``_select``."""
    committed = [
        record
        for record in engine._records.values()
        if record["generation"] <= generation
    ]
    by_document: dict[str, list[dict]] = defaultdict(list)
    for record in committed:
        by_document[record["document_id"]].append(record)
    kept: list[dict] = []
    for document in sorted(by_document):
        chain = sorted(by_document[document], key=lambda item: item["seq"])
        for position, record in enumerate(chain):
            successor = chain[position + 1] if position + 1 < len(chain) else None
            start = record["generation"]
            end = successor["generation"] if successor is not None else None
            if start <= generation and (end is None or generation < end):
                if not record["deleted"]:
                    kept.append(record)
    kept.sort(key=lambda item: (item["document_id"], item["seq"]))
    return kept


def half_line_kept(engine: Engine, generation: int) -> list[dict]:
    """The all-history rule: every committed non-deleted revision at or before g."""
    kept = [
        record
        for record in engine._records.values()
        if record["generation"] <= generation and not record["deleted"]
    ]
    kept.sort(key=lambda item: (item["document_id"], item["seq"]))
    return kept


def key_set(records) -> set[tuple[str, str]]:
    return {(record["document_id"], record["revision_id"]) for record in records}


def answer(engine: Engine, phrase: str, generation: int) -> list[tuple[str, str, int]]:
    """The public answer, as the entry triples the check compares."""
    result = engine.count_phrase(phrase, Scope.active(generation))
    return [
        (entry.document_id, entry.revision_id, entry.count)
        for entry in result.entries
    ]


def rule_answer(engine: Engine, phrase: str, kept) -> list[tuple[str, str, int]]:
    """The interval rule's answer: count only the revisions it keeps."""
    _tokens, token_ids = engine._phrase(phrase)
    entries = []
    for record in kept:
        count = engine._count_revision(record, token_ids, "positional", {})
        if count:
            entries.append((record["document_id"], record["revision_id"], count))
    return entries


def metadata_signature(engine: Engine) -> tuple:
    """Generation metadata plus vocabulary; no frame or source bytes."""
    documents = []
    for document in DOCUMENTS:
        chain = sorted(
            (
                record
                for record in engine._records.values()
                if record["document_id"] == document
            ),
            key=lambda item: item["seq"],
        )
        documents.append(
            (
                document,
                tuple(
                    (record["revision_id"], record["seq"], record["generation"], record["deleted"])
                    for record in chain
                ),
            )
        )
    generations = tuple(
        (
            record["gid"],
            record["max_seq"],
            tuple(sorted(record["active"].items())),
        )
        for record in engine._generations
    )
    return (tuple(documents), generations, tuple(sorted(engine._vocab_list)))


def build_state(root: Path, plan_a, plan_b):
    engine = Engine(root, write=True)
    generations = commit_plan(engine, plan_a, plan_b)
    return engine, generations


def witness() -> dict:
    """The two states of Theorem 1, built with the real engine."""
    observed = []
    for label, first, second in (
        ("a-in-d0", "a", "b"),
        ("a-in-d1", "b", "a"),
    ):
        root = Path(tempfile.mkdtemp(prefix=f"cdg-prune-001-witness-{label}-"))
        try:
            engine, generations = build_state(root, ((1, first),), ((1, second),))
            signature = metadata_signature(engine)
            observed.append(
                {
                    "state": label,
                    "sources": {"d0": first, "d1": second},
                    "generation": generations[0],
                    "answer_for_a": answer(engine, "a", generations[0]),
                    "metadata_sha256": __import__("hashlib").sha256(
                        json.dumps(signature, sort_keys=True).encode()
                    ).hexdigest(),
                }
            )
            engine.close()
        finally:
            shutil.rmtree(root, ignore_errors=True)
    return {
        "states": observed,
        "same_metadata": observed[0]["metadata_sha256"] == observed[1]["metadata_sha256"],
        "answers_agree": observed[0]["answer_for_a"] == observed[1]["answer_for_a"],
    }


def main() -> int:
    plan_list = plans()
    states = list(itertools.product(plan_list, plan_list))
    class_answers: dict[tuple, list[dict]] = defaultdict(list)
    class_members: dict[tuple, int] = defaultdict(int)
    class_example: dict[tuple, dict] = {}

    totals = {
        "plans_per_document": len(plan_list),
        "states_declared": len(states),
        "states_built": 0,
        "generations": 0,
        "cells": 0,
        "cells_with_empty_active": 0,
        "interval_set_mismatches": 0,
        "interval_answer_mismatches": 0,
        "frames_pruned": 0,
        "all_history_interval_set_mismatches": 0,
        "all_history_half_line_mismatches": 0,
        "interval_end_updates_total": 0,
        "interval_end_updates_max": 0,
    }
    first_interval_mismatch = None

    for state_index, (plan_a, plan_b) in enumerate(states):
        root = Path(
            tempfile.mkdtemp(prefix=f"cdg-prune-001-state-{state_index:05d}-")
        )
        try:
            engine, generations = build_state(root, plan_a, plan_b)
            signature = metadata_signature(engine)
            class_members[signature] += 1
            class_example.setdefault(signature, {"plan_a": plan_a, "plan_b": plan_b})
            totals["states_built"] += 1
            totals["generations"] += len(generations)

            updates = 0
            for document in DOCUMENTS:
                committed = sorted(
                    (
                        record
                        for record in engine._records.values()
                        if record["document_id"] == document
                    ),
                    key=lambda item: item["seq"],
                )
                updates += max(0, len(committed) - 1)
            totals["interval_end_updates_total"] += updates
            totals["interval_end_updates_max"] = max(
                totals["interval_end_updates_max"], updates
            )

            member_answers: dict[tuple, list] = {}
            for generation in generations:
                selected = engine._select(Scope.active(generation), generation)
                kept = interval_kept(engine, generation)
                totals["cells"] += len(QUERIES) * 1
                if not selected:
                    totals["cells_with_empty_active"] += 1
                totals["frames_pruned"] += len(selected) - len(kept)
                if key_set(selected) != key_set(kept):
                    totals["interval_set_mismatches"] += 1
                    if first_interval_mismatch is None:
                        first_interval_mismatch = {
                            "plans": [list(plan_a), list(plan_b)],
                            "generation": generation,
                            "selected": sorted(key_set(selected)),
                            "kept": sorted(key_set(kept)),
                        }
                for phrase in QUERIES:
                    public = answer(engine, phrase, generation)
                    ruled = rule_answer(engine, phrase, kept)
                    if public != ruled:
                        totals["interval_answer_mismatches"] += 1
                        if first_interval_mismatch is None:
                            first_interval_mismatch = {
                                "plans": [list(plan_a), list(plan_b)],
                                "generation": generation,
                                "phrase": phrase,
                                "public": public,
                                "rule": ruled,
                            }
                    member_answers[(generation, phrase)] = public

                history = engine._select(
                    Scope.all_history(generation), generation
                )
                if key_set(history) != key_set(interval_kept(engine, generation)):
                    totals["all_history_interval_set_mismatches"] += 1
                if key_set(history) != key_set(half_line_kept(engine, generation)):
                    totals["all_history_half_line_mismatches"] += 1
            class_answers[signature].append(member_answers)
            engine.close()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    separating = []
    non_separating = []
    pairs_compared = 0
    for signature, members in class_members.items():
        if members < 2:
            continue
        answer_maps = class_answers[signature]
        separates = False
        for left in range(len(answer_maps)):
            for right in range(left + 1, len(answer_maps)):
                pairs_compared += 1
                first, second = answer_maps[left], answer_maps[right]
                if set(first) != set(second):
                    separates = True
                    continue
                if any(first[key] != second[key] for key in first):
                    separates = True
        if separates:
            separating.append(signature)
        else:
            non_separating.append(signature)

    witness_result = witness()

    report = {
        "experiment": "CDG-PRUNE-001",
        "check": "prior-art gate: generation-interval rule over a finite state space",
        "protocol": None,
        "measured": False,
        "timing": None,
        "spend": 0,
        "machine": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "declared_space": {
            "documents": list(DOCUMENTS),
            "sources": list(SOURCES),
            "queries": list(QUERIES),
            "plans_per_document": len(plan_list),
            "plan_shapes": [
                "one revision at generation 1",
                "two revisions, both at generation 1",
                "two revisions, one at each generation",
                "one revision at generation 1 and a deletion at generation 2",
            ],
            "states": len(states),
            "exhaustive": (
                "cartesian product of every plan for both documents; every "
                "generation layout the plans induce; every query listed"
            ),
        },
        "rule": {
            "interval": "[gen(r), gen(successor(r))) for the revisions of one document",
            "active_scope": "keep r iff r is not deleted and the interval contains g",
            "all_history_scope": "keep r iff gen(r) <= g and r is not deleted",
            "maintenance": "one interval end per superseded revision",
        },
        "results": totals,
        "first_interval_mismatch": first_interval_mismatch,
        "metadata_classes": {
            "comparison": (
                "every member of a class is compared against every other "
                "member, key by key over the class's (generation, phrase) "
                "cells; queries of one member are never compared with each "
                "other"
            ),
            "classes": len(class_members),
            "classes_with_two_or_more_states": sum(
                1 for members in class_members.values() if members >= 2
            ),
            "member_pairs_compared": pairs_compared,
            "classes_with_different_answers": len(separating),
            "classes_with_identical_answers": len(non_separating),
            "example_members": (
                {
                    "plan_a": list(class_example[separating[0]]["plan_a"]),
                    "plan_b": list(class_example[separating[0]]["plan_b"]),
                }
                if separating
                else None
            ),
        },
        "theorem_witness": witness_result,
        "conclusion": {
            "interval_rule_exact_for_active": (
                totals["interval_set_mismatches"] == 0
                and totals["interval_answer_mismatches"] == 0
            ),
            "interval_rule_prunes_nothing_on_active": totals["frames_pruned"] == 0,
            "interval_rule_wrong_for_all_history": (
                totals["all_history_interval_set_mismatches"] > 0
            ),
            "half_line_rule_exact_for_all_history": (
                totals["all_history_half_line_mismatches"] == 0
            ),
            "generation_metadata_cannot_separate_answers": (
                len(separating) > 0 and len(non_separating) == 0
            ),
        },
    }
    out = HERE / "results" / "gate-check.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("results", "metadata_classes", "theorem_witness", "conclusion")}, indent=2, sort_keys=True))
    return 0 if all(report["conclusion"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
