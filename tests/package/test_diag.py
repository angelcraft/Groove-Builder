"""Diagnostic mode (GE-154 comment 7257065167; DIAG_INSTALLER_CONTRACT.md @ 5c16651).

Only a NEW sd:/groove-diag/ is ever touched; groove/ (levels, slots, saves, engine.json, mutex), atmosphere/,
JKSV and every other file stay byte-identical; leftovers are copied+listed and the installer stops; inventory and
removal are verified by SHA-256; faults are injected in staging/publication/removal; the lock is the mutex+sentinel."""
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from unittest import mock

from _util import REPO, FIX, valid, make_sd, corpus, A10, A11, B10
from test_install import third_package
from groove_package import cli, diag
from groove_package.diag import DiagSD, DiagError, PROFILE_BYTES, DIAG_DIR
from groove_package.errors import InstallError, PackageError
from groove_package.fsops import FS, SimulatedCrash
from groove_package.installer import SD

ID_A = "org.groovebuilder.e291e52f-c146-41b0-823e-40b9fccb1338"
ID_B = "org.groovebuilder.2247d7d8-7f17-4a5f-8a47-be342e2f3844"
ID_C = "org.groovebuilder.0f0e6c9e-4a54-4c8e-9a51-6f1d2b3c4d5e"
POSIX = os.name != "nt"


def snap(root, only_under=None, skip_under=None):
    """{rel: sha256|'DIR'} of everything (links recorded, never followed). Mutex files are recorded by size only
    (a held byte-range lock makes them unreadable on Windows)."""
    out = {}
    for d, dirs, files in os.walk(root, followlinks=False):
        for n in dirs + files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            top = rel.split("/")[0]
            if skip_under and top.casefold() == skip_under:
                continue
            if only_under and top != only_under:
                continue
            if os.path.islink(p):
                out[rel] = "LINK:" + os.readlink(p)
            elif os.path.isdir(p):
                out[rel] = "DIR"
            elif n == ".installer.mutex":
                out[rel] = "MUTEX:%d" % os.lstat(p).st_size
            else:
                with open(p, "rb") as f:
                    out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


def outside(root):
    return snap(root, skip_under=DIAG_DIR)


def diag_tree(root):
    return snap(root, only_under=DIAG_DIR)


def outside_ref(before):
    return {k: v for k, v in before.items() if k.split("/")[0].casefold() != DIAG_DIR}


def put(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def make_link(link, target):
    """Symlink on POSIX, directory junction on Windows. False when it cannot be created."""
    try:
        if POSIX:
            os.symlink(target, link)
            return True
        r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target], capture_output=True)
        return r.returncode == 0
    except OSError:
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.inv = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(shutil.rmtree, self.inv, True)
        make_sd(self.tmp)
        # an existing, in-use NORMAL installation that the diagnostic mode must never touch
        SD(self.tmp).install(valid(A10))
        put(os.path.join(self.tmp, "groove", "log", "ht3.log"), b"user's own groove log\n")
        put(os.path.join(self.tmp, "groove", "custom-saves", ID_A + ".gsv"), b"user save - JKSV first\n")
        self.before = snap(self.tmp)
        self.d = DiagSD(self.tmp, self.inv)

    def pk(self, *names):
        return [valid(n) for n in (names or (A10, B10))]

    def install(self, *names, **kw):
        return self.d.install(self.pk(*names), **kw)

    def assertOutsideUntouched(self):
        self.assertEqual(outside(self.tmp), outside_ref(self.before), "something outside groove-diag changed")

    def gate(self):
        return os.path.lexists(self.d.journal_path) or os.path.lexists(self.d.lock_path)


