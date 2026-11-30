#!/usr/bin/env python3
"""Synthetic GRVPRB02 blobs for tools/decode_stack_probe.py: GO/STOP/INCONCLUSIVE rules and malformed input."""
import struct, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import decode_stack_probe as d

NONE = d.NONE


def rec(count=None, inv=0, c64=None, c1m=None, oth=None):
    """c64/c1m/oth = (n, minFree) or None; count defaults to the consistent sum."""
    n64, m64 = c64 or (0, NONE); n1, m1 = c1m or (0, NONE); no, mo = oth or (0, NONE)
    if count is None: count = inv + n64 + n1 + no
    return struct.pack('<8Q', count, inv, n64, m64, n1, m1, no, mo)


def blob(recs=None, status=0x100, installed=39, magic=d.MAGIC, version=2, order=None, tail=d.TAIL, reserved=0):
    if recs is None: recs = [rec(c1m=(5, 0x80000)) for _ in range(39)]
    h = struct.pack('<8s9I5I', magic, version, d.SIZE, 39, installed, status, 64, 64, 224, 2720, reserved, 0, 0, 0, 0)
    offs = struct.pack('<40I', *((order or d.ORDER) + [0]))
    b = h + offs + b''.join(recs) + tail
    assert len(b) == d.SIZE or tail != d.TAIL or len(recs) != 39
    return b


def with_site(i, r, **kw):
    recs = [rec(c1m=(5, 0x80000)) for _ in range(39)]; recs[i] = r
    return blob(recs, **kw)


class Rules(unittest.TestCase):
    def test_pass_measured(self):
        r = d.decode(blob())
        self.assertEqual(r['overall'], 'PASS-MEASURED'); self.assertEqual(r['visited'], 39)

    def test_threshold_exact(self):
        thr = d.need(20) + 8192
        self.assertEqual(d.decode(with_site(20, rec(c1m=(1, thr))))['overall'], 'PASS-MEASURED')
        self.assertEqual(d.decode(with_site(20, rec(c1m=(1, thr - 1))))['overall'], 'STOP')

    def test_mixed_sizes_low_free_on_64k_is_stop(self):
        # Old GRVPRB01 decoder: maxDepth from the 1 MiB sample + maxDepthStackSize could give a false GO.
        # Here: 1 MiB class has lots of free, the 64 KiB class is below N+8K -> STOP.
        r = d.decode(with_site(5, rec(c1m=(100, 0xF0000), c64=(3, 0x4000))))
        self.assertEqual(r['overall'], 'STOP'); self.assertEqual(r['sites'][5]['below'], {'64K': 0x4000})

    def test_mixed_sizes_both_ok(self):
        r = d.decode(with_site(5, rec(c1m=(100, 0xF0000), c64=(3, 0xE000), oth=(1, 0x40000))))
        self.assertEqual(r['overall'], 'PASS-MEASURED')

    def test_other_class_low(self):
        self.assertEqual(d.decode(with_site(30, rec(oth=(1, 0x1000))))['overall'], 'STOP')

    def test_unvisited_is_inconclusive(self):
        r = d.decode(with_site(12, rec()))
        self.assertEqual(r['overall'], 'INCONCLUSIVE'); self.assertEqual(r['unvisited'], [12])

    def test_invalid_samples_inconclusive(self):
        r = d.decode(with_site(3, rec(inv=2, c1m=(5, 0x80000))))
        self.assertEqual(r['overall'], 'INCONCLUSIVE')
        r = d.decode(with_site(3, rec(inv=2)))
        self.assertEqual(r['overall'], 'INCONCLUSIVE')

    def test_inconsistent_snapshot(self):
        r = d.decode(with_site(7, rec(count=4, c1m=(5, 0x80000))))   # torn: class counted, total not yet
        self.assertEqual(r['overall'], 'INCONCLUSIVE'); self.assertEqual(r['inconsistent'], [7])
        r = d.decode(with_site(7, rec(count=9, c1m=(5, 0x80000))))
        self.assertEqual(r['overall'], 'INCONCLUSIVE')

    def test_stop_beats_inconclusive(self):
        recs = [rec() for _ in range(39)]; recs[0] = rec(c64=(1, 0x100))
        self.assertEqual(d.decode(blob(recs))['overall'], 'STOP')

    def test_gate_failure_is_stop(self):
        recs = [rec(c1m=(1, 0x80000)) if i < 17 else rec() for i in range(39)]
        r = d.decode(blob(recs, status=6, installed=17))
        self.assertEqual(r['overall'], 'STOP')

    def test_not_run_is_inconclusive(self):
        self.assertEqual(d.decode(blob([rec() for _ in range(39)], status=0, installed=0))['overall'], 'INCONCLUSIVE')


class Malformed(unittest.TestCase):
    def bad(self, b):
        with self.assertRaises(ValueError): d.decode(b)

    def test_sizes(self):
        b = blob(); self.bad(b[:-1]); self.bad(b + b'\0'); self.bad(b''); self.bad(b[:2720])

    def test_old_format(self):
        self.bad(blob(magic=b'GRVPRB01')); self.bad(blob(version=1))
        # an old SD-written GRVPRB01 file has the same 2736 bytes (80+160+39*64) but must not decode
        old = struct.pack('<8s4I', b'GRVPRB01', 1, 39, 39, 0x100).ljust(80, b'\0') + struct.pack('<39I', *d.ORDER).ljust(160, b'\0')
        old += b''.join(struct.pack('<8Q', 1, 0, 0x100, 0xF0000, 2, 0, 0, 0x100000) for _ in range(39))
        self.assertEqual(len(old), d.SIZE); self.bad(old)

    def test_tail_reserved(self):
        self.bad(blob(tail=b'GRVPRB02-END\0\0\0\1')); self.bad(blob(reserved=1))

    def test_order(self):
        o = list(d.ORDER); o[0], o[1] = o[1], o[0]; self.bad(blob(order=o))
        o = list(d.ORDER); o[38] = 0x1CD9A4; self.bad(blob(order=o))

    def test_installed_status(self):
        self.bad(blob(installed=38)); self.bad(blob(status=0x101)); self.bad(blob(status=6, installed=18))

    def test_samples_on_uninstalled_site(self):
        recs = [rec(c1m=(1, 0x80000)) if i < 21 else rec() for i in range(39)]
        self.bad(blob(recs, status=10, installed=20))

    def test_record_fields(self):
        self.bad(with_site(2, rec(c1m=(1, NONE))))                    # samples but no minFree
        self.bad(with_site(2, struct.pack('<8Q', 0, 0, 0, 0x100, 0, NONE, 0, NONE)))  # minFree without samples
        self.bad(with_site(2, rec(c64=(1, 0x10000))))                 # free >= 64 KiB stack size
        self.bad(with_site(2, rec(c1m=(1, 0x100000))))
        self.bad(with_site(2, rec(oth=(1, 1 << 32))))


class Cli(unittest.TestCase):
    def run_cli(self, b):
        with tempfile.NamedTemporaryFile(suffix='.bin', delete=False) as f: f.write(b)
        return subprocess.run([sys.executable, str(Path(d.__file__)), f.name], capture_output=True, text=True).returncode

    def test_exit_codes(self):
        self.assertEqual(self.run_cli(blob()), 0)
        self.assertEqual(self.run_cli(with_site(0, rec(c64=(1, 0x100)))), 1)
        self.assertEqual(self.run_cli(blob()[:-1]), 2)
        self.assertEqual(self.run_cli(with_site(12, rec())), 3)


if __name__ == '__main__':
    unittest.main(verbosity=1)
