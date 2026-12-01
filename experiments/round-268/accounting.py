"""R268: re-present the R249 temporal accounting and the R250 functionality split.

No new measurements are taken here: the R251 runs already applied one uniform
codec, level and record framing to every layout.  This module makes the
required decomposition explicit and fails loudly if a raw file is missing a
field, rather than filling gaps with placeholders.
"""

from __future__ import annotations

import json
from pathlib import Path

REQUIRED_A = ("archive_bytes", "mean_read_bytes", "max_read_bytes", "max_depth",
              "total_decompressed_bytes", "reconstruct_ok", "versions")


def r249_accounting(path="research/round-251/raw/phasea-temporal.json"):
    raw = json.loads(Path(path).read_text())
    out = {"source": path, "codec": "qcodec zstd level 3, one flag+varint per record",
           "note": raw.get("note", ""), "kinds": {}}
    for kind, block in raw["representations"].items():
        rows = []
        for name, m in block["layouts"].items():
            missing = [k for k in REQUIRED_A if k not in m]
            if missing:
                raise ValueError(f"{kind}/{name} missing {missing}")
            rows.append({
                "layout": name,
                "archive_bytes": m["archive_bytes"],
                "versions": m["versions"],
                "series": m["series"],
                "mean_read_bytes": m["mean_read_bytes"],
                "max_read_bytes": m["max_read_bytes"],
                "max_depth": m["max_depth"],
                "total_decompressed_bytes": m["total_decompressed_bytes"],
                "reconstruct_ok": m["reconstruct_ok"],
                "relative_to_full_comp": m.get("relative_to_full_comp"),
            })
        rows.sort(key=lambda r: r["archive_bytes"])
        out["kinds"][kind] = rows
    return out


def r250_separation(path="research/round-251/raw/phasec-controls.json"):
    raw = json.loads(Path(path).read_text())
    rows = []
    for r in raw["rows"]:
        comp = r["components"]
        source = comp["source_payload"]
        rows.append({
            "arm": r["name"],
            "complete_bytes": r["archive_bytes"],
            "source_only_bytes": source,
            "index_only_bytes": r["archive_bytes"] - source,
            "components": comp,
            "correct": r["correct"],
        })
    rows.sort(key=lambda r: r["complete_bytes"])
    return {"source": path, "rows": rows,
            "note": "index_only = complete - source_payload; no arm is compared "
                    "outside its functionality class"}


def main():
    out = {"round": 268, "r249": r249_accounting(), "r250": r250_separation()}
    path = Path("research/round-268/raw/r268-accounting.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=2) + "\n")
    for r in out["r249"]["kinds"]["exact"]:
        print(f'{r["layout"]:>18} {r["archive_bytes"]:>9} depth={r["max_depth"]} '
              f'mean_read={r["mean_read_bytes"]:.1f}')
    for r in out["r250"]["rows"]:
        print(f'{r["arm"]:>22} complete={r["complete_bytes"]:>9} '
              f'index={r["index_only_bytes"]:>9} source={r["source_only_bytes"]:>9}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
