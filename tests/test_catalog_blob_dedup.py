import hashlib
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from acquire_catalog_shard import acquire

def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()

class CatalogDedupTests(unittest.TestCase):
    def plan(self, ids):
        tags=["a","b","c"]
        return {"source":{"repo":"test/test","id":"test","tags":tags,"paths":["docs/a.txt"]},
                "revisions":{t:chr(97+i)*40 for i,t in enumerate(tags)},
                "scope":"development","rows":[{"path":"docs/a.txt","blob_ids":ids}]}
    def test_repeated_blob_fetched_once_preserves_all_revisions(self):
        a,b=b"first version",b"second version"
        with tempfile.TemporaryDirectory() as tmp, patch("acquire_catalog_shard.urllib.request.urlopen",side_effect=[io.BytesIO(a),io.BytesIO(b)]) as fetch:
            result=acquire(self.plan([blob(a),blob(a),blob(b)]),Path(tmp))
            self.assertEqual(fetch.call_count,2)
            self.assertEqual(len(result["documents"]),3)
            self.assertEqual(result["documents"][0]["sha256"],result["documents"][1]["sha256"])
            self.assertEqual([x["tag"] for x in result["documents"]],["a","b","c"])
            self.assertEqual(result["acquisition"]["avoided_duplicate_fetches"],1)
    def test_wrong_blob_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch("acquire_catalog_shard.urllib.request.urlopen",return_value=io.BytesIO(b"wrong")):
            with self.assertRaisesRegex(ValueError,"Git blob identity mismatch"):
                acquire(self.plan([blob(b"right")]*3),Path(tmp))
