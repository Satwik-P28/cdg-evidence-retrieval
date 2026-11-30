"""Gate 2 scope matrix and failure log.

A baseline that cannot be executed is reported as NOT_RUN with the probe output
that shows why. Nothing is assigned a zero byte count, no proxy is presented as a
measurement, and no engine's numbers are invented. `--strict` exits nonzero if any
row is NOT_RUN, so a CI job can refuse to call a partial matrix complete.

Rows are either
    EXECUTED     measured in this environment (with the artifact that holds it)
    NOT_RUN      blocked; `probe` records the actual command output
    SCOPE_LIMIT  runnable only under a narrower stated comparison
"""
import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "validation" / "evidence" / "gate2-attempts.json"


def scrub(text):
    """Keep failure evidence usable without carrying local absolute paths."""
    return (text.replace(str(ROOT), "<repo>")
                .replace(str(Path(sys.executable)), "python")
                .replace(sys.executable, "python"))


def probe(cmd):
    """Run a diagnostic command and keep its real output."""
    shown = ["python" if c == sys.executable else c for c in cmd]
    if shutil.which(cmd[0]) is None:
        return dict(command=" ".join(shown), returncode=None,
                    output=f"{cmd[0]}: executable not found")
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    return dict(command=" ".join(shown), returncode=p.returncode,
                output=scrub((p.stdout + p.stderr).strip())[:2000])


def ap_row():
    """The AP row is derived from evidence, never asserted.

    If an R238 AP run captured a result, the cohort is EXECUTED and the row names
    the run. If not, it stays NOT_RUN with the probe that shows what is missing.
    """
    runs = sorted((ROOT / "validation" / "evidence" / "runs").glob("R238-AP-*/result.json"))
    if runs:
        row = json.loads(runs[-1].read_text())
        return dict(gate="1", baseline="AP/NewsEdits 74,364-revision cohort",
                    status="EXECUTED",
                    artifact=str(runs[-1].relative_to(ROOT)),
                    revisions=row.get("revisions"),
                    manifest_sha256=row.get("manifest_sha256"),
                    note="re-acquired upstream, decompressed database matched the frozen "
                         "SOURCE_SHA, then measured; see validation/evidence/ap-acquisition.json")
    return dict(gate="1", baseline="AP/NewsEdits 74,364-revision cohort", status="NOT_RUN",
                artifact="experiments/round-148/151/159 results-74364.json (audited only)",
                probe=probe([sys.executable, str(ROOT / "validation" / "acquire_ap.py"),
                             "--help"]),
                note="no AP database under corpora/ap; run validation/acquire_ap.py first")


def build():
    rows = [
        dict(gate="2.1", baseline="native Git pack depth 1/8/50 (matched R132 schema)",
             status="EXECUTED",
             artifact="experiments/round-206/results-{djangodocs,flaskdocs}.json external_packs; "
                      "fresh rerun in validation/evidence/runs/R237-G1-*",
             note="storage and logical decode measured; entry headers charged; finalized read-only"),
        dict(gate="2.1", baseline="pinned TimIR DAO SQL on MonetDB 11.55.7", status="NOT_RUN",
             artifact="experiments/round-140/results-*.json (historical, audited only)",
             probe=probe([sys.executable, "-c", "import pymonetdb"]),
             note="a MonetDB 11.55.7 server and the pinned upstream checkout are both absent; "
                  "R140's committed component result is audited, not re-executed"),
        dict(gate="2.1", baseline="native Lucene 8.4.1 reference index", status="NOT_RUN",
             artifact="experiments/round-140/NativeReference.java (historical)",
             probe=probe(["java", "-version"]),
             note="no JVM in this image, so neither javac nor the Lucene jars can run"),
        dict(gate="2.2", baseline="WikECD 0.1.1 native compressor/retriever", status="NOT_RUN",
             artifact="experiments/round-135/results-*.json (historical, audited only)",
             probe=probe([sys.executable, "-c", "import WikECD"]),
             note="the WikECD package is not vendored and is not installable offline; R135's "
                  "mostly-literal setting never established a tuned frontier"),
        dict(gate="2.2", baseline="licensed, prospectively frozen Wikipedia revision cohort",
             status="NOT_RUN", artifact=None,
             note="requires a licensed Wikipedia history export that is not present; no selection "
                  "was frozen because the cohort could not be acquired"),
        dict(gate="2.2", baseline="independent Zstandard-6 screens and bounded CDG arms",
             status="EXECUTED", artifact="cohort runs (profile.independent_zstd6_bytes, four arms)"),
        dict(gate="2.3", baseline="24-cell budget sweep (alpha x beta) on R151/R159 schema",
             status="NOT_RUN", artifact=None,
             note="the alpha/beta knobs are not implemented in the frozen R151 writer; a sweep "
                  "would require new code, which this round does not add. No frontier is claimed."),
        dict(gate="0", baseline="container image build by digest", status="NOT_RUN",
             artifact="artifact/Dockerfile, artifact/docker-build-attempt.log",
             probe=probe(["docker", "--version"]),
             note="no Docker CLI or daemon in the verification environment"),
        ap_row(),
        dict(gate="3", baseline="independent human review", status="NOT_RUN",
             artifact="validation/INDEPENDENT_REVIEW.md",
             note="pending; no unaffiliated person has executed the artifact"),
    ]
    return rows


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--print", action="store_true")
    p.add_argument("--strict", action="store_true")
    a = p.parse_args(argv)
    rows = build()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(dict(rows=rows), indent=2) + "\n")
    if a.print:
        for r in rows:
            print(f"{r['status']:<11} {r['gate']:<4} {r['baseline']}")
            if r["status"] != "EXECUTED":
                print(f"            -> {r['note']}")
                if r.get("probe"):
                    print(f"            -> probe: {r['probe']['command']} :: {r['probe']['output'][:160]}")
        counts = {}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        print(json.dumps(counts))
    if a.strict and any(r["status"] == "NOT_RUN" for r in rows):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
