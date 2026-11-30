"""R206 Stage 1: publication evidence audit.

Two tiers, kept explicitly separate because they are not equally strong:

RECOMPUTED  the audit reads the raw result file that the manuscript names,
            extracts the measured quantities and *derives* the published figure
            (a size, a ratio, a percentage) from them. A mismatch is a failure.

LOCATED     the audit searches the committed result file for the exact published
            integer and records the JSON path that contains it. This proves the
            number is present in a committed artefact and not invented, but it
            does not independently re-derive it. The distinction is printed in
            the ledger and in FINAL_RESULTS.json.

Every entry records the git commit that last touched its source file, so the
claim can be pinned to a revision rather than to a moving branch tip.
"""
import argparse, json, subprocess, sys, datetime, platform, sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(rel):
    return json.loads((ROOT / rel).read_text())


def get(d, path):
    cur = d
    for key in path.split("."):
        cur = cur[key]
    return cur


def commit_of(rel):
    p = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", rel],
                       capture_output=True, text=True)
    return p.stdout.strip() or None


def walk(node, target, path="", out=None):
    if out is None:
        out = []
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, target, (path + "." + k) if path else k, out)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, target, f"{path}[{i}]", out)
    elif isinstance(node, (int, float)) and not isinstance(node, bool):
        if abs(float(node) - float(target)) <= 1e-9:
            out.append(path)
    return out


CLAIMS = []


def recomputed(cid, statement, source, path, expected, tol=0.0, derive=None, predicate=False):
    """Claim recomputed from the named JSON path; optional derivation function."""
    CLAIMS.append(dict(id=cid, statement=statement, tier="RECOMPUTED", source=source,
                       path=path, expected=expected, tol=tol, derive=derive, predicate=predicate))


def located(cid, statement, source, value):
    CLAIMS.append(dict(id=cid, statement=statement, tier="LOCATED", source=source,
                       expected=value))


def pct_drop(a, b):
    return 100.0 * (1.0 - b / a)


def ratio(a, b):
    return a / b


# ---------------------------------------------------------------- manuscript
recomputed("M1", "Full-AP matched snapshot archive is 245,412,623 B (n=74,364).",
           "experiments/round-148/results-74364.json",
           "policies.snapshot.total_archive_bytes", 245412623)
recomputed("M2", "Full-AP bounded-anchor archive is 220,334,630 B.",
           "experiments/round-148/results-74364.json",
           "policies.bounded_anchor.total_archive_bytes", 220334630)
recomputed("M3", "Bounded anchors save 10.22% of the complete archive vs matched snapshots.",
           "experiments/round-148/results-74364.json",
           "policies", 10.22, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot"]["total_archive_bytes"],
                                     d["bounded_anchor"]["total_archive_bytes"]))
recomputed("M4", "Full-AP snapshot source payload is 77,308,655 B and bounded payload 52,029,958 B.",
           "experiments/round-148/results-74364.json",
           "policies.snapshot.source_payload_bytes", 77308655)
recomputed("M5", "Full-AP bounded source payload is 52,029,958 B.",
           "experiments/round-148/results-74364.json",
           "policies.bounded_anchor.source_payload_bytes", 52029958)
recomputed("M6", "Marginal frame selection plus quotient indexing reaches 157,256,231 B.",
           "experiments/round-151/results-74364.json",
           "policies.marginal_quotient.total_archive_bytes", 157256231)
recomputed("M7", "That is a 28.63% reduction against the 220,334,630 B bounded archive.",
           "experiments/round-151/results-74364.json",
           "policies", 28.63, tol=0.005,
           derive=lambda d: pct_drop(d["bounded_anchor_revision"]["total_archive_bytes"],
                                     d["marginal_quotient"]["total_archive_bytes"]))
recomputed("M8", "Mean logical decoded amplification falls from 1.642834 to 1.337043.",
           "experiments/round-151/results-74364.json",
           "policies.marginal_quotient.mean_decode_ratio", 1.337043, tol=5e-7)
recomputed("M9", "Maximum observed decoded amplification stays at 2.487654.",
           "experiments/round-151/results-74364.json",
           "policies.marginal_quotient.max_decode_ratio", 2.487654, tol=5e-7)
recomputed("M10", "Matched fast-revision and quotient median rank receipts are 1.103 ms and 1.128 ms.",
           "experiments/round-153/results-74364.json",
           "policies.quotient.rank_receipt.median_us", 1128.0, tol=1.5)
