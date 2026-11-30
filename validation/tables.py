"""Generate the evidence tables from raw JSON. No number is typed into prose.

Inputs (all committed or produced by this round's scripts):
    experiments/round-206/results-*.json      integrated four-arm archives + packs
    experiments/round-160/results-*.json      four real Git cohorts
    validation/evidence/audit/FINAL_RESULTS.json
    validation/evidence/reproduction_matrix.json
    validation/evidence/gate2-attempts.json

Outputs:
    validation/tables/*.csv   machine-readable
    validation/tables/paper-tables.tex   booktabs fragment for the manuscript
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "tables"
EVID = ROOT / "validation" / "evidence"


def load(path, default=None):
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        return default
    return json.loads(p.read_text())


def write_csv(name, header, rows):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


def esc(text):
    return str(text).replace("_", r"\_").replace("%", r"\%").replace("&", r"\&")


def r206_rows():
    rows, lat = [], []
    for corpus, rel in (("flaskdocs", "experiments/round-206/results-flaskdocs.json"),
                        ("djangodocs", "experiments/round-206/results-djangodocs.json")):
        d = load(rel)
        if not d:
            continue
        for arm, a in d["integrated"].items():
            rows.append([corpus, d["revisions"], arm, a["total_archive_bytes"],
                         a["source_payload_bytes"], a.get("fts_index_bytes"), a.get("metadata_bytes"),
                         round(a["mean_decode_ratio"], 4), round(a["max_decode_ratio"], 4),
                         round(a["max_activation_ratio"], 4), a["source_checks"], a["rank_checks"]])
        for arm, p in d.get("external_packs", {}).get("policies", {}).items():
            rows.append([corpus, d["revisions"], "pack:" + arm, p["total_archive_bytes"], "", "", "",
                         round(p["decode_amplification"], 4),
                         round(p["max_decode_relative_to_nonempty_request"], 4), "", "", ""])
    return rows


def r160_rows():
    rows = []
    for corpus in ("cpython", "bips", "gitdocs", "k8sdocs"):
        d = load(f"experiments/round-160/results-{corpus}.json")
        if not d:
            continue
        p = d["policies"]
        snap, mr, mq = (p["snapshot_revision"]["total_archive_bytes"],
                        p["marginal_revision"]["total_archive_bytes"],
                        p["marginal_quotient"]["total_archive_bytes"])
        rows.append([corpus, d["revisions"], snap, mr, mq,
                     round(100.0 * (1 - mr / snap), 2), round(100.0 * (1 - mq / mr), 2)])
    return rows


def reproduction_rows():
    m = load(EVID / "reproduction_matrix.json")
    if not m:
        return []
    rows = []
    for r in m["runs"]:
        arms = r.get("arms") or {}
        matched = sum(1 for a in arms.values() if a["total_match"] and a["source_match"] and a["receipt_match"])
        rows.append([r["run_id"], r.get("corpus"), r["verdict"], matched, len(arms),
                     r.get("code_head", "")[:12], str(r.get("code_dirty")), r.get("duration_s")])
    return rows


def audit_rows():
    d = load(EVID / "audit" / "FINAL_RESULTS.json")
    if not d:
        return []
    return [[c["id"], c["tier"], c["status"], c["source"], c.get("path")] for c in d["claims"]]


def gate_rows():
    d = load(EVID / "gate2-attempts.json")
    return [[r["gate"], r["baseline"], r["status"], r.get("note", "")] for r in d["rows"]] if d else []


def main():
    sections = []
    rows = r206_rows()
    if rows:
        write_csv("r206_archives.csv",
                  ["corpus", "revisions", "arm", "complete_bytes", "source_payload_bytes",
                   "fts_index_bytes", "metadata_bytes", "mean_decode", "max_decode",
                   "max_activation", "source_checks", "rank_checks"], rows)
        sections.append((r"R206 complete archives and native Git pack control (bytes).",
                         ["corpus", "revs", "arm", "complete B", "payload B", "mean dec", "max dec"],
                         [[r[0], r[1], r[2], r[3], r[4], r[7], r[8]] for r in rows]))
    rows = r160_rows()
    if rows:
        write_csv("r160_cohorts.csv",
                  ["cohort", "revisions", "snapshot_revision", "marginal_revision",
                   "marginal_quotient", "marginal_vs_snapshot_pct", "quotient_vs_marginal_pct"], rows)
        sections.append((r"R160 four real Git cohorts: complete archive bytes.",
                         ["cohort", "revs", "snap/rev B", "marg/rev B", "marg/quot B",
                          "marg vs snap \\%", "quot vs marg \\%"], rows))
    rows = reproduction_rows()
    if rows:
        write_csv("reproduction.csv",
                  ["run_id", "corpus", "verdict", "arms_matched", "arms", "code_head", "dirty",
                   "duration_s"], rows)
        sections.append((r"Re-executed cohorts versus frozen values.",
                         ["run", "corpus", "verdict", "arms", "code", "dirty"],
                         [[r[0], r[1], r[2], f"{r[3]}/{r[4]}", r[5], r[6]] for r in rows]))
    rows = audit_rows()
    if rows:
        write_csv("audit_claims.csv", ["claim", "tier", "status", "source", "path"], rows)
    rows = gate_rows()
    if rows:
        write_csv("gate_scope.csv", ["gate", "baseline", "status", "note"], rows)

    OUT.mkdir(parents=True, exist_ok=True)
    tex = ["% Generated by validation/tables.py from raw JSON. Do not edit by hand.", ""]
    for caption, header, body in sections:
        tex += [r"\begin{table}[t]", r"\centering", r"\small",
                r"\begin{tabular}{" + "l" * len(header) + "}", r"\toprule",
                " & ".join(esc(h) for h in header) + r" \\", r"\midrule"]
        for row in body:
            tex.append(" & ".join(esc(c) for c in row) + r" \\")
        tex += [r"\bottomrule", r"\end{tabular}",
                r"\caption{" + caption + "}", r"\end{table}", ""]
    (OUT / "paper-tables.tex").write_text("\n".join(tex))
    print(json.dumps(dict(tables=len(sections),
                          files=sorted(p.name for p in OUT.iterdir()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
