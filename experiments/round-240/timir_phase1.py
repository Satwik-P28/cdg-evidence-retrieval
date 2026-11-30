#!/usr/bin/env python3
"""R240 Phase 1: what can and cannot be executed of TimIR in this environment.

Three separate things are recorded, and they are not interchangeable:

1. `build`   -- compiling the pinned upstream backend, with the exact toolchain, in this
                environment. Two JDKs are tried and both outcomes are kept.
2. `component` -- re-derivation of the 576 historical ranking comparisons from the
                committed R140 CI artifact, recounted here by an independent pass over
                the raw per-query records rather than trusting R140's own totals.
3. `lucene`  -- the Lucene-side bytes that the upstream schema would retain for the
                active snapshot at each cutoff, measured by building a real Lucene 8.4.1
                index here. This is a lower bound on TimIR's storage: the MonetDB
                dictionary and postings the service also needs are not measured because
                the service could not be started.

The full historical service (Spring boot + MariaDB + MonetDB) is NOT executed: this
environment has no Docker, no MariaDB and no MonetDB, and no root to install them.
That is recorded as a status, never as a failure of the baseline or as a result.
"""
import argparse, hashlib, json, os, platform, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RAW = ROOT / "research" / "round-240" / "raw"
for d in ("round-131", "round-132", "round-120", "round-119", "round-116"):
    sys.path.insert(0, str(ROOT / "experiments" / d))
import budget_archive as ba  # noqa: E402

JAVA_HOME = Path("/tmp/jdk11")
MVN = Path("/tmp/apache-maven-3.9.9/bin/mvn")
LUCENE = Path.home() / ".m2" / "repository" / "org" / "apache" / "lucene"


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def toolchain():
    out = {}
    for key, cmd in (("jdk11", [str(JAVA_HOME / "bin" / "java"), "-version"]),
                     ("maven", [str(MVN), "-v"]),
                     ("gcc", ["gcc", "--version"]),
                     ("docker", ["docker", "--version"]),
                     ("monetdb", ["mclient", "--version"])):
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=60,
                               env={**os.environ, "JAVA_HOME": str(JAVA_HOME)})
            out[key] = dict(cmd=" ".join(cmd), returncode=p.returncode,
                            first_lines=(p.stdout or p.stderr).strip().splitlines()[:3])
        except FileNotFoundError:
            out[key] = dict(cmd=" ".join(cmd), returncode=None, first_lines=["not installed"])
    out["platform"] = dict(system=platform.system(), release=platform.release(),
                           machine=platform.machine(), libc=list(platform.libc_ver()),
                           distro=Path("/etc/os-release").read_text().splitlines()[:3])
    out["python"] = sys.version.split()[0]
    return out


def build_evidence():
    """Report the two build attempts that were run by hand; the logs are committed."""
    jar = Path("/tmp/TimIR/backend/target/lucombonet-0.0.1-SNAPSHOT.jar")
    return dict(
        upstream_pin="90df24ba022f18280c30ffcf68fcbd0f4b7685a6",
        command="cd backend && JAVA_HOME=<jdk> mvn -B -DskipTests package",
        jdk17=dict(status="FAILED", stage="compile",
                   reason="Lombok's annotation processor cannot access "
                          "com.sun.tools.javac.processing on JDK 17 (module access)",
                   log="research/round-240/logs/timir-build-jdk17.log"),
        jdk11=dict(status="PASSED", jar_bytes=jar.stat().st_size if jar.exists() else None,
                   jar_sha256=sha_file(jar) if jar.exists() else None,
                   log="research/round-240/logs/timir-build-jdk11.log"),
        root_aggregator_status="FAILED",
        root_aggregator_reason="com.fasterxml.jackson:jackson-base:jar:2.10.3 is pom-only and the "
                               "aggregator resolves it as a jar dependency; upstream CI builds the "
                               "backend module directly, which resolves",
        full_service=dict(status="NOT_EXECUTED",
                          reason="Spring boot service needs MariaDB (JDBC) and MonetDB; no Docker, "
                                 "no MariaDB, no MonetDB and no root in this environment",
                          required_components=["spring.datasource.url=jdbc:mysql://...",
                                               "db_url=jdbc:monetdb://.../demo"],
                          recorded_ci_digest="monetdb/monetdb@sha256:a71e6e8c8402beadc51aebf944b465ee5b185c7ae4a9e6808b5d9133ee921786"))


