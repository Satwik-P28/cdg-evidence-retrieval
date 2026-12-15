import hashlib,os,unittest,tempfile
from pathlib import Path
from unittest.mock import patch
from scripts.strict_evidence_integrity import verify
def digest(b):return hashlib.sha256(b).hexdigest()
class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
        self.commit="a"*40;self.files={"commit.txt":(self.commit+"\n").encode(),"PROTOCOL.md":b"frozen protocol\n","nested/result.json":b"{}\n"}
        for name,b in self.files.items():
            p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        self.manifest()
    def manifest(self):
        (self.root/"SHA256SUMS").write_text("".join(digest(b)+"  "+n+"\n" for n,b in sorted(self.files.items())))
    def reject(self):
        with self.assertRaises((ValueError,OSError,UnicodeError)):verify(self.root)
    def test_complete(self):
        x=verify(self.root,self.commit,digest(self.files["PROTOCOL.md"]),["nested/result.json"])
        self.assertEqual(x["files"],3);self.assertEqual(x["bytes"],sum(map(len,self.files.values())))
    def test_unlisted_file(self):
        (self.root/"unlisted").write_text("hidden");self.reject()
    def test_missing_file(self):
        (self.root/"nested/result.json").unlink();self.reject()
    def test_digest_mismatch(self):
        (self.root/"nested/result.json").write_text("changed");self.reject()
    def test_duplicate(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text()+digest(self.files["commit.txt"])+"  ./commit.txt\n");self.reject()
    def test_traversal(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text()+digest(b"x")+"  ../x\n");self.reject()
    def test_absolute(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text()+digest(b"x")+"  /tmp/x\n");self.reject()
    def test_self_reference(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text()+digest(b"x")+"  SHA256SUMS\n");self.reject()
    def test_symlink_file(self):
        (self.root/"alias").symlink_to(self.root/"commit.txt");self.reject()
    def test_symlink_dir(self):
        (self.root/"alias").symlink_to(self.root/"nested",target_is_directory=True);self.reject()
    def test_hardlink(self):
        os.link(self.root/"commit.txt",self.root/"alias");self.reject()
    def test_fifo(self):
        os.mkfifo(self.root/"fifo");self.reject()
    def test_invalid_hash(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text().replace(digest(self.files["commit.txt"]),"x"*64));self.reject()
    def test_empty_manifest(self):
        (self.root/"SHA256SUMS").write_text("");self.reject()
    def test_wrong_commit(self):
        with self.assertRaises(ValueError):verify(self.root,"b"*40)
    def test_wrong_protocol(self):
        with self.assertRaises(ValueError):verify(self.root,expected_protocol="b"*64)
    def test_required_missing(self):
        with self.assertRaises(ValueError):verify(self.root,required=["missing"])
    def test_cap(self):
        with patch("scripts.strict_evidence_integrity.MAX_TOTAL",1):self.reject()
    def test_file_count_cap(self):
        with patch("scripts.strict_evidence_integrity.MAX_FILES",2):self.reject()
    def test_manifest_cap(self):
        with patch("scripts.strict_evidence_integrity.MAX_MANIFEST",8):self.reject()
    def test_invalid_path_separator(self):
        p=self.root/"SHA256SUMS";p.write_text(p.read_text()+digest(b"x")+"  a\\b\n");self.reject()
    def test_scan_error(self):
        with patch("scripts.strict_evidence_integrity.os.scandir",side_effect=PermissionError("denied")):
            self.reject()
    def test_directory_count(self):
        (self.root/"empty").mkdir()
        with patch("scripts.strict_evidence_integrity.MAX_DIRECTORIES",2):
            self.reject()
    def test_directory_depth(self):
        (self.root/"nested"/"deep").mkdir()
        with patch("scripts.strict_evidence_integrity.MAX_DEPTH",1):
            self.reject()
    def test_entry_count(self):
        with patch("scripts.strict_evidence_integrity.MAX_ENTRIES",3):
            self.reject()
    def test_commit_read_bound(self):
        self.files["commit.txt"]=b"x"*42
        (self.root/"commit.txt").write_bytes(self.files["commit.txt"])
        self.manifest()
        with self.assertRaises(ValueError):verify(self.root,self.commit)
if __name__=="__main__":unittest.main()
