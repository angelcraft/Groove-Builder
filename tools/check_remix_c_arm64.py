"""Execute the existing ARM64 C chart parser and workers with modelled callees."""
import argparse
import json
import re
from pathlib import Path
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_X0
from check_v0_arm64 import GAME, HEAP, STACK, Module

NS = '_ZN12_GLOBAL__N_1'
RING, KAERU = 9, 5
HOOP, FROG, CUT = 0x217960, 0x1b8db0, 0x4d7b40
EXPECTED = [
    (2, HOOP, RING, -1), (5, HOOP, RING, 2), (8, HOOP, RING, -1), (11, HOOP, RING, 2),
    (16, CUT, KAERU, 0),
    (18, FROG, KAERU, 3), (21, FROG, KAERU, 3), (24, FROG, KAERU, 3), (27, FROG, KAERU, 3),
    (32, CUT, RING, 0),
    (34, HOOP, RING, -1), (37, HOOP, RING, 2), (40, HOOP, RING, -1), (43, HOOP, RING, 2),
]


def verify(elf, root):
    from make_v0_custom_remix_c import PACKAGE_ID

    m = Module(elf)
    events, preloads = [], []
    stage, thread, data = HEAP+0x10000, HEAP+0x20000, HEAP+0x30000
    syms = m.symbols
    clock = thread+0x278
    stop_at = None
    m.put(syms[NS+'5gBaseE'], struct.pack('<Q', GAME))
    reg = (root/'slots.json').read_bytes()
    m.put(data, reg)
    assert m.call('_ZN6groove2v013parseRegistryEPKcjRNS0_8RegistryE', data, len(reg), data+0x4000) == 1
    assert m.read(data+0x4008, 97).split(b'\0')[0].decode() == PACKAGE_ID
    manifest = json.loads((root/'levels'/PACKAGE_ID/'manifest.json').read_bytes())
    raw = (root/'levels'/PACKAGE_ID/manifest['timeline']['path']).read_bytes()
    m.put(data, raw)
    assert m.call('_ZN6groove8parseGtfERNS_13MultiTimelineEPKcl', syms[NS+'3gMtE'], data, len(raw)) == 1
    for game, worker in ((RING,0),(KAERU,1)):
        m.i(syms[NS+'7gSlotOfE']+4*game, game)
        m.i(syms[NS+'9gThreadOfE']+4*game, worker)
    # Model successful cue signature checks, as in the installed engine after preflight.
    cue_header = (Path(__file__).resolve().parents[1]/'engine/src/cuefns.hpp').read_text()
    entries = cue_header.split('kCueFns[] = {',1)[1].split('};',1)[0]
    offsets = [int(raw,16) for raw in re.findall(r'^\s*\{\d+, (0x[\dA-Fa-f]+),', entries, re.M)]
    for off in (HOOP, FROG):
        m.put(syms[NS+'8gCueFnOkE']+offsets.index(off), b'\1')

    def intercept(cpu, pc, size, _):
        off = pc-GAME
        x = [cpu.reg_read(UC_ARM64_REG_X0+i) for i in range(6)]
        tick = struct.unpack('<I', m.read(clock,4))[0]
        result = 0
        if off == 0x514d70:
            m.i(clock, tick+x[1])
        elif off == 0x514dd0:
            result = int(stop_at is not None and tick >= stop_at)
        elif off == CUT:
            assert x[:2] == [stage+0x6e00, thread]
            events.append((tick//480, off, x[2], 0))
            assert tick%480 == 0
        elif off == 0x4d9ea0:
            result = stage+x[1]
        elif off == 0x4d9dc0:
            assert x[0] == stage and x[2]&0xffffffff == 0xffffffff and x[3] == 0
            preloads.append(x[1])
        elif off in (HOOP,FROG):
            assert x[1] == thread and x[3:] == [0,0,0] and tick%480 == 0
            arg = struct.unpack('<i',struct.pack('<I',x[2]&0xffffffff))[0]
            events.append((tick//480, off, x[0]-stage, arg))
        cpu.reg_write(UC_ARM64_REG_X0, result)
        cpu.reg_write(UC_ARM64_REG_PC, cpu.reg_read(UC_ARM64_REG_LR))

    for off in (0x514d70,0x514dd0,0x514fb0,0x514fd0,0x514ff0,0x4daa70,
                0x4d9ea0,0x4d9dc0,0x4d9e10,HOOP,FROG,CUT):
        m.u.hook_add(UC_HOOK_CODE, intercept, begin=GAME+off, end=GAME+off)

    def run(symbol):
        m.i(clock, 0)
        m.lowsp = STACK+0xF0000
        m.call(NS+symbol, stage, thread)
        return STACK+0xF0000-m.lowsp

    director = run('15mDirectorThreadEPvS0_')
    assert preloads == [KAERU]
    switch = run('13mSwitchThreadEPvS0_')
    cue0 = run('10mCueThreadILi0EEEvPvS1_')
    cue1 = run('10mCueThreadILi1EEEvPvS1_')
    assert sorted(events) == EXPECTED, events
    events.clear()
    stop_at = 32*480
    run('13mSwitchThreadEPvS0_')
    assert events == [(16,CUT,KAERU,0)]
    events.clear()
    stop_at = None
    run('13mSwitchThreadEPvS0_')
    assert events == [row for row in EXPECTED if row[1] == CUT]
    print(json.dumps({'cues':12, 'switches':2, 'preload_slot':5,
                      'stack_bytes_module_only':{'director':director,'switch':switch,'ring':cue0,'kaeru':cue1},
                      'modelled_callees':True, 'hardware_tested':False},indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('elf',type=Path)
    parser.add_argument('diag_root',type=Path)
    args = parser.parse_args()
    verify(args.elf,args.diag_root)
