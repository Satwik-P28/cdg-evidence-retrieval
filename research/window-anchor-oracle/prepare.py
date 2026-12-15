"""Bounded, exposed-corpus development screen; produces integer codec costs."""
import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
import zstandard as zstd

PINS = {
    "cpython": ("https://github.com/python/cpython.git", "60403a5409ff2c3f3b07dd2ca91a7a3e096839c7"),
    "bips": ("https://github.com/bitcoin/bips.git", "0d99ffd39fdaf75209c43b1f8ec3fbbc23f10814"),
}
SALT = b"cdg-window-oracle-v1:"
def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=180)
def digest(x):
    return hashlib.sha256(x).hexdigest()
def collect(root, corpus, url, pin):
    git(root, "init", "-q")
    git(root, "remote", "add", "origin", url)
    git(root, "fetch", "--quiet", "--depth=400", "--filter=blob:none", "origin", pin)
    head = git(root, "rev-parse", "FETCH_HEAD").decode().strip()
    if head != pin:
        raise ValueError("pin mismatch")
    current = set(git(root, "ls-tree", "-r", "--name-only", pin).decode().splitlines())
    touched = set(git(root, "log", "--first-parent", "--format=", "--name-only", pin).decode().splitlines())
    def eligible(p):
        return (p.startswith("Doc/") and p.endswith(".rst")) if corpus=="cpython" else (p.startswith("bip-") and p.endswith((".mediawiki",".md")))
    paths = sorted((p for p in current & touched if eligible(p)), key=lambda p: digest(SALT+p.encode()))[:24]
    histories, exclusions = [], []
    checks = 0
    for path in paths:
        commits = git(root,"log","--first-parent","--format=%H","-n","15",pin,"--",path).decode().splitlines()
        seq, ids = [], []
        for rev in reversed(list(dict.fromkeys([pin]+commits))):
            # A touched path may not exist at a deletion; reject the entire history.
            try:
                blob=git(root,"rev-parse",f"{rev}:{path}").decode().strip()
                raw=git(root,"cat-file","blob",blob)
            except subprocess.CalledProcessError:
                seq=[]; break
            if not raw or len(raw)>131072:
                seq=[]; break
            if hashlib.sha1(b"blob "+str(len(raw)).encode()+b"\0"+raw).hexdigest()!=blob:
                raise ValueError("Git blob digest mismatch")
            if ids and ids[-1]["blob"]==blob:
                continue
            seq.append(raw)
            ids.append({"commit":rev,"blob":blob,"sha256":digest(raw),"bytes":len(raw)})
        if len(seq)<2:
            exclusions.append({"path":path,"reason":"fewer than two eligible distinct consecutive revisions or missing/oversize blob"})
            continue
        literal=[zstd.ZstdCompressor(level=6).compress(x) for x in seq]
        f=[len(x) for x in literal]
        d=[]
        for t,x in enumerate(seq):
            if zstd.ZstdDecompressor().decompress(literal[t])!=x:
                raise ValueError("literal mismatch")
            checks+=1
            row=[]
            for j,b in enumerate(seq[:t]):
                dictionary=zstd.ZstdCompressionDict(b,dict_type=zstd.DICT_TYPE_RAWCONTENT)
                frame=zstd.ZstdCompressor(level=6,dict_data=dictionary).compress(x)
                if zstd.ZstdDecompressor(dict_data=dictionary).decompress(frame)!=x:
                    raise ValueError("delta mismatch")
                checks+=1
                c=len(frame)
                # Same logical eligibility as R129. Integer ratios avoid rounding ambiguity.
                ok=5*c<=4*f[t] and 2*(f[j]+c)<=3*f[t] and 2*(len(b)+len(x))<=5*len(x)
                row.append(c if ok else None)
            d.append(row)
        histories.append({"corpus":corpus,"path":path,"source_sha256":digest(json.dumps(ids,sort_keys=True,separators=(",",":")).encode()),"identities":ids,"f":f,"d":d})
        if len(histories)==8:
            break
    if not histories:
        raise ValueError(f"no usable histories for {corpus}")
    return histories,{"pin":pin,"examined_paths":len(histories)+len(exclusions),"exclusions":exclusions,"histories":len(histories),"codec_roundtrips":checks}

def main():
    histories, provenance = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for corpus,(url,pin) in PINS.items():
            root=Path(tmp)/corpus;root.mkdir()
            rows,meta=collect(root,corpus,url,pin)
            histories.extend(rows);provenance[corpus]=meta
    print(json.dumps({"provenance":{"corpora":provenance,"zstandard":zstd.__version__,"scope":"exposed development families, not prospective confirmation"},"histories":histories},indent=2))
if __name__=="__main__":
    main()
