#!/usr/bin/env python3
"""Offline checks of tools/read_probe_result.py against the final inert-probe artifacts and a synthetic
sys-botbase process (same RTLD model as tools/check_diag_profiles.py). No device, no network.

The served module RX and hooked main words are the REAL post-install state: hkMain of the final ELF runs in Unicorn
with Hakkun's own TrampolineStaticBase/HookOneInstr install code (only RoModule::writeRo is emulated, applying the
bytes to the synthetic main; the trampoline RW alias is the identity). tools/probe_rx_model.py must predict those
bytes exactly (full install and partial installs), and the reader must accept them and reject a static (uninstalled)
RX, any byte changed inside or outside the backups, a non-zero unused backup and wrong hooked main words."""
import argparse
import hashlib
import struct
import sys
from pathlib import Path
from unittest.mock import patch
from elftools.elf.elffile import ELFFile
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_PC, UC_ARM64_REG_LR, UC_ARM64_REG_TPIDRRO_EL0
from read_probe_result import capture
import decode_stack_probe as dec
import probe_rx_model as rxm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_ab_profile_arm64 import RealBoot, NEAR  # noqa: E402
from check_v0_arm64 import BASE, HEAP  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


class HakkunBoot(RealBoot):
    """hkMain with the real Hakkun install path; only writeRo (main RW alias) is emulated."""
    def __init__(self, elf, fail_at=None):
        super().__init__(elf, fail_at)
        self.fail_after = fail_at
        self.writes = []
        wr = self.symbols['_ZNK2hk2ro8RoModule7writeRoEmPKvm']
        self.u.hook_add(UC_HOOK_CODE, self.write_ro, begin=wr, end=wr)
        rw = self.symbols['_ZN2hk4hook6detail16cTrampolineRwMapE']
        self.put(rw, struct.pack('<Q', self.symbols['__static_trampolines_begin__']))  # identity RW alias
        self.u.reg_write(UC_ARM64_REG_TPIDRRO_EL0, HEAP + 0x30000)

    def install(self, u, pc, size, _):  # do not intercept: let Hakkun's installAtOffset run
        pass

    def write_ro(self, u, pc, size, _):
        x = [u.reg_read(UC_ARM64_REG_X0 + i) for i in range(4)]
        assert x[0] == self.main, 'writeRo on a module other than main'
        fail = self.fail_after is not None and len(self.writes) == self.fail_after
        if not fail:
            data = self.read(x[2], x[3]); self.writes.append((x[1], data)); u.mem_write(NEAR + x[1], data)
        u.reg_write(UC_ARM64_REG_X0, 0x1234 if fail else 0); u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))


def real_install(elf_path, code, code_offset, fail_at=None):
    b = HakkunBoot(elf_path, fail_at); b.call('hkMain')
    g = b.symbols['groove_probe']
    installed, status = struct.unpack('<II', b.read(g + 20, 8))
    rx = b.read(BASE + code_offset, len(code))
    main_words = {NEAR + off + k: struct.unpack('<I', b.read(NEAR + off + k, 4))[0]
                  for off in dec.ORDER for k in (0, 4)}
    return installed, status, rx, main_words, b.writes


