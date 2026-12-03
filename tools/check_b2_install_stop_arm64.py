"""Run active hkMain against a synthetic main with one invalid B2 signature."""
from pathlib import Path
import re
import struct
import sys
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from check_v0_arm64 import GAME, Module


def verify(elf):
    m = Module(elf)
    main = m.symbols['_ZN2hk2roL8sModulesE'] + 96
    m.i(m.symbols['_ZN2hk2roL11sNumModulesE'], 2)
    m.put(main, struct.pack('<Q', GAME))
    m.put(main+8, struct.pack('<2Q', GAME, 0xa67000))
    bid = GAME+0x1000000
    m.put(main+88, struct.pack('<Q', bid))
    m.put(bid, bytes.fromhex('03ff4a3bec96bde3a2e37ce3aa4caa0cae8935a8'))
    header = (Path(__file__).resolve().parents[1]/'engine/src/sigs.hpp').read_text()
    for offset, w0, w1 in re.findall(r'\{"[^"]+", (0x\w+), (0x\w+), (0x\w+),', header):
        m.put(GAME+int(offset,16), struct.pack('<II', int(w0,16), int(w1,16)))
    m.put(GAME+0x5096f0, bytes(8))
    def unexpected(*args):
        raise AssertionError("unexpected install attempt or game write")
    entries = [pc for name,pc in m.symbols.items() if 'installAtOffset' in name]
    assert entries
    for pc in set(entries):
        m.u.hook_add(UC_HOOK_CODE, unexpected, begin=pc, end=pc)
    m.u.hook_add(UC_HOOK_MEM_WRITE, unexpected, begin=GAME, end=GAME+0x1ffffff)
    m.call('hkMain')
    start=m.symbols['_ZN12_GLOBAL__N_17gLogBufE']
    length=struct.unpack('<I',m.read(m.symbols['_ZN12_GLOBAL__N_17gLogLenE'],4))[0]
    assert b'B2: signature check failed' in m.read(start,length)
    print('B2 preflight rejected; hkMain returned, no hook installation call or game write')


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
