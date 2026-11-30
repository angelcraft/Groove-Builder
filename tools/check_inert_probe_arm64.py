#!/usr/bin/env python3
"""GE-154 phase 2: check the INERT stack-probe build (tools/build_engine.py --inert-probe).

1. Static plan (real ELF): run the FINAL hkMain in Unicorn against the synthetic main of check_ab_profile_arm64
   (pinned build id, every signature word in place) with installAtOffset intercepted. Requires exactly the 39 A/B
   sites in the A/B order, every trampoline target = its own probe entry, the perfect call site = BL to probe entry 37,
   0 game writes, 0 SDK lookups, status 0x100, and fail-closed at EVERY one of the 39 positions (nothing installed
   after a failure).
2. Entries: execute each of the 39 probe entries from the final ELF with random x0-x8/x18-x30/q0-q31 and a synthetic
   nn::os::ThreadType (+0x50 stack, +0x58 size via TPIDRRO_EL0+0x1F8). The entry must reach the trampoline backup
   (or the original BL callee for the call site) with every non-scratch register and SP unchanged, and record count,
   depth, free, size class exactly. Also: no ThreadType -> svcQueryMemory path (kernel clobbering x9-x17 modelled),
   failed svc, 64 KiB thread.
3. Flush (entry 38 = V0 MapInit): fake nn::fs served through hk::ro::lookupSymbol. Flushes only with a verified
   >= 192 KiB free stack, only when profile.txt is exactly "groove-diag/1\\n", writes only the probe file, paints and
   measures a simulated SDK depth, never writes below the thread stack base, and preserves all registers.
No game image, SDK or Horizon is executed; this is not a device test.
"""
import argparse, json, random, struct, sys
from pathlib import Path
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import *

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ab_profile_arm64 import RealBoot, NEAR, bl  # noqa: E402

ORDER = [0x2AB5F0, 0x2ABA50, 0x2ABEB0, 0x2AC310, 0x2AC750, 0x4291A0, 0x4291D0, 0x429200, 0x429230, 0x429260,
         0x420C40, 0x420C70, 0x420CA0, 0x420CD0, 0x420D00, 0x509640, 0x5096F0, 0x4207F0, 0x420720, 0x4202C0,
         0x1CE200, 0x1D2CC0, 0x1CBCA0, 0x1CD4E0, 0x1CC420, 0x3F70, 0x1D3130, 0x48B0, 0x4A30, 0x4A70,
         0x4890, 0x4860, 0x137050, 0x1D39D0, 0x1D38A0, 0x3D60, 0x2064A0, 0x206A54, 0x1CD9A0]
PERFECT, TRIGGER = 37, 38
TAG = b"groove-diag/1\n"
BASE = 0x80000000; HEAP = 0x40000000; STK = 0x50000000; FAKE = 0x60000000
TLS, TT = HEAP + 0x10000, HEAP + 0x20000
FS = ['_ZN2nn2fs11MountSdCardEPKc', '_ZN2nn2fs15CreateDirectoryEPKc', '_ZN2nn2fs10CreateFileEPKcl',
      '_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci', '_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm',
      '_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE', '_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE',
      '_ZN2nn2fs9CloseFileENS0_10FileHandleE']
PROFILE, OUT = b'ht3sd:/groove-diag/profile.txt', b'ht3sd:/groove-diag/log/stack_probe.bin'
QREGS = [UC_ARM64_REG_Q0 + i for i in range(32)]
KEPT = [UC_ARM64_REG_X0 + i for i in range(9)] + [UC_ARM64_REG_X18 + i for i in range(11)] + \
       [UC_ARM64_REG_X29, UC_ARM64_REG_X30, UC_ARM64_REG_SP] + QREGS


def status_of(b):
    return struct.unpack('<I', b.read(b.symbols['groove_probe_header'] + 20, 4))[0]