# ============================================================================== happy path / layout
class InstallLayout(Base):
    def test_exact_files_profile_last_and_isolation(self):
        fs = FS()
        r = DiagSD(self.tmp, self.inv, fs).install(self.pk())
        files = {k for k, v in diag_tree(self.tmp).items() if v != "DIR"}
        self.assertEqual(files, {
            f"{DIAG_DIR}/slots.json", f"{DIAG_DIR}/profile.txt", f"{DIAG_DIR}/.installer.mutex",
            *(f"{DIAG_DIR}/levels/{i}/{n}" for i, ns in ((ID_A, ("manifest.json", "timeline.gtf")),
                                                         (ID_B, ("manifest.json", "timeline.gtl"))) for n in ns)})
        with open(os.path.join(self.tmp, DIAG_DIR, "profile.txt"), "rb") as f:
            self.assertEqual(f.read(), b"groove-diag/1\n")
        self.assertEqual(len(PROFILE_BYTES), 14)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, DIAG_DIR, "engine.json")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, DIAG_DIR, ".installer")))
        self.assertFalse(self.gate())
        self.assertOutsideUntouched()
        finals = [w.split(" -> ")[1] for w in fs.log if w.startswith("replace ")]
        prof = [i for i, w in enumerate(finals) if w.endswith("profile.txt")]
        others = [i for i, w in enumerate(finals) if not w.endswith("profile.txt") and ".installer" not in w]
        self.assertEqual(len(prof), 1)
        self.assertGreater(prof[0], max(others))
        with open(os.path.join(self.tmp, DIAG_DIR, "slots.json"), "rb") as f:
            reg = json.loads(f.read())
        self.assertEqual(reg["format"], "groove-slots/1")
        self.assertEqual([p["slot"] for p in r["packages"]], ["A", "B"])

    def test_inventory_outside_the_copy_with_hashes(self):
        r = self.install()
        self.assertTrue(r["inventory"].startswith(self.inv))
        inv = diag.load_inventory(r["inventory"])
        self.assertEqual(inv["state"], "installed")
        paths = [e["path"] for e in inv["files"]]
        self.assertEqual(paths[-1], "profile.txt")
        for e in inv["files"]:
            with open(os.path.join(self.tmp, DIAG_DIR, *e["path"].split("/")), "rb") as f:
                b = f.read()
            self.assertEqual((len(b), hashlib.sha256(b).hexdigest()), (e["size"], e["sha256"]))
        st = self.d.status(r["inventory"])
        self.assertEqual(st["problems"], [])
        self.assertEqual((st["profile"], len(st["inventory"]["ok"])), ("correct", len(paths)))

    def test_inventory_written_before_first_sd_write(self):
        seen = []
        inv = self.inv

        class Spy(FS):
            def _step(s, what):
                seen.append((what, [n for n in os.listdir(inv) if n.endswith(".inventory.json")]))
                super()._step(what)
        DiagSD(self.tmp, self.inv, Spy()).install(self.pk())
        self.assertTrue(seen[0][0].startswith("mkdir-new"))
        self.assertTrue(all(i for _, i in seen))

    def test_works_without_any_groove_folder_and_never_creates_one(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        put(os.path.join(tmp, "switch", "x.txt"), b"x")
        DiagSD(tmp, self.inv).install(self.pk())
        self.assertEqual(set(os.listdir(tmp)), {"switch", DIAG_DIR})

    def test_single_package_and_order(self):
        r = self.install(B10)
        self.assertEqual([(p["id"], p["slot"]) for p in r["packages"]], [(ID_B, "A")])
        self.d.uninstall(r["inventory"])
        r = self.install(B10, A10)
        self.assertEqual([(p["id"], p["slot"]) for p in r["packages"]], [(ID_B, "A"), (ID_A, "B")])

    def test_same_content_each_time(self):
        r1 = self.install()
        t1 = diag_tree(self.tmp)
        self.d.uninstall(r1["inventory"])
        self.assertEqual(diag_tree(self.tmp), {})
        self.install()
        self.assertEqual(diag_tree(self.tmp), t1)


# ================================================================================ package gates
class PackageGates(Base):
    def test_whole_invalid_corpus_is_refused_before_touching_anything(self):
        n = 0
        for name in sorted(corpus()["invalid"]):
            with open(os.path.join(FIX, "invalid", name), "rb") as f:
                data = f.read()
            with self.subTest(name):
                with self.assertRaises((PackageError, DiagError)):
                    self.d.install([data])
            n += 1
        self.assertEqual(n, 113)
        self.assertEqual(snap(self.tmp), self.before)
        self.assertEqual(os.listdir(self.inv), [])

    def test_valid_corpus_accepted(self):
        for name in (A10, A11, B10):
            with self.subTest(name):
                r = self.d.install([valid(name)])
                self.assertEqual(r["action"], "diag-install")
                self.d.uninstall(r["inventory"])
                self.assertEqual(snap(self.tmp), self.before)

    def test_non_synthetic_requires_explicit_allow(self):
        c = third_package()
        with self.assertRaises(DiagError) as cm:
            self.d.install([c])
        self.assertEqual(cm.exception.code, "DIAG_PACKAGE_NOT_ALLOWED")
        self.assertEqual(snap(self.tmp), self.before)
        r = self.d.install([c], allow_ids=[ID_C])
        self.assertEqual(r["packages"][0]["slot"], "A")

    def test_count_and_duplicates(self):
        for pk in ([], self.pk(A10, B10, A10), self.pk(A10, A10), self.pk(A10, A11)):
            with self.subTest(len(pk)):
                with self.assertRaises(DiagError) as cm:
                    self.d.install(pk)
                self.assertEqual(cm.exception.code, "DIAG_PACKAGES")
        self.assertEqual(snap(self.tmp), self.before)

    def test_entry_validation_rejects_traversal_and_collisions(self):
        h = "0" * 64
        good = {"path": "slots.json", "size": 1, "sha256": h}
        for bad in ("../groove/slots.json", "levels/../../x", "Slots.json", "levels/ID/evil.exe",
                    "groove/levels/x/manifest.json", "profile.txt/", "/profile.txt", "levels\\x\\manifest.json"):
            with self.subTest(bad):
                with self.assertRaises(DiagError):
                    diag.validate_entries([good, {"path": bad, "size": 1, "sha256": h}], "t")
        with self.assertRaises(DiagError):
            diag.validate_entries([good, dict(good)], "dup")


# ============================================================================== leftover handling
class Leftover(Base):
    def run_case(self, name, build):
        root = os.path.join(self.tmp, name)
        build(root)
        before = snap(self.tmp)
        with self.assertRaises(DiagError) as cm:
            self.d.install(self.pk())
        self.assertEqual(cm.exception.code, "DIAG_ROOT_EXISTS")
        self.assertEqual(snap(self.tmp), before, "the leftover (or anything else) changed")
        ev = cm.exception.details
        self.assertTrue(os.path.isfile(ev["listing"]))
        self.assertFalse(ev["evidence_dir"].startswith(self.tmp))
        self.assertEqual([n for n in os.listdir(self.inv) if n.endswith(".inventory.json")], [])
        return ev

    def test_case_variants_and_profile_states(self):
        profiles = {"correct": PROFILE_BYTES, "absent": None, "wrong": b"groove-diag/2\n", "nolf": b"groove-diag/1",
                    "crlf": b"groove-diag/1\r\n"}
        for name in ("groove-diag", "GROOVE-DIAG", "Groove-Diag"):
            for pname, prof in profiles.items():
                with self.subTest(name=name, profile=pname):
                    def build(root, prof=prof):
                        put(os.path.join(root, "log", "ht3.log"), b"old diagnostic log\n")
                        put(os.path.join(root, "levels", "x", "manifest.json"), b"{}")
                        put(os.path.join(root, ".installer", "journal.json"), b"{oops")
                        if prof is not None:
                            put(os.path.join(root, "profile.txt"), prof)
                    ev = self.run_case(name, build)
                    rows = {r["path"]: r for r in ev["inventory"]}
                    self.assertIn(f"{name}/log/ht3.log", rows)
                    for rel, r in rows.items():
                        if r["kind"] == "file":
                            copy = os.path.join(ev["evidence_dir"], "copy-0", *rel.split("/")[1:])
                            with open(copy, "rb") as f:
                                self.assertEqual(hashlib.sha256(f.read()).hexdigest(), r["sha256"])
                    shutil.rmtree(os.path.join(self.tmp, name))

    def test_status_reports_missing_or_wrong_profile(self):
        for prof, want in ((None, "absent"), (b"groove-diag/2\n", "incorrect"), (PROFILE_BYTES, "correct")):
            with self.subTest(want):
                shutil.rmtree(os.path.join(self.tmp, DIAG_DIR), ignore_errors=True)
                put(os.path.join(self.tmp, DIAG_DIR, "log", "a.log"), b"a")
                if prof:
                    put(os.path.join(self.tmp, DIAG_DIR, "profile.txt"), prof)
                before = snap(self.tmp)
                st = self.d.status()
                self.assertEqual(st["profile"], want)
                self.assertEqual(bool(st["problems"]), want == "incorrect")
                self.assertEqual(snap(self.tmp), before)

    def test_empty_dir_and_plain_file(self):
        self.run_case("groove-diag", lambda r: os.makedirs(r))
        os.rmdir(os.path.join(self.tmp, "groove-diag"))
        ev = self.run_case("groove-diag", lambda r: put(r, b"i am a file, not a folder"))
        self.assertEqual([r["kind"] for r in ev["inventory"]], ["file"])

    def test_link_or_junction_is_not_followed(self):
        outside_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside_dir, True)
        put(os.path.join(outside_dir, "precious.txt"), b"outside the SD")
        link = os.path.join(self.tmp, DIAG_DIR)
        if not make_link(link, outside_dir):
            self.skipTest("cannot create a link/junction here")
        ref, before = snap(outside_dir), snap(self.tmp)
        with self.assertRaises(DiagError) as cm:
            self.d.install(self.pk())
        self.assertEqual(cm.exception.code, "DIAG_ROOT_EXISTS")
        self.assertEqual(cm.exception.details["links_not_followed"], [DIAG_DIR])
        for call in (self.d.status, self.d.recover):
            with self.assertRaises(InstallError) as cm2:
                call()
            self.assertEqual(cm2.exception.code, "SYMLINK_REFUSED")
        self.assertEqual(snap(outside_dir), ref)       # nothing written through the link
        self.assertEqual(snap(self.tmp), before)

    def test_symlinked_sd_root_refused(self):
        if not POSIX:
            self.skipTest("POSIX symlink")
        link = tempfile.mkdtemp()
        os.rmdir(link)
        os.symlink(self.tmp, link)
        self.addCleanup(os.remove, link)
        with self.assertRaises(InstallError) as cm:
            DiagSD(link, self.inv).install(self.pk())
        self.assertEqual(cm.exception.code, "SYMLINK_REFUSED")
        self.assertEqual(snap(self.tmp), self.before)

    def test_recover_and_uninstall_do_not_touch_a_foreign_leftover(self):
        inv = self.install()["inventory"]
        self.d.uninstall(inv)
        put(os.path.join(self.tmp, DIAG_DIR, "somebody", "else.txt"), b"not ours")
        before = snap(self.tmp)
        self.assertEqual(self.d.recover()["result"], "clean")
        with self.assertRaises(DiagError) as cm:
            self.d.uninstall(inv)
        self.assertEqual(cm.exception.code, "DIAG_DISCREPANCY")
        self.assertEqual(snap(self.tmp), before)   # no .installer / mutex created inside the foreign folder


