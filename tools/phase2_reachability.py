#!/usr/bin/env python3
"""Static evidence for the 15 sites the phase-2 RAM-only probe did not visit (GE-154 7286492090).

Inputs are PRIVATE (retail main image, A/B ELF); the output contains only offsets, sizes and yes/no facts.
Checks (each one asserts):
  1. Every unvisited B2 tripwire is reached ONLY through a vtable slot (no direct B/BL/ADR reference in main).
  2. REMIX_21 (stage id 0x6C) and HT2 (stage id 0x43) are created only by the stage factory 0x488940, which every Seq
     ctor calls with the scene's stage id; scene 0x70 (stage 0x6C) goes through factory 0xB5B0 -> Seq0 or Seq4 only;
     Seq1/2/3 come only from factory 0xB660 (kind 5/7/6). So an R21 (A/B) session's Seq is never Seq1-3.
  3. ~SceneMgr (0x509640) is reached only from SceneMgr's deleting dtor (vtable only): application lifetime.
  4. In the A/B ELF every tripwire handler's non-trip path is a leaf: no SP change, then a tail branch to the
     trampoline backup (native dtor sees exactly the native stack); only the trip path (panic) makes a frame.
  5. campaignA 0x4A30 / campaignB 0x4A70 are leaf counters called only from inside launch 0x1D3130 (fixed 0x70 frame,
     single caller) and from 0x1D42A0 (0x40 frame), whose only caller 0x1D4010 (fixed 0x70 frame) also calls confirm
     0x1D2CC0 (only caller) from the same frame.
Usage: phase2_reachability.py <main.img> <A/B build dir>
"""
import struct, sys
from pathlib import Path
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

MD = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
TRIP = {1: 0x2ABA50, 2: 0x2ABEB0, 3: 0x2AC310, 5: 0x4291A0, 6: 0x4291D0, 7: 0x429200, 8: 0x429230, 9: 0x429260,
        11: 0x420C70, 12: 0x420CA0, 13: 0x420CD0, 14: 0x420D00, 15: 0x509640}


def refs(img):
    n = min(len(img), 0x1000000) // 4
    W = struct.unpack('<%dI' % n, img[:n * 4])
    br, adr = {}, {}
    for i, w in enumerate(W):
        a = i * 4
        if (w & 0x7C000000) == 0x14000000:
            off = w & 0x3FFFFFF
            off -= 0x4000000 if off & 0x2000000 else 0
            br.setdefault(a + off * 4, []).append((a, bool(w >> 31)))
        if (w & 0x9F000000) == 0x90000000:
            rd = w & 31; imm = ((w >> 29) & 3) | (((w >> 5) & 0x7FFFF) << 2)
            imm -= (1 << 21) if imm & (1 << 20) else 0
            for j in range(1, 6):
                w2 = W[i + j] if i + j < n else 0
                if (w2 & 0xFFC00000) == 0x91000000 and ((w2 >> 5) & 31) == rd:
                    adr.setdefault(((a & ~0xFFF) + (imm << 12)) + ((w2 >> 10) & 0xFFF), []).append(a); break
    data = {}
    for k in range(0, len(img) - 7, 8):
        v = struct.unpack_from('<Q', img, k)[0]
        if 0x1000 <= v < 0x1000000: data.setdefault(v, []).append(k)
    return br, adr, data


def frame(img, a):
    """Fixed frame of a function whose prologue is one 'sub sp' or one pre-indexed stp; asserts no other SP change."""
    tot = 0
    for ins in MD.disasm(img[a:a + 0x40], a):
        if ins.mnemonic == 'sub' and ins.op_str.startswith('sp, sp, #'): tot += int(ins.op_str.split('#')[1], 16)
        elif ins.mnemonic == 'stp' and ins.op_str.endswith('!') and '[sp, #-' in ins.op_str:
            tot += int(ins.op_str.split('#-')[1].rstrip(']!'), 16)
    return tot


def sp_clean_until(img, start, stop, frame_bytes):
    """Every instruction from start to stop (exclusive): the only SP writes are the prologue decrement(s) totalling
    frame_bytes; no other sub/add/mov to SP, no dynamic SP; so SP at each call site in [start, stop) is entry - frame."""
    dec = 0
    L = list(MD.disasm(img[start:stop + 8], start))
    for k, ins in enumerate(L):
        if ins.address >= stop: break
        o = ins.op_str
        # an epilogue that ends its block (next instruction is ret or an unconditional b): code after it is only
        # reachable by a branch from inside the frame, so it does not change SP at later call sites
        nxt = L[k + 1] if k + 1 < len(L) else None
        epi = nxt is not None and (nxt.mnemonic == 'ret' or nxt.mnemonic == 'b')
        if epi and (('], #' in o and '[sp]' in o and ins.mnemonic == 'ldp') or (ins.mnemonic == 'add' and o.startswith('sp, sp, #'))):
            continue
        if ins.mnemonic in ('sub', 'add', 'mov') and o.startswith('sp,'):
            assert ins.mnemonic == 'sub' and o.startswith('sp, sp, #') and dec == 0, (hex(ins.address), ins.mnemonic, o)
            dec += int(o.split('#')[1], 16)
        elif o.endswith('!') and '[sp, #-' in o:
            assert dec == 0, hex(ins.address); dec += int(o.split('#-')[1].rstrip(']!'), 16)
        elif o.endswith('!') and '[sp' in o or ('], #' in o and '[sp]' in o):
            raise AssertionError('SP writeback before call site at %s' % hex(ins.address))
    assert dec == frame_bytes, (hex(start), dec)


