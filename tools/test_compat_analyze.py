"""Synthetic fixtures only: no game, Orochi or HoopDX bytes."""
import hashlib, json, os, re, struct, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import compat_analyze as ca
ROOT = Path(__file__).resolve().parents[1]

# --- tiny AArch64 encoders
def add_imm(rd, rn, imm, lsl12=False): return 0x91000000 | (int(lsl12) << 22) | (imm << 10) | (rn << 5) | rd
def movz(rd, imm, hw=0): return 0xD2800000 | (hw << 21) | (imm << 5) | rd
def movk(rd, imm, hw): return 0xF2800000 | (hw << 21) | (imm << 5) | rd
def bl(pc, target): return 0x94000000 | (((target - pc) >> 2) & 0x3FFFFFF)
def add_reg(rd, rn, rm): return 0x8B000000 | (rm << 16) | (rn << 5) | rd
RET, NOP, LDR_X19 = 0xD65F03C0, 0xD503201F, 0xF9400013   # ldr x19,[x0]

def lz4_literals(b):
    """Valid LZ4 block made only of literals (tests the decoder's literal path)."""
    n = len(b); out = bytearray()
    out.append(0xF0 if n >= 15 else n << 4)
    if n >= 15:
        r = n - 15
        while r >= 255: out.append(255); r -= 255
        out.append(r)
    return bytes(out) + b

def make_nso(text, rodata, data=b"", build_id=b"", compress=True, hashes=True):
    segs = [text, rodata, data]; hdr = bytearray(0x100); hdr[:4] = b"NSO0"
    flags = 0; body = b""; mo = 0; fo = 0x100
    for i, s in enumerate(segs):
        c = lz4_literals(s) if compress else s
        if compress: flags |= 1 << i
        if hashes: flags |= 8 << i; hdr[0xA0 + i * 0x20:0xC0 + i * 0x20] = hashlib.sha256(s).digest()
        struct.pack_into("<III", hdr, 0x10 + i * 0x10, fo, mo, len(s)); struct.pack_into("<I", hdr, 0x60 + i * 4, len(c))
        body += c; fo += len(c); mo += (len(s) + 0xFFF) & ~0xFFF
    struct.pack_into("<I", hdr, 0xC, flags); hdr[0x40:0x40 + len(build_id)] = build_id
    return bytes(hdr) + body

def words(ws): return b"".join(struct.pack("<I", w) for w in ws)

def hakkun_like(sites, single=(), name=b"FakeMod", strs=(), syms=()):
    """hkMain: x19 = main base; installAt(base+off) for each site (same installer target) + writeBranch once."""
    code = [LDR_X19]; inst = 0x800; wb = 0x900
    for off in sites:
        hi, lo = off >> 12, off & 0xFFF
        code += [add_imm(8, 19, hi, True), add_imm(1, 8, lo)]
        code.append(bl(len(code) * 4, inst))
    for off in single:
        code += [movz(9, off & 0xFFFF), movk(9, off >> 16, 1), add_reg(0, 19, 9)]
        code.append(bl(len(code) * 4, wb))
    for n in syms:                                   # Sail installAtSym: murmur3 of the mangled name as a code constant
        hsh = ca.murmur3_32(n.encode()); code += [movz(0, hsh & 0xFFFF), movk(0, hsh >> 16, 1)]
    code.append(RET)
    text = words(code).ljust(0x1000, b"\0")
    ro = struct.pack("<II", 0, len(name)) + name + b"\0" + b"\0".join(s.encode() for s in strs) + b"\0"
    return make_nso(text, ro.ljust(0x100, b"\0"))

def fake_main(changed=()):
    """Main image containing only the engine's expected words (no game code)."""
    size = 0x510000
    mem = bytearray(size)
    for s in ca.ENGINE_SITES:
        if s["words"] and s["off"] + 8 <= size: struct.pack_into("<II", mem, s["off"], *s["words"])
    for off in changed: struct.pack_into("<I", mem, off, 0x14000000)
    bid = bytes.fromhex(ca.BUILD_ID)
    return make_nso(bytes(mem), b"\0" * 0x100, b"", bid, compress=False, hashes=False)

