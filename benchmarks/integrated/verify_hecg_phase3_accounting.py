"""Separate test implementation for the corrected phase3 accounting contract."""
import hashlib
import itertools
import json
import pathlib
import sys
import zlib
sys.path.insert(0,str(pathlib.Path("benchmarks/integrated").resolve()))
import hecg_phase3 as candidate

def digest(data):
    return hashlib.sha256(data).hexdigest()

def framed(items):
    return b"".join(len(item).to_bytes(8,"big")+item for item in items)

def ident(title,ss):
    return digest(framed([b"hecg-sentence-v1",bytes.fromhex("e3da074df24e8369009918aa5cdbdd254dadcde4c63f7569d36afd6f2268caa8"),title.encode(),*ss]))

def expected(docs,keys,shared):
    keys=set(keys)
    if not keys:return 0
    generation=digest(framed([bytes.fromhex(i) for i in sorted(docs)]))
    # Derive lengths independently from the public framing contract.
    total=56
    for i,j in keys:
        h=digest(docs[i][1][j])
        tag=digest(framed([b"hecg-receipt-v2",bytes.fromhex(generation),bytes.fromhex(i),j.to_bytes(8,"big"),bytes.fromhex(h)]))
        receipt=json.dumps([generation,i,j,h,tag],ensure_ascii=False,separators=(",",":")).encode()
        total+=8+len(receipt)
    if shared:
        for i in {i for i,j in keys}:
            raw=framed(docs[i][1])
            total+=104+len(str(len(raw)))+len(zlib.compress(raw,6))
    else:
        for i,j in keys:
            raw=docs[i][1][j]
            total+=120+len(str(len(raw)))+len(zlib.compress(raw,6))
    return total

def main():
    docs={}
    for title,ss in [("a",(b"same",b"same",b"")),("b",(b"x"*500,b"y",b"x"*500)),("c",("unicode α".encode(),b"z"*1000))]:
        docs[ident(title,ss)]=(title,ss)
    store=candidate.Store(docs)
    keys=[(i,j) for i,(_,ss) in sorted(docs.items()) for j in range(len(ss))]
    checks=monotone=duplicates=0
    for mask in range(1<<len(keys)):
        selection=[k for n,k in enumerate(keys) if mask>>n&1]
        for shared in (False,True):
            a=store.cost(selection,shared)
            b=expected(docs,selection,shared)
            if a!=b:raise AssertionError((mask,shared,a,b))
            checks+=1
            if store.cost(selection+selection,shared)!=a:raise AssertionError("duplicate")
            duplicates+=1
            for k in keys:
                if k not in selection:
                    if store.cost(selection+[k],shared)<a:raise AssertionError("nonmonotone")
                    monotone+=1
    print(json.dumps(dict(scope="separate reference implementation, synthetic exhaustive accounting, not external reviewer",subsets=1<<len(keys),cost_checks=checks,duplicate_checks=duplicates,monotonicity_checks=monotone),sort_keys=True))
if __name__=="__main__":main()