# ==================================================================================== uninstall
class Uninstall(Base):
    def setUp(self):
        super().setUp()
        self.r = self.install()
        self.invf = self.r["inventory"]
        self.installed = snap(self.tmp)

    def test_roundtrip_restores_the_exact_pre_state(self):
        u = self.d.uninstall(self.invf)
        self.assertEqual((u["result"], u["root_removed"]), ("removed", True))
        self.assertEqual(snap(self.tmp), self.before)
        self.assertEqual(diag.load_inventory(self.invf)["state"], "removed")
        self.assertEqual(self.d.uninstall(self.invf)["result"], "root-absent")

    def test_logs_are_collected_then_kept_by_default(self):
        put(os.path.join(self.tmp, DIAG_DIR, "log", "ht3.log"), b"engine wrote this\n")
        u = self.d.uninstall(self.invf)
        self.assertFalse(u["root_removed"])
        self.assertEqual(u["kept"], ["log/ht3.log"])
        with open(os.path.join(u["collected_logs"]["dir"], "log", "ht3.log"), "rb") as f:
            self.assertEqual(f.read(), b"engine wrote this\n")
        self.assertFalse(u["collected_logs"]["dir"].startswith(self.tmp))
        self.assertEqual(set(diag_tree(self.tmp)), {DIAG_DIR, f"{DIAG_DIR}/log", f"{DIAG_DIR}/log/ht3.log"})
        self.assertOutsideUntouched()

    def test_logs_removed_only_when_asked_after_verified_copy(self):
        put(os.path.join(self.tmp, DIAG_DIR, "log", "ht3.log"), b"engine wrote this\n")
        os.makedirs(os.path.join(self.tmp, DIAG_DIR, "save"))
        u = self.d.uninstall(self.invf, remove_collected_logs=True)
        self.assertTrue(u["root_removed"])
        self.assertEqual(snap(self.tmp), self.before)
        self.assertTrue(os.path.isfile(os.path.join(u["collected_logs"]["dir"], "log", "ht3.log")))

    def stops_without_touching(self, mutate, problem):
        mutate()
        before = snap(self.tmp)
        with self.assertRaises(DiagError) as cm:
            self.d.uninstall(self.invf)
        self.assertEqual(cm.exception.code, "DIAG_DISCREPANCY")
        self.assertIn(problem, json.dumps(cm.exception.details["mismatched"]))
        self.assertEqual(snap(self.tmp), before)
        self.assertFalse(os.path.exists(self.d.state))   # not even a lock directory was created
        self.assertNotEqual(diag.load_inventory(self.invf)["state"], "removed")

    def test_changed_files_stop_everything(self):
        base = os.path.join(self.tmp, DIAG_DIR)
        for rel, data in (("slots.json", b"{}"), (f"levels/{ID_A}/manifest.json", b"changed"),
                          ("profile.txt", b"groove-diag/2\n")):
            with self.subTest(rel):
                self.setUp()
                base = os.path.join(self.tmp, DIAG_DIR)
                self.stops_without_touching(lambda: self._overwrite(os.path.join(base, *rel.split("/")), data),
                                            "hash-differs")

    @staticmethod
    def _overwrite(path, data):
        with open(path, "wb") as f:
            f.write(data)

    def test_unknown_files_stop_everything(self):
        for rel in ("extra.txt", f"levels/{ID_A}/notes.txt", "levels/other/x", "save/x.json"):
            with self.subTest(rel):
                self.setUp()
                base = os.path.join(self.tmp, DIAG_DIR)
                self.stops_without_touching(lambda: put(os.path.join(base, *rel.split("/")), b"foreign"),
                                            "not-in-inventory")

    def test_profile_absent_is_fine_other_files_still_removed(self):
        os.remove(os.path.join(self.tmp, DIAG_DIR, "profile.txt"))
        u = self.d.uninstall(self.invf)
        self.assertIn("profile.txt", u["already_missing"])
        self.assertEqual(snap(self.tmp), self.before)

    def test_selective_never_removes_unlisted_files(self):
        keep = os.path.join(self.tmp, DIAG_DIR, "levels", ID_A, "mine.txt")
        put(keep, b"mine")
        with self.assertRaises(DiagError):
            self.d.uninstall(self.invf)
        self.assertTrue(os.path.isfile(keep))
        os.remove(keep)
        self.assertEqual(self.d.uninstall(self.invf)["result"], "removed")

    def test_links_inside_refuse_everything(self):
        outside_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside_dir, True)
        put(os.path.join(outside_dir, "t.txt"), b"outside")
        shutil.rmtree(os.path.join(self.tmp, DIAG_DIR, "levels", ID_B))
        if not make_link(os.path.join(self.tmp, DIAG_DIR, "levels", ID_B), outside_dir):
            self.skipTest("cannot create a link/junction here")
        ref, before = snap(outside_dir), snap(self.tmp)
        with self.assertRaises(InstallError) as cm:
            self.d.uninstall(self.invf)
        self.assertEqual(cm.exception.code, "SYMLINK_REFUSED")
        self.assertEqual((snap(outside_dir), snap(self.tmp)), (ref, before))

    def test_case_collision_sibling_refused(self):
        if not POSIX:
            self.skipTest("needs a case-sensitive file system")
        os.makedirs(os.path.join(self.tmp, "GROOVE-DIAG"))
        before = snap(self.tmp)
        with self.assertRaises(DiagError) as cm:
            self.d.uninstall(self.invf)
        self.assertEqual(cm.exception.code, "DIAG_ROOT_CASE_COLLISION")
        self.assertEqual(snap(self.tmp), before)

    def test_inventory_tampering(self):
        with open(self.invf) as f:
            obj = json.load(f)

        def rehash(o):
            o = {k: v for k, v in o.items() if k != "inventory_sha256"}
            o["inventory_sha256"] = hashlib.sha256(diag._canon(o)).hexdigest()
            return o
        cases = {}
        e1 = json.loads(json.dumps(obj))
        e1["files"][0]["sha256"] = "f" * 64
        cases["edited-without-checksum"] = e1
        e2 = json.loads(json.dumps(obj))
        e2["files"][0]["path"] = "../groove/slots.json"
        cases["traversal-rehashed"] = rehash(e2)
        e3 = json.loads(json.dumps(obj))
        e3["files"] = e3["files"][::-1]
        cases["profile-not-last"] = rehash(e3)
        e4 = json.loads(json.dumps(obj))
        e4["files"].append({"path": "levels/x/payload.exe", "size": 1, "sha256": "0" * 64})
        cases["foreign-name"] = rehash(e4)
        for name, o in cases.items():
            with self.subTest(name):
                bad = os.path.join(self.inv, name + ".json")
                with open(bad, "w") as f:
                    json.dump(o, f)
                before = snap(self.tmp)
                with self.assertRaises(DiagError) as cm:
                    self.d.uninstall(bad)
                self.assertEqual(cm.exception.code, "DIAG_INVENTORY_INVALID")
                self.assertEqual(snap(self.tmp), before)
        with self.assertRaises(DiagError) as cm:
            self.d.uninstall(os.path.join(self.inv, "nope.json"))
        self.assertEqual(cm.exception.code, "DIAG_INVENTORY_MISSING")