def sd(tmp, modules, patches=None, groove=True):
    root = Path(tmp) / "copia"; ex = root / "atmosphere/contents/0100D9F01D474000/exefs"; ex.mkdir(parents=True)
    for n, b in modules.items(): (ex / n).write_bytes(b)
    for rel, b in (patches or {}).items():
        p = root / "atmosphere/exefs_patches" / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
    if groove: (root / "groove").mkdir(); (root / "groove/slots.json").write_text("{}")
    return root

def ips(records, kind="PATCH"):
    w = 3 if kind == "PATCH" else 4; out = kind.encode()
    for off, data in records:
        out += (off + 0x100).to_bytes(w, "big")
        if isinstance(data, tuple): out += b"\0\0" + data[0].to_bytes(2, "big") + data[1]
        else: out += len(data).to_bytes(2, "big") + data
    return out + (b"EOF" if kind == "PATCH" else b"EEOF")

class Lz4AndFormats(unittest.TestCase):
    def test_lz4_match_overlap(self):
        # literal "ab" then match offset 2 length 6 -> "abababab"
        self.assertEqual(ca.lz4_block_decompress(bytes([0x22]) + b"ab" + b"\x02\x00", 8), b"abababab")
        with self.assertRaises(ValueError): ca.lz4_block_decompress(bytes([0x20]) + b"ab" + b"\x05\x00", 8)
    def test_nso_hash_checked(self):
        n = bytearray(make_nso(b"\x1f\x20\x03\xd5" * 4, b"\0" * 16))
        ca.load_nso(bytes(n))
        n[0x102] ^= 1   # first text literal byte
        with self.assertRaises(ValueError): ca.load_nso(bytes(n))
    def test_ips_strict(self):
        self.assertEqual(ca.parse_ips(ips([(0x10, b"\1\2"), (0x20, (5, b"\xAA"))])), [(0x110, 2), (0x120, 5)])
        self.assertEqual(ca.parse_ips(ips([(0x10, b"\1")], "IPS32")), [(0x110, 1)])
        for bad in (b"PATCH" + b"\0\1\0\0\4\1", b"PATCH\0\1\0\0\2\1\2", b"NOPE", ips([(0x10, (0, b"\1"))])):
            with self.assertRaises(ValueError): ca.parse_ips(bad)
    def test_pchtxt(self):
        bid, recs = ca.parse_pchtxt("@nsobid-%s\n@flag offset_shift 0x100\n@enabled\n004EFE80 1F2003D5\n@stop\n00001000 00\n" % ca.BUILD_ID)
        self.assertTrue(ca.build_id_matches(bid)); self.assertEqual(recs, [(0x4EFE80, 4)])
    def test_build_id_exact(self):
        self.assertTrue(ca.build_id_matches(ca.BUILD_ID + "0" * 24))
        self.assertFalse(ca.build_id_matches(ca.BUILD_ID[:16]))

class Extraction(unittest.TestCase):
    def test_installer_and_single(self):
        img = ca.load_nso(hakkun_like([0x50CBA0, 0x4EFE80, 0x5096F0], single=[0x206A54]))
        hc = ca.hook_candidates(img)
        self.assertEqual(hc["high"], [0x4EFE80, 0x5096F0, 0x50CBA0]); self.assertIn(0x206A54, hc["medium"])
        self.assertEqual(ca.module_name(img), "FakeMod")
    def test_sites_match_sigs_hpp(self):
        sigs = (ROOT / "engine/src/sigs.hpp").read_text()
        rows = {int(o, 16): (int(a, 16), int(b, 16), h == "true") for o, a, b, h in re.findall(r'\{"[^"]+", (0x\w+), (0x\w+), (0x\w+), (true|false)\}', sigs)}
        by_off = {s["off"]: s for s in ca.ENGINE_SITES}
        for off, (w0, w1, hook) in rows.items():
            if hook or off in by_off:
                self.assertIn(off, by_off, hex(off)); self.assertEqual(by_off[off]["words"], (w0, w1), hex(off))

