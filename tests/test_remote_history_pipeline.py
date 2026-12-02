import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import collect_remote_histories as collector
import audit_remote_histories as auditor

class RemoteTests(unittest.TestCase):
    def test_exact_replay_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            raw=b"a b a b"
            digest=hashlib.sha256(raw).hexdigest()
            commit="a"*40
            source={"id":"test","repo":"test/test","license":"fixture","tags":["v1"],"paths":["doc.txt"]}
            protocol={"sources":[source],"scope":"development","max_document_bytes":100}
            manifest={"source":source,"scope":"development","revisions":{"v1":commit},
                      "documents":[{"path":"doc.txt","tag":"v1","commit":commit,"sha256":digest,
                      "bytes":len(raw),"url":f"https://raw.githubusercontent.com/test/test/{commit}/doc.txt"}]}
            mf=root/"source.json"
            mf.write_text(json.dumps(manifest))
            out=root/"out"
            out.mkdir()
            (out/(digest+".txt")).write_bytes(raw)
            collector.replay(protocol,"test",mf,out)
            result=auditor.audit(out,"test")
            self.assertGreater(result["histories"][0]["presence_checks"],0)
            (out/(digest+".txt")).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                collector.replay(protocol,"test",mf,out)
            with self.assertRaises(ValueError):
                auditor.audit(out,"test")
            manifest["documents"].append(manifest["documents"][0])
            mf.write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                collector.replay(protocol,"test",mf,out)
