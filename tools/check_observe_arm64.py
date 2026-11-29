"""Execute the linked observer hkMain against a synthetic pinned-loader module table."""
import re
import struct
import sys
from pathlib import Path
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_SP
from elftools.elf.elffile import ELFFile
import hashlib
from check_v0_arm64 import Module, GAME, STACK, BASE, RET


def verify(elf):
    m = Module(elf)
    report = m.symbols['groove_observation']
    count = m.symbols['_ZN2hk2roL11sNumModulesE']
    # Pinned RoModule with SAIL disabled: module pointer, five ranges, build ID.
    main = m.symbols['_ZN2hk2roL8sModulesE'] + 96
    bid = GAME + 0x1000000
    signatures = Path(__file__).resolve().parents[1] / 'engine/src/sigs.hpp'
    rows = re.findall(r'\{"[^"]+", (0x\w+), (0x\w+), (0x\w+), (?:true|false)\}', signatures.read_text())
    assert rows

    # Exact linked bodies reviewed for direct calls and stack adjustments.
    # This covers hkMain after RTLD initialization, not the startup entry.
    bodies = {
        'hkMain': 'ee0a35fd09dc126157677490a15ad6e637046efb0dc0c7e4c5ad25efe740574b',
        '_ZN2hk2ro13getMainModuleEv': '59d9f3e2f4fc8c6c17a119719d6b2f429321df4fa2c01fa93907cba27c15e586',
    }
    ranges = []
    with elf.open('rb') as stream:
        image = ELFFile(stream)
        for name, digest in bodies.items():
            sym, = image.get_section_by_name('.symtab').get_symbol_by_name(name)
            start, size = sym['st_value'], sym['st_size']
            section = image.get_section(sym['st_shndx'])
            offset = start - section['sh_addr']
            assert hashlib.sha256(section.data()[offset:offset+size]).hexdigest() == digest
            ranges.append((BASE+start, BASE+start+size))

    def observe():
        writes = []
        hook = m.u.hook_add(UC_HOOK_MEM_WRITE, lambda u,k,a,n,v,d: writes.append((a,n)))
        stack = []
        def instruction(cpu, pc, size, _):
            if pc == RET: return
            assert any(lo <= pc and pc+size <= hi for lo, hi in ranges)
            stack.append(cpu.reg_read(UC_ARM64_REG_SP))
        trace = m.u.hook_add(UC_HOOK_CODE, instruction)
        try:
            m.call('hkMain')
            assert stack[0]-min(stack) == 32
        finally:
            m.u.hook_del(trace)
            m.u.hook_del(hook)
        assert all(report <= a and a+n <= report+20 or STACK <= a and a+n <= STACK+0x100000 for a,n in writes)
        return struct.unpack('<5I', m.read(report,20))

    assert observe()[1] == 1
    m.i(count,2)
    m.put(main+8,struct.pack('<2Q',GAME,0xa67000))
    m.put(main+88,struct.pack('<Q',bid))
    assert observe()[1] == 2
    m.put(bid,bytes.fromhex('03ff4a3bec96bde3a2e37ce3aa4caa0c'))
    assert observe()[1] == 2  # first 16 bytes alone do not identify the executable
    m.put(bid+16,bytes.fromhex('ae8935a8'))
    for off,first,second in rows:
        m.put(GAME+int(off,16),struct.pack('<2I',int(first,16),int(second,16)))
    assert observe() == (1,4,len(rows),0,0)
    m.put(report,bytes(20))  # independent boot
    off = int(rows[0][0],16)
    m.i(GAME+off,0)
    assert observe() == (1,3,len(rows),1,off)
    print(f'ARM64 hkMain: missing main, wrong build, {len(rows)} matching signatures, one mismatch; owned writes only; linked hkMain+getMainModule stack 32 bytes')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