def static_plan(elf):
    b = RealBoot(elf); b.call('hkMain')
    sites = [o for o, _, _ in b.installs]
    assert sites == ORDER, [hex(s) for s in sites]
    assert not b.lookups and not b.game_writes, (b.lookups, b.game_writes[:4])
    # exactly two install entries: Hakkun's out-of-line static trampoline and the out-of-line HookOneInstr wrapper
    assert len(b.entry_names) == 2 and any('TrampolineStaticBase' in n for n in b.entry_names) and \
        any('ProbeOneInstr' in n for n in b.entry_names), b.entry_names
    for i, (off, target, _) in enumerate(b.installs):
        entry = b.symbols['groove_probe_entry_%d' % i]
        if i == PERFECT:
            assert target & 0xffffffff == bl(NEAR + off, entry), hex(target)
        else:
            assert target == entry, (hex(off), hex(target))
    assert status_of(b) == 0x100, hex(status_of(b))
    for k in range(len(ORDER)):
        f = RealBoot(elf, fail_at=k); f.call('hkMain')
        got = [o for o, _, _ in f.installs]
        assert got == ORDER[:k + 1] and not f.game_writes, (k, len(got))
        assert status_of(f) in (5, 7, 10), (k, status_of(f))
    return {'sites': len(sites), 'fail_closed_positions': len(ORDER)}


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
        self.rng, self.files, self.handles, self.fscalls, self.lookups = rng, {}, {}, [], []
        self.qm = None; self.simdepth = 0; self.svc = 0; self.writes = []
        a = self.sym['groove_probe_sites']
        for i in range(39):  # hkMain initialises minFree/qmMinFree to ~0
            u.mem_write(a + 64 * i + 24, b'\xff' * 8); u.mem_write(a + 64 * i + 48, b'\xff' * 8)
        u.mem_write(self.sym['groove_probe_perfect_target'], struct.pack('<Q', FAKE + 0x8000))
        u.hook_add(UC_HOOK_INTR, self.intr)
        lk = self.sym['_ZN2hk2ro12lookupSymbolEPKc']
        u.hook_add(UC_HOOK_CODE, self.lookup, begin=lk, end=lk)
        u.hook_add(UC_HOOK_CODE, self.fs, begin=FAKE, end=FAKE + 4 * len(FS) - 1)
        u.hook_add(UC_HOOK_MEM_WRITE, lambda uc, k, a, n, v, d: self.writes.append((a, n)))

    def x(self, i): return self.u.reg_read(UC_ARM64_REG_X0 + i)
    def rd(self, a, n): return bytes(self.u.mem_read(a, n))
    def cstr(self, a): return self.rd(a, 128).split(b'\0')[0]
    def ret(self, v):
        self.u.reg_write(UC_ARM64_REG_X0, v); self.u.reg_write(UC_ARM64_REG_PC, self.u.reg_read(UC_ARM64_REG_LR))

    def intr(self, uc, intno, _):
        pc = uc.reg_read(UC_ARM64_REG_PC)
        ins = struct.unpack('<I', self.rd(pc - 4, 4))[0]
        assert ins == 0xD40000C1, hex(ins)  # svc #6 only
        self.svc += 1
        out = self.x(0)
        if self.qm is None: uc.reg_write(UC_ARM64_REG_X0, 0xE401)
        else:
            base, size, state = self.qm
            uc.mem_write(out, struct.pack('<QQ6I', base, size, state, 0, 3, 0, 0, 0))
            uc.reg_write(UC_ARM64_REG_X0, 0)
        uc.reg_write(UC_ARM64_REG_X1, 0)
        for r in range(9, 18): uc.reg_write(UC_ARM64_REG_X0 + r, 0xDEAD0000 + r)  # model a clobbering kernel

    def lookup(self, uc, *_):
        n = self.cstr(self.x(0)).decode(); self.lookups.append(n)
        self.ret(FAKE + 4 * FS.index(n) if n in FS else 0)

    def fs(self, uc, pc, *_):
        k = (pc - FAKE) // 4; name = FS[k]; self.fscalls.append(name)
        if self.simdepth:  # a simulated SDK frame below the current SP
            sp = uc.reg_read(UC_ARM64_REG_SP); uc.mem_write(sp - self.simdepth, b'\x11' * 16)
        r = 0
        if k == 1: r = 0x402
        elif k == 2: self.files.setdefault(self.cstr(self.x(0)), bytearray())
        elif k == 3:
            p = self.cstr(self.x(1))
            if p in self.files:
                h = len(self.handles) + 1; self.handles[h] = p; uc.mem_write(self.x(0), struct.pack('<Q', h))
            else: r = 0x202
        elif k == 4:
            data = self.files[self.handles[self.x(0)]][self.x(1):self.x(1) + self.x(3)]
            uc.mem_write(self.x(2), bytes(data))
        elif k == 5:
            f = self.files[self.handles[self.x(0)]]; off, n = self.x(1), self.x(3)
            f[off:off + n] = self.rd(self.x(2), n)
        elif k == 6: uc.mem_write(self.x(0), struct.pack('<q', len(self.files[self.handles[self.x(1)]])))
        self.ret(r)

    def thread(self, base, size):
        self.u.mem_write(TLS + 0x1F8, struct.pack('<Q', TT if base else 0))
        self.u.mem_write(TT + 0x50, struct.pack('<QQ', base, size))

    def run(self, i, sp):
        u, rng = self.u, self.rng
        init = {}
        for r in KEPT:
            v = sp if r == UC_ARM64_REG_SP else rng.getrandbits(128 if r in QREGS else 64)
            u.reg_write(r, v); init[r] = u.reg_read(r)
        stop = FAKE + 0x8000 if i == PERFECT else self.sym['groove_probe_backup'] + 20 * i
        got = {}
        def at(uc, *_):
            got.update({r: uc.reg_read(r) for r in KEPT}); uc.emu_stop()
        h = u.hook_add(UC_HOOK_CODE, at, begin=stop, end=stop)
        self.writes = []
        u.emu_start(self.sym['groove_probe_entry_%d' % i], 0, count=3000000)
        u.hook_del(h)
        assert got, ('entry did not reach its original', i)
        bad = [r for r in KEPT if got[r] != init[r]]
        assert not bad, (i, bad)

    def site(self, i): return struct.unpack('<8Q', self.rd(self.sym['groove_probe_sites'] + 64 * i, 64))


