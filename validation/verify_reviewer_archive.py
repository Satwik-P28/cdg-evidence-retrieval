"""Fail-closed verification of the reviewer archive, from a clean extraction.

Building a tarball is not evidence that a reviewer can use it. This script builds
the archive, then treats its own output as hostile input:

1. the tarball must exist and its SHA-256 must match the sidecar it ships;
2. every required member must be present;
3. no member may be `.git`, a symlink, an absolute path or a traversal;
4. the digest of every pinned evidence file must be identical inside and outside
   the archive (the copy must not have been "tidied");
5. the extracted copy must then pass its own offline core in place:
   `make -f artifact/Makefile smoke`, with the extracted directory as the root.

Any failure exits nonzero and says which check failed. A partial pass is not a
pass: there is no `--lenient`, and the receipt records `PASS` only when every
check ran and succeeded.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "validation" / "evidence" / "archive-verification.json"

REQUIRED_MEMBERS = [
    "cdg-review/README.md",
    "cdg-review/artifact/Makefile",
    "cdg-review/artifact/requirements.lock",
    "cdg-review/artifact/vendor/sqlite-amalgamation-3450100.zip",
    "cdg-review/artifact/scripts/build_extensions.sh",
    "cdg-review/experiments/round-206/audit.py",
    "cdg-review/experiments/round-206/results-flaskdocs.json",
    "cdg-review/experiments/round-206/results-djangodocs.json",
    "cdg-review/experiments/round-159/results-74364.json",
    "cdg-review/validation/EVIDENCE_REPORT.md",
    "cdg-review/validation/REPRODUCE.md",
    "cdg-review/validation/INDEPENDENT_REVIEW.md",
    "cdg-review/validation/cohort_manifest.json",
    "cdg-review/research/AI_RESEARCH_DISCLOSURE.md",
    "cdg-review/LICENSE-NOTE.md",
    "cdg-review/ANONYMIZATION.md",
]

# Files whose bytes a reviewer will be asked to trust. They are compared by digest,
# which also proves the redaction pass never touched them.
PINNED = [
    "experiments/round-206/results-flaskdocs.json",
    "experiments/round-206/results-djangodocs.json",
    "experiments/round-159/results-74364.json",
    "experiments/round-148/results-74364.json",
    "experiments/round-151/results-74364.json",
    "validation/cohort_manifest.json",
    "artifact/requirements.lock",
    "artifact/vendor/sqlite-amalgamation-3450100.zip",
]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run(cmd, cwd, env=None, timeout=900):
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                       env=env, timeout=timeout)
    return dict(command=[str(c) for c in cmd], cwd=str(cwd), returncode=p.returncode,
                stdout=p.stdout[-8000:], stderr=p.stderr[-8000:])


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--python", default=sys.executable, help="interpreter with the locked deps")
    p.add_argument("--out", type=Path, default=None, help="reuse an existing tarball")
    p.add_argument("--receipt", type=Path, default=RECEIPT)
    a = p.parse_args(argv)

    checks = []
    failures = []

    def check(name, ok, detail):
        checks.append(dict(check=name, ok=bool(ok), detail=detail))
        if not ok:
            failures.append(name)
        return ok

    work = Path(tempfile.mkdtemp(prefix="r238-archive-"))
    try:
        # 1. build (or reuse) the archive and its sidecar digest
        if a.out is None:
            dist = work / "dist"
            build = run([a.python, str(ROOT / "validation" / "make_reviewer_archive.py"),
                         "--out", str(dist), "--json"], ROOT)
            check("archive_build_exit_zero", build["returncode"] == 0, build["stdout"][-1500:])
            tars = sorted(dist.glob("reviewer-archive-*.tar.gz"))
            if not tars:
                check("archive_produced", False, "no tarball in " + str(dist))
                raise SystemExit(1)
            tar_path = tars[-1]
        else:
            tar_path = a.out

        digest = sha256_file(tar_path)
        sidecar = tar_path.with_name(tar_path.name + ".sha256")
        check("archive_exists", tar_path.is_file(), str(tar_path))
        if sidecar.exists():
            recorded = sidecar.read_text().split()[0]
            check("sidecar_matches_tarball", recorded == digest,
                  f"sidecar={recorded} recomputed={digest}")
        else:
            check("sidecar_matches_tarball", False, "missing " + sidecar.name)

        # 2/3. structure: required members, no git, no symlinks, no traversal
        with tarfile.open(tar_path, "r:gz") as tar:
            members = tar.getmembers()
            names = {m.name for m in members}
            missing = [m for m in REQUIRED_MEMBERS if m not in names]
            check("required_members_present", not missing, f"missing={missing}")
            bad = [m.name for m in members if ".git" in m.name.split("/")
                   or m.name.startswith("/") or ".." in m.name.split("/")]
            check("no_git_or_traversal", not bad, f"offending={bad[:5]}")
            links = [m.name for m in members if m.issym() or m.islnk()]
            check("no_links", not links, f"symlinks={links[:5]}")
            tar.extractall(work / "extract")

        tree = work / "extract" / "cdg-review"
        check("extraction_root", tree.is_dir(), str(tree))

        # 4. pinned files are byte-identical inside and outside the archive
        mismatched = []
        for rel in PINNED:
            inside, outside = tree / rel, ROOT / rel
            if not inside.is_file() or not outside.is_file():
                mismatched.append((rel, "absent"))
                continue
            if sha256_file(inside) != sha256_file(outside):
                mismatched.append((rel, "digest differs"))
        check("pinned_files_identical", not mismatched, f"{mismatched}")

        # 5. the extracted copy runs its own offline core, in place
        smoke = run(["make", "-f", "artifact/Makefile", "smoke", f"PY={a.python}"], tree)
        check("extracted_smoke_exit_zero", smoke["returncode"] == 0,
              (smoke["stdout"] + smoke["stderr"])[-2000:])
        check("extracted_smoke_marker", "SMOKE_OK" in smoke["stdout"], "SMOKE_OK not printed")

        receipt = dict(
            archive=str(tar_path.name), sha256=digest,
            archive_bytes=tar_path.stat().st_size,
            extraction=str(tree),
            checks=checks, smoke=smoke,
            verdict="PASS" if not failures else "FAIL",
            failures=failures,
            limits=[
                "This verifies that one sanitized copy builds and audits itself; it is not a "
                "reviewer's judgement and not independent reproduction.",
                "The interpreter supplying pytest/zstandard is the preparation environment's, "
                "not a freshly installed one; the archive ships the hash-locked requirement file "
                "so a reviewer can install it independently.",
                "Corpora are absent from the archive by design, so the extracted copy cannot "
                "re-execute a cohort and this check does not run one.",
            ],
        )
        a.receipt.parent.mkdir(parents=True, exist_ok=True)
        a.receipt.write_text(json.dumps(receipt, indent=2) + "\n")
        print(json.dumps({k: receipt[k] for k in ("verdict", "sha256", "archive_bytes",
                                                  "failures")}))
        for c in checks:
            if not c["ok"]:
                print("ARCHIVE_CHECK_FAILED", c["check"], c["detail"][:300])
        return 0 if not failures else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
