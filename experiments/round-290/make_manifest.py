"""R290: freeze the real long-history manifests used by every later stage.

Run once, before any candidate is evaluated.  The manifests are committed, so a
later reader can resolve every commit, verify every raw byte hash and re-run the
same chains without re-cloning.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import longchain as L  # noqa: E402

RAW = HERE.parent.parent / "research" / "round-290" / "raw"

TZ = "/tmp/tz.git"
TZ_URL = "https://github.com/eggert/tz.git"
TZ_PATHS = ["africa", "europe", "northamerica"]

CPY = "/tmp/cpython.git"
CPY_URL = "https://github.com/python/cpython.git"
CPY_PATHS = ["Doc/reference/datamodel.rst", "Doc/reference/expressions.rst",
             "Doc/reference/lexical_analysis.rst", "Doc/reference/simple_stmts.rst"]


def main():
    out = {}
    full = L.freeze(TZ, TZ_URL, "tz-full", TZ_PATHS, limit_revisions=0)
    out["tz-full"] = L.write_manifest(full, RAW / "manifest-tz-full.json")

    window = L.freeze(TZ, TZ_URL, "tz-64", TZ_PATHS, limit_revisions=64)
    out["tz-64"] = L.write_manifest(window, RAW / "manifest-tz-64.json")

    cpy = L.freeze(CPY, CPY_URL, "cpython-reference-64", CPY_PATHS,
                   limit_revisions=64)
    out["cpython-reference-64"] = L.write_manifest(
        cpy, RAW / "manifest-cpython-reference-64.json")

    summary = {}
    for name, path in out.items():
        man = json.loads(Path(path).read_text())
        summary[name] = {
            "path": str(path.relative_to(HERE.parent.parent)),
            "repo_head": man["repo_head"],
            "histories": [{"path": h["path"], "revisions": h["revisions"],
                           "tokens_first": h["tokens_first"],
                           "tokens_last": h["tokens_last"],
                           "first_date": h["first_date"],
                           "last_date": h["last_date"]}
                          for h in man["histories"]],
            "totals": man["totals"],
        }
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
