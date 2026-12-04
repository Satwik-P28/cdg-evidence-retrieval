"""HECG phase-one development pilot. No learned-model or held-out claim."""
import argparse, collections, hashlib, json, math, pathlib, re, statistics, struct, time, urllib.request, zlib

URL = "https://huggingface.co/datasets/namlh2004/hotpotqa/resolve/7e54db4656209750ff487f6fdf8e39a66dba136b/hotpot_dev_distractor_v1.json"
DIGEST = "e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8"
SIZE = 61065698
TOKEN = re.compile(r"\w+", re.UNICODE)
ARMS = ("raw_flat", "zlib_flat", "dictionary_flat", "dictionary_route4", "dictionary_route8")

def sha(b):
    return hashlib.sha256(b).hexdigest()

def tokens(s):
    return TOKEN.findall(s.casefold())

def encoded(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()

def pack(parts):
    return b"".join(struct.pack(">Q", len(x)) + x for x in parts)

def docid(title, raw):
    return sha(pack([title.encode(), raw]))

def materialize(records, limit):
    docs, queries = {}, []
    for record in sorted(records, key=lambda r: sha(str(r["_id"]).encode())):
        context = {}
        for title, sentences in record["context"]:
            raw = "".join(sentences).encode("utf-8")
            ident = docid(title, raw)
            context[title] = (ident, len(sentences), raw)
        gold = set()
        for title, i in record["supporting_facts"]:
            if title not in context or not isinstance(i, int) or not 0 <= i < context[title][1]:
                break
            gold.add(context[title][0])
        else:
            if not gold:
                continue
            for title, (ident, _, raw) in context.items():
                docs[ident] = (title, raw)
            queries.append((record["_id"], record["question"], gold))
            if len(queries) == limit:
                break
    if len(queries) != limit:
        raise ValueError("insufficient valid questions")
    return docs, queries

def compress(raw, dictionary):
    if not dictionary:
        return zlib.compress(raw, 6)
    c = zlib.compressobj(6, zdict=dictionary)
    return c.compress(raw) + c.flush()

def restore(blob, dictionary, expected, limit):
    if dictionary:
        d = zlib.decompressobj(zdict=dictionary)
    else:
        d = zlib.decompressobj()
    raw = d.decompress(blob, limit + 1)
    if len(raw) != limit or not d.eof or d.unused_data or d.unconsumed_tail or sha(raw) != expected:
        raise ValueError("invalid frame or source digest")
    return raw

def build(docs):
    ids = sorted(docs, key=lambda i: (docs[i][0].casefold(), i))
    groups = [ids[j:j+16] for j in range(0, len(ids), 16)]
    counts = {i: collections.Counter(tokens(docs[i][0] + " " + docs[i][1].decode())) for i in ids}
    lengths = {i: sum(c.values()) for i, c in counts.items()}
    df = collections.Counter(t for c in counts.values() for t in c)
    avg = sum(lengths.values()) / len(ids) or 1.0
    idf = {t: math.log(1 + (len(ids) - n + .5) / (n + .5)) for t, n in df.items()}
    group_terms, dictionaries, membership, frames = [], [], {}, {}
    for g, members in enumerate(groups):
        group_terms.append(set(t for i in members for t in counts[i]))
        dictionary = b"".join(docs[i][1][:2048] for i in members)[-32768:]
        dictionaries.append(dictionary)
        for i in members:
            membership[i] = g
            frames[i] = compress(docs[i][1], dictionary)
    flat = {i: zlib.compress(docs[i][1], 6) for i in ids}
    meta = {i: [docs[i][0], sha(docs[i][1]), len(docs[i][1])] for i in ids}
    common = pack([zlib.compress(encoded(meta)), zlib.compress(encoded(counts)), zlib.compress(encoded(idf)), encoded(avg)])
    group_meta = pack([encoded(groups), zlib.compress(encoded([sorted(t) for t in group_terms]))])
    raw_store = pack([docs[i][1] for i in ids])
    flat_store = pack([flat[i] for i in ids])
    dict_store = pack([pack(dictionaries), pack([frames[i] for i in ids]), pack([encoded(groups)])])
    routed_store = pack([pack(dictionaries), pack([frames[i] for i in ids]), group_meta])
    order_bytes = len(pack([encoded(ids)]))
    sizes = {"raw_flat": len(raw_store)+len(common)+order_bytes,
             "zlib_flat": len(flat_store)+len(common)+order_bytes,
             "dictionary_flat": len(dict_store)+len(common)+order_bytes}
    sizes.update(dictionary_route4=len(routed_store)+len(common)+order_bytes,
                 dictionary_route8=len(routed_store)+len(common)+order_bytes)
    # Readback of every stored document before timing, including both compressed formats.
    for i in ids:
        expected = meta[i][1]
        n = meta[i][2]
        assert restore(flat[i], b"", expected, n) == docs[i][1]
        assert restore(frames[i], dictionaries[membership[i]], expected, n) == docs[i][1]
    return locals()

def rank(state, question, arm, k=10):
    q = set(tokens(question))
    ids = state["ids"]
    group_count = 0
    fallback = False
    if arm.startswith("dictionary_route"):
        beam = int(arm[-1])
        scored = sorted(range(len(state["groups"])), key=lambda g: (-sum(state["idf"].get(t, 0) for t in sorted(q & state["group_terms"][g])), g))
        selected = scored[:beam]
        ids = [i for g in selected for i in state["groups"][g]]
        group_count = len(selected)
        if len(ids) < min(k, len(state["ids"])):
            ids = state["ids"]
            fallback = True
    def score(i):
        c = state["counts"][i]
        norm = 1.2 * (.25 + .75 * state["lengths"][i] / state["avg"])
        return sum(state["idf"].get(t, 0) * c[t] * 2.2 / (c[t] + norm) for t in sorted(q) if c[t])
    result = sorted(ids, key=lambda i: (-score(i), i))[:k]
    for i in result:
        _, expected, n = state["meta"][i]
        if arm == "raw_flat":
            raw = state["docs"][i][1]
            if sha(raw) != expected:
                raise ValueError("raw source mismatch")
        elif arm == "zlib_flat":
            restore(state["flat"][i], b"", expected, n)
        else:
            restore(state["frames"][i], state["dictionaries"][state["membership"][i]], expected, n)
    return result, len(ids), group_count, fallback

def run(records, limit):
    docs, queries = materialize(records, limit)
    state = build(docs)
    rows = []
    for qi, (qid, question, gold) in enumerate(queries):
        for rep in range(3):
            offset = (qi+rep) % len(ARMS)
            for arm in ARMS[offset:] + ARMS[:offset]:
                t0 = time.perf_counter_ns()
                result, candidates, groups, fallback = rank(state, question, arm)
                elapsed = time.perf_counter_ns() - t0
                rows.append(dict(qid=qid, rep=rep, arm=arm, ns=elapsed, candidates=candidates, groups=groups, fallback=fallback,
                                 complete5=gold.issubset(result[:5]), complete10=gold.issubset(result), result=result))
    for qi in range(0, len(rows), len(ARMS)):
        block = {r["arm"]: r for r in rows[qi:qi+len(ARMS)]}
        if not block["raw_flat"]["result"] == block["zlib_flat"]["result"] == block["dictionary_flat"]["result"]:
            raise ValueError("flat ranking parity")
    summary = {}
    for arm in ARMS:
        subset = [r for r in rows if r["arm"] == arm]
        once = [r for r in subset if r["rep"] == 0]
        summary[arm] = dict(bytes=state["sizes"][arm], median_ns=statistics.median(r["ns"] for r in subset),
                            complete5=sum(r["complete5"] for r in once), complete10=sum(r["complete10"] for r in once),
                            median_candidates=statistics.median(r["candidates"] for r in once), fallbacks=sum(r["fallback"] for r in once))
    return dict(scope="development-only sampled global HotpotQA context pool; document support not answer accuracy; in-memory timing", documents=len(docs), queries=limit, summary=summary, rows=rows)

def smoke():
    records = [{"_id":"a","question":"alpha beta","context":[["A",["alpha beta"]],["B",["beta gamma"]]],"supporting_facts":[["A",0],["B",0]]},
               {"_id":"b","question":"delta","context":[["A",["alpha beta"]],["C",["delta"]]],"supporting_facts":[["C",0]]}]
    r = run(records, 2)
    assert r["documents"] == 3 and len(r["rows"]) == 30
    assert r["summary"]["raw_flat"]["complete10"] == 2
    try:
        restore(zlib.compress(b"x"), b"", sha(b"y"), 1)
    except ValueError:
        pass
    else:
        raise AssertionError("corruption not rejected")
    print("HECG smoke passed")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--output", default="evidence/hecg/results.json")
    args = parser.parse_args()
    smoke()
    if args.smoke:
        return
    with urllib.request.urlopen(URL, timeout=90) as response:
        raw = response.read(SIZE+1)
    if len(raw) != SIZE or sha(raw) != DIGEST:
        raise ValueError("upstream data identity mismatch")
    result = run(json.loads(raw), 128)
    result["dataset_sha256"] = DIGEST
    out = pathlib.Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(encoded(result)+b"\n")
    print(json.dumps({k:v for k,v in result.items() if k != "rows"}, sort_keys=True))

if __name__ == "__main__":
    main()