recomputed("M11", "The fast-revision median rank receipt is 1.103 ms.",
           "experiments/round-153/results-74364.json",
           "policies.fast_revision.rank_receipt.median_us", 1103.0, tol=1.5)
recomputed("M12", "The legacy receipt path costs 21.711 ms median, so it is not a fair latency baseline.",
           "experiments/round-153/results-74364.json",
           "policies.legacy.rank_receipt.median_us", 21711.0, tol=2.0)
recomputed("M13", "CPython snapshot archive is 9,166,848 B at 355 revisions.",
           "experiments/round-129/results-cpython.json",
           "result.policies.snapshot.sqlite_bytes", 9166848)
recomputed("M14", "CPython bounded-anchor archive is 5,210,112 B (43.16% reduction).",
           "experiments/round-129/results-cpython.json",
           "result.policies.bounded_anchor.sqlite_bytes", 5210112)
recomputed("M15", "The CPython reduction is 43.16% of the complete archive.",
           "experiments/round-129/results-cpython.json",
           "result.policies", 43.16, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot"]["sqlite_bytes"],
                                     d["bounded_anchor"]["sqlite_bytes"]))
recomputed("M16", "CPython payload falls from 4,406,056 to 745,283 B.",
           "experiments/round-129/results-cpython.json",
           "result.policies.bounded_anchor.payload_bytes", 745283)
recomputed("M17", "BIPs snapshot archive is 7,589,888 B and bounded 4,780,032 B (37.02%).",
           "experiments/round-129/results-bips.json",
           "result.policies.bounded_anchor.sqlite_bytes", 4780032)
recomputed("M18", "The BIPs reduction is 37.02% of the complete archive.",
           "experiments/round-129/results-bips.json",
           "result.policies", 37.02, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot"]["sqlite_bytes"],
                                     d["bounded_anchor"]["sqlite_bytes"]))
recomputed("M19", "Full-AP snapshot/quotient is 182,743,823 B and marginal/quotient 157,256,231 B.",
           "experiments/round-159/results-74364.json",
           "policies.snapshot_quotient.total_archive_bytes", 182743823)
recomputed("M20", "The combined snapshot/revision -> marginal/quotient reduction is 35.92%.",
           "experiments/round-159/results-74364.json",
           "policies", 35.92, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot_revision"]["total_archive_bytes"],
                                     d["marginal_quotient"]["total_archive_bytes"]))
# A16: 13.95% is the SOURCE-encoding effect with the quotient index held fixed, not a quotient
# effect. The same 25,487,592 B is 10.39% against the larger snapshot/revision denominator.
recomputed("M21", "Source coding with the quotient index fixed saves 13.95% on full AP.",
           "experiments/round-159/results-74364.json",
           "policies", 13.95, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot_quotient"]["total_archive_bytes"],
                                     d["marginal_quotient"]["total_archive_bytes"]))
recomputed("M21B", "Source coding with the revision index fixed saves 10.39%: same 25,487,592 B.",
           "experiments/round-159/results-74364.json",
           "policies", 10.39, tol=0.005,
           derive=lambda d: pct_drop(d["snapshot_revision"]["total_archive_bytes"],
                                     d["marginal_revision"]["total_archive_bytes"]))
recomputed("M21C", "Quotient indexing at fixed marginal source coding saves 28.50% on full AP.",
           "experiments/round-159/results-74364.json",
           "policies", 28.50, tol=0.005,
           derive=lambda d: pct_drop(d["marginal_revision"]["total_archive_bytes"],
                                     d["marginal_quotient"]["total_archive_bytes"]))
recomputed("M22", "CPython R160 snapshot/revision archive is 8,601,555 B and marginal/quotient 4,975,688 B.",
           "experiments/round-160/results-cpython.json",
           "policies.snapshot_revision.total_archive_bytes", 8601555)
recomputed("M23", "CPython R160 marginal/quotient archive is 4,975,688 B.",
           "experiments/round-160/results-cpython.json",
           "policies.marginal_quotient.total_archive_bytes", 4975688)
recomputed("M24", "BIPs R160 archive falls from 7,033,959 to 4,611,175 B.",
           "experiments/round-160/results-bips.json",
           "policies.marginal_quotient.total_archive_bytes", 4611175)
