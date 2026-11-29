"""Native oracle: Codex's real loader (engine/src/v0_loader.cpp, grok/engine-b2-integration) reading the trees the
diagnostic installer writes into sd:/groove-diag. Needs a READ-ONLY checkout of that branch and g++:

    GROOVE_ENGINE_SRC=/path/to/engine-checkout python3 tests/package/run_all.py

Skipped when GROOVE_ENGINE_SRC is not set (CI sets it on ubuntu with the pinned commit). Nothing is ever written to
the engine checkout; the shared library is built in a temp folder.
"""
import ctypes
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from _util import FIX, valid, make_sd, A10, B10
from groove_package import diag
from groove_package.diag import DiagSD, DIAG_DIR
from groove_package.fsops import FS, SimulatedCrash
from groove_package.installer import SD
from groove_package.manifest import valid_id_syntax
from test_diag import KIT_A, KIT_B, KID_A, KID_B, kit, put, snap

SRC = os.environ.get("GROOVE_ENGINE_SRC")
SOURCES = ["tests/v0_loader_bridge.cpp", "engine/src/v0_loader.cpp", "engine/src/gtf.cpp", "engine/src/multi.cpp",
           "engine/src/timeline.cpp"]


class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SRC:
            raise unittest.SkipTest("GROOVE_ENGINE_SRC not set (native loader oracle)")
        if not shutil.which("g++"):
            raise unittest.SkipTest("g++ not available")
        missing = [x for x in SOURCES if not os.path.isfile(os.path.join(SRC, x))]
        if missing:
            raise unittest.SkipTest(f"not an engine checkout: {missing}")
        cls.tmp = tempfile.mkdtemp()
        cls.lib = os.path.join(cls.tmp, "loader.so")
        subprocess.run(["g++", "-std=c++17", "-shared", "-fPIC", "-O1", "-Iengine/src", *SOURCES, "-o", cls.lib],
                       cwd=SRC, check=True, capture_output=True)
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def fresh_lib(self):
        """A new copy of the .so = fresh static state (the loader remembers the last accepted generation)."""
        type(self).n += 1
        path = os.path.join(self.tmp, f"loader{self.n}.so")
        shutil.copy(self.lib, path)
        lib = ctypes.CDLL(path)
        lib.registry.argtypes = [ctypes.c_char_p, ctypes.c_uint]
        return lib

    def load(self, root, lib=None):
        """(load, compile(0), compile(1)) with the working directory = the diagnostic root, like the engine."""
        lib = lib or self.fresh_lib()
        old = os.getcwd()
        os.chdir(root)
        try:
            return lib.load(), lib.compile(0), lib.compile(1)
        finally:
            os.chdir(old)

    def sd(self):
        tmp = tempfile.mkdtemp()
        inv = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(shutil.rmtree, inv, True)
        make_sd(tmp)
        SD(tmp).install(valid(A10))
        return tmp, inv

    def test_installed_trees_are_accepted_for_both_pairs(self):
        for name, pk, want in (("fixtures", [valid(A10), valid(B10)], (1, 1, 1)),
                               ("fixtures B,A", [valid(B10), valid(A10)], (1, 1, 1)),
                               ("v0-kit", [kit(KIT_A), kit(KIT_B)], (1, 1, 1)),
                               ("v0-kit B,A (slots by id)", [kit(KIT_B), kit(KIT_A)], (1, 1, 1)),
                               ("kit A alone", [kit(KIT_A)], (1, 1, 0)),
                               ("kit B alone (slot B)", [kit(KIT_B)], (1, 0, 1))):
            with self.subTest(name):
                tmp, inv = self.sd()
                DiagSD(tmp, inv).install(pk)
                root = os.path.join(tmp, DIAG_DIR)
                self.assertEqual(self.load(root), want)
                # the files the engine must ignore: permanent mutex (present), log/, save/, a stray stages/ tree
                put(os.path.join(root, "log", "ht3.log"), b"x")
                put(os.path.join(root, "save", "ht3.json"), b"{}")
                self.assertTrue(os.path.exists(os.path.join(root, ".installer.mutex")))
                self.assertEqual(self.load(root), want)

    def test_gate_closes_the_loader(self):
        tmp, inv = self.sd()
        DiagSD(tmp, inv).install([kit(KIT_A), kit(KIT_B)])
        root = os.path.join(tmp, DIAG_DIR)
        lib = self.fresh_lib()
        self.assertEqual(self.load(root, lib)[0], 1)
        for name in ("lock", "journal.json"):
            put(os.path.join(root, ".installer", name), b"x")
            self.assertEqual(self.load(root, self.fresh_lib())[0], 0, name)
            os.remove(os.path.join(root, ".installer", name))
        self.assertEqual(self.load(root, self.fresh_lib())[0], 1)

    def test_loader_never_accepts_a_partial_tree(self):
        tmp, inv = self.sd()
        pk = [kit(KIT_A), kit(KIT_B)]
        fs = FS()
        DiagSD(tmp, inv, fs).install(pk)
        post = snap(tmp)
        for k in range(1, fs.steps + 1):
            with self.subTest(crash_at=k):
                t, i = self.sd()
                with self.assertRaises(SimulatedCrash):
                    DiagSD(t, i, FS(crash_at=k)).install(pk)
                root = os.path.join(t, DIAG_DIR)
                if os.path.isdir(root):
                    if self.load(root)[0] == 1:
                        self.assertEqual({a: b for a, b in snap(t).items() if not a.startswith(f"{DIAG_DIR}/.installer/")
                                          and a != f"{DIAG_DIR}/.installer"}, post)
                DiagSD(t, i).recover()
                if os.path.isdir(root):
                    self.assertEqual(self.load(root), (1, 1, 1))
                    self.assertEqual(snap(t), post)

    def write_tree(self, files):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        for rel, data in files.items():
            if rel != "profile.txt":
                put(os.path.join(d, *rel.split("/")), data)
        return d

    def test_mirror_agrees_with_the_native_loader(self):
        base = dict(diag.build_plan([kit(KIT_A), kit(KIT_B)]).files)
        mp, tp = f"levels/{KID_A}/manifest.json", f"levels/{KID_A}/timeline.gtf"
        m = json.loads(base[mp])
        cases = {"as installed": dict(base)}
        for name, over in {"extra key": {"extra": 1}, "results native": {"results": "native"},
                           "two caps": {"required_capabilities": ["timeline.gtf", "adapter.multi"]},
                           "adapter": {"adapter": "hoop"}, "engine_min": {"engine_min": "0.6.1"},
                           "engine_min old": {"engine_min": "0.5.0"}, "blank title": {"title": "  "},
                           "ctl title": {"title": "a\u0007b"}, "tl path": {"timeline": {"format": "gtf", "path": "x"}},
                           "contract": {"engine_contract": 2}, "profile": {"profile": "full"}}.items():
            d = dict(base)
            d[mp] = json.dumps(dict(m, **over)).encode()
            cases[name] = d
        for name, text in {"two starts": b"first RING\nstart 0\nstart 1\nresults exit\n", "no results": b"first RING\nstart 0\n",
                           "legacy force": b"first RING\nstart 0\nresults exit\nforce x\n",
                           "comments": b"first RING # c\nSTART 0 // c\nResults exit\nRING.hoop\n"}.items():
            d = dict(base)
            d[tp] = text
            cases[name] = d
        for name, files in cases.items():
            with self.subTest(name):
                native_ok = self.load(self.write_tree(files)) == (1, 1, 1)
                mirror_ok = not diag.engine_loader_problems(files)
                # the mirror may be stricter only where the native timeline parser (cue names) is the extra judge
                if mirror_ok and name not in ("comments", "as installed"):
                    self.assertTrue(native_ok, name)
                if not mirror_ok:
                    self.assertFalse(native_ok, f"{name}: mirror refuses but the engine accepts")
                if name == "as installed":
                    self.assertTrue(native_ok)

    def test_id_syntax_agrees(self):
        ids = [KID_A, "org.demo.a", "a.b", "ab", "org..demo", "org.demo-", "org.-demo", "Org.demo", "con.demo", "com1.x",
               "com0.x", "lpt9.x", "org.demo\n", "org.demo_x", "x" * 96 + ".a", "a." + "b" * 90, "org.groovebuilder." + "0" * 77]
        for pid in ids:
            with self.subTest(pid):
                reg = json.dumps({"format": "groove-slots/1", "capacity": 2, "generation": 0, "slots": [
                    {"index": 0, "coord": [0, 9, 0], "id": pid}, {"index": 1, "coord": [0, 9, 1], "id": None}]}).encode()
                self.assertEqual(bool(self.fresh_lib().registry(reg, len(reg))), valid_id_syntax(pid), repr(pid))


if __name__ == "__main__":
    unittest.main()
