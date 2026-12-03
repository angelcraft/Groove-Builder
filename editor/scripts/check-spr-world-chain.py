"""Run the original 0x4F7068..0x4F70F8 matrix-composition block with synthetic inputs.

Requires the PR #10 harness in --harness-root, unicorn, and the owner's existing
retail --image. Does not boot a scene, draw pixels, or recover live parents.
Only synthetic matrices/results may be written with --out.
"""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import struct
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True, type=Path)
    parser.add_argument('--harness-root', required=True, type=Path)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.harness_root / 'tests' / 'emulation'))
    from spr_harness import Harness, G, STK, EXPECTED_SHA256, EXPECTED_SIZE
    from spr_parse import part_matrix, mul_matrix
    from unicorn import arm64_const as k
    image = args.image.read_bytes()
    if len(image) != EXPECTED_SIZE or hashlib.sha256(image).hexdigest() != EXPECTED_SHA256:
        raise ValueError('Retail main.img SHA mismatch; never regenerate or modify automatically')
    h = Harness(image)
    mgr, obj, out = h.alloc(0x3000), h.alloc(0x180), h.alloc(0x40)

    def put(addr, m):
        h.mu.mem_write(addr, struct.pack('<12fB', *m, 0))

    # Noncommuting synthetic transforms distinguish pre- and post-multiply.
    root = part_matrix(1.1, .9, .31, 11, 17)
    p0 = part_matrix(1, 1, -.27, 7, -3)
    p1 = part_matrix(2, .8, .12, -9, 6)
    local = part_matrix(.7, 1.3, -.4, 4, 13)
    p2 = part_matrix(.8, .6, .22, 19, -8)
    tail = part_matrix(1.4, .9, -.11, -2, 12)
    put(mgr + 0x2878 + 0x1c, root)
    put(obj + 8 + 0x1c, local)
    put(obj + 0x88 + 0x1c, tail)
    pointers = [h.alloc(0x40) for _ in range(3)]
    for pointer, matrix in zip(pointers, [p0, p1, p2]):
        put(pointer, matrix)
    results = []
    for mask in itertools.product([False, True], repeat=3):
        for i, (pointer, enabled) in enumerate(zip(pointers, mask)):
            h.wq(obj + 0x128 + i * 8, pointer if enabled else 0)
        for reg, val in [('X20', mgr), ('X21', out), ('X24', obj), ('SP', STK + 0xF000)]:
            h.mu.reg_write(getattr(k, 'UC_ARM64_REG_' + reg), val)
        # Execute all original node reads, branches, wrappers, and multiplies.
        # Nodes are clean (dirty=0), so their explicitly supplied cache is read.
        h.mu.emu_start(G + 0x4F7068, G + 0x4F70F8, timeout=2_000_000, count=100000)
        if h.mu.reg_read(k.UC_ARM64_REG_PC) != G + 0x4F70F8:
            raise RuntimeError('Composition block did not reach its bounded exit')
        actual = list(struct.unpack('<12f', h.rd(out, 48)))
        expected = root
        if mask[0]: expected = mul_matrix(expected, p0)  # P0 * root
        if mask[1]: expected = mul_matrix(p1, expected)  # world * P1
        expected = mul_matrix(local, expected)
        if mask[2]: expected = mul_matrix(p2, expected)
        expected = mul_matrix(expected, tail)          # tail * world
        if max(abs(a-b) for a,b in zip(actual, expected)) > 0.0001:
            raise AssertionError((mask, actual, expected))
        results.append({'mask':list(mask), 'world':actual})
    # Downstream draw-math block of backend vfunc +0xA8. Check both texture
    # orientation flags, without selecting either for a real RING texture.
    backend, texture = h.alloc(0x130000), h.alloc(0x200)
    put(backend + 0x12614, part_matrix(1, 1, 0, 100, 200))
    h.mu.mem_write(backend + 0x126a0, struct.pack('<16f',
        1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1))
    h.mu.mem_write(texture + 0x1c, struct.pack('<2f', 1/64, 1/64))
    draw_math = []
    for flag in [0, 1]:
        h.mu.mem_write(texture + 0x198, bytes([flag]))
        for reg, val in [('X19',backend),('X20',texture),('SP',STK+0xf000),('X29',STK+0xf120)]:
            h.mu.reg_write(getattr(k,'UC_ARM64_REG_'+reg), val)
        for reg, val in [('S8',5),('S9',10),('S10',30),('S11',20)]:
            h.mu.reg_write(getattr(k,'UC_ARM64_REG_'+reg),struct.unpack('<I',struct.pack('<f',val))[0])
        h.mu.emu_start(G+0x50ece8,G+0x50edb0,count=100000,timeout=2_000_000)
        if h.mu.reg_read(k.UC_ARM64_REG_PC) != G+0x50edb0:
            raise RuntimeError('Draw-math block did not reach its bounded exit')
        matrices = [list(struct.unpack('<16f',h.rd(h.mu.reg_read(reg),64)))
                    for reg in [k.UC_ARM64_REG_X1,k.UC_ARM64_REG_X2]]
        expected_world = [10,0,0,0, 0,15 if flag else -15,0,0, 0,0,1,0, 100,200,0,1]
        expected_uv = [.3125,0,0,0, 0,.46875,0,0, 0,0,1,0, .15625,.078125,0,1]
        if matrices != [expected_world,expected_uv]:
            raise AssertionError((flag,matrices))
        draw_math.append({'synthetic_texture_flag_198':flag,'world4x4':matrices[0],'uv4x4':matrices[1]})
    # Execute original CPU vertex/index generation, stopping before GPU allocation.
    h.mu.reg_write(k.UC_ARM64_REG_SP,STK+0xf000)
    h.mu.reg_write(k.UC_ARM64_REG_X0,backend)
    h.mu.emu_start(G+0x50fd70,G+0x50fde0,count=100000,timeout=2_000_000)
    if h.mu.reg_read(k.UC_ARM64_REG_PC)!=G+0x50fde0: raise RuntimeError('Vertex builder exit')
    vertices=h.rq(G+0xd9dc58)
    expected=[(-1,1,0,0,0),(-1,-1,0,0,1),(1,1,0,1,0),(1,-1,0,1,1)]
    for batch in range(300):
        for i,v in enumerate(expected):
            actual=struct.unpack('<5fI',h.rd(vertices+(batch*4+i)*24,24))
            if actual!=(*v,batch): raise AssertionError(('vertex',batch,i,actual))
    h.mu.reg_write(k.UC_ARM64_REG_SP,STK+0xf000)
    h.mu.emu_start(G+0x50fe30,G+0x50fe94,count=100000,timeout=2_000_000)
    if h.mu.reg_read(k.UC_ARM64_REG_PC)!=G+0x50fe94: raise RuntimeError('Index builder exit')
    indices=h.rq(G+0xd9dc68)
    for batch in range(300):
        actual=struct.unpack('<6H',h.rd(indices+batch*12,12))
        if actual!=tuple(batch*4+i for i in [0,1,2,2,1,3]): raise AssertionError(('indices',batch))
    # File loader argument immediately before constructor call, no filesystem stubs.
    h.mu.emu_start(G+0x50f0f0,G+0x50f0fc,count=10)
    if h.mu.reg_read(k.UC_ARM64_REG_W6)!=1: raise AssertionError('File orientation argument')
    # Constructor stores saved w6 at +198; isolate this store from GPU init.
    h.mu.reg_write(k.UC_ARM64_REG_X19,texture)
    h.mu.reg_write(k.UC_ARM64_REG_W21,1)
    h.mu.emu_start(G+0x510d14,G+0x510d18,count=1)
    if h.rd(texture+0x198,1)!=b'\1': raise AssertionError('Texture orientation store')
    doc = {'scope':'synthetic cached nodes and texture; original bounded math and unit builders, no live scene',
           'inputs':{'root':root,'p0':p0,'p1':p1,'local':local,'p2':p2,'tail':tail},
           'results':results,'draw_math':draw_math}
    if args.out: args.out.write_text(json.dumps(doc, indent=2)+'\n', encoding='utf-8')
    print('8/8 nonidentity slot/null combinations match the original composition block')
    print('2/2 synthetic texture-orientation branches match original vfunc A8 draw math')
    print('300/300 original quad and index batches match; file loader orientation argument/store match')


if __name__ == '__main__':
    main()
