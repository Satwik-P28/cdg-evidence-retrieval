"""Build a sanitized reviewer archive, and audit it for identity leaks.

The archive is a committed-content snapshot (tracked plus untracked-but-not-ignored
files) with three exclusions: `.git` (never copied), local run evidence under
`validation/evidence/runs/`, and `dist/`. Text files are copied through a redactor
that replaces author identifiers, absolute home/workspace paths and contact
addresses with stable placeholders. Repository files are never modified: the
redaction happens on the copy, and the archive carries the mapping it applied.

Third-party attribution is *not* redacted: licence notices, upstream project names
and DOI/URL references stay exactly as they are. Only the implementing author's
identity is masked, because the reviewer handoff is meant to be judged on content.

Anonymity is verified, not assumed: after writing the tarball the archive is
re-extracted and every file is scanned; a single surviving identifier fails the
build (nonzero) and the offending paths are printed.
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"

# `archive-verification.json` is the receipt this build's own verifier writes; excluding
# it keeps the tarball digest stable whether or not that receipt exists yet.
SKIP_PREFIXES = ("validation/evidence/runs/", "dist/", ".git/",
                 "validation/evidence/archive-verification.json")
SKIP_SUFFIXES = (".so", ".pyc")

# An archive that silently omits one of these is not reviewable, so the build
# aborts instead of producing a smaller tarball that looks complete.
REQUIRED = ("README.md", "artifact/Makefile", "artifact/requirements.lock",
            "artifact/vendor/sqlite-amalgamation-3450100.zip",
            "artifact/scripts/build_extensions.sh",
            "experiments/round-206/audit.py", "validation/EVIDENCE_REPORT.md",
            "validation/REPRODUCE.md", "validation/cohort_manifest.json",
            "research/AI_RESEARCH_DISCLOSURE.md", "LICENSE-NOTE.md")

IDENTITY_PATTERNS = [
    (re.compile(r"Satwik[-A-Za-z0-9_]*"), "author-handle"),
    (re.compile(r"fbe7b88fc3a830283a08277382"), "local-chat-id"),
    (re.compile(r"/home/[A-Za-z0-9_.-]+"), "home-path"),
    (re.compile(r"/workspace/chats/[A-Za-z0-9_-]+"), "workspace-path"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "email"),
]
TEXT_SUFFIXES = {".md", ".json", ".py", ".c", ".h", ".sh", ".txt", ".tex", ".csv",
                 ".svg", ".java", ".js", ".yml", ".yaml", ".toml", ".cfg", ".lock", ""}


def tracked_files():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--cached", "--others",
                          "--exclude-standard", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def is_text(path):
    if path.suffix.lower() not in TEXT_SUFFIXES and path.name not in ("Makefile", ".gitignore",
                                                                     ".dockerignore"):
        return False
    try:
        path.read_bytes().decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def redact(text, rel, applied):
    for pattern, label in IDENTITY_PATTERNS:
        for m in set(pattern.findall(text)):
            applied.setdefault(label, {}).setdefault(m, dict(original=m, placeholder=f"<{label.upper()}>",
                                                            files=[]))
            applied[label][m]["files"] = sorted(set(applied[label][m]["files"] + [rel]))[:5]
            text = text.replace(m, f"<{label.upper()}>")
    return text


def build(out_dir):
    applied = {}
    files = [p for p in tracked_files()
             if not p.startswith(SKIP_PREFIXES) and not p.endswith(SKIP_SUFFIXES)]
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "archive"
        count = 0
        for rel in files:
            src = ROOT / rel
            if not src.is_file():
                continue
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if is_text(src):
                dst.write_text(redact(src.read_text(), rel, applied), encoding="utf-8")
            else:
                shutil.copyfile(src, dst)
            count += 1
        notes = stage / "ANONYMIZATION.md"
        lines = ["# Anonymization applied to this copy", "",
                 "The original repository keeps the author's provenance. This reviewer copy",
                 "replaces identity-bearing strings with fixed placeholders so the content can be",
                 "judged without them. No evidence file, measurement or attribution was edited;",
                 "only identifiers were masked, consistently within the copy.", "",
                 "| placeholder | distinct values replaced | example files |", "|---|---:|---|"]
        for label, mapping in sorted(applied.items()):
            example = sorted({f for v in mapping.values() for f in v["files"]})[:3]
            lines.append(f"| `<{label.upper()}>` | {len(mapping)} | {', '.join(example)} |")
        lines += ["", "Third-party licences, project names, DOIs and upstream URLs are unchanged.",
                  "No Git metadata, remote URL, commit author identity or local path is included.",
                  "", "This repository was produced with substantial AI-agent assistance; that fact is",
                  "disclosed in research/AI_RESEARCH_DISCLOSURE.md and is not anonymized."]
        notes.write_text("\n".join(lines) + "\n")
        count += 1

        out_dir.mkdir(parents=True, exist_ok=True)
        head = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short=12", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        tar_path = out_dir / f"reviewer-archive-{head}.tar.gz"
        with tarfile.open(tar_path, "w:gz") as tar:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    tar.add(path, arcname=str(Path("cdg-review") / path.relative_to(stage)),
                            recursive=False)
        digest = hashlib.sha256(tar_path.read_bytes()).hexdigest()
        (out_dir / f"reviewer-archive-{head}.tar.gz.sha256").write_text(
            f"{digest}  {tar_path.name}\n")
        (out_dir / "anonymization-map.json").write_text(json.dumps(applied, indent=2) + "\n")
    return tar_path, digest, count


def audit(tar_path, verbose=False):
    """Scan every member, including non-UTF-8 ones.

    A file that is not valid UTF-8 used to be skipped, which made binary files an
    unscanned channel for an identity. They are decoded as latin-1 (a total map
    over bytes) so the byte patterns are still matched, and a member name is
    scanned too. Links and absolute paths are structural failures, not warnings.
    """
    leaks = []
    checked = 0
    with tarfile.open(tar_path, "r:gz") as tar:
        for member in tar.getmembers():
            if member.issym() or member.islnk():
                leaks.append((member.name, "link member"))
                continue
            if member.name.startswith("/") or ".." in member.name.split("/"):
                leaks.append((member.name, "absolute or traversing path"))
                continue
            if not member.isfile():
                continue
            if member.name.startswith("cdg-review/.git/") or "/.git/" in member.name:
                leaks.append((member.name, "git metadata"))
                continue
            data = tar.extractfile(member).read()
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("latin-1")
            checked += 1
            for pattern, label in IDENTITY_PATTERNS:
                for hit in pattern.findall(text):
                    leaks.append((member.name, f"{label}: {hit}"))
                for hit in pattern.findall(member.name):
                    leaks.append((member.name, f"{label} in path: {hit}"))
            if member.size == 0:
                leaks.append((member.name, "empty member"))
    return checked, leaks


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--out", type=Path, default=DIST)
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    missing = [rel for rel in REQUIRED if not (ROOT / rel).is_file()]
    if missing:
        print(json.dumps(dict(archive=None, anonymity="NOT_BUILT", missing_required=missing)))
        for rel in missing:
            print("MISSING_REQUIRED", rel)
        return 2
    tar_path, digest, count = build(a.out)
    checked, leaks = audit(tar_path)
    if checked == 0:
        print(json.dumps(dict(archive=str(tar_path), sha256=digest, anonymity="NOT_VERIFIED")))
        print("NO_TEXT_SCANNED")
        return 2
    try:
        archive_name = str(tar_path.relative_to(ROOT))
    except ValueError:
        # --out outside the repository is legitimate (the verifier builds into a
        # temporary directory); the path is reported as given instead of raising.
        archive_name = str(tar_path)
    result = dict(archive=archive_name, sha256=digest, files=count,
                  text_files_scanned=checked, leaks=leaks,
                  anonymity="PASS" if not leaks else "FAIL")
    if a.json:
        print(json.dumps(result, indent=2))
    print(json.dumps({k: v for k, v in result.items() if k != "leaks"}))
    for name, why in leaks[:20]:
        print("IDENTITY_LEAK", name, why)
    return 0 if not leaks else 1


if __name__ == "__main__":
    sys.exit(main())