# ============================================================================= fault injection
class Faults(Base):
    def fresh(self):
        tmp = tempfile.mkdtemp()
        inv = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.addCleanup(shutil.rmtree, inv, True)
        make_sd(tmp)
        SD(tmp).install(valid(A10))
        return tmp, inv

    def pair(self):
        return [valid(A10), valid(B10)]

    def reference(self):
        tmp, inv = self.fresh()
        pre = snap(tmp)
        fs = FS()
        DiagSD(tmp, inv, fs).install(self.pair())
        return pre, snap(tmp), fs.steps

    @staticmethod
    def no_state(t):
        return {k: v for k, v in snap(t).items() if not k.startswith(f"{DIAG_DIR}/.installer")
                or k == f"{DIAG_DIR}/.installer.mutex"}

    def test_crash_at_every_step_then_recover(self):
        pre, post, n = self.reference()
        self.assertGreater(n, 20)
        out = {"pre": 0, "post": 0}
        for k in range(1, n + 1):
            with self.subTest(crash_at=k):
                tmp, inv = self.fresh()
                with self.assertRaises(SimulatedCrash):
                    DiagSD(tmp, inv, FS(crash_at=k)).install(self.pair())
                d = DiagSD(tmp, inv)
                if os.path.exists(d.p("profile.txt")):  # profile visible => gate closed, or the tree is complete
                    self.assertTrue(os.path.lexists(d.journal_path) or self.no_state(tmp) == post)
                self.assertEqual(outside(tmp), outside_ref(pre))
                d.recover()
                got = snap(tmp)
                self.assertIn(got, (pre, post))
                out["pre" if got == pre else "post"] += 1
        self.assertGreater(out["pre"], 0)
        self.assertGreater(out["post"], 0)

    def test_io_error_at_every_step(self):
        pre, post, n = self.reference()
        for k in range(1, n + 1):
            with self.subTest(fail_at=k):
                tmp, inv = self.fresh()
                try:
                    r = DiagSD(tmp, inv, FS(fail_at=k)).install(self.pair())
                except OSError:
                    self.assertEqual(snap(tmp), pre, "an error was reported but the SD changed")
                else:
                    if r["cleanup_pending"]:
                        DiagSD(tmp, inv).recover()
                    self.assertEqual(snap(tmp), post)
                self.assertEqual(outside(tmp), outside_ref(pre))

    def test_crash_during_recovery(self):
        pre, post, n = self.reference()
        for k in range(1, n + 1):
            probe_t, probe_i = self.fresh()
            with self.assertRaises(SimulatedCrash):
                DiagSD(probe_t, probe_i, FS(crash_at=k)).install(self.pair())
            probe = FS()
            DiagSD(probe_t, probe_i, probe).recover()
            for m in range(1, probe.steps + 1):
                with self.subTest(crash_at=k, recover_crash_at=m):
                    t, i = self.fresh()
                    with self.assertRaises(SimulatedCrash):
                        DiagSD(t, i, FS(crash_at=k)).install(self.pair())
                    with self.assertRaises(SimulatedCrash):
                        DiagSD(t, i, FS(crash_at=m)).recover()
                    self.assertEqual(outside(t), outside_ref(pre))
                    DiagSD(t, i).recover()
                    self.assertIn(snap(t), (pre, post))

    def installed(self):
        t, i = self.fresh()
        r = DiagSD(t, i).install(self.pair())
        return t, i, r["inventory"]

    def test_crash_at_every_step_of_uninstall(self):
        t, i, invf = self.installed()
        fs = FS()
        DiagSD(t, i, fs).uninstall(invf)
        base_state = snap(t)
        for k in range(1, fs.steps + 1):
            with self.subTest(crash_at=k):
                t, i, invf = self.installed()
                with self.assertRaises(SimulatedCrash):
                    DiagSD(t, i, FS(crash_at=k)).uninstall(invf)
                self.assertEqual(outside(t), outside_ref(base_state))
                d = DiagSD(t, i)
                d.recover()
                if os.path.exists(d.root):
                    d.uninstall(invf)       # whatever recovery left is finished by a normal uninstall
                self.assertEqual(snap(t), base_state)

    def test_io_error_at_every_step_of_uninstall(self):
        t, i, invf = self.installed()
        fs = FS()
        DiagSD(t, i, fs).uninstall(invf)
        base_state = snap(t)
        for k in range(1, fs.steps + 1):
            with self.subTest(fail_at=k):
                t, i, invf = self.installed()
                with contextlib.suppress(OSError):
                    DiagSD(t, i, FS(fail_at=k)).uninstall(invf)
                self.assertEqual(outside(t), outside_ref(base_state))
                d = DiagSD(t, i)
                if d._gate_files():
                    d.recover()
                if os.path.exists(d.root):
                    d.uninstall(invf)
                self.assertEqual(snap(t), base_state)

    def test_tampered_journal_is_untrusted(self):
        self.install()
        os.makedirs(self.d.state)
        base = {"format": diag.JOURNAL_FORMAT, "install_id": "0123456789ab", "op": "uninstall", "state": "removing",
                "files": [{"path": "slots.json", "size": 3, "sha256": "0" * 64}]}
        cases = {
            "traversal": dict(base, files=[{"path": "../groove/slots.json", "size": 3, "sha256": "0" * 64}]),
            "extra-key": dict(base, purge=["custom-saves/x"]),
            "bad-state": dict(base, state="done"),
            "unknown-op": dict(base, op="rm"),
            "not-json": b"{oops",
            "wrong-hash": base,   # schema-valid, but the file does not match: evidence retained, nothing removed
        }
        for name, j in cases.items():
            with self.subTest(name):
                put(self.d.journal_path, j if isinstance(j, bytes) else json.dumps(j).encode())
                before = snap(self.tmp)
                with self.assertRaises(DiagError) as cm:
                    self.d.recover()
                self.assertIn(cm.exception.code, ("DIAG_JOURNAL_CORRUPT", "DIAG_DISCREPANCY"))
                self.assertTrue(os.path.exists(self.d.journal_path))   # gate stays closed
                self.assertEqual(outside(self.tmp), outside_ref(self.before))
                after = snap(self.tmp)
                self.assertEqual({k: v for k, v in after.items() if not k.endswith("/lock")},
                                 {k: v for k, v in before.items() if not k.endswith("/lock")})
                os.remove(self.d.journal_path)
                if os.path.exists(self.d.lock_path):
                    os.remove(self.d.lock_path)