def entries(elf):
    p = Probe(elf, random.Random(154))
    base, size = STK + 0x100000, 0x100000
    p.thread(base, size)
    for i in range(38):  # MapInit (38) is exercised in flush()
        for d in (0x40, 0x9000):
            p.run(i, base + size - d)
        c, oor, mx, mn, mask, qmx, qmn, msz = p.site(i)
        assert (c, oor, mx, mn, mask, msz) == (2, 0, 0x9000, size - 0x9000, 2, size), (i, p.site(i))
        assert all(STK <= a < STK + 0x400000 or BASE <= a < BASE + p.end for a, n in p.writes) and \
            not any(STK <= a < STK + 0x400000 for a, n in p.writes), (i, 'normal path must not touch the stack')
    p.thread(STK, 0x10000); p.run(5, STK + 0x10000 - 0x2000)           # 64 KiB worker
    p.thread(STK, 0x10000); p.run(5, STK + 0x20000)                    # SP outside the ThreadType stack
    p.qm = (STK, 0x10000, 0x0B)
    p.thread(0, 0); p.run(5, STK + 0x8000)                             # no ThreadType: QueryMemory
    p.qm = None; p.run(5, STK + 0x8000)                                # svc failure: count only
    c, oor, mx, mn, mask, qmx, qmn, msz = p.site(5)
    assert c == 6 and oor == 3 and mx == 0x9000 and mn == 0xE000 and qmx == 0x8000 and qmn == 0x8000, p.site(5)
    assert mask & 1 and mask & 2 and mask & 8 and mask & (1 << (32 + 0x0B)), hex(mask)
    assert p.svc == 3 and not p.lookups and not p.fscalls, (p.svc, p.lookups)
    m = Probe(elf, random.Random(9)); m.thread(base, size)          # negative: a clobbered x0 must be caught
    m.u.mem_write(m.sym['groove_probe_entry_3'], struct.pack('<I', 0x910003E0))  # mov x0, sp
    try: m.run(3, base + size - 0x40); raise RuntimeError('mutation not detected')
    except AssertionError: pass
    return {'entries': 39, 'mutation_detected': True, 'preserved': 'x0-x8,x18-x30,sp,q0-q31', 'normal_path_stack_bytes': 0, 'svc_paths': 3}