def recount_component():
    """Recount R140's comparisons from its raw per-query records."""
    paths = sorted((ROOT / "experiments" / "round-140").glob("results-*.json"))
    if not paths:
        return dict(status="MISSING", file="experiments/round-140/results-*.json")
    per = {}
    for path in paths:
        data = json.loads(path.read_text())
        per[data.get("corpus", path.stem)] = data
    total = exact = rep = 0
    corpus_totals = {}
    for corpus, block in (per.items() if isinstance(per, dict) else []):
        if not isinstance(block, dict) or "details" not in block:
            continue
        c_exact = sum(1 for d in block["details"] if d["rank_exact"])
        corpus_totals[corpus] = dict(comparisons=block.get("comparisons"),
                                     recounted_comparisons=len(block["details"]),
                                     rank_exact=c_exact,
                                     repeat_checks=block.get("repeat_checks"),
                                     results_with_md5=sum(1 for d in block["details"]
                                                          if len(d.get("result_name_md5", "")) == 32),
                                     max_score_error=max(d["max_common_score_error"]
                                                         for d in block["details"]))
        total += block.get("comparisons", 0)
        exact += c_exact
        rep += block.get("repeat_checks", 0)
    return dict(status="RECOUNTED",
                file=[p.relative_to(ROOT).as_posix() for p in paths],
                declared_total=total, recounted_exact=exact, recount_checks=rep,
                per_corpus=corpus_totals,
                note="this is a recount of committed evidence, not a new execution")


def events_tsv(corpus, path):
    if corpus in ("cpython", "bips"):
        events, manifest = ba.collect(ROOT / "corpora" / corpus, corpus)
    else:
        import corpus as r206
        events, manifest = r206.collect(corpus, ROOT / "corpora" / "flask")
    import base64
    with path.open("w") as fh:
        for g, (name, i, raw) in enumerate(events, 1):
            fh.write("%d\t%s\t%s\n" % (
                g,
                base64.b64encode(name.encode()).decode(),
                base64.b64encode(raw).decode()))
    return manifest


def lucene_storage(corpus, cutoffs, tmp):
    src = tmp / (corpus + ".tsv")
    events_tsv(corpus, src)
    cp = os.pathsep.join(str(p) for p in (LUCENE / "lucene-core/8.4.1/lucene-core-8.4.1.jar",
                                          LUCENE / "lucene-analyzers-common/8.4.1/lucene-analyzers-common-8.4.1.jar"))
    classes = tmp / "classes"
    classes.mkdir(exist_ok=True)
    subprocess.run([str(JAVA_HOME / "bin" / "javac"), "-cp", cp, "-d", str(classes),
                    str(HERE / "LuceneStorage.java")], check=True)
    out = tmp / ("lucene-" + corpus)
    subprocess.run([str(JAVA_HOME / "bin" / "java"), "-cp", str(classes) + os.pathsep + cp,
                    "LuceneStorage", str(src), str(out), ",".join(map(str, cutoffs))],
                   check=True, capture_output=True, text=True)
    rows = [line.split("\t") for line in (out / "lucene-storage.tsv").read_text().splitlines()[1:]]
    return dict(classpath=[cp.split(os.pathsep)[0], cp.split(os.pathsep)[1]],
                cutoffs=[dict(cutoff=int(a), documents=int(b), index_bytes=int(c)) for a, b, c in rows],
                scope="Lucene segments only; MonetDB dictionary/postings excluded, so this "
                      "understates the upstream system's retained storage")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--corpora", default="cpython,bips")
    args = ap.parse_args()
    result = dict(round=240, phase=1, baseline="TimIR",
                  upstream="https://github.com/MoritzStaudinger/TimIR",
                  pin="90df24ba022f18280c30ffcf68fcbd0f4b7685a6",
                  licence="MIT (upstream LICENSE)",
                  toolchain=toolchain(), build=build_evidence(),
                  component_recount=recount_component(), lucene={})
    for corpus in args.corpora.split(","):
        with tempfile.TemporaryDirectory() as d:
            result["lucene"][corpus] = lucene_storage(corpus, (40, 200, 400), Path(d))
        print("LUCENE", corpus, result["lucene"][corpus]["cutoffs"], flush=True)
    result["capabilities"] = dict(
        result_commitment=dict(present=True,
                               mechanism="MD5 over the concatenation of the result names, hex encoded",
                               file="backend/src/main/java/at/ac/tuwien/lucombonet/Service/Implementation/SearchService.java",
                               line=136,
                               commits_to=["ordered result names"],
                               does_not_commit_to=["scores", "document frequencies",
                                                   "the cutoff itself as a value",
                                                   "source bytes", "the query plan"]),
        source_provenance=dict(present=False,
                               evidence="the only MessageDigest use in backend/src/main/java is the "
                                        "result-name MD5 above; no document content digest is "
                                        "computed or stored"),
        content_archive=dict(present=False,
                             evidence="documents are indexed as non-stored Lucene fields "
                                      "(content TextField with Field.Store.NO) and retrieved from "
                                      "MonetDB; the service stores no verbatim source copy of its own"),
        limits=["capability statements come from reading the pinned source, not from running the service",
                "the Lucene measurement uses upstream's schema and searcher configuration but "
                "not upstream's ingestion pipeline"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"build_jdk11": result["build"]["jdk11"],
                      "recount": {k: v for k, v in result["component_recount"].items()
                                  if k != "per_corpus"}}, indent=2))


if __name__ == "__main__":
    main()