class EngineCalls(unittest.TestCase):
    def test_engine_calls_match_headers(self):
        sigs = (ROOT / "engine/src/sigs.hpp").read_text(); cue = (ROOT / "engine/src/cuefns.hpp").read_text()
        want = {}
        for n, o, h in re.findall(r'\{"([^"]+)", (0x\w+), 0x\w+, 0x\w+, (true|false)\}', sigs):
            if h == "false": want.setdefault(int(o, 16), n)
        for o, n in re.findall(r'\{\d+, (0x[0-9A-Fa-f]+), 0x\w+, 0x\w+\},\s*//\s*(\S+)', cue): want.setdefault(int(o, 16), "cue:" + n)
        self.assertEqual(ca.ENGINE_CALLS, want)
    def test_orochi_fork_diff(self):
        # a dd58f3f-like set with 0x509E10 moved by +0x20 and one new site: closest dd58f3f, not exact, moved pair reported
        strs = ["=== Orochi Initialised! ==="]
        o = ca.identify_orochi([0x416220, 0x4EFE80, 0x509E30, 0x50CBA0, 0x514D70], strs, [], ["_ZN12StageFactory6createEjyjjjjj"])
        self.assertEqual(o["closest_public_commit"], "dd58f3f"); self.assertFalse(o["exact"]); self.assertTrue(o["fork_or_unpublished"])
        self.assertEqual(o["possibly_moved"], [["0x509e10", "0x509e30"]]); self.assertIn("0x514d70", o["extra_in_binary"])
        self.assertEqual(len(o["per_version"]), len(ca.OROCHI_VERSIONS))
        self.assertTrue(ca.identify_orochi([0x416220, 0x4EFE80, 0x509E10, 0x50CBA0], strs, [], ["_ZN12StageFactory6createEjyjjjjj"])["exact"])

class SailSymbols(unittest.TestCase):
    def test_murmur_reference(self):
        self.assertEqual(ca.murmur3_32(b""), 0)
        self.assertEqual(ca.murmur3_32(b"hello"), 0x248BFA47)        # MurmurHash3_x86_32 reference vector, seed 0
    def test_symbol_offset(self):
        self.assertEqual(ca.symbol_offset("_ZN5Stage14FUN_7100137050Eb"), 0x137050)
        self.assertEqual(ca.symbol_offset("_ZN12StageFactory6createEjyjjjjj"), 0x488940)
        self.assertIsNone(ca.symbol_offset("_ZN2nn2fs11MountSdCardEPKc"))
    def test_lookup_in_code_vs_db(self):
        used = "_ZN12StageFactory6createEjyjjjjj"; h = ca.murmur3_32(used.encode())
        dbn = next(n for n in ca.SYMBOL_MAP if n != used); hd = ca.murmur3_32(dbn.encode())
        text = words([movz(0, h & 0xFFFF), movk(0, h >> 16, 1), RET]).ljust(0x1000, b"\0")
        ro = (struct.pack("<II", 0, 3) + b"Mod\0").ljust(0x40, b"\0") + struct.pack("<II", hd, ca.SYMBOL_MAP[dbn])
        img = ca.load_nso(make_nso(text, ro.ljust(0x100, b"\0")))
        u, db = ca.sail_symbols(img, ca.hook_candidates(img)["consts"])
        self.assertEqual(u, {used: 0x488940}); self.assertIn(dbn, db); self.assertNotIn(used, db)