def decode(blob):
    hdr = struct.unpack_from('<8s4I4Q2IQ', blob, 0)
    return {'magic': hdr[0], 'version': hdr[1], 'sites': hdr[2], 'installed': hdr[3], 'status': hdr[4],
            'flushes': hdr[5], 'fsDepthFirst': hdr[6], 'fsDepthMax': hdr[7], 'lastFlushFree': hdr[8],
            'lastMode': hdr[9], 'paintOverflow': hdr[10],
            'offsets': list(struct.unpack_from('<39I', blob, 80)),
            'site': [struct.unpack_from('<8Q', blob, 240 + 64 * i) for i in range(39)]}


def flush(elf):
    res = {}
    p = Probe(elf, random.Random(1)); base, size = STK + 0x100000, 0x100000
    p.files[PROFILE] = bytearray(TAG); p.simdepth = 6000; p.thread(base, size)
    p.run(TRIGGER, base + size - 0x1000)
    assert p.lookups == FS, p.lookups
    blob = bytes(p.files[OUT]); d = decode(blob)
    assert len(blob) == 80 + 160 + 39 * 64 and d['magic'] == b'GRVPRB01' and d['offsets'] == ORDER, d
    assert d['flushes'] == 1 and d['lastMode'] == 1 and 6000 <= d['fsDepthFirst'] < 6000 + 2048, d
    assert d['site'][TRIGGER][0] == 1 and d['site'][TRIGGER][2] == 0x1000, d['site'][TRIGGER]
    low = min(a for a, n in p.writes if STK <= a < STK + 0x400000)
    assert low >= base, hex(low)
    assert all(STK <= a < STK + 0x400000 or BASE <= a < BASE + p.end or HEAP <= a < HEAP + 0x100000
               for a, n in p.writes), 'write outside module/stack/fake heap'
    assert set(p.files) == {PROFILE, OUT} and p.files[PROFILE] == bytearray(TAG)
    res['simulated_sdk_depth_6000'] = d['fsDepthFirst']; res['file_bytes'] = len(blob)
    for content in (b'groove-diag/2\n', b'groove-diag/1', None):
        q = Probe(elf, random.Random(2)); q.thread(base, size)
        if content is not None: q.files[PROFILE] = bytearray(content)
        q.run(TRIGGER, base + size - 0x1000); n = len(q.fscalls)
        q.run(TRIGGER, base + size - 0x1000)
        assert OUT not in q.files and len(q.fscalls) == n, (content, q.fscalls)
    for b2, s2, d2 in ((STK, 0x10000, 0x100), (base, size, size - 0x20000)):
        q = Probe(elf, random.Random(3)); q.files[PROFILE] = bytearray(TAG); q.thread(b2, s2)
        q.run(TRIGGER, b2 + s2 - d2)
        assert not q.lookups and not q.fscalls, (hex(s2), q.fscalls)
    q = Probe(elf, random.Random(4)); q.files[PROFILE] = bytearray(TAG); q.thread(0, 0); q.qm = (base, size, 0x0B)
    q.run(TRIGGER, base + size - 0x1000); dd = decode(bytes(q.files[OUT]))
    assert dd['lastMode'] == 2 and dd['fsDepthFirst'] == 0, dd
    q = Probe(elf, random.Random(5)); q.files[PROFILE] = bytearray(TAG); q.thread(0, 0); q.qm = (STK, 0x400000, 0x0B)
    q.run(TRIGGER, STK + 0x300000)
    assert not q.fscalls
    res['gates'] = 'exact profile, >=192 KiB verified free, QueryMemory region <= 1 MiB + 64 KiB, 64 KiB thread never'
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('build', type=Path)
    a = ap.parse_args()
    m = json.loads((a.build / 'build-manifest.json').read_text())
    assert m.get('inert_probe') is True and not m.get('ab_only') and not m.get('emulation'), 'expected --inert-probe'
    elf = a.build / 'build/GrooveHT3.nss'
    out = {'static': static_plan(elf), 'entries': entries(elf), 'flush': flush(elf)}
    print(json.dumps(out, indent=1))
    print('INERT PROBE: PASS')


if __name__ == '__main__':
    main()