def check(probe):
    elf_path = probe/'build/GrooveHT3.nss'
    with elf_path.open('rb') as stream:
        elf = ELFFile(stream)
        rx, ro, rw = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD']
        code = rx.data(); module_ro = ro.data(); ro_off = ro['p_vaddr']; code_offset = rx['p_vaddr']
        mod = struct.unpack_from('<I', code, 4)[0]
        _, dyn, _, _, _, _, obj = struct.unpack_from('<4s6i', module_ro, mod-ro_off)
        sym = elf.get_section_by_name('.symtab').get_symbol_by_name('groove_probe')[0]['st_value']
        initial = rw.data()[sym-rw['p_vaddr']:sym-rw['p_vaddr']+dec.SIZE]
        backup_offset, entries, words = rxm.from_elf(elf, ROOT/'engine/src/sigs.hpp', dec.ORDER)
    start, main = BASE, NEAR

    # 1. model == real Hakkun, full and partial installs
    real = {}
    for fail_at in (None, 0, 5, 16, 17, 19, 20, 25, 37, 38):
        inst, status, rx_real, mw, writes = real_install(elf_path, code, code_offset, fail_at)
        exp_rx, hooked = rxm.expected(code, code_offset, backup_offset, entries, words, inst, main, start, status)
        assert rx_real == exp_rx, ('RX model differs from Hakkun', fail_at, inst)
        for a, w in hooked.items():
            assert mw[a] == w, ('main word model differs', fail_at, hex(a - main))
        assert len(writes) == inst and all(len(d) == 4 for _, d in writes), (fail_at, len(writes))
        changed = [k for k in range(len(code)) if rx_real[k] != code[k]]
        lo = backup_offset - code_offset
        assert all(lo <= k < lo + 20 * 39 for k in changed), 'RX changed outside the backup array'
        real[fail_at] = (inst, status, rx_real, mw)
    inst, status, rx_installed, main_words = real[None]
    assert (inst, status) == (39, 0x100) and rx_installed != code
    nchanged = sum(1 for k in range(len(code)) if rx_installed[k] != code[k])

    nodes = [main+0x5000, start+mod+obj, 0x60000000+0x5000]
    sdk, head = 0x60000000, 0x70000000
    records = {}
    raw = struct.pack('<4s6i', b'MOD0', 0x3000-0x1100, 0x4000-0x1100, 0x6000-0x1100, 0, 0, 0x5000-0x1100)
    meta = dict(mod0_offset=0x1100, mod0_sha256=hashlib.sha256(raw).hexdigest(), dynamic_offset=0x3000, module_object_offset=0x5000)
    profile = dict(main=meta, sdk=meta, sdk_anchor=dict(main_got_offset=0x3400, export_offset=0x200), sdk_auto_list_offset=0x3500)
    for i, (b, dynamic) in enumerate(((main, 0x3000), (start, mod+dyn), (sdk, 0x3000))):
        node = bytearray(64)
        struct.pack_into('<QQ', node, 0, nodes[i+1] if i < 2 else head, nodes[i-1] if i else head)
        struct.pack_into('<QQ', node, 32, b, b+dynamic)
        records[(nodes[i], 64)] = node
        if b != start:
            records[(b, 8)] = struct.pack('<II', 0, 0x1100)
            records[(b+0x1100, 28)] = raw
    records[(head, 16)] = struct.pack('<QQ', nodes[0], nodes[-1])
    records[(main+0x3400, 8)] = struct.pack('<Q', sdk+0x200)
    records[(sdk+0x3500, 8)] = struct.pack('<Q', head)
    records[(start+mod, 28)] = module_ro[mod-ro_off:mod-ro_off+28]
    records[(start+ro_off, 32)] = module_ro[:32]
    blk = start+sym
    lo = backup_offset - code_offset

    def played(counter, installed, status):
        b = bytearray(initial)
        struct.pack_into('<II', b, 20, installed, status)
        for i in range(39):
            c = 3 + counter if i < installed else 0
            struct.pack_into('<8Q', b, 224+64*i, c, 0, 0, dec.NONE, c, 0x80000 if c else dec.NONE, 0, dec.NONE)
        return bytes(b)

    accept = {'none', 'changes-once', 'partial-20'}
    faults = ('none', 'changes-once', 'partial-20', 'static-rx', 'backup-word0', 'backup-return', 'backup-tail',
              'unused-37', 'uninstalled-backup', 'pool-outside-backups', 'code-outside-pool', 'main-hook-word',
              'main-w1', 'main-bl', 'always-changing', 'header-differs', 'different-main', 'broken-list', 'ambiguous',
              'out-of-range', 'disconnect', 'incomplete')
    passed = 0
    for fault in faults:
        counters = {'main': 0, 'reads': 0}
        f_inst, f_status, f_rx, f_mw = real[20] if fault in ('partial-20', 'uninstalled-backup') else real[None]
        if fault == 'partial-20': assert (f_inst, f_status) == (20, 10), (f_inst, f_status)
        rxb = bytearray(code if fault == 'static-rx' else f_rx)
        flip = {'backup-word0': lo + 20*3, 'backup-return': lo + 20*3 + 4, 'backup-tail': lo + 20*3 + 8,
                'unused-37': lo + 20*37, 'uninstalled-backup': lo + 20*30, 'pool-outside-backups': lo + 20*39 + 16,
                'code-outside-pool': 0x2000}.get(fault)
        if flip is not None: rxb[flip] ^= 1
        mw = dict(f_mw)
        if fault == 'main-hook-word': mw[main + dec.ORDER[3]] ^= 1
        if fault == 'main-w1': mw[main + dec.ORDER[3] + 4] ^= 1
        if fault == 'main-bl': mw[main + dec.ORDER[37]] ^= 1
        reported = f_inst

        def query(cmd):
            if cmd == 'getTitleID': return '0100d9f01d474000'
            if cmd == 'getBuildID': return '03ff4a3bec96bde3'
            if cmd == 'getMainNsoBase':
                counters['main'] += 1
                return f"{main+(0x1000 if fault == 'different-main' and counters['main'] == 2 else 0):016x}"
            op, addr, n = cmd.split()
            addr, n = int(addr, 16), int(n)
            assert op == 'peekAbsolute' and 0 < n <= 128
            if fault == 'disconnect': raise ConnectionError("synthetic disconnect")
            if fault == 'incomplete': return 'aa'
            if fault == 'out-of-range' and addr == head: return struct.pack('<QQ', 1 << 39, nodes[-1]).hex()
            if fault == 'broken-list' and addr == nodes[1]: return (bytes(16)+records[(addr, n)][16:]).hex()
            if fault == 'ambiguous':
                extra = start+0x2000000; extra_node = extra+mod+obj
                if addr == nodes[1]: return (struct.pack('<Q', extra_node)+records[(addr, n)][8:]).hex()
                if addr == nodes[2]: return (records[(addr, n)][:8]+struct.pack('<Q', extra_node)+records[(addr, n)][16:]).hex()
                if addr == extra_node:
                    node = bytearray(records[(nodes[1], 64)])
                    struct.pack_into('<QQ', node, 0, nodes[2], nodes[1]); struct.pack_into('<QQ', node, 32, extra, extra+mod+dyn)
                    return node.hex()
                if extra <= addr < extra_node: addr -= extra-start
            if (addr, n) in records: return records[(addr, n)].hex()
            if n == 4 and addr in mw: return struct.pack('<I', mw[addr]).hex()
            if blk <= addr < blk+dec.SIZE:
                assert addr+n <= blk+dec.SIZE
                if addr == blk: counters['reads'] += 1
                k = counters['reads']
                c = {'changes-once': min(k, 2), 'always-changing': k}.get(fault, 0)
                b = bytearray(played(c, reported, f_status))
                if fault == 'header-differs': b[16] ^= 1
                return bytes(b[addr-blk:addr-blk+n]).hex()
            offset = addr-start-code_offset
            assert 0 <= offset <= len(code)-n, hex(addr)
            return bytes(rxb[offset:offset+n]).hex()
        try:
            with patch('rtld_observation.loader_profile', return_value=profile):
                blob, where = capture(query, probe)
        except (ValueError, ConnectionError) as exc:
            assert fault not in accept, fault
            want = {'static-rx': 'mapped RX', 'backup-word0': 'mapped RX', 'backup-return': 'mapped RX',
                    'backup-tail': 'mapped RX', 'unused-37': 'mapped RX', 'uninstalled-backup': 'mapped RX',
                    'pool-outside-backups': 'mapped RX', 'code-outside-pool': 'mapped RX',
                    'main-hook-word': 'hooked main word', 'main-w1': 'hooked main word', 'main-bl': 'hooked main word',
                    'always-changing': 'kept changing', 'header-differs': 'differ from the verified ELF'}.get(fault)
            assert want is None or want in str(exc), (fault, str(exc))
        else:
            assert fault in accept, fault
            r = dec.decode(blob)
            want = 'STOP' if fault == 'partial-20' else 'PASS-MEASURED'
            assert r['overall'] == want and where['block_address'] == hex(blk), (fault, r['overall'])
            assert where['installed'] == reported and where['main_words_checked'] == (2*reported - (reported > 37)), where
        passed += 1
    print(f'model == real Hakkun install for 10 install lengths (39 full: {nchanged} RX bytes differ from the ELF, '
          f'all inside groove_probe_backup); {passed} reader scenarios passed ({len(accept)} accepted, '
          f'{passed-len(accept)} rejected); block at module+{sym:#x}')


if __name__ == '__main__':
    p = argparse.ArgumentParser(); p.add_argument('probe', type=Path); check(p.parse_args().probe)