# ================================================================================ lock coherence
HOLDER = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    from groove_package.lock import InstallerLock
    lk = InstallerLock(sys.argv[2], sys.argv[3])
    lk.acquire()
    print("locked", flush=True)
    sys.stdin.read()
    lk.release()
""")


class Locking(Base):
    def hold(self, sentinel, mutex):
        p = subprocess.Popen([sys.executable, "-c", HOLDER, os.path.join(REPO, "tools"), sentinel, mutex],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "locked")

        def stop():
            with contextlib.suppress(Exception):
                p.stdin.close()
            p.wait()
            with contextlib.suppress(Exception):
                p.stdout.close()
        self.addCleanup(stop)
        return stop

    def test_diag_mutex_blocks_recover_and_uninstall(self):
        r = self.install()
        os.makedirs(self.d.state, exist_ok=True)
        stop = self.hold(self.d.lock_path, self.d.mutex_path)
        before = snap(self.tmp)
        for call in (self.d.recover, lambda: self.d.uninstall(r["inventory"])):
            with self.assertRaises(InstallError) as cm:
                call()
            self.assertEqual(cm.exception.code, "LOCKED")
        self.assertEqual(snap(self.tmp), before)
        stop()
        self.assertEqual(self.d.uninstall(r["inventory"])["result"], "removed")

    def test_independent_from_the_normal_mode_lock(self):
        """Normal mode (groove/.installer.mutex + groove/.installer/lock) and diagnostic mode (groove-diag/...)
        use different mutexes: one never blocks, creates, or deletes the other's files."""
        normal = SD(self.tmp)
        os.makedirs(normal.state, exist_ok=True)
        stop = self.hold(normal.lock_path, normal.mutex_path)
        g_before = snap(self.tmp, only_under="groove")
        r = self.install()                        # works while the normal installer is busy
        self.assertEqual(snap(self.tmp, only_under="groove"), g_before)
        with self.assertRaises(InstallError) as cm:   # and the normal installer is still locked out
            normal.install(valid(B10))
        self.assertEqual(cm.exception.code, "LOCKED")
        stop()
        d_before = diag_tree(self.tmp)
        normal.install(valid(B10))                # normal mode afterwards leaves the diagnostic root alone
        self.assertEqual(diag_tree(self.tmp), d_before)
        self.d.uninstall(r["inventory"])
        self.assertTrue(os.path.exists(normal.mutex_path))

    def test_gate_closed_for_every_mutation(self):
        """Sentinel or journal exists at every mutating step after the root exists (like normal mode)."""
        open_steps = []
        outer = self

        class Gate(FS):
            def _step(s, what):
                d = DiagSD(outer.tmp, outer.inv)
                scaffolding = what.startswith("mkdir") and (what.endswith(DIAG_DIR) or what.endswith(".installer"))
                if not scaffolding and "rmdir" not in what and os.path.isdir(d.root) and not (
                        os.path.lexists(d.lock_path) or os.path.lexists(d.journal_path)):
                    open_steps.append(what)
                super()._step(what)
        DiagSD(self.tmp, self.inv, Gate()).install(self.pk())
        self.assertEqual([w for w in open_steps if not w.endswith(".installer.mutex")], [])


