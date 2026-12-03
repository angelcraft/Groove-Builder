"""Check the A/B (--ab-only) hook plan.

Emulation builds: query the linked groove_hook_plan table.
Real builds (static mode): execute the FINAL linked hkMain of the real ELF in Unicorn against a synthetic main
module (pinned build id, every signature and cue word in place) and record every Hakkun installAtOffset call
instead of performing it. Checks the 39 offsets, their group order, the R21/V0 trigger-last order, the V0 perfect
call-site BL, that no other game byte is written, and that a failure at each group boundary installs nothing later.
No game image, SDK, Horizon service or loader is executed; installAtOffset itself is not run (Hakkun source review).
"""
import argparse
import json
from pathlib import Path
import re
import struct

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_LR, UC_ARM64_REG_PC

from check_v0_arm64 import HEAP, BASE, Module

ROOT = Path(__file__).resolve().parents[1]
BUILD_ID = bytes.fromhex('03ff4a3bec96bde3a2e37ce3aa4caa0cae8935a8')
# Synthetic main mapped below the module so the V0 perfect call-site BL (+-128 MiB) is encodable, as on the console
# where subsdk modules are mapped after main. The distance itself is a runtime fact this check does not prove.
NEAR = BASE - 0x4000000
GROUPS = ('kSigsB2', 'kSigsMulti', 'kSigsV0')
PERFECT_SITE, PERFECT_ENTRY = 0x206A54, 'groove_v0_perfect_site_entry'
B2_TRIGGER, R21_TRIGGER, V0_TRIGGER = 0x5096F0, 0x4202C0, 0x1CD9A0


def hook_sites():
    header = (ROOT/'engine/src/sigs.hpp').read_text()
    out = {}
    for group in GROUPS:
        body = header.split(' '+group+'[] = {', 1)[1].split('};', 1)[0]
        out[group] = [int(o, 16) for o in re.findall(r'\{"[^"]+", (0x\w+), 0x\w+, 0x\w+, true\}', body)]
    return out


def verify_emulation(root, expected):
    m = Module(root/'build/GrooveHT3.nss')
    count = m.call('groove_hook_plan', HEAP, 64)
    assert 0 < count <= 64
    sites = [struct.unpack('<IIQQ', m.read(HEAP+24*i, 24))[0] for i in range(count)]
    assert count == len(expected) and set(sites) == expected, (count, sorted(set(sites) ^ expected))
    print(f'{count} unique B2/Multi/V0 hook sites; no legacy or cosmetic entries')


class RealBoot(Module):
    """hkMain of the real ELF with installAtOffset intercepted (x1 = RoModule*, x2 = offset, x3 = target/instr)."""
    def __init__(self, elf, fail_at=None):
        super().__init__(elf)
        u = self.u
        u.mem_map(NEAR, 0x2000000)
        mods = self.symbols['_ZN2hk2roL8sModulesE']; main = mods + 96
        self.i(self.symbols['_ZN2hk2roL11sNumModulesE'], 2)
        self.main = main
        self.put(main, struct.pack('<Q', NEAR)); self.put(main+8, struct.pack('<2Q', NEAR, 0xa67000))
        bid = NEAR + 0x1000000
        self.put(main+88, struct.pack('<Q', bid)); self.put(bid, BUILD_ID)
        for name in ('sigs.hpp', 'cuefns.hpp'):
            for off, w0, w1 in re.findall(r'(0x[0-9A-Fa-f]+), (0x[0-9A-Fa-f]{8}), (0x[0-9A-Fa-f]{8})',
                                          (ROOT/'engine/src'/name).read_text()):
                self.put(NEAR+int(off, 16), struct.pack('<II', int(w0, 16), int(w1, 16)))
        self.installs, self.game_writes, self.fail_at, self.lookups = [], [], fail_at, []
        self.entry_names = sorted(n for n in self.symbols if 'installAtOffset' in n)
        entries = {self.symbols[n] for n in self.entry_names}
        for pc in entries:
            u.hook_add(UC_HOOK_CODE, self.install, begin=pc, end=pc)
        lk = self.symbols.get('_ZN2hk2ro12lookupSymbolEPKc')  # absent from the RAM-only inert probe (never linked)
        if lk is not None:
            u.hook_add(UC_HOOK_CODE, self.lookup, begin=lk, end=lk)
        u.hook_add(UC_HOOK_MEM_WRITE, lambda uc, k, a, n, v, d: self.game_writes.append(a), begin=NEAR, end=NEAR+0x1ffffff)

    def ret(self, value):
        self.u.reg_write(UC_ARM64_REG_X0, value); self.u.reg_write(UC_ARM64_REG_PC, self.u.reg_read(UC_ARM64_REG_LR))

    def install(self, u, pc, size, _):
        x = [u.reg_read(UC_ARM64_REG_X0+i) for i in range(4)]
        assert x[1] == self.main, ('install on a module other than main', hex(x[1]))
        self.installs.append((x[2], x[3], pc))
        self.ret(0x1234 if len(self.installs) - 1 == self.fail_at else 0)  # nonzero Result = failure

    def lookup(self, u, *_):  # hkMain must not resolve SDK symbols (no nn::fs/os before nnMain)
        self.lookups.append(self.read(u.reg_read(UC_ARM64_REG_X0), 96).split(b'\0')[0])
        self.ret(0)

    def log(self):
        start = self.symbols['_ZN12_GLOBAL__N_17gLogBufE']
        n = struct.unpack('<I', self.read(self.symbols['_ZN12_GLOBAL__N_17gLogLenE'], 4))[0]
        return self.read(start, n).decode(errors='replace')


