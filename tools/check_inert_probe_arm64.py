#!/usr/bin/env python3
"""GE-154 phase 2: check the INERT, RAM-ONLY stack-probe build (tools/build_engine.py --inert-probe).

1. Block (real ELF): groove_probe is a 2736-byte object in the RW segment, statically initialised with the
   GRVPRB02 marker, layout fields, the 39 A/B offsets in order, minFree = ~0 and the tail marker; the decoder
   accepts it as a well-formed "hkMain not run" snapshot. No unresolved imports, no nn::fs/lookupSymbol in the
   ELF, no svc/brk/hvc/smc/system-register write in any probe entry, no stack-relative store in any entry.
2. Static plan (real ELF): run the FINAL hkMain in Unicorn against the synthetic main of check_ab_profile_arm64
   with installAtOffset intercepted. Exactly the 39 A/B sites in A/B order, each target = its own probe entry, the
   perfect call site = BL to entry 37, 0 game writes, status 0x100, installed 39, fail-closed at all 39 positions.
3. Entries: run each of the 39 entries from the final ELF with random x0-x8/x18-x30/q0-q31/FPCR/FPSR and a
   synthetic nn::os::ThreadType (TPIDRRO_EL0+0x1F8 -> +0x50 base, +0x58 size). Must reach the trampoline backup
   (or the original BL callee for 37) with those registers and SP unchanged, write ONLY inside its own 64-byte
   record, record class/minFree/invalid exactly and keep count == invalid + n64k + n1m + nOther.
   Claimed preserved: x0-x8, x18-x30, SP, q0-q31, FPCR, FPSR. NOT preserved (by design): x9-x17, NZCV.
No game image, SDK or Horizon is executed; this is not a device test.
"""
import argparse, json, random, struct, sys
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import *

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ab_profile_arm64 import RealBoot, NEAR, bl  # noqa: E402
import decode_stack_probe as dec  # noqa: E402

ORDER = dec.ORDER
PERFECT = 37
BASE = 0x80000000; HEAP = 0x40000000; STK = 0x50000000; FAKE = 0x60000000
TLS, TT = HEAP + 0x10000, HEAP + 0x20000
QREGS = [UC_ARM64_REG_Q0 + i for i in range(32)]
KEPT = [UC_ARM64_REG_X0 + i for i in range(9)] + [UC_ARM64_REG_X18 + i for i in range(11)] + \
       [UC_ARM64_REG_X29, UC_ARM64_REG_X30, UC_ARM64_REG_SP, UC_ARM64_REG_FPCR, UC_ARM64_REG_FPSR] + QREGS


