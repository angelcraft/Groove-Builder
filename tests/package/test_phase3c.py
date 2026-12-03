"""Reviewed C identity/content and reversible diagnostic staging."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from _util import REPO, valid, A10
REPO=Path(REPO)
from groove_package import diag, testkit
from groove_package.diag import DiagSD, DiagError
from groove_package.validator import validate_package

sys.path.insert(0,str(REPO/"tools"))
from make_v0_custom_remix_c import generate

class Phase3C(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        package=self.root/"C.groove"
        generate(package)
        self.data=package.read_bytes()
        self.sd=self.root/"sd";self.sd.mkdir()
        (self.sd/"groove").mkdir()
        (self.sd/"groove/control").write_bytes(b"untouched")
        self.installer=DiagSD(str(self.sd),str(self.root/"inventory"))

    def test_exact_package_roundtrip_without_dev(self):
        self.assertEqual(hashlib.sha256(self.data).hexdigest(),testkit.C_SHA256)
        result=self.installer.install([self.data])
        self.assertEqual(result["packages"][0]["slot"],"A")
        registry=json.loads((self.sd/"groove-diag/slots.json").read_text())
        self.assertEqual(registry["slots"][0]["id"],testkit.C_ID)
        self.assertIsNone(registry["slots"][1]["id"])
        removed=self.installer.uninstall(result["inventory"])
        self.assertTrue(removed["root_removed"])
        self.assertEqual((self.sd/"groove/control").read_bytes(),b"untouched")

    def changed(self, version=None):
        target=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(self.data)) as src,zipfile.ZipFile(target,"w") as out:
            for name in src.namelist():
                body=src.read(name)
                if name=="manifest.json" and version:
                    m=json.loads(body);m["version"]=version;body=json.dumps(m).encode()
                if name=="timeline.gtf" and version is None:
                    body+=b"# changed\n"
                out.writestr(src.getinfo(name),body)
        return target.getvalue()

    def test_modified_bytes_or_version_cannot_use_dev_override(self):
        for body in (self.changed(),self.changed("1.0.1")):
            with self.subTest(body=hashlib.sha256(body).hexdigest()),self.assertRaises(DiagError):
                self.installer.install([body],allow_ids=[testkit.C_ID])
        self.assertFalse((self.sd/"groove-diag").exists())

    def test_no_mix_with_ab(self):
        for pair in ([self.data,valid(A10)],[valid(A10),self.data]):
            with self.assertRaises(DiagError):
                self.installer.install(pair)
        self.assertFalse((self.sd/"groove-diag").exists())

    def test_normal_profile_rejects_c(self):
        package=self.root/"normal.groove";package.write_bytes(self.data)
        p=subprocess.run([sys.executable,str(REPO/"tools/groove_install.py"),"--json",
                          "plan",str(package),"--engine-version","0.6.0","--engine-contract","1",
                          "--build-id",diag.DIAG_BUILD_ID],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn("PACKAGE_DIAG_ONLY",p.stdout)

if __name__=="__main__":
    unittest.main()
