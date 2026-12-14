#!/usr/bin/env python3
"""Public-API equivalence check, as PROTOCOL.md §6.2 specifies.

`count_phrase` — the public entry point, not the internal call the paired cells
use — is run on both engines for one single-token query per active frame, and the
total count and the entry tuple must agree exactly.

This script was written and run **after** the measured run. It is a correctness
check on deterministic data, not a timing measurement, so it cannot move a
measured number; the report says it ran late.
"""

from __future__ import annotations

import json
import shutil
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import corpus  # noqa: E402
import harness as H  # noqa: E402
from cdg import Scope  # noqa: E402

ROUNDS = 3


def main() -> int:
    started_wall = time.time()
    stores = HERE / ".work" / "stores"
    if not stores.exists():
        print("the measured-run store is gone; rebuild with measure.py first")
        return 2
    out = {
        "experiment": "CDG-COST-002",
        "stage": "public-API equivalence",
        "note": "run after the measured run; correctness check only",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "machine": H.machine(),
        "classes": {},
        "all_equal": True,
    }
    for item in corpus.build()["classes"]:
        name = item["class"]
        store = stores / name
        default, flagged = H.open_readers(store)
        records = H.active_records(default)
        rows = []
        for round_id in range(1, ROUNDS + 1):
            for record in records:
                frame = default._frame(record)
                token_id = sorted(frame.positions)[7 % len(frame.positions)]
                word = default._vocab_list[token_id]
                answers = {}
                for label, engine in (("full", default), ("block", flagged)):
                    H.clear_one(engine)
                    result = engine.count_phrase(word, Scope.active())
                    answers[label] = {
                        "total": result.total_count,
                        "entries": [[entry.document_id, entry.revision_id, entry.count] for entry in result.entries],
                    }
                equal = answers["full"] == answers["block"]
                out["all_equal"] = out["all_equal"] and equal
                rows.append(
                    {
                        "round": round_id,
                        "document_id": record["document_id"],
                        "word": word,
                        "equal": equal,
                        "total": answers["block"]["total"],
                    }
                )
        default.close()
        flagged.close()
        out["classes"][name] = {
            "checks": len(rows),
            "equal": sum(1 for row in rows if row["equal"]),
            "words_with_matches": sum(1 for row in rows if row["total"] > 0),
            "rows": rows,
        }
        print(name, out["classes"][name]["equal"], "/", len(rows), flush=True)
    out["wall_seconds"] = time.time() - started_wall
    user, system = H.cpu_seconds()
    out["resources"] = {
        "cpu_user_s": user,
        "cpu_system_s": system,
        "vm_hwm_bytes": H.vm_bytes("VmHWM"),
        "rchar_bytes": H.rchar(),
    }
    target = HERE / "results" / "public-equivalence.json"
    target.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("all_equal", out["all_equal"], "wrote", target)
    return 0 if out["all_equal"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
