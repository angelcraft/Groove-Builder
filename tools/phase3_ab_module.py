#!/usr/bin/env python3
"""GE-154 phase 3 module transaction, DRAFT. Physical mutation disabled.
GE-155 owns groove-diag. This tool never creates/deletes that tree.
Only the simulated self-test is exposed until the real NSO is independently pinned.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import unittest
from contextlib import contextmanager

TITLE = '0100D9F01D474000'
EXEFS = Path('atmosphere/contents') / TITLE / 'exefs'
SLOT = EXEFS / 'subsdk4'
TREES = (EXEFS, Path('atmosphere/exefs_patches'), Path('groove'))
REAL_ORIGINAL = 'db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c'
REAL_ELF = 'a965d565656c38ea30e03d34e65717821af576b70922f91ddf080f774b4ee1b2'
REAL_AB_PREFIX = '032d94c6'
REAL_AB_SHA256 = None  # Deliberately unavailable, never accept a prefix or caller pin.


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def exists(p):
    return os.path.lexists(p)


def safe(p):
    st = p.lstat()
    require(not p.is_symlink() and not (getattr(st, 'st_file_attributes', 0) & 0x400),
            'link/reparse point: ' + str(p))
    return st


def sha(p):
    require(stat.S_ISREG(safe(p).st_mode), 'not a regular file: ' + str(p))
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def tree(p, exclude_slot=False):
    if not exists(p):
        return None
    require(stat.S_ISDIR(safe(p).st_mode), 'not a directory: ' + str(p))
    out = {}
    def walk(q):
        for child in sorted(q.iterdir()):
            rel = child.relative_to(p).as_posix()
            st = safe(child)
            if exclude_slot and rel == 'subsdk4':
                require(stat.S_ISREG(st.st_mode), 'subsdk4 is not a regular file')
                continue
            if stat.S_ISDIR(st.st_mode):
                out[rel + '/'] = 'dir'
                walk(child)
            else:
                out[rel] = sha(child)
    walk(p)
    return out


def snapshot(root):
    # Validate ancestors, not just leaf paths; reject junctions/links.
    for rel in (Path('atmosphere'), Path('atmosphere/contents'), EXEFS.parent, EXEFS, Path('Nintendo')):
        require(stat.S_ISDIR(safe(root / rel).st_mode), 'missing directory: ' + str(rel))
    return {p.as_posix(): tree(root / p, p == EXEFS) for p in TREES}


def external_to(root, p):
    root, p = root.resolve(), p.resolve()
    require(p != root and root not in p.parents, 'PC file/folder must be outside SD')


def write_new(p, data):
    with p.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def copy_new(src, dst):
    with src.open('rb') as a, dst.open('xb') as b:
        shutil.copyfileobj(a, b)
        b.flush()
        os.fsync(b.fileno())


@contextmanager
def lock(work):
    # OS releases lock if process dies; never steal or delete a live lock.
    with (work / 'lock').open('a+b') as f:
        if f.tell() == 0:
            f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            try:
                yield
            finally:
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield


class Transaction:
    """Internal module transaction. Caller supplies a trusted volume identity and pins.
    Physical caller is intentionally not exposed in this draft.
    """
    def __init__(self, root, work, volume, original, ab):
        self.root, self.work = Path(root).resolve(), Path(work).resolve()
        external_to(self.root, self.work)
        require(self.work not in self.root.parents, 'work must not contain SD root')
        self.volume, self.original, self.ab = volume, original, ab
        self.slot = self.root / SLOT
        self.diag = self.root / 'groove-diag'
        self.state = self.work / 'state.json'
        self.backup = self.work / 'subsdk4.original'
        self.candidate = self.work / 'subsdk4.ab'

    def no_diag(self):
        require(not exists(self.diag), 'groove-diag present: use GE-155 to collect and uninstall; preserve evidence')

    def install(self, candidate, external):
        candidate, external = Path(candidate), Path(external)
        external_to(self.root, candidate); external_to(self.root, external)
        require(self.root not in external.resolve().parents and external.resolve() not in self.root.parents,
                'external backup and SD must be separate')
        self.no_diag()
        before = snapshot(self.root)
        require(snapshot(external) == before, 'external protected inventory differs')
        require(sha(self.slot) == self.original == sha(external / SLOT), 'original hash mismatch')
        require(sha(candidate) == self.ab and self.ab != self.original, 'A/B hash mismatch')
        self.work.mkdir(parents=True, exist_ok=False)
        with lock(self.work):
            copy_new(self.slot, self.backup)
            copy_new(candidate, self.candidate)
            require(sha(self.backup) == self.original and sha(self.candidate) == self.ab, 'staged copies mismatch')
            # State durable before mutation; never overwrite it. Interrupted install is restored, not retried.
            st = {'version': 1, 'volume': self.volume, 'original': self.original, 'ab': self.ab, 'before': before}
            temp = self.work / 'state.pending'
            write_new(temp, json.dumps(st, sort_keys=True).encode('utf-8'))
            os.replace(temp, self.state)
            self.no_diag()
            require(snapshot(self.root) == before and sha(self.slot) == self.original, 'preflight changed')
            self.slot.unlink()
            copy_new(self.candidate, self.slot)
            require(sha(self.slot) == self.ab and snapshot(self.root) == before, 'install incomplete; restore offline')
            self.no_diag()

    def checked_state(self):
        require(stat.S_ISREG(safe(self.state).st_mode), 'invalid state')
        st = json.loads(self.state.read_text(encoding='utf-8'))
        require((st['version'], st['volume'], st['original'], st['ab']) == (1, self.volume, self.original, self.ab),
                'state or volume identity mismatch')
        require(sha(self.backup) == self.original and sha(self.candidate) == self.ab, 'PC recovery copies mismatch')
        require(snapshot(self.root) == st['before'], 'protected inventory differs: preserve evidence')
        return st

    def classify(self):
        if not exists(self.slot):
            return 'absent'
        h = sha(self.slot)
        if h == self.original: return 'original'
        if h == self.ab: return 'ab'
        # Only known exact prefixes from interrupted copies; foreign data is never deleted.
        if self.slot.stat().st_size < max(self.backup.stat().st_size, self.candidate.stat().st_size):
            data = self.slot.read_bytes()
            if any(len(data) < p.stat().st_size and p.read_bytes().startswith(data) for p in (self.backup, self.candidate)):
                return 'partial'
        return 'foreign'

    def status(self):
        with lock(self.work):
            self.checked_state()
            return {'slot': self.classify(), 'protected_identical': True, 'diag_present': exists(self.diag),
                    'boot_authorized': False}

    def restore(self):
        with lock(self.work):
            st = self.checked_state()
            self.no_diag()
            kind = self.classify()
            require(kind != 'foreign', 'unknown subsdk4: refusing to delete')
            if kind != 'original':
                if kind != 'absent': self.slot.unlink()
                copy_new(self.backup, self.slot)
            require(sha(self.slot) == self.original and snapshot(self.root) == st['before'], 'restore incomplete')
            self.no_diag()
            # Keep immutable state, original and candidate for idempotent recovery/audit.
            return 'RESTORED'


class MockTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ge154-ab-mock-')
        self.addCleanup(self.tmp.cleanup)
        p = Path(self.tmp.name)
        self.root, self.ext, self.work, self.abfile = p/'sd', p/'external', p/'state', p/'ab.nso'
        self.old, self.new = b'MOCK original module\n', b'MOCK different AB module\n'
        for d in (EXEFS, Path('Nintendo'), Path('atmosphere/exefs_patches'), Path('groove')):
            (self.root/d).mkdir(parents=True, exist_ok=True)
        self.slot = self.root/SLOT
        self.slot.write_bytes(self.old)
        (self.root/EXEFS/'subsdk1').write_bytes(b'Orochi fixture')
        (self.root/'groove'/'keep').write_bytes(b'data')
        shutil.copytree(self.root, self.ext)
        self.abfile.write_bytes(self.new)
        self.t = Transaction(self.root,self.work,'mock-volume',digest(self.old),digest(self.new))

    def install(self): self.t.install(self.abfile,self.ext)
    def test_roundtrip(self):
        self.install(); self.assertEqual(self.t.status()['slot'],'ab')
        self.assertEqual(self.t.restore(),'RESTORED'); self.assertEqual(self.slot.read_bytes(),self.old)
        self.assertEqual(self.t.restore(),'RESTORED')
        self.assertEqual(self.t.status()['slot'],'original')
    def test_preexisting_diag(self):
        (self.root/'groove-diag').mkdir()
        with self.assertRaises(ValueError): self.install()
        self.assertEqual(self.slot.read_bytes(),self.old)
    def test_wrong_candidate(self):
        self.abfile.write_bytes(b'wrong')
        with self.assertRaises(ValueError): self.install()
        self.assertEqual(self.slot.read_bytes(),self.old)
    def test_backup_inventory(self):
        (self.ext/'groove'/'keep').write_bytes(b'changed')
        with self.assertRaises(ValueError): self.install()
    def test_second_install(self):
        self.install()
        with self.assertRaises(ValueError): self.install()
    def test_diag_owner(self):
        self.install(); diag=self.root/'groove-diag'; diag.mkdir(); (diag/'log').write_bytes(b'log')
        with self.assertRaises(ValueError): self.t.restore()
        self.assertEqual((diag/'log').read_bytes(),b'log'); self.assertEqual(self.slot.read_bytes(),self.new)
        # Simulate GE-155 successful uninstall, not an actual GE-155 integration test.
        (diag/'log').unlink(); diag.rmdir(); self.t.restore()
    def test_partial_install(self):
        self.install(); self.slot.write_bytes(self.new[:7]); self.t.restore()
        self.assertEqual(self.slot.read_bytes(),self.old)
    def test_partial_restore(self):
        self.install(); self.slot.write_bytes(self.old[:8]); self.t.restore()
        self.assertEqual(self.slot.read_bytes(),self.old)
    def test_missing_slot(self):
        self.install(); self.slot.unlink(); self.t.restore()
        self.assertEqual(self.slot.read_bytes(),self.old)
    def test_foreign(self):
        self.install(); self.slot.write_bytes(b'foreign')
        with self.assertRaises(ValueError): self.t.restore()
        self.assertEqual(self.slot.read_bytes(),b'foreign')
    def test_other_tree_changed(self):
        self.install(); (self.root/'groove'/'keep').write_bytes(b'changed')
        with self.assertRaises(ValueError): self.t.restore()
        self.assertEqual(self.slot.read_bytes(),self.new)
    def test_wrong_volume(self):
        self.install(); self.t.volume='wrong'
        with self.assertRaises(ValueError): self.t.restore()
        self.assertEqual(self.slot.read_bytes(),self.new)
    def test_bad_pc_backup(self):
        self.install(); self.t.backup.write_bytes(b'bad')
        with self.assertRaises(ValueError): self.t.restore()
    def test_state_on_sd(self):
        with self.assertRaises(ValueError): Transaction(self.root,self.root/'state','mock',digest(self.old),digest(self.new))
    def test_symlink(self):
        try: (self.root/'groove'/'link').symlink_to(self.abfile)
        except OSError: self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError): self.install()


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['self-test'])
    p.parse_args()
    unittest.main(argv=[__file__],verbosity=2)
