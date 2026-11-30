#!/usr/bin/env python3
"""Unicorn harness for the original SPR reader in main 03FF4A3B.

Runs relocate 0x500760 and the accessor / name-lookup family on an SPR
supplied at runtime by the user. A synthetic fixture (no game assets) is
always available. The game image is never written back and never committed.

    python3 tests/emulation/spr_harness.py $GE_MAIN_IMG \\
        --spr /private/type_00/main.spr --anim Jump -o /private/jump.json

    python3 tests/emulation/spr_harness.py --selftest
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from spr_parse import (  # noqa: E402
    ANIM_COUNT_OFF,
    ANIM_DIR_PTR,
    ANIM_POOL_PTR,
    DUMMY_RECT,
    SprError,
    SprFile,
    build_synthetic_jump,
    sample_clip,
)

EXPECTED_SHA256 = "87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722"
EXPECTED_SIZE = 0x1400000

# Same slide as the T10 / GE-152 harnesses.
G = 0x20000000
GSIZE = 0x1400000
HEAP = 0x40000000
STK = 0x50000000
FAKE = 0x60000000
RET = 0x7FFFFFF0
# RX/RO boundary: official .text is 0xA66BF0 bytes; .rodata still starts at 0xA67000.
TEXT_END = 0xA67000
PLT_LO = 0xA65000

# Original functions (unslid offsets in main 03FF4A3B).
FN_RELOCATE = 0x500760          # add base to the 27 directory pointers
FN_GET_GROUP = 0x4F2B10         # 8-byte group, stride 8, ptrs[2]
FN_GET_KEYFRAME = 0x4F2B40      # 36-byte keyframe, stride 0x24, ptrs[3]
FN_GET_REC20 = 0x4F2B70         # 20-byte record, stride 0x14, ptrs[4]
FN_GET_CHANNEL = 0x4F2BA0       # 112-byte channel, stride 0x70, ptrs[6]
FN_FIND_ANIM = 0x4F3340         # name table 3, strcmp via PLT 0xA65FB0
FN_PART_MATRIX = 0x4F4950        # part TRS (axis char in w1, sx, sy, rot, tx, ty in s0..s4)
FN_MUL_MATRIX = 0x4F1470         # out=x8 = B·A (A=x0, B=x1)
FN_XFORM_POINT = 0x4F4F40        # out=x0 from in=x1 (vec2) and matrix=x2
FN_DRAW_SUBMIT = 0x4F5320        # no-lerp path to renderer vfuncs 0x90/0x98/0xA0/0xA8
SINGLETON_OFF = 0x10D6968        # 0x4F5C40 getter; [ptr+8] is the renderer
SINF_PLT = 0xA65E80
COSF_PLT = 0xA65E70
STRCMP_PLT = 0xA65FB0


class Harness:
    def __init__(self, image: bytes):
        from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE, UC_HOOK_BLOCK
        from unicorn.arm64_const import (
            UC_ARM64_REG_CPACR_EL1, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
            UC_ARM64_REG_LR, UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_W0,
        )
        self._Uc_regs = {
            "CPACR": UC_ARM64_REG_CPACR_EL1,
            "PC": UC_ARM64_REG_PC,
            "SP": UC_ARM64_REG_SP,
            "LR": UC_ARM64_REG_LR,
            "X0": UC_ARM64_REG_X0,
            "X1": UC_ARM64_REG_X1,
            "W0": UC_ARM64_REG_W0,
        }
        self._UC_HOOK_CODE = UC_HOOK_CODE
        self._UC_HOOK_BLOCK = UC_HOOK_BLOCK

        img = bytearray(image[:GSIZE])
        if len(image) < GSIZE:
            img.extend(b"\0" * (GSIZE - len(img)))
        # Relocate base-0 pointers in .data the same way T10 does.
        for a in range(0xCC0000, 0xDC0000, 8):
            v = struct.unpack_from("<Q", img, a)[0]
            if 0x1000 <= v < 0x1300000:
                struct.pack_into("<Q", img, a, v + G)
        mu = self.mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        mu.reg_write(self._Uc_regs["CPACR"], 0x300000)
        mu.mem_map(G, GSIZE)
        mu.mem_write(G, bytes(img))
        mu.mem_map(HEAP, 0x2000000)
        mu.mem_map(STK, 0x100000)
        mu.mem_map(FAKE, 0x10000)
        mu.mem_map(0x7FFF0000, 0x10000)
        mu.mem_write(RET, b"\x1f\x20\x03\xd5" * 4)
        self.heap = HEAP + 0x1000
        self.calls = []
        mu.hook_add(UC_HOOK_CODE, self._on_code, begin=G + PLT_LO, end=G + TEXT_END)

    def alloc(self, n: int, fill: int = 0) -> int:
        p = self.heap
        self.heap += (n + 0x3F) & ~0x3F
        self.mu.mem_write(p, bytes([fill]) * n)
        return p

    def wq(self, a, v):
        self.mu.mem_write(a, struct.pack("<Q", v & (2 ** 64 - 1)))

    def rq(self, a) -> int:
        return struct.unpack("<Q", self.mu.mem_read(a, 8))[0]

    def rd(self, a, n) -> bytes:
        return bytes(self.mu.mem_read(a, n))

    def cstr(self, a) -> str:
        raw = bytearray()
        while True:
            b = self.mu.mem_read(a + len(raw), 1)[0]
            if b == 0:
                break
            raw.append(b)
            if len(raw) > 4096:
                raise RuntimeError("unterminated string")
        return raw.decode("ascii", "replace")

    def _on_code(self, uc, addr, size, ud):
        off = addr - G
        if off == STRCMP_PLT:
            from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_LR, UC_ARM64_REG_PC
            a = uc.reg_read(UC_ARM64_REG_X0)
            b = uc.reg_read(UC_ARM64_REG_X1)
            sa = self.cstr(a)
            sb = self.cstr(b)
            r = 0 if sa == sb else (1 if sa > sb else -1)
            uc.reg_write(UC_ARM64_REG_X0, r & 0xFFFFFFFF)
            uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
            self.calls.append(("strcmp", sa, sb, r))
            return
        if off in (SINF_PLT, COSF_PLT):
            import math
            from unicorn.arm64_const import UC_ARM64_REG_S0, UC_ARM64_REG_LR, UC_ARM64_REG_PC
            raw = uc.reg_read(UC_ARM64_REG_S0) & 0xFFFFFFFF
            a = struct.unpack("<f", struct.pack("<I", raw))[0]
            r = math.sin(a) if off == SINF_PLT else math.cos(a)
            uc.reg_write(UC_ARM64_REG_S0, struct.unpack("<I", struct.pack("<f", r))[0])
            uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
            self.calls.append(("sinf" if off == SINF_PLT else "cosf", a, r))
            return
        if PLT_LO <= off < TEXT_END and off != STRCMP_PLT:
            # Any other PLT entry is unexpected in this harness.
            raise RuntimeError("unexpected PLT call at 0x%X" % off)

    def call(self, off: int, x0=0, x1=0, x2=0, x3=0, x4=0, x5=0, x6=0, x7=0,
             stack=(), timeout=2_000_000):
        from unicorn.arm64_const import (
            UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
            UC_ARM64_REG_X4, UC_ARM64_REG_X5, UC_ARM64_REG_X6, UC_ARM64_REG_X7,
            UC_ARM64_REG_SP, UC_ARM64_REG_LR, UC_ARM64_REG_PC,
        )
        mu = self.mu
        sp = STK + 0xF000
        for i, v in enumerate(stack):
            mu.mem_write(sp + i * 8, struct.pack("<Q", v & (2 ** 64 - 1)))
        mu.reg_write(UC_ARM64_REG_X0, x0)
        mu.reg_write(UC_ARM64_REG_X1, x1)
        mu.reg_write(UC_ARM64_REG_X2, x2)
        mu.reg_write(UC_ARM64_REG_X3, x3)
        mu.reg_write(UC_ARM64_REG_X4, x4)
        mu.reg_write(UC_ARM64_REG_X5, x5)
        mu.reg_write(UC_ARM64_REG_X6, x6)
        mu.reg_write(UC_ARM64_REG_X7, x7)
        mu.reg_write(UC_ARM64_REG_SP, sp)
        mu.reg_write(UC_ARM64_REG_LR, RET)
        mu.emu_start(G + off, RET, timeout=timeout)
        return mu.reg_read(UC_ARM64_REG_X0)

    def call_f(self, off: int, x=(), s=(), timeout=2_000_000):
        """Call with integer args x0.. and float args s0.."""
        from unicorn import arm64_const as k
        for i, v in enumerate(s):
            self.mu.reg_write(getattr(k, "UC_ARM64_REG_S%d" % i),
                              struct.unpack("<I", struct.pack("<f", v))[0])
        xs = list(x) + [0] * (4 - len(x))
        return self.call(off, *xs[:4], timeout=timeout)

    def part_matrix(self, sx, sy, rot, tx, ty):
        """Run the original 0x4F4950 (axis 'z') and return its 12 floats + flag."""
        out = self.alloc(0x40, 0xCC)
        self.call_f(FN_PART_MATRIX, x=(out, ord("z")), s=(sx, sy, rot, tx, ty))
        raw = self.rd(out, 0x34)
        return list(struct.unpack("<12f", raw[:48])), raw[0x30]

    def mul_matrix(self, a, b):
        """Run 0x4F1470(A, B, out) and return the 12 floats."""
        from unicorn.arm64_const import UC_ARM64_REG_X8
        pa, pb, out = self.alloc(0x40, 0xCC), self.alloc(0x40, 0xCC), self.alloc(0x40, 0xCC)
        def put(addr, m):
            self.mu.mem_write(addr, struct.pack("<12fB", *m, 0))
        put(pa, a); put(pb, b)
        self.mu.reg_write(UC_ARM64_REG_X8, out)
        self.call(FN_MUL_MATRIX, x0=pa, x1=pb)
        return list(struct.unpack("<12f", self.rd(out, 48)))

    def install_renderer_stubs(self):
        """Bounded vtable at renderer vfuncs 0x90/0x98/0xA0/0xA8; record args.

        Writes the 0x4F5C40 singleton ([G+0x10D6968]+8 = renderer). Stubs
        only `ret`; they do not emulate NVN, shaders, or a real GPU.
        """
        from unicorn.arm64_const import (
            UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2,
            UC_ARM64_REG_X3, UC_ARM64_REG_X4, UC_ARM64_REG_X5,
            UC_ARM64_REG_S0, UC_ARM64_REG_S1, UC_ARM64_REG_S2, UC_ARM64_REG_S3,
        )
        RET_INS = b"\xC0\x03\x5F\xD6"
        self.vfunc_calls = []
        # One 4-byte `ret` per vfunc, 16-byte aligned in FAKE.
        stubs = {
            0x90: FAKE + 0x200,
            0x98: FAKE + 0x210,
            0xA0: FAKE + 0x220,
            0xA8: FAKE + 0x230,
        }
        for addr in stubs.values():
            self.mu.mem_write(addr, RET_INS)
        vtable = self.alloc(0xB0, 0)
        for off, addr in stubs.items():
            self.wq(vtable + off, addr)
        renderer = self.alloc(0x20, 0)
        self.wq(renderer, vtable)
        wrapper = self.alloc(0x10, 0)
        self.wq(wrapper + 8, renderer)
        self.wq(G + SINGLETON_OFF, wrapper)

        def _on_stub(uc, addr, size, ud):
            def s(reg):
                raw = uc.reg_read(reg) & 0xFFFFFFFF
                return struct.unpack("<f", struct.pack("<I", raw))[0]
            rec = {
                "addr": addr,
                "vfunc": {v: k for k, v in stubs.items()}.get(addr),
                "x0": uc.reg_read(UC_ARM64_REG_X0),
                "x1": uc.reg_read(UC_ARM64_REG_X1),
                "x2": uc.reg_read(UC_ARM64_REG_X2),
                "x3": uc.reg_read(UC_ARM64_REG_X3),
                "x4": uc.reg_read(UC_ARM64_REG_X4),
                "x5": uc.reg_read(UC_ARM64_REG_X5),
                "s0": s(UC_ARM64_REG_S0),
                "s1": s(UC_ARM64_REG_S1),
                "s2": s(UC_ARM64_REG_S2),
                "s3": s(UC_ARM64_REG_S3),
            }
            self.vfunc_calls.append(rec)

        self.mu.hook_add(self._UC_HOOK_CODE, _on_stub, begin=FAKE + 0x200, end=FAKE + 0x234)
        return stubs

    def draw_submit(self, holder, rect_index, m0, m1, m2, tex_side=0, w5=0, w6=0, w7=0):
        """Run 0x4F5320 with a stubbed renderer and return recorded vfunc calls."""
        if not hasattr(self, "vfunc_calls"):
            self.install_renderer_stubs()
        return_calls_before = len(self.vfunc_calls)
        self.call(
            FN_DRAW_SUBMIT,
            x0=holder, x1=rect_index, x2=m0, x3=m1, x4=m2,
            x5=w5, x6=w6, x7=w7, stack=(tex_side,),
        )
        return self.vfunc_calls[return_calls_before:]

    def xform_point(self, matrix, x, y):
        """Run 0x4F4F40 and return the transformed (x, y)."""
        vin, vout, pm = self.alloc(16, 0), self.alloc(16, 0), self.alloc(0x40, 0xCC)
        self.mu.mem_write(vin, struct.pack("<2f", x, y))
        self.mu.mem_write(pm, struct.pack("<12fB", *matrix, 0))
        self.call(FN_XFORM_POINT, x0=vout, x1=vin, x2=pm)
        return struct.unpack("<2f", self.rd(vout, 8))

    def load_spr(self, data: bytes) -> int:
        ptr = self.alloc(len(data) + 0x40)
        self.mu.mem_write(ptr, data)
        # relocate in place (bit 0 of word 0 must be clear)
        flags = struct.unpack_from("<I", data, 0)[0]
        if flags & 1:
            raise SprError("input SPR already has the relocated flag")
        self.call(FN_RELOCATE, x0=ptr)
        return ptr

    def holder(self, spr_ptr: int) -> int:
        # Accessors load the SPR pointer from this+8.
        h = self.alloc(0x20)
        self.wq(h + 8, spr_ptr)
        return h

    def verify_relocate(self, file_data: bytes, spr_ptr: int) -> dict:
        # After 0x500760, each of the 27 pointers is file_offset + spr_ptr,
        # and word 0 has bit 0 set.
        word0 = struct.unpack("<I", self.rd(spr_ptr, 4))[0]
        ptrs = [struct.unpack("<Q", self.rd(spr_ptr + 0x38 + i * 8, 8))[0] for i in range(27)]
        file_ptrs = [struct.unpack_from("<Q", file_data, 0x38 + i * 8)[0] for i in range(27)]
        expected = [spr_ptr + p for p in file_ptrs]
        return {
            "relocated_flag": bool(word0 & 1),
            "word0": word0,
            "pointers_match": ptrs == expected,
            "n_pointers": 27,
        }

    def find_anim(self, holder: int, name: str) -> int:
        p = self.alloc(len(name) + 1)
        self.mu.mem_write(p, name.encode("ascii") + b"\0")
        # w0 is signed 32-bit: -1 means not found.
        r = self.call(FN_FIND_ANIM, x0=holder, x1=p)
        return struct.unpack("<i", struct.pack("<I", r & 0xFFFFFFFF))[0]

    def get_channel(self, holder: int, index: int) -> int:
        return self.call(FN_GET_CHANNEL, x0=holder, x1=index)

    def get_keyframe(self, holder: int, index: int) -> int:
        return self.call(FN_GET_KEYFRAME, x0=holder, x1=index)

    def get_group(self, holder: int, index: int) -> int:
        return self.call(FN_GET_GROUP, x0=holder, x1=index)


def run_on_bytes(image: bytes, spr_data: bytes, anim: str, times) -> dict:
    parsed = SprFile(spr_data)
    summary = parsed.summary()
    clip = parsed.sanitize_clip(anim) if anim and anim in summary["anim_names"] else None
    if anim and clip is None:
        raise SprError("animation %r not found; available: %s" % (anim, summary["anim_names"]))
    samples = sample_clip(clip, times) if clip else []

    h = Harness(image)
    spr_ptr = h.load_spr(spr_data)
    holder = h.holder(spr_ptr)
    relocate = h.verify_relocate(spr_data, spr_ptr)
    native = {"find_anim": None, "channels": [], "accessor_pointers_ok": True}
    if anim:
        native["find_anim"] = h.find_anim(holder, anim)
        if clip is not None and native["find_anim"] != clip["ordinal"]:
            native["accessor_pointers_ok"] = False
        # Confirm get_channel returns spr+ptrs[6] + index*112
        file_ch = struct.unpack_from("<Q", spr_data, 0x38 + 6 * 8)[0]
        for part in (clip or {}).get("parts", []):
            idx = part["channel"]["index"]
            got = h.get_channel(holder, idx)
            expect = spr_ptr + file_ch + idx * 112
            native["channels"].append({"index": idx, "ptr": got, "expected": expect, "ok": got == expect})
            if got != expect:
                native["accessor_pointers_ok"] = False
        # Confirm one keyframe pointer
        if clip and clip["parts"]:
            tr = clip["parts"][0]["tracks"][0]
            if tr["count"]:
                file_kf = struct.unpack_from("<Q", spr_data, 0x38 + 3 * 8)[0]
                kidx = tr["start"]
                got = h.get_keyframe(holder, kidx)
                expect = spr_ptr + file_kf + kidx * 36
                native["first_keyframe"] = {"index": kidx, "ok": got == expect}

    return {
        "engine": "unicorn+original-main-03FF4A3B",
        "functions": {
            "relocate": hex(FN_RELOCATE),
            "get_group": hex(FN_GET_GROUP),
            "get_keyframe": hex(FN_GET_KEYFRAME),
            "get_rec20": hex(FN_GET_REC20),
            "get_channel": hex(FN_GET_CHANNEL),
            "find_anim": hex(FN_FIND_ANIM),
        },
        "summary": summary,
        "clip": clip,
        "samples": samples,
        "native": {"relocate": relocate, **native},
        "notes": [
            "No texture or image bytes are included.",
            "official tick is hold/step on key duration; interp is stored only.",
            "Rectangle (-43, 6, 37, 37) is the dummy sentinel, not an atlas crop.",
        ],
    }


def load_image(path: Path) -> bytes:
    if not path.is_file():
        sys.exit("missing private flat memory image: %s" % path)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != EXPECTED_SHA256:
        sys.exit("T-SPR NOT RUN: private main.img SHA-256 mismatch (need 03FF4A3B flatten)")
    if len(data) < EXPECTED_SIZE:
        sys.exit("T-SPR NOT RUN: image shorter than 0x1400000")
    return data


def selftest(image: bytes | None) -> int:
    spr = build_synthetic_jump()
    parsed = SprFile(spr)
    names = parsed.anim_names()
    assert names == ["Jump"], names
    assert parsed.find_anim("Jump") == 0
    assert parsed.find_anim("Idle") == -1
    clip = parsed.sanitize_clip("Jump")
    assert clip["parts"][0]["channel"]["duration"] == 12.0
    sprites = parsed.sprites()
    assert sprites[1]["x"] == -12.5
    assert sprites[1]["y"] == 3.0
    rects = parsed.rects()
    assert rects[0]["dummy_sentinel"] is True
    assert rects[1]["dummy_sentinel"] is False
    print("synthetic host parse: ok  names=%s duration=%s negative_x=%s" % (
        names, clip["parts"][0]["channel"]["duration"], sprites[1]["x"]))
    if image is None:
        print("synthetic Unicorn: skipped (no main image)")
        return 0
    result = run_on_bytes(image, spr, "Jump", [0.0, 6.0, 12.0])
    assert result["native"]["relocate"]["relocated_flag"]
    assert result["native"]["relocate"]["pointers_match"]
    assert result["native"]["find_anim"] == 0
    assert result["native"]["accessor_pointers_ok"]
    print("synthetic Unicorn: ok  find_anim=0 relocate pointers match")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, help="flat 03FF4A3B main.img")
    parser.add_argument("--spr", type=Path, help="legal SPR (private, not committed)")
    parser.add_argument("--anim", default="Jump")
    parser.add_argument("-o", "--output", type=Path, help="JSON report (private)")
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--times", default="0,3,6,9,12",
                        help="comma-separated sample times")
    args = parser.parse_args()
    image = load_image(args.image) if args.image else None
    if args.selftest or not args.spr:
        if args.selftest or not args.spr:
            rc = selftest(image)
            if not args.spr:
                return rc
    if not args.image:
        sys.exit("a flat main image is required to run the original reader")
    times = [float(x) for x in args.times.split(",") if x.strip() != ""]
    spr_data = args.spr.read_bytes()
    # Refuse obviously huge inputs; never dump them.
    if len(spr_data) > 16 * 1024 * 1024:
        sys.exit("SPR exceeds 16 MiB")
    result = run_on_bytes(image, spr_data, args.anim, times)
    result["source"] = {"spr_bytes": len(spr_data), "anim": args.anim, "path_omitted": True}
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
        print("wrote", args.output)
    else:
        print(text)
    nat = result["native"]
    print("relocate_ok=%s find_anim=%s accessors_ok=%s" % (
        nat["relocate"]["pointers_match"], nat.get("find_anim"), nat.get("accessor_pointers_ok")))
    return 0 if nat["relocate"]["pointers_match"] and nat.get("accessor_pointers_ok") else 1


if __name__ == "__main__":
    sys.exit(main())