# ====================================================================== junctions (normal mode too)
class NormalModeLinks(Base):
    """GE-154 asked for a reparse/junction test with a target OUTSIDE the SD; custom-saves must stay untouched."""

    def test_levels_link_outside_the_sd_is_refused(self):
        outside_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, outside_dir, True)
        put(os.path.join(outside_dir, "precious.txt"), b"outside")
        levels = os.path.join(self.tmp, "groove", "levels")
        shutil.rmtree(levels)
        if not make_link(levels, outside_dir):
            self.skipTest("cannot create a link/junction here")
        ref = snap(outside_dir)
        saves = snap(os.path.join(self.tmp, "groove", "custom-saves"))
        sd = SD(self.tmp)
        for name, call in (("install", lambda: sd.install(valid(B10))), ("uninstall", lambda: sd.uninstall(ID_A)),
                           ("assign", lambda: sd.assign(ID_A, 1))):
            with self.subTest(name):
                with self.assertRaises(InstallError) as cm:
                    call()
                self.assertEqual(cm.exception.code, "SYMLINK_REFUSED")
        self.assertEqual(snap(outside_dir), ref)
        self.assertEqual(snap(os.path.join(self.tmp, "groove", "custom-saves")), saves)


# ==================================================================== CLI / controller / policy
class CliAndGui(Base):
    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = cli.main(["--json", *args])
        return rc, json.loads(buf.getvalue())

    def test_cli_roundtrip_and_leftover_exit_code(self):
        pa, pb = (os.path.join(FIX, "valid", n) for n in (A10, B10))
        rc, out = self.run_cli("diag-install", pa, pb, "--sd", self.tmp, "--inventory-dir", self.inv)
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, DIAG_DIR, "profile.txt")))
        rc, st = self.run_cli("diag-status", "--sd", self.tmp, "--inventory", out["inventory"])
        self.assertEqual((rc, st["profile"], st["problems"]), (0, "correct", []))
        rc, again = self.run_cli("diag-install", pa, "--sd", self.tmp, "--inventory-dir", self.inv)
        self.assertNotEqual(rc, 0)
        self.assertEqual(again["code"], "DIAG_ROOT_EXISTS")
        self.assertTrue(os.path.isfile(again["details"]["listing"]))
        rc, u = self.run_cli("diag-uninstall", "--sd", self.tmp, "--inventory", out["inventory"],
                             "--inventory-dir", self.inv)
        self.assertEqual((rc, u["result"]), (0, "removed"))
        self.assertEqual(snap(self.tmp), self.before)
        rc, r = self.run_cli("diag-recover", "--sd", self.tmp, "--inventory-dir", self.inv)
        self.assertEqual((rc, r["result"]), (0, "clean"))

    def test_normal_commands_never_touch_groove_diag(self):
        self.install()
        before = diag_tree(self.tmp)
        pb = os.path.join(FIX, "valid", B10)
        for args in (("install", pb, "--sd", self.tmp), ("status", "--sd", self.tmp), ("recover", "--sd", self.tmp),
                     ("uninstall", ID_A, "--sd", self.tmp)):
            self.run_cli(*args)
        self.assertEqual(diag_tree(self.tmp), before)

    def test_controller(self):
        from groove_gui import controller as ctl
        pa, pb = (os.path.join(FIX, "valid", n) for n in (A10, B10))
        o = ctl.diag_install(self.tmp, pa, pb, self.inv)
        self.assertTrue(o.ok, o.text())
        self.assertIn("profile.txt", o.text())
        self.assertTrue(ctl.diag_status(self.tmp, o.data["inventory"], self.inv).ok)
        again = ctl.diag_install(self.tmp, pa, None, self.inv)
        self.assertFalse(again.ok)
        self.assertEqual(again.code, "DIAG_ROOT_EXISTS")
        self.assertIn("listing.tsv", again.text())
        put(os.path.join(self.tmp, DIAG_DIR, "levels", ID_A, "x.txt"), b"x")
        bad = ctl.diag_uninstall(self.tmp, o.data["inventory"], self.inv)
        self.assertFalse(bad.ok)
        self.assertIn("not-in-inventory", bad.text())
        os.remove(os.path.join(self.tmp, DIAG_DIR, "levels", ID_A, "x.txt"))
        self.assertTrue(ctl.diag_uninstall(self.tmp, o.data["inventory"], self.inv).ok)
        self.assertTrue(ctl.diag_recover(self.tmp, self.inv).ok)
        self.assertFalse(ctl.diag_install(self.tmp, os.path.join(FIX, "invalid", "traversal.groove"), None,
                                          self.inv).ok)
        self.assertEqual(snap(self.tmp), self.before)

    def test_window_smoke(self):
        try:
            import tkinter as tk
            root = tk.Tk()
        except Exception as e:  # no tkinter / no display
            self.skipTest(f"no tkinter display: {e}")
        root.withdraw()
        self.addCleanup(root.destroy)
        from groove_gui.diag_window import DiagWindow
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        env = mock.patch.dict(os.environ, {"HOME": home, "USERPROFILE": home})
        env.start()
        self.addCleanup(env.stop)
        w = DiagWindow(root, confirm=lambda t, m: True)
        self.assertFalse(w.on_install().ok)
        w.sd.set(self.tmp)
        self.assertFalse(w.on_install().ok)           # package A missing
        w.pa.set(os.path.join(FIX, "valid", A10))
        w.pb.set(os.path.join(FIX, "valid", B10))
        self.assertTrue(w.on_install().ok, w.last.text())
        self.assertTrue(w.inv.get())
        self.assertTrue(w.on_status().ok)
        self.assertTrue(w.on_uninstall().ok, w.last.text())
        self.assertEqual(snap(self.tmp), self.before)
        self.assertIn("DIAGNÓSTICO", root.title().upper())


class NoBundledBinaries(unittest.TestCase):
    def test_spec_bundles_only_the_two_vendor_json_files(self):
        import re
        with open(os.path.join(REPO, "tools", "windows", "GrooveInstaller.spec"), encoding="utf-8") as f:
            spec = f.read()
        m = re.search(r"DATAS = \[(.*?)\]\n", spec, re.S)
        self.assertIsNotNone(m, "DATAS list not found in the spec")
        names = sorted(re.findall(r"([A-Za-z_]+\.json)", m.group(1)))
        self.assertEqual(names, ["PIN.json", "engine_contract.json"])
        self.assertNotIn("binaries=[(", spec.replace(" ", ""))

    def test_core_has_no_embedded_game_assets(self):
        for d, _, files in os.walk(os.path.join(REPO, "tools", "groove_package")):
            for n in files:
                self.assertFalse(n.endswith((".groove", ".nso", ".ips", ".spr", ".tex", ".msbt", ".bwav", ".cwv",
                                             ".rhref", ".exe", ".bin")), os.path.join(d, n))


if __name__ == "__main__":
    unittest.main()
