"""HECG phase 2: exact lexical pruning and charged dictionary admission."""
import argparse
import hashlib
import json
import math
import pathlib
import sqlite3
import statistics
import tempfile
import time
import urllib.request
import zlib
import hecg_phase1 as p

def score_term(s, i, t):
    c = s["counts"][i][t]
    if not c:
        return 0.0
    norm = 1.2 * (.25 + .75 * s["lengths"][i] / s["avg"])
    return s["idf"].get(t, 0) * c * 2.2 / (c + norm)

def maxima(s):
    out = []
    for members in s["groups"]:
        m = {}
        for i in members:
            for t in s["counts"][i]:
                m[t] = max(m.get(t, 0.0), score_term(s, i, t))
        out.append(m)
    return out

def bound(m, q):
    result = 0.0
    for t in q:
        result = math.nextafter(result + m.get(t, 0.0), math.inf)
    return result

def route(s, m, question, k=10):
    q = sorted(set(p.tokens(question)))
    groups = sorted(((bound(x, q), g) for g, x in enumerate(m)),
                    key=lambda x: (-x[0], x[1]))
    top = []
    visited = 0
    for upper, g in groups:
        if len(top) >= k and upper < -top[-1][0]:
            break
        for i in s["groups"][g]:
            top.append((-sum(score_term(s, i, t) for t in q if s["counts"][i][t]), i))
            visited += 1
        top = sorted(top)[:k]
    ids = [i for _, i in top]
    restore_selected(s, ids)
    return ids, visited

def restore_selected(s, ids):
    for i in ids:
        _, digest, n = s["meta"][i]
        p.restore(s["flat"][i], b"", digest, n)

def storage(s):
    # Dictionary choice includes mode byte, length framing, compressed dictionary,
    # frame payloads, and an explicit ordered ID map for the dictionary alternative.
    # The flat comparator uses the same global ID order and length-framed frames.
    selected = 0
    wire = []
    raw_wire = []
    independent = []
    for g, members in enumerate(s["groups"]):
        flat = p.pack([s["flat"][i] for i in members])
        independent.append(flat)
        base = b"F" + flat
        dictionary = s["dictionaries"][g]
        raw_wire.append(b"R" + p.pack([dictionary, p.encoded(members),
                                       p.pack([s["frames"][i] for i in members])]))
        compressed_dictionary = zlib.compress(dictionary, 6)
        grouped = b"D" + p.pack([compressed_dictionary,
                        p.encoded(members), p.pack([s["frames"][i] for i in members])])
        if len(grouped) < len(base):
            selected += 1
            recovered = zlib.decompress(compressed_dictionary)
            for i in members:
                _, h, n = s["meta"][i]
                assert p.restore(s["frames"][i], recovered, h, n) == s["docs"][i][1]
            wire.append(grouped)
        else:
            wire.append(base)
    common = len(s["common"]) + len(p.pack([p.encoded(s["ids"])]))
    # The adaptive representation has an outer group framing and explicit group
    # membership; charge even if all groups choose flat. No persistent reader claim.
    adaptive = len(p.pack(wire)) + len(p.encoded(s["groups"])) + common
    return {"flat_total_bytes": s["sizes"]["zlib_flat"],
            "adaptive_total_bytes": adaptive,
            "raw_prefix_total_bytes": len(p.pack(raw_wire)) + len(p.encoded(s["groups"])) + common,
            "adaptive_groups": selected, "groups": len(wire),
            "source_layout_only": len(p.pack(wire)),
            "scope": "serialized layout accounting; no persisted random-access reader"}

def native_create(s, path):
    db = sqlite3.connect(path)
    db.execute("CREATE VIRTUAL TABLE ft USING fts5(title, body, content='')")
    db.executemany("INSERT INTO ft(rowid,title,body) VALUES(?,?,?)",
        ((j+1, s["docs"][i][0], s["docs"][i][1].decode()) for j,i in enumerate(s["ids"])))
    db.commit()
    return db

