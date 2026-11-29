import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat_inventory as ci

class CompatInventory(unittest.TestCase):
    def test_ips_overlap_and_inventory(self):
        with tempfile.TemporaryDirectory() as root:
            ex = os.path.join(root, "atmosphere/contents/0100D9F01D474000/exefs"); os.makedirs(ex)
            for n in ("subsdk1", "subsdk5", "main.npdm"): open(os.path.join(ex, n), "wb").write(b"x" * 8)
            pd = os.path.join(root, "atmosphere/exefs_patches/Synthetic"); os.makedirs(pd)
            # synthetic IPS: one record over GetMessage (0x4EFE80) and one RLE record far away
            rec = (0x4EFE80 + 0x100).to_bytes(3, "big") + (4).to_bytes(2, "big") + b"\x00\x00\x00\x14"
            rle = (0x100).to_bytes(3, "big") + b"\x00\x00" + (8).to_bytes(2, "big") + b"\xAA"
            open(os.path.join(pd, ci.BUILD + ".ips"), "wb").write(b"PATCH" + rec + rle + b"EOF")
            with tempfile.TemporaryDirectory() as reports:
                rep = ci.main(root, os.path.join(reports, "out.json"))
                with self.assertRaises(FileExistsError): ci.main(root, os.path.join(reports,"out.json"))
            with self.assertRaises(ValueError): ci.main(root, os.path.join(root,"out.json"))
            self.assertEqual(rep["exefs_slots"], ["main.npdm", "subsdk1", "subsdk5"])
            ips = rep["ips"][0]; self.assertTrue(ips["build_match"])
            self.assertEqual([h["site"] for h in ips["overlaps_engine_sites"]], ["GetMessage"])
            self.assertEqual(len(rep["files"]["atmosphere/contents/0100D9F01D474000"]), 3)
            self.assertNotIn(root, json.dumps(rep)); self.assertFalse(rep["verified_on_hardware"])
            open(os.path.join(pd, ci.BUILD[:16] + ".ips"), "wb").write(b"PATCH" + rec + b"EOF")
            with tempfile.TemporaryDirectory() as reports:
                short = [i for i in ci.main(root, os.path.join(reports, "o.json"))["ips"] if i["path"].endswith(ci.BUILD[:16] + ".ips")]
            self.assertFalse(short[0]["build_match"])          # GE-154: exact build id only
            os.symlink("/etc", os.path.join(root, "atmosphere/exefs_patches/link"))
            with tempfile.TemporaryDirectory() as reports, self.assertRaises(ValueError): ci.main(root, os.path.join(reports, "o.json"))
    def test_incomplete_root(self):
        with tempfile.TemporaryDirectory() as root, tempfile.TemporaryDirectory() as reports:
            os.makedirs(os.path.join(root, "atmosphere"))
            with self.assertRaises(ValueError): ci.main(root, os.path.join(reports, "o.json"))
    def test_malformed(self):
        with self.assertRaises(ValueError): ci.ips_ranges(b"NOPE")
        with self.assertRaises(ValueError): ci.ips_ranges(b"PATCH\x00\x01")

if __name__ == "__main__": unittest.main()