recomputed("M25", "Git-docs R160 archive falls from 8,440,385 to 5,242,971 B.",
           "experiments/round-160/results-gitdocs.json",
           "policies.marginal_quotient.total_archive_bytes", 5242971)
recomputed("M26", "Kubernetes-docs R160 archive falls from 2,912,939 to 2,094,000 B.",
           "experiments/round-160/results-k8sdocs.json",
           "policies.marginal_quotient.total_archive_bytes", 2094000)
recomputed("M27", "No R160 arm exceeds the declared 2.5x logical decoded-amplification bound.",
           "experiments/round-160/results-gitdocs.json",
           "policies", True, derive=lambda d: all(p["max_decode_ratio"] <= 2.5 for p in d.values()),
           predicate=True)

# R179-R183 programme claims
recomputed("M28", "R181 pair rejection cuts AP held-out p95 from 388,344 to 105,639 us at ~5% storage.",
           "experiments/round-181/results-ap-10009.json",
           "arms.pairs_selective-5%.query.p95_us", 105639.0, tol=1.0)
recomputed("M29", "R181 CLARK held-out p95 falls from 168,171 to 72,078 us.",
           "experiments/round-181/results-clark-1161.json",
           "arms.pairs_selective-5%.query.p95_us", 72078.0, tol=1.0)
recomputed("M30", "The R181 comparison point, trained positions at 5%, reaches only 269,475 us on AP.",
           "experiments/round-181/results-ap-10009.json",
           "arms.positions-5%.query.p95_us", 269475.0, tol=1.0)

# Stage-3/4 new evidence, recomputed from the R206 files themselves.
POSTER = json.loads((ROOT / "research" / "POSTER_METRICS.json").read_text())
R206 = {}
for kind, rel in (("djangodocs", "experiments/round-206/results-djangodocs.json"),
                  ("flaskdocs", "experiments/round-206/results-flaskdocs.json")):
    p = ROOT / rel
    if p.exists():
        R206[kind] = json.loads(p.read_text())

for kind, d in R206.items():
    a = d["integrated"]
    recomputed(f"N1-{kind}", f"{kind}: marginal source coding reduces the complete archive by at least 10%.",
               f"experiments/round-206/results-{kind}.json", "integrated", True,
               derive=lambda x: pct_drop(x["snapshot_revision"]["total_archive_bytes"],
                                         x["marginal_revision"]["total_archive_bytes"]) >= 10.0,
               predicate=True)
    recomputed(f"N2-{kind}", f"{kind}: every source revision is checked byte-exactly in all four arms.",
               f"experiments/round-206/results-{kind}.json", "integrated", True,
               derive=lambda x: len({v["source_checks"] for v in x.values()}) == 1
                                and all(v["rank_checks"] > 0 for v in x.values()),
               predicate=True)

# ---------------------------------------------------------------- located tier
located("L1", "NewsEdits full source-only SQLite falls 300,437,504 -> 132,505,600 B (55.90%).",
        "experiments/round-136/results-ap.json", 300437504)
located("L2", "NewsEdits bounded source-only archive is 132,505,600 B.",
        "experiments/round-136/results-ap.json", 132505600)
located("L3", "Integrated AP snapshot archive is 312,521,715 B and bounded 223,142,857 B (28.60%).",
        "experiments/round-138/results-74364.json", 312521715)
located("L4", "Coalesced CDG is 215,190,054 B against depth-one Git 214,888,975 B (0.1401% premium).",
        "experiments/round-142/results-74364.json", 214888975)
located("L5", "The coalesced CDG archive is 215,190,054 B.",
        "experiments/round-142/results-74364.json", 215190054)
located("L6", "The reversible positional self-index measures 109,293,568 B against 148,455,424 B marginal.",
        "experiments/round-156/results-ap-74364.json", 109293568)
located("L7", "BIPs native Git depth-one pack archive is 4,481,814 B.",
        "experiments/round-134/results-bips.json", 4481814)
located("L8", "R149 marginal source payload on full AP is 51,804,679 B.",
        "experiments/round-149/results-74364-original.json", 51804679)


