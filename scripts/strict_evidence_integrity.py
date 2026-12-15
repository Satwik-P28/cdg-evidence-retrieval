#!/usr/bin/env python3
"""Verify a complete, bounded immutable evidence directory, not scientific truth.
No external dependencies. SHA256SUMS must list every regular file except itself.
Reject paths outside root, symlinks, special files, duplicate entries and extras.
Intended for downloaded untrusted artifacts in credential-free jobs.
"""
from __future__ import annotations
import argparse, hashlib, json, os, re, stat
from pathlib import Path, PurePosixPath

MAX_FILES=4096
MAX_DIRECTORIES=4096
MAX_DEPTH=32
MAX_ENTRIES=8193
MAX_TOTAL=512*1024*1024
MAX_MANIFEST=2*1024*1024
SHA=re.compile(r"[0-9a-f]{64}")
LINE=re.compile(r"([0-9a-f]{64}) [ *](.+)")
COMPONENT=re.compile(r"[A-Za-z0-9_.-]+")
def require(ok,msg):
    if not ok:raise ValueError(msg)
def relative_path(name):
    require(isinstance(name,str) and 0<len(name)<=512,"path length")
    if name.startswith("./"):name=name[2:]
    parts=name.split("/")
    require(all(COMPONENT.fullmatch(p) and p not in (".","..") for p in parts),"unsafe path")
    require(name!="SHA256SUMS","self reference")
    return "/".join(parts)
def regular(p):
    s=p.lstat()
    require(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"not a single-link regular file")
    return s
def hash_file(p,remaining):
    s=regular(p);require(s.st_size<=remaining,"byte cap")
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        first=os.fstat(fd)
        require((first.st_dev,first.st_ino,first.st_size)==(s.st_dev,s.st_ino,s.st_size),"file replaced")
        h=hashlib.sha256();n=0
        with os.fdopen(fd,"rb",closefd=False) as f:
            for b in iter(lambda:f.read(1048576),b""):
                n+=len(b);require(n<=remaining and n<=s.st_size,"file grew");h.update(b)
        end=os.fstat(fd)
        require(n==s.st_size and (first.st_size,first.st_mtime_ns,first.st_ctime_ns)==(end.st_size,end.st_mtime_ns,end.st_ctime_ns),"file changed")
        return h.hexdigest(),n
    finally:os.close(fd)
def bounded_read(p,limit):
    s=regular(p);require(s.st_size<=limit,"read cap")
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
    try:
        first=os.fstat(fd)
        require((first.st_dev,first.st_ino,first.st_size)==(s.st_dev,s.st_ino,s.st_size),"file replaced")
        with os.fdopen(fd,"rb",closefd=False) as f:
            raw=f.read(limit+1)
        end=os.fstat(fd)
        require(len(raw)<=limit and len(raw)==s.st_size and (first.st_size,first.st_mtime_ns,first.st_ctime_ns)==(end.st_size,end.st_mtime_ns,end.st_ctime_ns),"bounded file changed")
        return raw
    finally:os.close(fd)
def verify(root:Path,expected_commit:str|None=None,expected_protocol:str|None=None,required=()):
    root=Path(root);require(stat.S_ISDIR(root.lstat().st_mode),"root not a real directory")
    m=root/"SHA256SUMS";s=regular(m);require(0<s.st_size<=MAX_MANIFEST,"manifest size")
    raw=bounded_read(m,MAX_MANIFEST);require(len(raw)==s.st_size,"manifest changed")
    entries={}
    for line in raw.decode("ascii").splitlines():
        match=LINE.fullmatch(line);require(match is not None,"invalid manifest line")
        h,name=match.groups();name=relative_path(name)
        require(name not in entries,"duplicate path");entries[name]=h
        require(len(entries)<=MAX_FILES,"file count cap")
    require(bool(entries),"empty manifest")
    actual=set()
    pending=[(root,0)]
    directories=1
    visited=0
    while pending:
        base,depth=pending.pop()
        # scandir streams entries and propagates enumeration errors.
        with os.scandir(base) as scan:
            for entry in scan:
                visited+=1;require(visited<=MAX_ENTRIES,"directory entry cap")
                p=Path(entry.path)
                mode=p.lstat().st_mode
                if stat.S_ISDIR(mode):
                    directories+=1
                    require(directories<=MAX_DIRECTORIES,"directory count cap")
                    require(depth<MAX_DEPTH,"directory depth cap")
                    pending.append((p,depth+1))
                else:
                    regular(p)
                    rel=p.relative_to(root).as_posix()
                    if rel=="SHA256SUMS":continue
                    actual.add(relative_path(rel));require(len(actual)<=MAX_FILES,"file count cap")
    require(actual==set(entries),"manifest coverage mismatch")
    require(set(required)<=actual,"required file missing")
    total=0
    for name,h in sorted(entries.items()):
        got,n=hash_file(root/name,MAX_TOTAL-total);require(got==h,"digest mismatch: "+name);total+=n
    if expected_commit is not None:
        require(re.fullmatch("[0-9a-f]{40}",expected_commit) is not None,"invalid commit pin")
        require("commit.txt" in entries and bounded_read(root/"commit.txt",41)==(expected_commit+"\n").encode(),"commit mismatch")
    if expected_protocol is not None:
        require(SHA.fullmatch(expected_protocol) is not None,"invalid protocol pin")
        require(entries.get("PROTOCOL.md")==expected_protocol,"protocol mismatch")
    return {"status":"PASS","files":len(entries),"bytes":total,"manifest_sha256":hashlib.sha256(raw).hexdigest(),
            "expected_commit":expected_commit,"expected_protocol_sha256":expected_protocol,
            "limits":"Structural artifact integrity only. Does not prove truthful results, authorship, independent execution, or resistance to a privileged concurrent writer."}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("directory",type=Path);p.add_argument("--commit");p.add_argument("--protocol-sha256");p.add_argument("--require",action="append",default=[]);a=p.parse_args()
    print(json.dumps(verify(a.directory,a.commit,a.protocol_sha256,a.require),sort_keys=True))