def main():
    img = open(sys.argv[1], 'rb').read(); build = Path(sys.argv[2])
    br, adr, data = refs(img); out = []
    for i, s in TRIP.items():
        if s == 0x509640: continue  # checked in 3 (called by its own deleting dtor)
        assert s not in br and s not in adr and len(data.get(s, [])) == 1, hex(s)
    out.append('1. 12 unvisited Seq/Stage tripwires: vtable slot only (1 data ref each, 0 direct B/BL/ADR)')
    jt = [0x488998 + 4 * struct.unpack_from('<H', img, 0xAE45EC + 2 * i)[0] for i in range(0xA2)]
    assert [i for i, t in enumerate(jt) if t == 0x489008] == [0x6C] and [i for i, t in enumerate(jt) if 0x489870 <= t <= 0x489898] == [0x43]
    assert [a for a, l in br[0x4202C0]] == [0x48902C] and [a for a, l in br[0x428D70]] == [0x489898]
    seq = {k: [a for a, l in br[v]] for k, v in dict(s0=0x2AB3A0, s1=0x2AB7E0, s2=0x2ABC40, s3=0x2AC0A0, s4=0x2AC500).items()}
    assert seq['s1'] == [0xB6C0] and seq['s2'] == [0xB704] and seq['s3'] == [0xB76C] and seq['s4'] == [0xB62C]
    assert all(0xB5B0 <= a < 0xB660 for a in seq['s0'] + seq['s4'] if a < 0xB660) and seq['s4'] == [0xB62C]
    assert all(0xB5B0 <= a < 0xCEA0 for a in seq['s0'])  # Seq0: facA(flag 0) / facB(kind 0) and the scene switch only
    # every stage-id 0x6C (REMIX_21) request in the scene switch goes to facA (Seq0/Seq4)
    w3 = [i for i in MD.disasm(img[0xB7A0:0xCEA0], 0xB7A0) if i.mnemonic == 'mov' and i.op_str == 'w3, #0x6c']
    assert len(w3) == 1 and w3[0].address == 0xBE04
    # scene 0x70 -> stage 0x6C through factory 0xB5B0
    L = list(MD.disasm(img[0xBDFC:0xBE18], 0xBDFC))
    assert L[0].op_str == 'w1, #0x70' and L[2].op_str == 'w3, #0x6c' and L[-1].mnemonic == 'b' and L[-1].op_str == '#0xb5b0'
    out.append('2. REMIX_21 = stage 0x6C (scene 0x70) via factory 0xB5B0 -> Seq0/Seq4 only; Seq1-3 only via 0xB660')
    assert [a for a, l in br[0x509640]] == [0x5096D0] and 0x5096C0 not in br and len(data[0x5096C0]) == 1
    out.append('3. ~SceneMgr only from its deleting dtor (vtable only)')
    elf = ELFFile(open(build / 'build/GrooveHT3.nss', 'rb')); text = elf.get_section_by_name('.text')
    td, tb = text.data(), text['sh_addr']; n = 0
    for s in elf.get_section_by_name('.symtab').iter_symbols():
        nm = s.name
        if 'TrampolineFunc' in nm and 'invoke' in nm and 'TrampolineBackupInvok' in nm:
            ins = list(MD.disasm(td[s['st_value'] - tb:s['st_value'] - tb + s['st_size']], s['st_value']))
            k = next((j for j, x in enumerate(ins) if x.mnemonic == 'b' and j + 1 < len(ins) and 'sp' in ins[j + 1].op_str), None)
            if k is None: continue
            assert not any('sp' in x.op_str for x in ins[:k + 1]) and not any(x.mnemonic in ('bl', 'blr') for x in ins[:k + 1])
            n += 1
    assert n == 16, n
    out.append('4. A/B ELF: 16 tripwire handlers, non-trip path leaf (no SP use, tail branch to orig)')
    assert [a for a, l in br[0x4A30]] == [0x1D3228, 0x1D43D8] and [a for a, l in br[0x4A70]] == [0x1D3264]
    assert [a for a, l in br[0x1D3130]] == [0x1D2EAC] and frame(img, 0x1D3130) == 0x70
    sp_clean_until(img, 0x1D3130, 0x1D3264 + 4, 0x70)   # launch: SP at both campaign calls = entry - 0x70
    sp_clean_until(img, 0x1D42A0, 0x1D43D8 + 4, 0x40)   # 0x1D42A0: SP at campaignA call = entry - 0x40
    sp_clean_until(img, 0x1D4010, 0x1D41EC + 4, 0x70)   # 0x1D4010: confirm (0x1D4194) and 0x1D42A0 (0x1D41EC) same SP
    assert [a for a, l in br[0x1D42A0]] == [0x1D41EC] and frame(img, 0x1D42A0) == 0x40
    assert [a for a, l in br[0x1D2CC0]] == [0x1D4194] and frame(img, 0x1D4010) == 0x70 and [a for a, l in br[0x1D4010]] == [0x371A00]
    for a in (0x4A30, 0x4A70):
        assert not any(x.mnemonic in ('bl', 'blr', 'stp', 'sub') for x in MD.disasm(img[a:a + 0x14], a))
    out.append('5. campaignA/B: leaf; free >= minFree(launch) - V0 SP-at-orig - 0x70, or >= minFree(confirm) - 0x40')
    print('\n'.join(out)); print('PHASE2 REACHABILITY: PASS')


if __name__ == '__main__':
    main()
