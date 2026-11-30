"""Record one reproduction run as immutable evidence.

Usage:

    python validation/run_record.py --id R237-G1-flask --result <result.json> -- \
        python experiments/round-206/corpus.py --root ... --out ...

Every run directory under validation/evidence/runs/<id>/ contains:

    metadata.json   code SHA, dirty status, environment fingerprint, argv, seeds,
                    dataset/plan SHA, duration, exit code, digests of everything
    stdout.log      captured stdout (UTF-8, undecorated)
    stderr.log      captured stderr
    result.json     copy of the declared result file, if it was produced

Nothing is rewritten after the fact: a second run gets a new id, and the
metadata records the exact command and the digest of every captured byte.
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "validation" / "evidence" / "runs"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def git(*args, cwd=ROOT):
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    return p.stdout.strip()


def sqlite_compile_options():
    db = sqlite3.connect(":memory:")
    try:
        return [row[0] for row in db.execute("PRAGMA compile_options")]
    finally:
        db.close()


def environment(extension):
    gcc = subprocess.run(["cc", "--version"], capture_output=True, text=True)
    meta = dict(
        python=platform.python_version(),
        python_implementation=platform.python_implementation(),
        python_build=sys.version.split()[0],
        sqlite=sqlite3.sqlite_version,
        sqlite_compile_options=sqlite_compile_options(),
        platform=platform.platform(),
        machine=platform.machine(),
        kernel=platform.release(),
        cpu_count=os.cpu_count(),
        git=git("--version", cwd=Path("/")),
        cc=(gcc.stdout.splitlines() or [""])[0] if gcc.returncode == 0 else None,
        cc_version=(gcc.stdout.splitlines()[2].strip() if gcc.returncode == 0
                    and len(gcc.stdout.splitlines()) > 2 else None),
    )
    if extension and Path(extension).exists():
        meta["extension_path"] = str(extension)
        meta["extension_sha256"] = sha256(extension)
    return meta


def dataset_from_result(path):
    """Pull the small set of provenance fields a result file is required to carry."""
    if not path or not Path(path).exists():
        return None
    try:
        d = json.loads(Path(path).read_text())
    except Exception:
        return None
    out = {}
    for k in ("corpus", "revisions", "manifest_sha256", "query_plan_sha256",
              "pin", "dataset", "round"):
        if isinstance(d, dict) and k in d:
            out[k] = d[k]
    if isinstance(d, dict) and "manifest" in d and isinstance(d["manifest"], dict):
        out["manifest"] = {k: d["manifest"].get(k) for k in ("pin", "cutoffs")}
    return out or None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--id", required=True)
    p.add_argument("--result", type=Path)
    p.add_argument("--note", default=None)
    p.add_argument("--seed", default=os.environ.get("CDG_SEED"))
    p.add_argument("cmd", nargs=argparse.REMAINDER)
    a = p.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        p.error("a command is required after --")

    out_dir = RUNS / a.id
    if out_dir.exists():
        p.error(f"run id already exists, refusing to overwrite: {out_dir}")
    out_dir.mkdir(parents=True)

    ext = os.environ.get("CDG_FTS_EXTENSION")
    dirty = git("status", "--porcelain")
    started = datetime.datetime.now(datetime.timezone.utc)
    t0 = time.perf_counter_ns()
    with open(out_dir / "stdout.log", "wb") as out, open(out_dir / "stderr.log", "wb") as err:
        proc = subprocess.run(cmd, stdout=out, stderr=err, env=os.environ.copy())
    duration_ns = time.perf_counter_ns() - t0
    finished = datetime.datetime.now(datetime.timezone.utc)

    result_copy = None
    if a.result and Path(a.result).exists():
        result_copy = out_dir / "result.json"
        shutil.copyfile(a.result, result_copy)

    meta = dict(
        run_id=a.id,
        note=a.note,
        started_utc=started.isoformat(timespec="seconds"),
        finished_utc=finished.isoformat(timespec="seconds"),
        duration_s=round(duration_ns / 1e9, 3),
        exit_code=proc.returncode,
        argv=cmd,
        cwd=str(ROOT),
        seed=a.seed,
        code=dict(
            head=git("rev-parse", "HEAD"),
            branch=git("rev-parse", "--abbrev-ref", "HEAD"),
            full_sha=git("rev-parse", "HEAD^{commit}"),
            dirty=bool(dirty),
            dirty_entries=(dirty.splitlines() if dirty else []),
            describe=git("describe", "--always", "--dirty"),
        ),
        environment=environment(ext),
        inputs=dataset_from_result(a.result),
        stdout=dict(path=f"validation/evidence/runs/{a.id}/stdout.log",
                    bytes=(out_dir / "stdout.log").stat().st_size,
                    sha256=sha256(out_dir / "stdout.log")),
        stderr=dict(path=f"validation/evidence/runs/{a.id}/stderr.log",
                    bytes=(out_dir / "stderr.log").stat().st_size,
                    sha256=sha256(out_dir / "stderr.log")),
        result=(dict(path=f"validation/evidence/runs/{a.id}/result.json",
                     bytes=result_copy.stat().st_size, sha256=sha256(result_copy))
                if result_copy else None),
        exit_status="PASS" if proc.returncode == 0 else "FAIL",
    )
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(json.dumps(dict(run_id=a.id, exit_code=proc.returncode,
                          duration_s=meta["duration_s"], result=meta["result"])))
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