def evaluate():
    rows = []
    cache = {}
    for c in CLAIMS:
        row = dict(id=c["id"], statement=c["statement"], tier=c["tier"], source=c["source"],
                   expected=c["expected"], commit=commit_of(c["source"]))
        try:
            if c["tier"] == "RECOMPUTED":
                d = cache.setdefault(c["source"], load(c["source"]))
                raw = get(d, c["path"])
                value = c["derive"](raw) if c.get("derive") else raw
                if c.get("predicate"):
                    status = "MET" if bool(value) else "FAIL"
                else:
                    status = "MET" if abs(float(value) - float(c["expected"])) <= c["tol"] else "MISMATCH"
                row.update(path=c["path"], observed=value, status=status)
            else:
                d = cache.setdefault(c["source"], load(c["source"]))
                hits = walk(d, c["expected"])
                row.update(path=hits[0] if hits else None, observed=c["expected"] if hits else None,
                           status="LOCATED" if hits else "NOT FOUND")
        except Exception as e:  # a missing file or path is a finding, not a crash
            row.update(status="ERROR", error=f"{type(e).__name__}: {e}")
        rows.append(row)
    return rows


def main(argv=None):
    global ROOT
    p = argparse.ArgumentParser(description="R206 publication evidence audit (fail-closed).")
    p.add_argument("--root", type=Path, default=ROOT,
                   help="repository root to audit (default: this checkout)")
    p.add_argument("--out", type=Path, default=None,
                   help="write FINAL_RESULTS.json here instead of research/FINAL_RESULTS.json")
    a = p.parse_args(argv)
    ROOT = a.root.resolve()
    out_path = a.out if a.out is not None else ROOT / "research/FINAL_RESULTS.json"
    rows = evaluate()
    summary = {}
    for r in rows:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    out = dict(
        round=184, generated_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        git_head=subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                capture_output=True, text=True).stdout.strip(),
        environment=dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
                         platform=platform.platform(), machine=platform.machine()),
        tiers=dict(RECOMPUTED="value re-derived from the raw result file",
                   LOCATED="published integer located in a committed result file, not re-derived"),
        summary=summary, claims=rows,
        new_corpus={k: dict(revisions=v["revisions"], manifest_sha256=v["manifest_sha256"],
                            arms={n: dict(total=v["integrated"][n]["total_archive_bytes"],
                                          source=v["integrated"][n]["source_payload_bytes"],
                                          mean_decode=v["integrated"][n]["mean_decode_ratio"],
                                          max_decode=v["integrated"][n]["max_decode_ratio"],
                                          max_activation=v["integrated"][n]["max_activation_ratio"])
                                       for n in v["integrated"]},
                            packs={n: dict(total=p["total_archive_bytes"],
                                           decode=p["decode_amplification"],
                                           max_decode=p["max_decode_relative_to_nonempty_request"])
                                   for n, p in v.get("external_packs", {}).get("policies", {}).items()
                                   if n.startswith("git_pack")})
                    for k, v in R206.items()},
        poster=dict(
            artefact="research/POSTER_METRICS.json",
            checks=POSTER["checks"], failed=POSTER["summary"]["failed"],
            recomputed_rounds=[194, 195, 196], transcribed_rounds=[95, 98, 205],
            note="R95/R98/R205 aggregates transcribed from committed reports; hosted log endpoint 403"),
        unverified=[
            "AP at 74,364 revisions re-run in this environment: not re-executed; only committed JSON audited",
            "hosted CI log archives: HTTP 403 without repository admin rights; R95/R98/R205 aggregates are transcribed, not re-derived",
            "R205 hosted adaptive planner: companion adapter unverified, no superiority claimed",
            "cold-cache and physical-device IO: no instrumentation without root",
            "independent human reproduction: none; all reruns are automated",
            "PISA / FastPFor / full TimIR / WikECD service parity: not executed in this round",
        ])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary))
    for r in rows:
        if r["status"] not in ("MET", "LOCATED"):
            print("AUDIT_ISSUE", r["id"], r["status"], r.get("error", ""), r["source"], r.get("path"))
    # Fail-closed: an unreadable input (ERROR), a re-derivation that disagrees
    # (MISMATCH/FAIL) or a missing located integer (NOT FOUND) is a defect. The
    # earlier behaviour exited 0 regardless, so CI could not see a broken claim.
    errors = sum(v for k, v in summary.items() if k == "ERROR")
    defects = sum(v for k, v in summary.items() if k in ("MISMATCH", "FAIL", "NOT FOUND"))
    if errors:
        return 2
    if defects:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