class EndToEnd(unittest.TestCase):
    def run_tool(self, root, extra=()):
        out = Path(root).parent / "salida"
        rc = ca.main([str(root), "--out", str(out), *extra])
        return rc, (json.loads((out / "compat_report.json").read_text()) if rc == 0 else None), out
    def test_conflicts_and_sanitized(self):
        with tempfile.TemporaryDirectory() as t:
            ora = hakkun_like([0x50CBA0, 0x509E10, 0x4EFE80, 0x416220], strs=["=== Orochi Initialised! ===", "sdmc:/Orochi/log.txt"], name=b"Orochi",
                              syms=["_ZN12StageFactory6createEjyjjjjj"])
            late = hakkun_like([0x5096F0, 0x420C40], strs=["ht3sd:/groove/x"], name=b"LateMod")
            root = sd(t, {"main": fake_main(changed=[0x1CC420]), "subsdk1": ora, "subsdk5": late},
                      {"Legacy/%s.ips" % ca.BUILD_ID: ips([(0xAE07B8 + 9 * 0x28, b"\1" * 8)]), "Other/0123456789ABCDEF.ips": ips([(0x5096F0, b"\0" * 4)]),
                       "Broken/%s.ips" % ca.BUILD_ID: b"PATCH\0\1"})
            rc, rep, out = self.run_tool(root)
            self.assertEqual(rc, 0)
            text = (out / "compat_report.json").read_text()
            self.assertNotIn(str(Path(t).resolve()), text)
            self.assertNotIn(t, text)
            c = rep["conflicts"]
            def has(sev, src, site): return any(x["severity"] == sev and src in x["source"] and site in x["engine_site"] for x in c)
            self.assertTrue(has("ALTA", "subsdk5", "destroyPending")); self.assertTrue(has("ALTA", "subsdk5", "r21Deleting"))
            self.assertTrue(has("MEDIA", "subsdk1", "GetMessage"))
            self.assertTrue(has("ALTA", "exefs/main", "cellState"))
            self.assertTrue(has("ALTA", "Legacy", "kGrid world0"))
            self.assertFalse(any("Other/" in x["source"] for x in c))          # wrong build id: not applied
            self.assertTrue(any("Broken" in x["source"] and "truncado" in x["what"] for x in c))
            self.assertTrue(any("ht3sd" in x["what"] for x in c)); self.assertTrue(any("sd:/groove" in x["what"] for x in c))
            o = rep["modules"]["subsdk1"]["orochi"]; self.assertEqual(o["closest_public_commit"], "dd58f3f"); self.assertTrue(o["exact"])
            self.assertEqual(rep["presumed_init_order"], ["subsdk1", "subsdk5"]); self.assertFalse(rep["verified_on_hardware"])
            self.assertIn("después", rep["modules"]["subsdk5"]["init_position_vs_subsdk4"])
            for m in rep["modules"].values(): self.assertNotIn("bytes_dump", m)
            # outputs are never overwritten
            self.assertEqual(ca.main([str(root), "--out", str(out)]), 2)
    def test_hooked_engine_call_and_detail(self):
        with tempfile.TemporaryDirectory() as t:
            mod = hakkun_like([0x514D70, 0x139140, 0x4EFE80], strs=["sdmc:/Recorder/log.txt"], name=b"Recorder")
            root = sd(t, {"main": fake_main(), "subsdk1": mod})
            rc, rep, out = self.run_tool(root, ["--detail"])
            self.assertEqual(rc, 0)
            m = rep["modules"]["subsdk1"]
            self.assertEqual(m["engine_called_functions_hooked"], {"0x139140": "playBgm", "0x514d70": "wait"})
            self.assertEqual(m["hook_sites_named"]["0x4efe80"], "GetMessage (title hook)")
            self.assertIn("text", m["detail"]["segment_sha256"])
            c = [x for x in rep["conflicts"] if x["kind"] == "hooked_engine_call"]
            self.assertEqual(sorted((x["engine_off"], x["severity"]) for x in c), [("0x139140", "MEDIA"), ("0x514d70", "ALTA")])
            self.assertTrue(any("orden real" in x["item"] for x in rep["missing_inventory"]))
            self.assertNotIn(t, (out / "compat_report.json").read_text())
    def test_reanalyze_v1_report(self):
        # a v1-shaped report (as produced before ENGINE_CALLS existed): recorder-like Orochi derivative, retail main
        v1 = {"tool": "groove compat_analyze/1", "exefs_slots": ["main", "subsdk1", "main.npdm", "NOTE.txt"], "presumed_init_order": ["subsdk1"],
              "files": {"atmosphere/contents/0100D9F01D474000": [{"path": "atmosphere/contents/0100D9F01D474000/romfs.off/x", "bytes": 1, "sha256": "0" * 64},
                                                                  {"path": "atmosphere/contents/0100D9F01D474000/exefs/main.npdm", "bytes": 1, "sha256": "2" * 64}]},
              "patches": [], "conflicts": [], "summary": {"ALTA": 0, "MEDIA": 0, "BAJA": 0, "INFO": 0},
              "modules": {"main": {"slot": "main", "sha256": "494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e", "bytes": 1, "format": "NSO0",
                                   "build_id": ca.BUILD_ID + "0" * 24, "engine_sites_changed": []},
                          "subsdk1": {"slot": "subsdk1", "sha256": "1" * 64, "bytes": 1, "format": "NSO0", "module_name": None,
                                      "hook_sites_high": ["0x50cba0", "0x514d70", "0x4d9dc0", "0x139140", "0x217960", "0x488940", "0x12dd60"] + [hex(o) for o in ca.ENGINE_CALLS if ca.ENGINE_CALLS[o].startswith("cue:")][:5],
                                      "hook_sites_medium": [], "mount_names": ["grooverec"], "sd_paths": ["grooverec:/Orochi/groove-recorder-%llu.v2"],
                                      "orochi": {"closest_public_commit": "84bfcec"}}}}
        with tempfile.TemporaryDirectory() as t:
            src = Path(t) / "old.json"; src.write_text(json.dumps(v1))
            self.assertEqual(ca.main(["--reanalyze", str(src), "--out", str(Path(t) / "o")]), 0)
            rep = json.loads((Path(t) / "o/compat_report.json").read_text())
        self.assertEqual(rep["reanalysed_from"], "groove compat_analyze/1")
        self.assertTrue(rep["modules"]["main"]["known"].startswith("original main"))
        sev = {c["engine_off"]: c["severity"] for c in rep["conflicts"] if c["kind"] == "hooked_engine_call"}
        self.assertEqual((sev["0x514d70"], sev["0x4d9dc0"], sev["0x139140"], sev["0x217960"]), ("ALTA", "ALTA", "MEDIA", "MEDIA"))
        o = rep["modules"]["subsdk1"]["orochi"]
        self.assertEqual(o["closest_public_commit"], "84bfcec"); self.assertIn("derivado", o["classification"])
        self.assertTrue(rep["modules"]["subsdk1"]["recorder"])
        info = json.dumps(rep["info"], ensure_ascii=False)
        self.assertIn("NOTE.txt", info); self.assertIn("romfs.off", info); self.assertIn("0x12dd60", info)
        self.assertNotIn("Remix 20", info)                                        # no dd58f3f semantics for a derivative
        self.assertIn("main.npdm desconocido", info)
        self.assertNotIn("subsdk1", [k for k in rep["modules"] if k == "NOTE.txt"])
    def test_reanalyze_reclassify_and_legacy_ips(self):
        # v2-shaped report: Recorder with matching headers + the legacy GrooveHT3 IPS (data-only cells)
        full = dict(ca.RECORDER_EXPECTED_A190D14, matches_a190d14_full_install=True)
        base = {"tool": "groove compat_analyze/2", "exefs_slots": ["main", "subsdk1"], "presumed_init_order": ["subsdk1"], "files": {},
                "patches": [{"path": "atmosphere/exefs_patches/GrooveHT3/" + ca.BUILD_ID + ".ips", "sha256": "a" * 64, "build_id_matches": True,
                             "records": 5, "ranges": ca.LEGACY_IPS_CELLS}],
                "modules": {"subsdk1": {"slot": "subsdk1", "sha256": "1" * 64, "bytes": 1, "format": "NSO0", "module_name": None,
                                        "hook_sites_high": ["0x50cba0", "0x514d70", "0x4d9dc0", "0x139140"], "hook_sites_medium": [],
                                        "mount_names": ["grooverec"], "sd_paths": ["grooverec:/Orochi/groove-recorder-%llu.v2"],
                                        "orochi": {"closest_public_commit": "84bfcec"}}}}
        out = {}
        for tag, hdr in (("ok", [full, full]), ("bad", [full, dict(full, gameplay=40, matches_a190d14_full_install=False)]), ("none", [])):
            with tempfile.TemporaryDirectory() as t:
                src = Path(t) / "old.json"; src.write_text(json.dumps(dict(base, recorder_headers=hdr)))
                self.assertEqual(ca.main(["--reanalyze", str(src), "--out", str(Path(t) / "o")]), 0)
                out[tag] = json.loads((Path(t) / "o/compat_report.json").read_text())
        sev = lambda r: {c["engine_off"]: c["severity"] for c in r["conflicts"] if c["kind"] == "hooked_engine_call"}
        self.assertEqual((sev(out["ok"])["0x514d70"], sev(out["ok"])["0x139140"]), ("BAJA", "INFO"))
        self.assertTrue(all(c.get("basis") for c in out["ok"]["conflicts"] if c["kind"] == "hooked_engine_call"))
        for tag in ("bad", "none"): self.assertEqual(sev(out[tag])["0x514d70"], "ALTA")
        ips = [c for c in out["ok"]["conflicts"] if c["source"].endswith(".ips")]
        self.assertEqual([c["severity"] for c in ips], ["MEDIA"]); self.assertNotIn("reclassified_from", ips[0])
        self.assertIn("IPS legada GrooveHT3", json.dumps(out["ok"]["info"], ensure_ascii=False))
        self.assertIn("binario no se ha reproducido", json.dumps(out["ok"]["missing_inventory"], ensure_ascii=False))
        self.assertIn("ninguna versión pública", json.dumps(out["bad"]["missing_inventory"], ensure_ascii=False))
    def test_recorder_headers(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t); (root / "Orochi").mkdir()
            (root / "Orochi/groove-recorder-5.v2").write_bytes(b"OROCHIV2" + bytes(32) + b"# session boundary\nGROOVE_SESSION3 5 19200000 1 1 1 1 1 1 1 1 84\n"
                b"GROOVE_DIAG native_hooks attached=1 evaluated=1 dispatched=1 advanced=1 rearmed=1\nGROOVE_REC2 secret 1 2\n")
            (root / "Orochi/groove-recorder-6.v2").write_bytes(b"GROOVE_SESSION3 6 19200000 1 0 1 1 1 1 1 1 40\n")
            (root / "Orochi/other.txt").write_bytes(b"GROOVE_SESSION3 7 1 1 1 1 1 1 1 1 1 1\n")
            r = ca.recorder_headers(root)
        self.assertEqual(len(r), 2)
        self.assertTrue(r[0]["matches_a190d14_full_install"]); self.assertFalse(r[1]["matches_a190d14_full_install"])
        self.assertEqual((r[1]["wait"], r[1]["gameplay"]), (0, 40))
        self.assertNotIn("secret", json.dumps(r)); self.assertNotIn("19200000", json.dumps(r))

    def test_npdm_known(self):
        self.assertIn("Recorder", ca.npdm_info("f9e0f4945021c5ed75adee90a96642fbf18a6e418a744a746ee9061c363ad127")["detail"])
        self.assertIn("original", ca.npdm_info("9ac7be05fbefa81857e23f43b905ba4efad38f948b02bfc842b844b9b6edd5cd")["detail"])

    def test_rejections(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(ca.main([str(Path(t) / "nope"), "--out", str(Path(t) / "o1")]), 2)
            (Path(t) / "inc/atmosphere").mkdir(parents=True)
            self.assertEqual(ca.main([str(Path(t) / "inc"), "--out", str(Path(t) / "o2")]), 2)
            root = sd(t, {"main": fake_main()})
            self.assertEqual(ca.main([str(root), "--out", str(root / "dentro")]), 2)
            os.symlink("/etc", root / "groove/link")
            self.assertEqual(ca.main([str(root), "--out", str(Path(t) / "o3")]), 2)

if __name__ == "__main__": unittest.main()
