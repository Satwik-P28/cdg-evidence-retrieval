"""Frozen external cohort for CDG-FB-003.

The cohort is frozen *before* adaptive models are fitted.  Families are split
by repository, never by random revision rows from the same history:

``development``   this repository's documentation at a pinned commit
``validation``    bitcoin/bips at a pinned commit
``confirmation``  python/peps and rust-lang/rfcs at pinned commits

The confirmation families are never read while selecting a model, threshold or
representation policy.  Every loaded revision is checked against the digest in
the frozen manifest; a changed blob, missing commit or overlapping source hash
raises instead of silently replacing the cohort.

Acquisition (the clones stay outside version control)::

    git clone --filter=blob:limit=300k --depth 80 \
        https://github.com/python/peps .scratch-pinned/peps
    git -C .scratch-pinned/peps fetch --deepen=1500 --filter=blob:limit=300k origin
    git clone --filter=blob:limit=300k --depth 80 \
        https://github.com/rust-lang/rfcs .scratch-pinned/rfcs
    git clone --filter=blob:limit=300k --depth 40 \
        https://github.com/bitcoin/bips .scratch-pinned/bips

``CDG_PEPS_REPO``, ``CDG_RFCS_REPO`` and ``CDG_BIPS_REPO`` override the clone
locations.  Only text blobs are read; sources are not redistributed.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Sequence

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))

from corpus import Corpus, Revision, _active_keys, _queries, _revision  # noqa: E402

MANIFEST_VERSION = 1
MAX_DOCUMENT_BYTES = 128 * 1024

FAMILIES = {
    "dev_docs": {
        "split": "development",
        "domain": "software documentation",
        "source": "repository",
        "base_commit": "44c86326af2a8c2fea1b73f6a412e041bc7c8d86",
        "paths": (
            "docs/methodology.md",
            "research-governance/README.md",
            "docs/research-decisions.md",
            "README.md",
        ),
        "max_revisions": 8,
        "seed": 20261210,
    },
    "bips": {
        "split": "validation",
        "domain": "bitcoin improvement proposals",
        "source": "bitcoin/bips",
        "repo_env": "CDG_BIPS_REPO",
        "repo_default": ".scratch-pinned/bips",
        "paths": (
            "bip-0001.mediawiki",
            "bip-0002.mediawiki",
            "bip-0016.mediawiki",
            "bip-0141.mediawiki",
        ),
        "max_revisions": 8,
        "seed": 20261211,
    },
    "peps": {
        "split": "confirmation",
        "domain": "python enhancement proposals",
        "source": "python/peps",
        "repo_env": "CDG_PEPS_REPO",
        "repo_default": ".scratch-pinned/peps",
        "paths": (
            "peps/pep-0008.rst",
            "peps/pep-0020.rst",
            "peps/pep-0484.rst",
            "peps/pep-0572.rst",
        ),
        "max_revisions": 40,
        "seed": 20261212,
    },
    "rfcs": {
        "split": "confirmation",
        "domain": "rust language requests for comments",
        "source": "rust-lang/rfcs",
        "repo_env": "CDG_RFCS_REPO",
        "repo_default": ".scratch-pinned/rfcs",
        "paths": (
            "text/3923-cargo-min-publish-age.md",
            "text/4016-registry-crate-unavailability.md",
            "text/3892-complex-numbers.md",
            "text/3875-build-std-explicit-dependencies.md",
        ),
        "max_revisions": 25,
        "seed": 20261213,
    },
}


def _git(repo: Path, *args: str, binary: bool = False):
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=not binary,
    )
    return completed.stdout


def _history(
    name: str,
    *,
    repo: Path,
    base_commit: str,
    paths: Sequence[str],
    max_revisions: int,
    seed: int,
) -> Corpus:
    revisions: list[Revision] = []
    provenance: dict = {
        "kind": "frozen_external_git",
        "family": name,
        "repository": str(repo),
        "base_commit": base_commit,
        "files": {},
    }
    for path in paths:
        log = _git(repo, "log", "--format=%H", base_commit, "--", path).splitlines()
        commits = [line for line in log if line.strip()][:max_revisions]
        commits.reverse()
        entries = []
        for commit in commits:
            completed = subprocess.run(
                ["git", "-C", str(repo), "show", f"{commit}:{path}"],
                capture_output=True,
            )
            if completed.returncode != 0 or len(completed.stdout) > MAX_DOCUMENT_BYTES:
                continue
            revision = _revision(f"{name}:{path}", commit[:12], completed.stdout)
            revisions.append(revision)
            entries.append(
                {
                    "commit": commit,
                    "revision_id": revision.revision_id,
                    "sha256": revision.digest,
                    "bytes": len(revision.source),
                    "tokens": len(revision.tokens),
                }
            )
        if entries:
            provenance["files"][path] = entries
    if not revisions:
        raise RuntimeError(f"no history available for {name} at {base_commit}")
    active = _active_keys(revisions)
    return Corpus(
        name=name,
        revisions=tuple(revisions),
        active=active,
        queries=_queries(revisions, active, seed),
        provenance=provenance,
    )


def _repository(spec: dict) -> Path:
    if spec["source"] == "repository":
        return ROOT
    return Path(os.environ.get(spec["repo_env"], ROOT / spec["repo_default"]))


def load_family(name: str) -> Corpus:
    spec = FAMILIES[name]
    repo = _repository(spec)
    if not repo.exists():
        raise RuntimeError(f"{name}: repository not found at {repo}; see cohort.py")
    base = spec.get("base_commit")
    if base is None:
        base = _git(repo, "rev-parse", "HEAD").strip()
    try:
        _git(repo, "cat-file", "-e", f"{base}^{{commit}}")
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"{name}: pinned commit {base} is not present in {repo}"
        ) from exc
    return _history(
        name,
        repo=repo,
        base_commit=base,
        paths=spec["paths"],
        max_revisions=spec["max_revisions"],
        seed=spec["seed"],
    )


def _corpus_record(corpus: Corpus) -> dict:
    return {
        "name": corpus.name,
        "split": FAMILIES[corpus.name]["split"],
        "domain": FAMILIES[corpus.name]["domain"],
        "source": FAMILIES[corpus.name]["source"],
        "base_commit": corpus.provenance["base_commit"],
        "revisions": len(corpus.revisions),
        "documents": len({revision.document_id for revision in corpus.revisions}),
        "active": len(corpus.active),
        "tokens": sum(len(revision.tokens) for revision in corpus.revisions),
        "source_bytes": sum(len(revision.source) for revision in corpus.revisions),
        "queries": list(corpus.queries),
        "query_set_sha256": hashlib.sha256(
            "\n".join(corpus.queries).encode("utf-8")
        ).hexdigest(),
        "provenance": corpus.provenance,
        "revision_digests": [
            {
                "document_id": revision.document_id,
                "revision_id": revision.revision_id,
                "sha256": revision.digest,
                "bytes": len(revision.source),
                "tokens": len(revision.tokens),
            }
            for revision in corpus.revisions
        ],
    }


def freeze(path: Path) -> dict:
    corpora = {name: load_family(name) for name in FAMILIES}
    # Cross-split leakage guard: no exact source bytes or document family may
    # occur in two splits.  Exact phrases may recur naturally; queries are
    # nevertheless assigned to the split in which they first arise.
    by_split: dict[str, set[str]] = {}
    seen_digest: dict[str, str] = {}
    for name, corpus in corpora.items():
        split = FAMILIES[name]["split"]
        digests = by_split.setdefault(split, set())
        for revision in corpus.revisions:
            previous = seen_digest.get(revision.digest)
            if previous is not None and previous != split:
                raise RuntimeError(
                    f"source overlap between {previous} and {split}: {revision.key}"
                )
            seen_digest[revision.digest] = split
            digests.add(revision.digest)
    split_queries: dict[str, set[str]] = {split: set() for split in by_split}
    for name, corpus in corpora.items():
        split_queries[FAMILIES[name]["split"]].update(corpus.queries)
    for split, queries in split_queries.items():
        for other, other_queries in split_queries.items():
            if other != split:
                shared = queries & other_queries
                if shared:
                    # A repeated phrase is not a leak of *histories*, but a
                    # frozen confirmation query must not have been selected by
                    # looking at validation results.  Keep it only in the split
                    # that owns the family; report the overlap.
                    queries.difference_update(shared)
    records = {}
    for name, corpus in corpora.items():
        split = FAMILIES[name]["split"]
        queries = tuple(sorted(split_queries[split] & set(corpus.queries)))
        records[name] = _corpus_record(replace(corpus, queries=queries))
        records[name]["split_queries"] = list(queries)
    manifest = {
        "schema": MANIFEST_VERSION,
        "campaign": "CDG-FB-003",
        "status": "frozen before adaptive model fitting",
        "families": records,
        "splits": {
            split: sorted(name for name in records if FAMILIES[name]["split"] == split)
            for split in ("development", "validation", "confirmation")
        },
        "overlap": {
            "shared_source_digests_across_splits": 0,
            "shared_queries_removed": {
                split: len(set().union(*[
                    set(corpora[name].queries) for name in corpora
                    if FAMILIES[name]["split"] == split
                ])) - len(split_queries[split])
                for split in split_queries
            },
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def load_frozen(name: str, manifest_path: Path) -> Corpus:
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    if manifest.get("campaign") != "CDG-FB-003":
        raise RuntimeError("not a CDG-FB-003 cohort manifest")
    record = manifest["families"][name]
    spec = FAMILIES[name]
    corpus = _history(
        name,
        repo=_repository(spec),
        base_commit=record["base_commit"],
        paths=spec["paths"],
        max_revisions=spec["max_revisions"],
        seed=spec["seed"],
    )
    if corpus.provenance["base_commit"] != record["base_commit"]:
        raise RuntimeError(f"{name}: checkout does not match the frozen base commit")
    expected = {
        (item["document_id"], item["revision_id"]): item
        for item in record["revision_digests"]
    }
    actual = {(revision.document_id, revision.revision_id): revision for revision in corpus.revisions}
    if set(expected) != set(actual):
        raise RuntimeError(f"{name}: revision set differs from the frozen manifest")
    for key, item in expected.items():
        revision = actual[key]
        if revision.digest != item["sha256"] or len(revision.source) != item["bytes"]:
            raise RuntimeError(f"{name}: source digest changed for {key}")
    queries = tuple(record["queries"])
    return replace(corpus, queries=queries)


def main(argv: Sequence[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    manifest = freeze(args.out)
    print(
        json.dumps(
            {
                "manifest": str(args.out),
                "splits": manifest["splits"],
                "revisions": {
                    name: record["revisions"] for name, record in manifest["families"].items()
                },
                "tokens": {
                    name: record["tokens"] for name, record in manifest["families"].items()
                },
                "queries": {
                    name: len(record["split_queries"]) for name, record in manifest["families"].items()
                },
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