def bl(site, target):
    d = (target - site) >> 2
    assert -(1 << 25) <= d < (1 << 25)
    return 0x94000000 | (d & 0x3FFFFFF)


def verify_real(root, groups):
    elf = root/'build/GrooveHT3.nss'
    expected = [o for g in GROUPS for o in groups[g]]
    b = RealBoot(elf); b.call('hkMain')
    sites = [o for o, _, _ in b.installs]
    log = b.log()
    assert len(b.entry_names) == 2 and all('Trampoline' in n or 'HookOneInstr' in n for n in b.entry_names), b.entry_names
    assert not b.lookups, b.lookups
    assert not b.game_writes, [hex(a) for a in b.game_writes[:4]]
    assert len(sites) == len(set(sites)) == len(expected) == 39 and set(sites) == set(expected), \
        (len(sites), sorted(hex(s) for s in set(sites) ^ set(expected)))
    nb, nm = len(groups['kSigsB2']), len(groups['kSigsMulti'])
    assert set(sites[:nb]) == set(groups['kSigsB2']) and sites[nb-1] == B2_TRIGGER          # B2 first, H-B2 last
    assert set(sites[nb:nb+nm]) == set(groups['kSigsMulti']) and sites[nb+nm-1] == R21_TRIGGER  # R21 ctor last
    assert set(sites[nb+nm:]) == set(groups['kSigsV0']) and sites[-1] == V0_TRIGGER          # V0 MapInit last
    lo, hi = BASE, BASE + 0x400000
    for off, target, pc in b.installs:
        if off == PERFECT_SITE:
            assert target & 0xffffffff == bl(NEAR+PERFECT_SITE, b.symbols[PERFECT_ENTRY]), hex(target)
        else:
            assert lo <= target < hi, (hex(off), hex(target))  # trampoline target inside our own module
    for line in ('B2 hooks (16 tripwires + destroyPending): ACTIVE', '-> ACTIVE', 'GSV1 writes disabled', 'range=1): ACTIVE'):
        assert line in log, line
    assert 'HT2ctor' not in log and 'title hook' not in log and 'sky hook' not in log
    # Fail closed at every boundary: a failure inside group k installs nothing from later groups.
    cases = {'B2 first': 0, 'H-B2 (last B2)': nb-1, 'R21 first': nb, 'R21 ctor': nb+nm-1, 'V0 first': nb+nm, 'V0 MapInit': 38}
    for name, k in cases.items():
        f = RealBoot(elf, fail_at=k); f.call('hkMain')
        got = [o for o, _, _ in f.installs]
        assert len(got) == k+1 and not f.game_writes, (name, len(got))
        assert f.read(f.symbols['_ZN12_GLOBAL__N_17gV0LiveE'], 1) == b'\0', name
    print(f'real A/B ELF: hkMain installs {len(sites)} unique sites (B2 {nb} H-B2 last, R21 {nm} ctor last, '
          f'V0 {len(sites)-nb-nm} MapInit last), perfect-site BL to own entry, trampolines target own module, '
          f'0 other game writes, 0 SDK lookups; fail-closed at {len(cases)} group boundaries')
    return {'sites': len(sites), 'boundaries': len(cases)}


def verify(root):
    manifest = json.loads((root/'build-manifest.json').read_text())
    if not all(manifest.get(k) is True for k in ('ab_only', 'volatile_diagnostic')):
        raise ValueError('expected volatile A/B profile')
    groups = hook_sites()
    if manifest.get('emulation') is True:
        return verify_emulation(root, {o for g in groups.values() for o in g})
    return verify_real(root, groups)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('build', type=Path)
    verify(p.parse_args().build)
