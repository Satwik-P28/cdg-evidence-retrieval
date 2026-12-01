"""R247 exploratory residue certificates: standalone reproduction of executed pilot.
Uses local stdlib files and libzstd. Compare corpus hash before comparing numbers.
"""
import collections, ctypes, ctypes.util, hashlib, json, pathlib, random, re, sys, sysconfig

root = pathlib.Path(sysconfig.get_path("stdlib"))
docs = []
for f in sorted(root.glob("*.py"))[:100]:
    t = re.findall(r"[A-Za-z_][A-Za-z_0-9]*|\d+", f.read_text(errors="replace").lower())
    docs.extend(t[i:i+256] for i in range(0, len(t)-255, 256))
P, inv = [], collections.defaultdict(set)
for i, t in enumerate(docs):
    d = collections.defaultdict(list)
    for j, w in enumerate(t):
        d[w].append(j)
    P.append(d)
    for w in d:
        inv[w].add(i)
rng = random.Random(247)
Q = set()
while len(Q)<600:
    t = docs[rng.randrange(len(docs))]
    n = rng.choice([2,3,4])
    i = rng.randrange(len(t)-n+1)
    Q.add(tuple(t[i:i+n]))
while len(Q)<1200:
    t = docs[rng.randrange(len(docs))]
    n = rng.choice([2,3,4])
    Q.add(tuple(rng.sample(t,n)))
cases = [(q,i) for q in sorted(Q) for i in sorted(set.intersection(*(inv[w] for w in q)))]
oracles = [sum(tuple(docs[i][j:j+len(q)])==q for j in range(257-len(q))) for q,i in cases]
for (q,i),v in zip(cases,oracles):
    assert bool(v)==bool(set(P[i][q[0]]).intersection(*(set(p-j for p in P[i][w]) for j,w in enumerate(q[1:],1))))
lib = ctypes.CDLL(ctypes.util.find_library("zstd"))
for name, args, result in [
    ("ZSTD_compressBound",[ctypes.c_size_t],ctypes.c_size_t),
    ("ZSTD_compress",[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int],ctypes.c_size_t),
    ("ZSTD_decompress",[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.c_size_t],ctypes.c_size_t),
    ("ZSTD_isError",[ctypes.c_size_t],ctypes.c_uint),
    ("ZSTD_versionString",[],ctypes.c_char_p),
]:
    fn=getattr(lib,name); fn.argtypes=args; fn.restype=result

def zstd_roundtrip(x):
    out=ctypes.create_string_buffer(lib.ZSTD_compressBound(len(x)))
    n=lib.ZSTD_compress(out,len(out),x,len(x),3)
    assert not lib.ZSTD_isError(n)
    b=out.raw[:n]
    raw=ctypes.create_string_buffer(len(x))
    k=lib.ZSTD_decompress(raw,len(raw),b,len(b))
    assert k==len(x) and raw.raw==x
    return n

def pack(p,ms):
    a=off=0
    for m in ms:
        v=0
        for j in p: v|=1<<(j%m)
        a|=v<<off
        off+=m
    return a.to_bytes((off+7)//8,"little")

def expand(mask,ms):
    out=0
    for pos in range(256):
        off=0
        ok=True
        for m in ms:
            if not ((mask>>(off+pos%m))&1):
                ok=False
                break
            off+=m
        if ok: out|=1<<pos
    return out

results=[]
for ms in [(),(32,),(13,19),(64,),(29,35),(128,),(61,67),(256,)]:
    B=(sum(ms)+7)//8 if ms else 0
    decoded=[]; zbytes=rawbytes=0
    for d in P:
        payload=b"".join(bytes(p) if not ms or len(p)<=B else pack(p,ms) for w,p in sorted(d.items()))
        rawbytes+=len(payload); zbytes+=zstd_roundtrip(payload)
        off=0; lookup={}
        for w,p in sorted(d.items()):
            dense=bool(ms and len(p)>B)
            n=B if dense else len(p)
            chunk=payload[off:off+n];off+=n
            val=expand(int.from_bytes(chunk,"little"),ms) if dense else sum(1<<j for j in chunk)
            lookup[w]=(val,dense and ms!=(256,))
        assert off==len(payload)
        decoded.append(lookup)
    rejected=exact_positive=fallback=negative_fallback=positive_fallback=upper_total=0
    for (q,i),truth in zip(cases,oracles):
        mask=(1<<(257-len(q)))-1; uncertain=False
        for j,w in enumerate(q):
            a,dense=decoded[i][w]; mask &= a>>j; uncertain |= dense
        ub=mask.bit_count()
        assert ub>=truth and (uncertain or ub==truth)
        upper_total+=ub
        if not ub: rejected+=1
        elif not uncertain: exact_positive+=1
        else:
            fallback+=1; negative_fallback+=truth==0; positive_fallback+=truth>0
    results.append(dict(ms=ms,raw=rawbytes,zstd=zbytes,rejected=rejected,exact_positive=exact_positive,fallback=fallback,negative_fallback=negative_fallback,positive_fallback=positive_fallback,upper_total=upper_total))
print(json.dumps(dict(python=sys.version,zstd=lib.ZSTD_versionString().decode(),corpus_sha256=hashlib.sha256("\n".join(" ".join(t) for t in docs).encode()).hexdigest(),documents=len(docs),queries=len(Q),cases=len(cases),positive=sum(v>0 for v in oracles),results=results),indent=2))