def symbols(elf):
    with open(elf, 'rb') as f:
        e = ELFFile(f)
        syms = {s.name: s for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
        loads = [s for s in e.iter_segments() if s['p_type'] == 'PT_LOAD']
        rx, ro, rw = loads
        code = rx.data(); data = rw.data()
        und = [s.name for s in e.get_section_by_name('.symtab').iter_symbols() if s.name and s['st_shndx'] == 'SHN_UNDEF']
        return syms, rx['p_vaddr'], code, rw['p_vaddr'], data, rw['p_memsz'], und


def flagged(w):
    """svc/hvc/smc/brk/hlt, any MSR (system register write), or a load/store whose base register is SP."""
    if (w & 0xFF000000) == 0xD4000000: return True
    if (w & 0xFFF00000) == 0xD5100000: return True
    return (w & 0x0A000000) == 0x08000000 and ((w >> 5) & 31) == 31


def block(elf):
    syms, cva, code, dva, data, memsz, und = symbols(elf)
    assert not und, und
    for bad in ('_ZN2hk2ro12lookupSymbolEPKc',):
        assert bad not in syms, bad
    assert not any('nn2fs' in n for n in syms), 'nn::fs referenced'
    g = syms['groove_probe']
    assert g['st_size'] == dec.SIZE and dva <= g['st_value'] and g['st_value'] + dec.SIZE <= dva + len(data), 'block not in initialised RW'
    raw = data[g['st_value'] - dva:g['st_value'] - dva + dec.SIZE]
    assert raw[:8] == b'GRVPRB02' and raw[2720:2736] == dec.TAIL
    r = dec.decode(raw)
    assert r['overall'] == 'INCONCLUSIVE' and r['header']['status'] == 0 and r['header']['installed'] == 0, r['overall']
    assert all(s['count'] == 0 for s in r['sites'])
    bad_ops = []
    # self-test of the scan: stp x0,x1,[sp,#48] / svc #6 / msr nzcv,x0 must be flagged, ldxr x12,[x17] must not
    assert flagged(0xA90307E0) and flagged(0xD40000C1) and flagged(0xD51B4200) and not flagged(0xC85F7E2C)
    for i in range(39):
        s = syms['groove_probe_entry_%d' % i]
        body = code[s['st_value'] - cva:s['st_value'] - cva + s['st_size']]
        assert 0 < s['st_size'] < 256, (i, s['st_size'])
        for k in range(0, len(body), 4):
            w = struct.unpack_from('<I', body, k)[0]
            if flagged(w): bad_ops.append((i, k, hex(w)))
    assert not bad_ops, bad_ops
    return {'block_bytes': dec.SIZE, 'block_offset_in_module': hex(g['st_value']), 'segment': 'RW (.data, initialised)',
            'entries_without_svc_msr_or_stack_access': 39, 'unresolved_imports': 0}


def status_of(b, sym):
    return struct.unpack('<II', b.read(sym + 20, 8))


def static_plan(elf):
    b = RealBoot(elf); b.call('hkMain')
    g = b.symbols['groove_probe']
    sites = [o for o, _, _ in b.installs]
    assert sites == ORDER, [hex(s) for s in sites]
    assert not b.lookups and not b.game_writes, (b.lookups, b.game_writes[:4])
    assert len(b.entry_names) == 2 and any('TrampolineStaticBase' in n for n in b.entry_names) and \
        any('ProbeOneInstr' in n for n in b.entry_names), b.entry_names
    for i, (off, target, _) in enumerate(b.installs):
        entry = b.symbols['groove_probe_entry_%d' % i]
        if i == PERFECT:
            assert target & 0xffffffff == bl(NEAR + off, entry), hex(target)
        else:
            assert target == entry, (hex(off), hex(target))
    assert status_of(b, g) == (39, 0x100), status_of(b, g)
    blob = b.read(g, dec.SIZE)
    r = dec.decode(blob)
    assert r['header']['status'] == 0x100 and r['overall'] == 'INCONCLUSIVE' and len(r['unvisited']) == 39
    for k in range(len(ORDER)):
        f = RealBoot(elf, fail_at=k); f.call('hkMain')
        got = [o for o, _, _ in f.installs]
        inst, st = status_of(f, f.symbols['groove_probe'])
        assert got == ORDER[:k + 1] and not f.game_writes and inst == k, (k, len(got), inst)
        assert st in (5, 7, 10), (k, st)
    return {'sites': len(sites), 'order': 'A/B', 'fail_closed_positions': len(ORDER), 'status': '0x100', 'installed': 39}


class Probe:
    def __init__(self, elf, rng):
        self.u = u = Uc(UC_ARCH_ARM64, UC_MODE_ARM); u.reg_write(UC_ARM64_REG_CPACR_EL1, 0x300000)
        with open(elf, 'rb') as f:
            e = ELFFile(f)
            self.sym = {s.name: s['st_value'] + BASE for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
            loads = [s for s in e.iter_segments() if s['p_type'] == 'PT_LOAD']
            self.end = end = max(s['p_vaddr'] + s['p_memsz'] for s in loads)
            u.mem_map(BASE, (end + 4095) & ~4095)
            for s in loads: u.mem_write(BASE + s['p_vaddr'], s.data())
            for sec in e.iter_sections():
                if sec['sh_type'] == 'SHT_RELA':
                    for r in sec.iter_relocations():
                        assert r['r_info_type'] == 1027
                        u.mem_write(BASE + r['r_offset'], struct.pack('<Q', BASE + r['r_addend']))
        for a, n in ((HEAP, 0x100000), (STK, 0x400000), (FAKE, 0x10000)): u.mem_map(a, n)
        u.mem_write(FAKE, b'\xc0\x03\x5f\xd6' * 0x4000)
        u.reg_write(UC_ARM64_REG_TPIDRRO_EL0, TLS)
        self.rng, self.writes, self.intr = rng, [], 0
        self.block = self.sym['groove_probe']
        u.mem_write(self.sym['groove_probe_perfect_target'], struct.pack('<Q', FAKE + 0x8000))
        u.hook_add(UC_HOOK_INTR, self.on_intr)
        u.hook_add(UC_HOOK_MEM_WRITE, lambda uc, k, a, n, v, d: self.writes.append((a, n)))

    def on_intr(self, uc, intno, _):
        self.intr += 1; uc.emu_stop()

    def thread(self, base, size, tls=True):
        self.u.reg_write(UC_ARM64_REG_TPIDRRO_EL0, TLS if tls else 0)
        self.u.mem_write(TLS + 0x1F8, struct.pack('<Q', TT if base else 0))
        self.u.mem_write(TT + 0x50, struct.pack('<QQ', base, size))

    def run(self, i, sp):
        u, rng = self.u, self.rng
        init = {}
        for r in KEPT:
            if r == UC_ARM64_REG_SP: v = sp
            elif r == UC_ARM64_REG_FPCR: v = rng.choice((0, 0x00C00000, 0x03000000))
            elif r == UC_ARM64_REG_FPSR: v = rng.choice((0, 0x1F, 0x08000010))
            else: v = rng.getrandbits(128 if r in QREGS else 64)
            u.reg_write(r, v); init[r] = u.reg_read(r)
        stop = FAKE + 0x8000 if i == PERFECT else self.sym['groove_probe_backup'] + 20 * i
        got = {}
        def at(uc, *_):
            got.update({r: uc.reg_read(r) for r in KEPT}); uc.emu_stop()
        h = u.hook_add(UC_HOOK_CODE, at, begin=stop, end=stop)
        self.writes = []
        u.emu_start(self.sym['groove_probe_entry_%d' % i], 0, count=100000)
        u.hook_del(h)
        assert not self.intr, ('exception instruction executed', i)
        assert got, ('entry did not reach its original', i)
        bad = [r for r in KEPT if got[r] != init[r]]
        assert not bad, (i, bad)
        rec = self.block + 224 + 64 * i
        assert self.writes and all(rec <= a and a + n <= rec + 64 for a, n in self.writes), \
            (i, 'write outside its own record', [hex(a) for a, n in self.writes])
        c, inv, n64, m64, n1, m1, no, mo = self.site(i)
        assert c == inv + n64 + n1 + no, (i, self.site(i))

    def site(self, i): return struct.unpack('<8Q', bytes(self.u.mem_read(self.block + 224 + 64 * i, 64)))


NONE = 2 ** 64 - 1


def entries(elf):
    p = Probe(elf, random.Random(154))
    base, size = STK + 0x100000, 0x100000
    for i in range(39):
        p.thread(base, size)
        for d in (0x40, 0x9000):
            p.run(i, base + size - d)
        assert p.site(i) == (2, 0, 0, NONE, 2, size - 0x9000, 0, NONE), (i, p.site(i))
    p.thread(STK, 0x10000); p.run(5, STK + 0x10000 - 0x2000)            # 64 KiB worker: free 0xE000
    p.thread(STK, 0x80000); p.run(5, STK + 0x80000 - 0x100)             # other size: free 0x7FF00
    p.thread(STK, 0x10000); p.run(5, STK + 0x20000)                     # SP outside the ThreadType stack
    p.thread(STK, 0x10000); p.run(5, STK)                               # SP == base: free 0 (valid, worst)
    p.thread(STK, 0x10000); p.run(5, STK + 0x10000)                     # SP == top: invalid
    p.thread(0, 0); p.run(5, STK + 0x8000)                              # no ThreadType
    p.thread(STK, 0x10000, tls=False); p.run(5, STK + 0x8000)           # no TLS
    p.thread(0xFFFFFFFFFFFFF000, 0x2000); p.run(5, STK + 0x8000)        # wrapping bounds
    assert p.site(5) == (10, 5, 2, 0, 2, size - 0x9000, 1, 0x7FF00), p.site(5)
    m = Probe(elf, random.Random(9)); m.thread(base, size)            # negative: a clobbered x0 must be caught
    m.u.mem_write(m.sym['groove_probe_entry_3'], struct.pack('<I', 0x910003E0))  # mov x0, sp
    try: m.run(3, base + size - 0x40); raise RuntimeError('mutation not detected')
    except AssertionError: pass
    return {'entries': 39, 'mutation_detected': True, 'preserved': 'x0-x8,x18-x30,sp,q0-q31,fpcr,fpsr',
            'clobbered_by_design': 'x9-x17,nzcv', 'stack_bytes': 0, 'svc': 0,
            'writes': 'own 64-byte record only', 'classes': '64K,1M,other,invalid'}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('build', type=Path)
    a = ap.parse_args()
    m = json.loads((a.build / 'build-manifest.json').read_text())
    assert m.get('inert_probe') is True and not m.get('ab_only') and not m.get('emulation'), 'expected --inert-probe'
    elf = a.build / 'build/GrooveHT3.nss'
    out = {'block': block(elf), 'static': static_plan(elf), 'entries': entries(elf)}
    print(json.dumps(out, indent=1))
    print('INERT RAM-ONLY PROBE: PASS')


if __name__ == '__main__':
    main()
