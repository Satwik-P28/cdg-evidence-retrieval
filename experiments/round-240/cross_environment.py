#!/usr/bin/env python3
"""R240 Phase 8: re-execute the artifact outside its development workspace.

The workspace here is a copy of the tree with no Git metadata, no virtual environment
and no prebuilt extension. Everything is compiled from source in that copy with a fresh
interpreter, and the fixture pipeline is run from there. Only deterministic outputs are
compared (fixture digest, ranking, receipts, source reconstruction); timings are
recorded as descriptive measurements and are never required to match.

With no Docker, no second distribution and no ARM64 host available, this is the strongest
cross-environment check this round can execute. A CI workflow definition is included in
the artifact but was not executed here, and it is reported as unexecuted.
"""
import argparse, hashlib, json, os, platform, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "research" / "round-240" / "raw"


def digest(path):
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


def run(cmd, cwd, env=None, timeout=1800):
    start = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                       env={**os.environ, **(env or {})})
    return dict(command=" ".join(cmd), cwd=str(cwd), returncode=p.returncode,
                seconds=round(time.perf_counter() - start, 3),
                stdout_tail=p.stdout.strip().splitlines()[-8:],
                stderr_tail=p.stderr.strip().splitlines()[-8:])


def fingerprint(python):
    def first(cmd):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            return (p.stdout or p.stderr).strip().splitlines()[0]
        except FileNotFoundError:
            return "not installed"
    info = dict(system=platform.system(), release=platform.release(),
                machine=platform.machine(), distro=[l for l in
                                                    Path("/etc/os-release").read_text().splitlines()
                                                    if l.startswith(("PRETTY_NAME", "VERSION_ID"))],
                cpus=os.cpu_count(), cflags=os.environ.get("CFLAGS", ""),
                gcc=first(["gcc", "--version"]), git=first(["git", "--version"]),
                docker=first(["docker", "--version"]), node=first(["node", "--version"]))
    p = subprocess.run([python, "-c",
                        "import sys,sqlite3,platform;print(sys.version.split()[0],"
                        "sqlite3.sqlite_version,platform.python_implementation())"],
                       capture_output=True, text=True, timeout=60)
    info["python"] = p.stdout.strip() or p.stderr.strip().splitlines()[-1]
    try:
        info["memory_bytes"] = int(open("/proc/meminfo").readline().split()[1]) * 1024
    except Exception:
        pass
    return info


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--workdir", type=Path, default=Path("/tmp/r240-env2"))
    args = ap.parse_args()
    work = args.workdir
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    steps = []
    steps.append(run(["rsync", "-a", "--exclude", ".git", "--exclude", ".venv",
                      "--exclude", "corpora", "--exclude", "__pycache__",
                      str(ROOT) + "/", str(work) + "/"], ROOT))
    venv = work / ".venv-fresh"
    steps.append(run([sys.executable, "-m", "venv", str(venv)], work))
    py = str(venv / "bin" / "python")
    steps.append(run([py, "-m", "pip", "install", "-q", "--disable-pip-version-check",
                      "zstandard==0.25.0"], work))
    steps.append(run(["make", "-f", "artifact/Makefile", "clean"], work))
    steps.append(run(["bash", "artifact/scripts/build_extensions.sh"], work,
                     env={"PYTHON": py, "CC": "gcc"}))
    ext = work / "artifact" / "build" / "cdgfts.so"
    bpext = work / "artifact" / "build" / "cdgbp.so"
    fixture = work / "fixture-rebuilt.json"
    steps.append(run([py, "experiments/round-240/reference/gen_fixture.py", "--out", str(fixture)], work))
    prod = work / "production-rebuilt.json"
    steps.append(run([py, "experiments/round-240/reference/production_run.py",
                      "--fixture", str(fixture), "--db", str(work / "production.sqlite"),
                      "--extension", str(ext), "--out", str(prod)], work))

    committed_fixture = ROOT / "research" / "round-240" / "fixtures" / "fixture.json"
    committed_prod = RAW / "production-fixture.json"
    rebuilt = json.loads(prod.read_text()) if prod.exists() else {}
    baseline = json.loads(committed_prod.read_text()) if committed_prod.exists() else {}
    compare_keys = ["archive_bytes", "fixture_sha256", "correlation_id", "rejected"]
    same = {k: (rebuilt.get(k) == baseline.get(k)) for k in compare_keys}
    same["receipts"] = rebuilt.get("receipts") == baseline.get("receipts")
    same["sources"] = rebuilt.get("sources") == baseline.get("sources")
    result = dict(
        round=240, phase=8,
        environment=fingerprint(py),
        source_commit=subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                     capture_output=True, text=True).stdout.strip(),
        working_tree_dirty=bool(subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain"],
                                               capture_output=True, text=True).stdout.strip()),
        extension=dict(path=str(ext), exists=ext.exists(),
                       sha256=digest(ext) if ext.exists() else None,
                       baseline_sha256=(digest(ROOT / "artifact" / "build" / "cdgfts.so")
                                        if (ROOT / "artifact" / "build" / "cdgfts.so").exists()
                                        else None),
                       bold_patch=dict(exists=bpext.exists(),
                                       sha256=digest(bpext) if bpext.exists() else None)),
        fixture=dict(rebuilt_sha256=digest(fixture) if fixture.exists() else None,
                     committed_sha256=digest(committed_fixture) if committed_fixture.exists() else None,
                     identical=(digest(fixture) == digest(committed_fixture))
                     if (fixture.exists() and committed_fixture.exists()) else None),
        deterministic_match=same,
        all_deterministic_outputs_match=all(v for v in same.values() if v is not None),
        steps=steps,
        executed=["fresh tree copy without Git metadata or prebuilt binaries",
                  "fresh interpreter and virtual environment",
                  "C extension rebuilt from source with gcc",
                  "fixture regenerated and compared",
                  "production archive, ranking, receipts and source reconstruction re-run"],
        not_executed=["a second Linux distribution", "a container built from the Dockerfile",
                      "ARM64", "a GitHub-hosted runner (workflow definition included, not run)"],
        timing_note="timings in this file are single-run wall clock and are not compared")
    result["extension"]["sha256_matches_baseline"] = (
        result["extension"]["sha256"] == result["extension"]["baseline_sha256"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: result[k] for k in ("deterministic_match",
                                             "all_deterministic_outputs_match",
                                             "fixture", "extension")}, indent=2))
    for i, s in enumerate(steps):
        print(i, s["returncode"], s["command"][:110])


if __name__ == "__main__":
    main()
