#!/usr/bin/env python3
"""Development-only controls for temporal delta indexing; no frozen corpus.

A fixed local edit does not determine global phrase document-frequency changes
without sufficient global occurrence information. A unicode61 token may span
a long contiguous alphanumeric run. Native FTS5 clamps nonpositive BM25 IDF.
These are correctness constraints and known baseline semantics, not novelty.
"""
import json
import math
import sqlite3

def phrase_count(body):
    t = body.split()
    return sum(t[i:i+2] == ["a","b"] for i in range(len(t)-1))

def check():
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE VIRTUAL TABLE docs USING fts5(body, tokenize='unicode61')")
        db.execute("CREATE VIRTUAL TABLE vocab USING fts5vocab(docs, instance)")
        def df():
            return db.execute("SELECT count(*) FROM docs WHERE docs MATCH ?", ('"a b"',)).fetchone()[0]
        cases=[]
        for suffix in ("a b", "c d"):
            before="a b "+("q "*1000)+suffix
            after=before[4:]
            counts=(phrase_count(before),phrase_count(after))
            db.execute("DELETE FROM docs")
            db.execute("INSERT INTO docs VALUES(?)",(before,))
            initial=df()
            db.execute("UPDATE docs SET body=?",(after,))
            final=df()
            assert (initial,final)==tuple(int(v>0) for v in counts)
            cases.append({"counts":counts,"local_count_delta":counts[1]-counts[0],"df_delta":final-initial})
        assert cases[0]["counts"]==(2,1) and cases[0]["df_delta"]==0
        assert cases[1]["counts"]==(1,0) and cases[1]["df_delta"]==-1
        db.execute("DELETE FROM docs")
        db.execute("INSERT INTO docs VALUES(?)",("a"*4096,))
        original=db.execute("SELECT length(term),offset FROM vocab ORDER BY offset").fetchall()
        db.execute("UPDATE docs SET body=?",("a"*2048+" "+"a"*2048,))
        split=db.execute("SELECT length(term),offset FROM vocab ORDER BY offset").fetchall()
        assert original==[(4096,0)] and split==[(2048,0),(2048,1)]
        db.execute("DELETE FROM docs")
        db.executemany("INSERT INTO docs VALUES(?)",[("a b",),("a b",),("a b",),("c d",)])
        scores=[r[0] for r in db.execute("SELECT bm25(docs) FROM docs WHERE docs MATCH ?",('"a b"',))]
        raw=math.log((4-3+.5)/(3+.5))
        assert len(scores)==3 and raw<0 and all(abs(x+1e-6)<1e-12 for x in scores)
        # Nontrivial low-DF positive-IDF control, same equal doc lengths.
        rare=[r[0] for r in db.execute("SELECT bm25(docs) FROM docs WHERE docs MATCH ?",('"c d"',))]
        assert len(rare)==1 and abs(rare[0]+math.log(3.5/1.5))<1e-12
        return {"scope":"native FTS5 and synthetic local-edit counterexamples only",
                "sqlite_version":sqlite3.sqlite_version,"zero_crossing_cases":cases,
                "token_original":original,"token_split":split,
                "raw_high_df_idf":raw,"native_high_df_bm25":scores,"native_rare_bm25":rare}
if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