def native_rank(s, db, question, k=10):
    q = sorted(set(p.tokens(question)))
    query = " OR ".join('"' + t.replace('"','""') + '"' for t in q)
    ids = [s["ids"][row[0]-1] for row in db.execute(
        "SELECT rowid FROM ft WHERE ft MATCH ? ORDER BY bm25(ft), rowid LIMIT ?",
        (query, k))] if query else []
    # Native FTS can omit zero-match documents. Fill by stable ID for equal k.
    chosen = set(ids)
    if len(ids) < k:
        ids.extend(i for i in sorted(s["ids"]) if i not in chosen)
    ids = ids[:k]
    restore_selected(s, ids)
    return ids

def run(records, limit):
    docs, queries = p.materialize(records, limit)
    s = p.build(docs)
    m = maxima(s)
    # Descriptor representation, including group mapping, is explicitly charged.
    sidecar = len(p.pack([zlib.compress(p.encoded(m)), p.encoded(s["groups"])]))
    rows = []
    with tempfile.TemporaryDirectory() as td:
        path = pathlib.Path(td) / "index.sqlite"
        db = native_create(s, path)
        native_bytes = path.stat().st_size
        for j, (qid, question, gold) in enumerate(queries):
            for rep in range(3):
                arms = ["flat", "safe_route", "fts5"]
                offset = (j+rep) % 3
                block = {}
                for arm in arms[offset:] + arms[:offset]:
                    start = time.perf_counter_ns()
                    if arm == "flat":
                        result, n, _, _ = p.rank(s, question, "zlib_flat")
                    elif arm == "safe_route":
                        result, n = route(s, m, question)
                    else:
                        result, n = native_rank(s, db, question), None
                    elapsed = time.perf_counter_ns() - start
                    row = dict(qid=qid, rep=rep, arm=arm, ns=elapsed,
                               candidates=n, complete10=gold.issubset(result), result=result)
                    rows.append(row)
                    block[arm] = result
                if block["flat"] != block["safe_route"]:
                    raise AssertionError("safe-route ranking mismatch: " + str(qid))
        db.close()
    summary = {}
    for arm in ("flat", "safe_route", "fts5"):
        subset = [r for r in rows if r["arm"] == arm]
        times = sorted(r["ns"] for r in subset)
        once = [r for r in subset if r["rep"] == 0]
        candidates = [r["candidates"] for r in once if r["candidates"] is not None]
        summary[arm] = dict(median_ns=statistics.median(times),
                            p95_ns=times[math.ceil(.95*len(times))-1],
                            complete10=sum(r["complete10"] for r in once),
                            median_candidates=statistics.median(candidates) if candidates else None)
    return dict(scope="exposed development pool; warm in-memory scoring, native SQLite file; not end-to-end QA",
                queries=limit, documents=len(docs), exact_ranking_checks=limit*3,
                route_sidecar_bytes=sidecar, fts5_index_bytes=native_bytes,
                storage=storage(s), summary=summary, rows=rows)

def smoke():
    records = [{"_id":str(i), "question": "alpha" if i%2 else "no_match",
                "context":[[str(i), ["alpha beta" if i%2 else "gamma"]]],
                "supporting_facts":[[str(i),0]]} for i in range(34)]
    result = run(records, len(records))
    assert result["exact_ranking_checks"] == 102
    assert len(result["rows"]) == 306
    print("HECG phase 2 smoke passed")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--output", default="evidence/hecg/phase2.json")
    args = ap.parse_args()
    smoke()
    if args.smoke:
        return
    with urllib.request.urlopen(p.URL, timeout=90) as response:
        raw = response.read(p.SIZE+1)
    if len(raw)!=p.SIZE or hashlib.sha256(raw).hexdigest()!=p.DIGEST:
        raise ValueError("dataset identity")
    result = run(json.loads(raw), 128)
    result["dataset_sha256"] = p.DIGEST
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(p.encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"}, sort_keys=True))

if __name__ == "__main__":
    main()
