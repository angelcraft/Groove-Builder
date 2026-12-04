"""GE-151 interim (Grok) - integration harness for grok/engine-b2-integration.
The REAL compiled module (GrooveHT3 .nss ELF built with tools/build_engine.py) is loaded next to a LOCAL main 03FF4A3B
image; every hook hkMain installs is patched into the image from the module's own plan (groove_hook_plan: offset, entry,
backup), the module is activated as hkMain does after a full install (groove_emu_activate), and nn::fs / nn::os symbols
resolved through hk::ro::lookupSymbol are served by a fake SD rooted at a copy of a GE-155-installed tree.
Covers: compiled H-B2 (decision table, barrier, safe-stop, tripwires, observers) on stages constructed THROUGH the module
ctor hooks (HT2 custom, legacy multi, V0 Custom Remix A/B), T10 paths (finish/abandon/retry) + late spawn + failures,
and the V0 map flow (confirm -> launch -> Seq/R21 ctor -> worker -> exit -> H-B2 -> teardown -> map -> H9).
Cooperative scheduler (sched.py), NOT Horizon. Neither the image nor the module is ever committed.
Usage: python b2int.py $GE_MAIN_IMG $GE_MODULE_ELF $SD_TREE [out.json]"""
import re, sys, os, json, shutil, tempfile, collections, struct, traceback
IMG, ELF, SDSRC = sys.argv[1], sys.argv[2], sys.argv[3]; OUT = sys.argv[4] if len(sys.argv) > 4 else None
# Pin the retail flat memory image. The former baseline used modified HT2 code.
# Verify dependent signatures before the harness installs any patches.
from pathlib import Path
import hashlib
if not Path(IMG).is_file():
    sys.exit("T10 NOT RUN: missing private flat memory image: " + IMG)
if hashlib.sha256(Path(IMG).read_bytes()).hexdigest() != "87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722":
    sys.exit("T10 NOT RUN: private main.img SHA-256 mismatch")
raw_image = Path(IMG).read_bytes()
if len(raw_image) != 0x1400000:
    sys.exit("T10 NOT RUN: unexpected retail layout")
header = Path(__file__).resolve().parents[2] / "engine/src/sigs.hpp"
dependency_signatures = re.findall(
        r'\{"([^"]+)", (0x\w+), (0x\w+), (0x\w+), (?:true|false)\}', header.read_text())
if len(dependency_signatures) != 93:
    sys.exit("T10 NOT RUN: incomplete dependency signature table")
for name, offset, first, second in dependency_signatures:
    actual = struct.unpack_from("<II", raw_image, int(offset, 16))
    if actual != (int(first, 16), int(second, 16)):
        sys.exit("T10 NOT RUN: retail dependency signature differs: " + name)
del raw_image
manifest=json.loads((Path(ELF).resolve().parents[1]/"build-manifest.json").read_text())
if hashlib.sha256(Path(ELF).read_bytes()).hexdigest()!=manifest["artifacts"]["GrooveHT3.nss"]["sha256"]:
    sys.exit("ELF differs from build manifest")
DIAG=manifest["volatile_diagnostic"]
ROOT="groove-diag" if DIAG else "groove"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], IMG]
from elftools.elf.elffile import ELFFile
import capstone  # preload in the parent: a lazy import inside a forked case raced in capstone __init__ (audit)
from unicorn import UC_HOOK_BLOCK, UC_HOOK_CODE
from unicorn.arm64_const import *
import exp_owner3 as X
from exp_owner3 import E, G, Sched, BudgetExhausted, tstate, handle, os_state
from harness import HEAP
def _all_threads(h, runner, limit=128):
    out, p = [], h.rq(runner + 8)
    while p and len(out) < limit and p not in out: out.append(p); p = h.rq(p + 8)
    return out
E.all_threads = _all_threads                      # bounded: a corrupted (cyclic) list must not hang the harness
MOD = G + 0x1800000
N = "_ZN12_GLOBAL__N_1"
MAIN_OS = 0x7fff8000            # nn::os::ThreadType* of the main thread (fake, non-null)
RET = 0x7ffffff0
CALL_SITE, CALL_LR = 0x50A05C, 0x50A060
RET_SCENE = 0x7                 # return scene id the map registers at 0x1CE154 (harness model of *(0xDAB880))
PATH_NOT_FOUND, ALREADY_EXISTS, FS_ERR = 0x202, 0x402, 0x1
# ---------------------------------------------------------------- fake SD (nn::fs over a temp copy of an installed tree)
class FakeSD:
    def __init__(s, h, src):
        s.h = h; s.root = tempfile.mkdtemp(prefix="b2sd-"); shutil.copytree(src, s.root, dirs_exist_ok=True)
        s.fh = {}; s.next = 1; s.ops = []; s.mutations = []; s.mkdir_results = []
    def path(s, a):
        p = s.h.cstr(a); assert p.startswith("ht3sd:/"), p
        rel=p[7:]
        if DIAG and (rel.split("/")[0]!=ROOT or any(c in ("",".","..") for c in rel.split("/")) or "\\" in rel):
            raise AssertionError("diagnostic path escaped: "+p)
        return p, os.path.join(s.root, rel)
    def rec(s, op, p, mut):
        s.ops.append((s.h.phase, op, p))
        if mut: s.mutations.append((s.h.phase, op, p))
    def mount(s, h, a): s.rec("mount", h.cstr(a[0]), False); return 0
    def mkdir(s, h, a):
        p, f = s.path(a[0]); s.rec("mkdir", p, True)
        if os.path.exists(f):
            result = ALREADY_EXISTS if os.path.isdir(f) and not os.path.islink(f) else FS_ERR
        elif not os.path.isdir(os.path.dirname(f)):
            result = PATH_NOT_FOUND
        else:
            os.mkdir(f)
            result = 0
        s.mkdir_results.append((s.h.phase, p, result))
        return result
    def create(s, h, a):
        p, f = s.path(a[0]); s.rec("create", p, True)
        if os.path.exists(f): return ALREADY_EXISTS
        if not os.path.isdir(os.path.dirname(f)): return PATH_NOT_FOUND
        open(f, "wb").write(b"\0" * a[1]); return 0
    def delete(s, h, a):
        p, f = s.path(a[0]); s.rec("delete", p, True)
        if not os.path.isfile(f): return PATH_NOT_FOUND
        os.remove(f); return 0
    def rename(s, h, a):
        p, f = s.path(a[0]); q, g = s.path(a[1]); s.rec("rename", p + " -> " + q, True)
        if not os.path.exists(f): return PATH_NOT_FOUND
        if os.path.exists(g): return ALREADY_EXISTS
        os.rename(f, g); return 0
    def open(s, h, a):
        p, f = s.path(a[1]); s.rec("open%d" % a[2], p, False)
        if not os.path.isfile(f): return PATH_NOT_FOUND
        k = s.next; s.next += 1; s.fh[k] = (f, a[2], p); h.wq(a[0], k); return 0
    def read(s, h, a):
        f, mode, p = s.fh[a[0]]; d = open(f, "rb").read()[a[1]:a[1] + a[3]]; h.mu.mem_write(a[2], d); return 0
    def write(s, h, a):
        f, mode, p = s.fh[a[0]]
        if not mode & 2: return FS_ERR
        s.rec("write", p, True)
        d = bytearray(open(f, "rb").read()); data = h.rd(a[2], a[3]); off = a[1]
        if off + len(data) > len(d):
            if not mode & 4: return FS_ERR
            d.extend(b"\0" * (off + len(data) - len(d)))
        d[off:off + len(data)] = data; open(f, "wb").write(bytes(d)); return 0
    def size(s, h, a):
        f, mode, p = s.fh[a[1]]; h.wq(a[0], os.path.getsize(f)); return 0
    def close(s, h, a): s.fh.pop(a[0], None); return 0
    def flush(s, h, a): s.rec("flush", s.fh.get(a[0], ("", 0, "?"))[2], True); return 0
    def entry(s, h, a):
        p, f = s.path(a[1]); s.rec("stat", p, False)
        if os.path.isdir(f): h.wi(a[0], 0); return 0
        if os.path.isfile(f): h.wi(a[0], 1); return 0
        return PATH_NOT_FOUND
    def files(s):
        out = {}
        for dp, dn, fn in os.walk(s.root):
            for n in fn: q = os.path.join(dp, n); out[os.path.relpath(q, s.root)] = open(q, "rb").read()
        return out
# ---------------------------------------------------------------- module
class Mod:
    def __init__(s, h, S, sd_src, cur_thread=True):
        f = ELFFile(open(ELF, "rb")); s.h = h; s.S = S; s.sym = {}
        top = max(p["p_vaddr"] + p["p_memsz"] for p in f.iter_segments() if p["p_type"] == "PT_LOAD")
        s.size = (top + 0xFFFF) & ~0xFFFF; h.mu.mem_map(MOD, s.size)
        for p in f.iter_segments():
            if p["p_type"] == "PT_LOAD": h.mu.mem_write(MOD + p["p_vaddr"], p.data())
        s.nrel = 0
        for r in f.get_section_by_name(".rela.dyn").iter_relocations():
            assert r["r_info_type"] == 1027, "only R_AARCH64_RELATIVE expected"
            h.wq(MOD + r["r_offset"], MOD + r["r_addend"]); s.nrel += 1
        for x in f.get_section_by_name(".symtab").iter_symbols():
            if x.name and x["st_value"]: s.sym.setdefault(x.name, x["st_value"])
        s.stubs = {}; s.nullcalls = collections.Counter(); s.breaks = []
        h.mu.hook_add(UC_HOOK_BLOCK, s._blk, begin=MOD, end=MOD + s.size - 1)
        h.mu.hook_add(UC_HOOK_CODE, s._null, begin=0, end=0xF)
        h.cstr = lambda a: bytes(h.mu.mem_read(a, 256)).split(b"\0")[0].decode()
        s.sd = FakeSD(h, sd_src); sd = s.sd
        s.tick = 0x1000
        def cur(hh, a):
            if s.S.cur == "main": return MAIN_OS
            return next((k for k, v in s.S.th.items() if v["name"] == s.S.cur), 0xdead0)
        def systick(hh, a): s.tick += 0x111; return s.tick
        names = {"_ZN2nn2fs11MountSdCardEPKc": sd.mount, "_ZN2nn2fs15CreateDirectoryEPKc": sd.mkdir,
                 "_ZN2nn2fs10CreateFileEPKcl": sd.create, "_ZN2nn2fs10DeleteFileEPKc": sd.delete,
                 "_ZN2nn2fs10RenameFileEPKcS2_": sd.rename, "_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci": sd.open,
                 "_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm": sd.read,
                 "_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE": sd.write,
                 "_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE": sd.size, "_ZN2nn2fs9CloseFileENS0_10FileHandleE": sd.close,
                 "_ZN2nn2fs12GetEntryTypeEPNS0_18DirectoryEntryTypeEPKc": sd.entry,
                 "_ZN2nn2fs9FlushFileENS0_10FileHandleE": sd.flush, "_ZN2nn2os13GetSystemTickEv": systick}
        if cur_thread: names["_ZN2nn2os16GetCurrentThreadEv"] = cur
        s.fakes = {n: h.make_fake(n, fn) for n, fn in names.items()}
        s.lookups = collections.Counter()
        def lookup(uc):
            n = h.cstr(h.x(0)); s.lookups[n] += 1; return s.fakes.get(n, 0)
        s.stubs[s.a("_ZN2hk2ro12lookupSymbolEPKc")] = lookup
        # Report the emulator's actual mapping and permissions to LiveEnv.
        # This models QueryMemory only; it cannot establish Horizon exclusion.
        def query(uc):
            out, page, addr = h.x(0), h.x(1), h.x(2)
            for lo, hi, perms in uc.mem_regions():
                if lo <= addr <= hi:
                    uc.mem_write(out, struct.pack("<QQ6I", lo, hi-lo+1, 0, 0, perms, 0, 0, 0))
                    uc.mem_write(page, bytes(4))
                    return 0
            return 1
        s.stubs[s.a("_ZN2hk3svc11QueryMemoryEPNS0_10MemoryInfoEPjm")] = query
        def brk(uc):
            s.breaks.append((h.phase, s.S.cur)); uc.emu_stop(); return None
        s.stubs[s.a("_ZN2hk3svc5BreakENS0_11BreakReasonEPvm")] = brk
    def a(s, name): return MOD + s.sym[name]
    def g(s, name): return MOD + s.sym[N + name]
    def _blk(s, uc, addr, size, ud):
        if addr in s.stubs:
            v = s.stubs[addr](uc)
            if v is None: return
            uc.reg_write(UC_ARM64_REG_X0, v); uc.reg_write(UC_ARM64_REG_PC, uc.reg_read(UC_ARM64_REG_LR))
    def _null(s, uc, addr, size, ud):
        lr = uc.reg_read(UC_ARM64_REG_LR); s.nullcalls[hex(lr - MOD) if lr >= MOD else hex(lr)] += 1
        uc.reg_write(UC_ARM64_REG_X0, 0); uc.reg_write(UC_ARM64_REG_PC, lr)
    def install(s):
        h = s.h; buf = h.alloc(24 * 64)
        n = h.call(s.a("groove_hook_plan"), buf, 64); assert 0 < n <= 64
        s.plan = []
        for i in range(n):
            off, kind, to, bk = struct.unpack("<IIQQ", h.rd(buf + 24 * i, 24)); s.plan.append((off, kind, to, bk))
            if kind == 0 and not h.is_real(off):
                # unlisted game function: its original is a logged harness stub (never half a prologue)
                stub = h.make_fake("orig:%#x" % off)
                h.mu.mem_write(bk, struct.pack("<II", 0x58000050, 0xD61F0200) + struct.pack("<Q", stub) + b"\0" * 4)
            elif kind == 0:
                first = h.img[off:off + 4]
                h.mu.mem_write(bk, first + struct.pack("<II", 0x58000050, 0xD61F0200) + struct.pack("<Q", G + off + 4))
            if kind == 0:
                d = (to - (G + off)) >> 2; assert -(1 << 25) <= d < (1 << 25)
                h.mu.mem_write(G + off, struct.pack("<I", 0x14000000 | (d & 0x3FFFFFF)))
            if kind == 1:
                d = (to - (G + off)) >> 2; assert -(1 << 25) <= d < (1 << 25)
                h.mu.mem_write(G + off, struct.pack("<I", 0x94000000 | (d & 0x3FFFFFF)))
            if not h.is_real(off): h.add_real_range(off, off + 4)    # patched instr runs; orig continues as stub if unlisted
        h.mu.ctl_remove_cache(G, G + 0x1400000)                     # drop translations made before the patches
        h.wq(s.g("5gBaseE"), G)
        s.v0_bound = bool(h.call(s.a("groove_emu_activate")) & 1)
        return n
    def u8(s, name): return s.h.rb(s.g(name))
    def b2(s):
        a = s.g("3gB2E"); h = s.h
        return {"active": h.rb(a), "passed": h.rb(a + 1), "kind": h.rb(a + 2), "gen": h.rq(a + 8), "seq": h.rq(a + 16), "stage": h.rq(a + 24)}
    def branches(s): return [s.h.ri(s.g("9gB2BranchE") + 4 * i) for i in range(5)]
    def log(s):
        a = s.g("7gLogBufE"); n = s.h.ri(s.g("7gLogLenE")); return s.h.rd(a, n).decode(errors="replace")
    def sdlog(s):
        f = os.path.join(s.sd.root, f"{ROOT}/log/ht3.log"); return open(f, errors="replace").read() if os.path.exists(f) else ""
# ---------------------------------------------------------------- scenario plumbing
GTL_DH = b"GTL1\nticks_per_beat 480\nbgm 64\nresults exit\nH 480 1\nC 960 tag_a\nH 1440 2\nA 480 Bg01\nS 960\nend 1920 480\nfinish 2400\n"
GTLM = b"GTLM 1\nstart 0\nresults exit\nX 0 RING 0x217960 -1\nX 480 RING 0x217960 -1\nX 960 RING 0x217960 -1\nend 1920 960\nfinish 3840\n"
def sd_tree(kind, v0=True):
    """GE-155-installed tree (levels + slots.json + engine.json) plus the legacy stage files the test needs."""
    d = tempfile.mkdtemp(prefix="b2src-"); shutil.copytree(SDSRC, d, dirs_exist_ok=True)
    if DIAG and not (Path(d)/ROOT/"profile.txt").is_file():
        raise ValueError("Provide the SD tree staged by tools/stage_v0_diag_test.py")
    if not v0:
        for x in (f"{ROOT}/levels", f"{ROOT}/slots.json"): p = os.path.join(d, x); shutil.rmtree(p) if os.path.isdir(p) else (os.path.exists(p) and os.remove(p))
    if kind == "HT2":
        os.makedirs(os.path.join(d, f"{ROOT}/stages/doublehell"), exist_ok=True)
        open(os.path.join(d, f"{ROOT}/stages/doublehell/doublehell.gtl"), "wb").write(GTL_DH)
        open(os.path.join(d, f"{ROOT}/stages/doublehell/FORCE"), "wb").write(b"")
    if kind == "R21L":
        os.makedirs(os.path.join(d, f"{ROOT}/stages/multi"), exist_ok=True)
        open(os.path.join(d, f"{ROOT}/stages/multi/multi.gtl"), "wb").write(GTLM)
        open(os.path.join(d, f"{ROOT}/stages/multi/FORCE"), "wb").write(b"")
    return d
STACK_SAMPLES = []
CHART_TRACES = []
# GE-152 t177u: cue functions the charts call (engine/src/cuefns.hpp); hits counted while ticking (end-to-end A/B play).
CUE_OFFS = sorted({int(o, 16) for o in re.findall(r"\{\d+, (0x[0-9A-Fa-f]+), 0x", (Path(__file__).resolve().parents[2] / "engine/src/cuefns.hpp").read_text())})
CUE_EXPECT = {"A": {0x217960: 2}, "B": {0x1B8DB0: 2}}   # GE-155 diag packages: A = 2x RING.hoop, B = 2x KAERU.frog3
_CUESET = set(CUE_OFFS)
def cue_counter(env):   # every call into a chart cue function since the last reset (harness call log: stubbed/unlisted/real-pre)
    return collections.Counter(c[2] for c in env.h.calls[env.h.cue_mark:] if isinstance(c[2], int) and c[2] in _CUESET)
def cue_reset(env): env.h.cue_mark = len(env.h.calls)
def cue_hits(env): return {hex(k): v for k, v in sorted(cue_counter(env).items())}
def cue_args(env):   # (fn, scene is the modelled scene of a hosted slot, a0..a3) for every cue call since the reset
    sc = set(env.h.scenes.values())
    return [(hex(c[2]), c[3][0] in sc, [(x & 0xffffffff) - ((x & 0x80000000) << 1) for x in (c[3][2], c[3][3], c[3][4], c[3][5])])
            for c in env.h.calls[env.h.cue_mark:] if isinstance(c[2], int) and c[2] in _CUESET]
def cues_ok(env, slot, n=1): return dict(cue_counter(env)) == {k: v * n for k, v in CUE_EXPECT[slot].items()} and cue_seq_ok(env, slot)
# GE-154 7267490811: exact ORDERED sequence (cue fn, hosting scene slot from getScenePtr, signed a0..a3), not a Counter.
def cue_seq(env):
    inv = {v: k for k, v in env.h.scenes.items()}
    return [(hex(c[2]), inv.get(c[3][0]), tuple((x & 0xffffffff) - ((x & 0x80000000) << 1) for x in (c[3][2], c[3][3], c[3][4], c[3][5])))
            for c in env.h.calls[env.h.cue_mark:] if isinstance(c[2], int) and c[2] in _CUESET]
# GE-155 diag packages: A = RING (game slot 9) .hoop -1 then .hoop 2; B = KAERU (game slot 5) .frog3 (a=2 since t191u), twice.
CUE_SEQ = {"A": [("0x217960", 9, (-1, 0, 0, 0)), ("0x217960", 9, (2, 0, 0, 0))],
           "B": [("0x1b8db0", 5, (2, 0, 0, 0)), ("0x1b8db0", 5, (2, 0, 0, 0))]}
# t191u: KAERU.frog3 = native hop count 2 (RHRE frogN -> a = N-1; engine/src/gtf_cues.hpp). NSOs built
# before t191u still compile frog3 as (3,0,0,0) (= a frog4 shape); use those with OLD_FROG3 = True.
OLD_FROG3 = False
if OLD_FROG3: CUE_SEQ["B"] = [("0x1b8db0", 5, (3, 0, 0, 0))] * 2
def cue_seq_ok(env, slot): return cue_seq(env) == CUE_SEQ[slot]
OLD_ORACLE = False   # negative test only: the pre-afdbdd4 harness (getScenePtr unmodelled -> returns 0)
def mrun_counts(env):
    h, m = env.h, env.m
    return {nm: (h.ri(m.g("5gMRunE.%d" % i)) & 0xffffffff if (N + "5gMRunE.%d" % i) in m.sym else None) for i, nm in ((7, "calls"), (8, "callsSkipped"))}
def counts_ok(env, slot, n=1):
    c = mrun_counts(env); return c["callsSkipped"] == 0 and c["calls"] == len(CUE_SEQ[slot])
class Env:
    def __init__(s, kind, v0=True, cur_thread=True, ret_scene=RET_SCENE):
        s.kind = kind
        s.runner_time = None
        if os.environ.get("B2INT_PHASE3C") == "1":
            from runner_time import RunnerTime
            s.runner_time = RunnerTime()
        h = s.h = E.mk("HT2" if kind == "HT2" else "R21")
        peaks = {} if os.environ.get("B2INT_STACK") == "1" else None
        if peaks is not None: STACK_SAMPLES.append(peaks)
        S = s.S = Sched(h, peaks); h.phase = "build"
        s.code = X.install_code(h)
        h.cue_mark = 0
        # REMIX_21 getScenePtr(stage, slot) 0x4D9EA0 was unlisted (returned 0), so every chart cue was skipped
        # (callsSkipped) and no cue function ever ran in emulation. Model it as a per-slot scene object; the cue
        # functions themselves stay at the game boundary (recorded with their arguments, return 0).
        h.scenes = {}
        if not OLD_ORACLE: h.stubs[0x4D9EA0] = lambda hh: hh.scenes.setdefault(hh._args()[1] & 0xffffffff, hh.alloc(0x400))
        h.appends = collections.Counter()
        h.pre[X.APPEND] = lambda hh, a: (hh.appends.update([hh.phase.split(":")[0]]), None)[1]
        s.m = Mod(h, S, sd_tree(kind, v0), cur_thread); h.m = s.m
        s.nplan = s.m.install()
        h.add_real(0x509570)                                       # setNextScene: real field writes
        h.add_real_range(CALL_SITE, CALL_SITE + 0x14)
        h.mu.mem_write(G + CALL_LR, struct.pack("<II", 0x58000050, 0xD61F0200) + struct.pack("<Q", RET))
        h.wi(G + 0xDAB880, ret_scene); h.wq(G + 0x10B5A98, 0)    # what the map registers at 0x1CE154 (0x130560)
        if not h.rq(h.MGR + 0x3AA0): s.flags = h.alloc(16); h.wq(h.MGR + 0x3AA0, s.flags)
        else: s.flags = h.rq(h.MGR + 0x3AA0)
        h.exits = []
        h.pre[0x130500] = lambda hh, a: (hh.exits.append((hh.phase, a[1])), None)[1]
        h.pre[0x138F80] = lambda hh, a: (hh.exits.append((hh.phase, "enablePause")), None)[1]
        h.pre[0x138D40] = lambda hh, a: (hh.exits.append((hh.phase, "toResults")), None)[1]
    def build(s):
        trace = getattr(s, "clock_trace", None)
        if trace is not None: trace.attempt += 1
        if s.runner_time is not None:
            from runner_time import RunnerTime
            s.runner_time = RunnerTime()
        h, S = s.h, s.S; h.phase = "ctor"; f0 = h.ri(s.flags)
        b = E.build(h, S, "HT2" if s.kind == "HT2" else "R21", 0)  # Seq + Stage through the MODULE ctor hook
        h.wi(b["seq"] + 8, 0xE); h.wi(b["seq"] + 0x18, -1)
        b["kids0"] = E.all_threads(h, b["runner"]); b["flags0"] = f0
        return b
    def tick(s, b, n):
        h, S = s.h, s.S; h.phase = "tick"
        for _ in range(n):
            trace = getattr(s, "clock_trace", None)
            if trace is not None: trace.frame += 1
            if s.runner_time is not None:
                def step(th):
                    if trace is not None: trace.step = th
                    S.call(X.STEP, th)
                s.runner_time.advance(
                    lambda: E.all_threads(h, b["runner"]),
                    lambda th: tstate(h, th),
                    lambda th: h.ri(th + 0x278), step)
            else:
                for th in E.all_threads(h, b["runner"]):
                    if tstate(h, th) in (0, 1):
                        if trace is not None: trace.step = th
                        S.call(X.STEP, th)
            if trace is not None: trace.step = None
    def run_to_finish(s, b, run_sym, maxk=80):
        for k in range(maxk):
            s.tick(b, 1)
            fin = s.h.ri(s.m.g(run_sym) + 12) if run_sym == "4gRunE" else s.h.ri(s.m.g("5gMRunE.3"))
            if fin and all(tstate(s.h, t) != 1 for t in E.all_threads(s.h, b["runner"])): return k + 1
        return None
    def destroy(s, b, phase="b2", lr_site=CALL_SITE, mgr=None):
        """SceneMgr::update -> bl destroyPending at 0x50A05C (LR 0x50A060): compiled H-B2 + native teardown."""
        h, S, m = s.h, s.S, s.m; h.phase = phase; h.order.clear(); h.late.clear(); n0 = len(S.log); io0 = len(m.sd.ops)
        nbrk = len(m.breaks); r = {"returned": True}
        try: r["ret"] = S.call(lr_site, mgr or b["mgr"])
        except BudgetExhausted as e: r["returned"] = False; r["exc"] = str(e)[:120]
        r["safe_stop"] = len(m.breaks) > nbrk
        r["hang_intact"] = r["returned"] and r.get("ret") is None   # join never completes: cooperative DEADLOCK (rev3 §4: no timeout)
        r["stage_freed"] = b["stage"] in h.freed; r["seq_freed"] = b["seq"] in h.freed
        r["late_access"] = len(h.late)
        r["child_events_after_b2"] = sum(1 for e in S.log[n0:] if e[0] != "main" and e[1] not in ("exit",))
        r["io"] = [(p, o, q) for p, o, q in m.sd.ops[io0:]]
        r["global_list_has_stage"] = any(b["stage"] <= n < b["stage"] + b["size"] for n in E.list_nodes(h, h.gm + 8))
        r["threads"] = collections.Counter(tstate(h, t) for t in E.all_threads(h, b["runner"])) if not r["stage_freed"] else {}
        return r
def ok_teardown(r): return r["returned"] and not r["safe_stop"] and r["stage_freed"] and r["seq_freed"] and r["late_access"] == 0 and not r["global_list_has_stage"]
def stopped_intact(env, b, r): return r["safe_stop"] and not r["stage_freed"] and not r["seq_freed"]
R, F = [], []
def check(c, msg):
    if not c: F.append(msg)
    return c
ONLY = os.environ.get("B2INT_ONLY")
def case(tag, fn):
    if ONLY and not tag.startswith(ONLY): return {"error": "skipped", "tag": tag}
    # one forked process per case: every case owns a fresh Unicorn instance (memory is returned to the OS)
    rd, wr = os.pipe(); pid = os.fork()
    if pid == 0:
        os.close(rd)
        try: r = fn()
        except Exception as e: r = {"error": repr(e)[:300], "tb": traceback.format_exc()[-1500:]}
        if STACK_SAMPLES: r["scheduled_sp_depth_bytes_sdk_modelled"] = STACK_SAMPLES
        if CHART_TRACES: r["chart_clock_traces"] = [t.output() for t in CHART_TRACES]
        os.write(wr, json.dumps(r, default=str).encode()); os._exit(0)
    os.close(wr); data = b""
    while True:
        chunk = os.read(rd, 1 << 16)
        if not chunk: break
        data += chunk
    os.close(rd); _, status = os.waitpid(pid, 0)
    r = json.loads(data) if data else {"error": "case process died (status %d)" % status}
    r["tag"] = tag; R.append(r)
    if "error" in r: F.append(tag + ": " + r["error"])
    return r
# ---------------------------------------------------------------- legacy custom stages (HT2 / R21 multi) - T10 through compiled H-B2
RUNSYM = {"HT2": "4gRunE", "R21L": "5gMRunE"}
def stage_ptr(env): return env.h.rq(env.m.g("9gHt3StageE") if env.kind == "HT2" else env.m.g("11gMultiStageE"))
def legacy_common(env, b, st):
    m = env.m; st["plan_hooks"] = env.nplan; st["b2_after_ctor"] = m.b2(); st["diverted"] = stage_ptr(env) == b["stage"]
    st["nullcalls"] = dict(m.nullcalls); st["unmapped"] = env.h.unmapped[:3]
def run_stats(env):
    a = env.m.g(RUNSYM[env.kind]) if env.kind == "HT2" else None
    if env.kind == "HT2": return {k: env.h.ri(a + 4 * i) for i, k in enumerate(("started", "gameplayStarted", "reachedEnd", "finished", "stopped"))}
    return {k: mrun_field(env, i) for i, k in enumerate(("started", "gameplayStarted", "reachedEnd", "finished", "stopped"))}
def mrun_field(env, i):
    return env.h.ri(env.m.g("5gMRunE.%d" % i))
def p_finish(kind):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st)
    st["ticks"] = env.run_to_finish(b, RUNSYM[kind]); st["run"] = run_stats(env)
    st["exits"] = list(env.h.exits); st["seq_next"] = env.h.ri(b["seq"] + 0x18); st["flags_after"] = env.h.ri(env.flags)
    st["io_before_b2"] = len(env.m.sd.ops); st["teardown"] = env.destroy(b); st["b2_after"] = env.m.b2(); st["branches"] = env.m.branches()
    st["log_b2"] = [l for l in env.m.sdlog().splitlines() if "B2 " in l or "exit:" in l or "dtor" in l][-6:]
    return st
def p_abandon(kind, k):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st)
    env.tick(b, k); st["run"] = run_stats(env); st["exits"] = list(env.h.exits)
    st["teardown"] = env.destroy(b); st["b2_after"] = env.m.b2(); return st
def p_retry(kind):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st)
    env.tick(b, 3); st["A"] = env.destroy(b); st["gen_A"] = st["b2_after_ctor"]["gen"]
    b2 = env.build(); st["B_b2"] = env.m.b2(); st["B_diverted"] = stage_ptr(env) == b2["stage"]
    st["B_ticks"] = env.run_to_finish(b2, RUNSYM[kind]); st["B"] = env.destroy(b2); st["b2_after"] = env.m.b2(); return st
def p_stuck(kind):
    """bodies re-arm after cancel (wait sees state 1): barrier cannot reach a fixed point -> safe stop, nothing freed."""
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st)
    env.tick(b, 3); mt = set(t for t in E.all_threads(env.h, b["runner"]) if t not in b["kids0"]); st["module_threads"] = len(mt)
    def rearm(hh, a):
        if hh.phase.startswith("b2") and a[0] in mt: hh.wi(a[0] + 0x250, 1)
        return None
    env.h.pre[0x514D70] = rearm
    env.h.pre[0x514DD0] = lambda hh, a: 0 if hh.phase.startswith("b2") and a[0] in mt else None
    st["teardown"] = env.destroy(b); st["b2_after"] = env.m.b2(); return st
def p_identity(kind, what):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st)
    env.tick(b, 3); before = collections.Counter(tstate(env.h, t) for t in E.all_threads(env.h, b["runner"]))
    if what == "back": env.h.wq(b["stage"] + 0x29D8, b["seq"] + 0x40)
    if what == "vptr": env.h.wq(b["seq"], G + 0xD2B730 + 0x100)
    if what == "runner": env.h.wq(b["stage"] + 0x2980, 0)
    if what == "cycle":
        ts = E.all_threads(env.h, b["runner"]); env.h.wq(ts[-1] + 8, ts[0])
    if what == "state": env.h.wi(E.all_threads(env.h, b["runner"])[0] + 0x250, 7)
    if what == "incoherent":
        t = next(t for t in E.all_threads(env.h, b["runner"]) if tstate(env.h, t) == 1); env.h.wq(t + 0x1F0, 0)
    r = st["teardown"] = env.destroy(b)
    st["threads_untouched"] = what in ("cycle", "state", "incoherent") or collections.Counter(tstate(env.h, t) for t in E.all_threads(env.h, b["runner"])) == before
    return st
def p_lr(kind):
    """H-B2 entry reached from a call site other than 0x50A05C (LR != 0x50A060) with our Seq current -> safe stop."""
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st); env.tick(b, 2)
    tramp = 0x7fff3000; env.h.mu.mem_write(tramp, struct.pack("<IIII", 0xA9BF7BFD, 0x94000000, 0xA8C17BFD, 0xD65F03C0))
    # bl from harness page cannot reach the image; use blr x16 to the patched entry instead
    code = [0xA9BF7BFD] + X.movx(16, G + 0x5096F0) + X.blr(16) + [0xA8C17BFD, 0xD65F03C0]
    env.h.mu.mem_write(tramp, b"".join(struct.pack("<I", w) for w in code))
    r = st["teardown"] = env.destroy(b, lr_site=tramp); return st
def p_foreign_nonext(kind):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st); env.tick(b, 2)
    other = env.h.alloc(0x60); env.h.wq(other + 0x10, env.h.alloc(0x100)); env.h.wi(other + 0x18, -1)
    st["foreign"] = env.destroy(b, mgr=other); st["after_foreign"] = env.m.b2()
    env.h.wi(b["mgr"] + 0x18, -1); st["nonext"] = env.destroy(b); st["after_nonext"] = env.m.b2()
    env.h.wi(b["mgr"] + 0x18, 5); st["own"] = env.destroy(b); st["branches"] = env.m.branches(); return st
def p_trip(kind, where):
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st); env.tick(b, 2)
    env.h.phase = "trip"; nb = len(env.m.breaks)
    try:
        if where == "seq": env.S.call(0x2AB5F0, b["seq"])
        elif where == "stage": env.S.call(0x4291A0 if kind == "HT2" else 0x420C40, b["stage"])
        elif where == "thunk": env.S.call(0x4291D0 if kind == "HT2" else 0x420C70, b["stage"] + 0x2978)
        elif where == "mgr": env.S.call(0x509640, b["mgr"])
        st["returned"] = True
    except BudgetExhausted: st["returned"] = False
    st["safe_stop"] = len(env.m.breaks) > nb; st["stage_freed"] = b["stage"] in env.h.freed; st["seq_freed"] = b["seq"] in env.h.freed
    st["trips"] = env.h.ri(env.m.g("8gB2TripsE")); return st
def p_late_spawn(kind):
    """GE-151 spawn()/spawnR21() with a cancelled parent: no thread object, no append (rev3 §5.2)."""
    env = Env(kind, v0=False); b = env.build(); st = {}; legacy_common(env, b, st); env.tick(b, 2)
    th = E.all_threads(env.h, b["runner"])[0]; env.h.wi(th + 0x250, 2)
    fn = [v for k, v in env.m.sym.items() if k == N + ("5spawnEPvS0_PFvS0_S0_E" if kind == "HT2" else "8spawnR21EPvS0_PFvS0_S0_E")]
    st["spawn_sym"] = bool(fn); n0 = len(E.all_threads(env.h, b["runner"])); a0 = sum(env.h.appends.values())
    env.h.phase = "late"; env.S.call(MOD + fn[0], b["stage"], th, env.code["coop"])
    st["appended"] = sum(env.h.appends.values()) - a0; st["threads_delta"] = len(E.all_threads(env.h, b["runner"])) - n0
    env.h.wi(th + 0x250, 1); st["teardown"] = env.destroy(b); return st
def p_not_ready(kind):
    """GetCurrentThread unresolved: B2 not ready -> no custom session, stage stays native."""
    env = Env(kind, v0=False, cur_thread=False); b = env.build(); st = {}; legacy_common(env, b, st)
    env.tick(b, 2); st["teardown"] = env.destroy(b); return st
def p_no_return_scene(kind):
    env = Env(kind, v0=False, ret_scene=-1); b = env.build(); st = {}; legacy_common(env, b, st)
    st["ticks"] = env.run_to_finish(b, RUNSYM[kind]); st["exits"] = list(env.h.exits); st["seq_next"] = env.h.ri(b["seq"] + 0x18)
    st["teardown"] = env.destroy(b); return st
# ---------------------------------------------------------------- V0 Custom Remix A/B (installer layout) map flow
ON_CONFIRM, MAP_INIT, MAP_DTOR = 0x1D2CC0, 0x1CD9A0, 0x1CE200
SLOTS = {"A": (0, 9, 0), "B": (0, 9, 1)}
def v0_map(env):
    h = env.h; mp = h.alloc(0x8000)
    for o in (0x52D8, 0x52E0, 0x52F0, 0x2A30, 0x38C0, 0x29D8): h.wq(mp + o, h.alloc(0x400))
    bb = h.alloc(0x40); h.wq(mp + 0x6F88, bb + 0x18); h.wi(mp + 0x2A38, 0); return mp
def blob(env): return env.h.rd(env.h.MGR + 0x548, 0x1188)
def map_init(env, mp):
    env.h.phase = "mapInit"; env.h.call(MAP_INIT, mp, env.h.alloc(0x100), 0)
def confirm(env, mp, slot):
    h = env.h; w, c, r = SLOTS[slot] if slot in SLOTS else slot
    h.wi(mp + 0x5274, w); h.wi(mp + 0x5298, c); h.wi(mp + 0x529C, r)
    th = h.alloc(0x300); h.phase = "confirm"; launches = []
    h.pre[0x1D3134] = lambda hh, a: (launches.append(1), None)[1]   # native launch body ran (V0 did not reject)
    if not h.is_real(0x1D3134): h.add_real_range(0x1D3134, 0x1D3138)
    h.call(ON_CONFIRM, mp, th); h.pre.pop(0x1D3134, None)
    return launches
def map_back(env, mp):
    h = env.h; M = h.MGR
    h.phase = "mapDtor2"; map_init(env, mp)
    mode = 1 if h.ri(mp + 0x2A38) == 1 else 0
    outs = (mp + 0x5274, mp + 0x5298, mp + 0x529C, mp + 0x52A0); h.wi(mp + 0x52A0, 0x55)
    # getSel from its real call site in Map::init (bl 0x4860 at 0x1CE03C, LR 0x1CE040) so H6 sees the proven LR
    h.mu.mem_write(G + 0x1CE040, struct.pack("<II", 0x58000050, 0xD61F0200) + struct.pack("<Q", RET))
    if not h.is_real(0x1CE03C): h.add_real_range(0x1CE03C, 0x1CE050)
    h.mu.ctl_remove_cache(G + 0x1CE000, G + 0x1CE100)
    h.phase = "getSel"; h.call(0x1CE03C, M, mode, *outs); cur = tuple(h.ri(o) for o in outs)
    h.phase = "mapEnter"; h.call(0x1D38A0, mp); env.phase_after_return = h.call(env.m.a("groove_emu_v0_phase"))
    h.phase = "refresh"; h.call(0x1D3CA0, mp)
    h.phase = "writeSave"; h.call(0x3D60, M, 1)
    return cur
def v0_session(slot, mode, k=3):
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {"slot": slot, "mode": mode, "v0_bound": m.v0_bound}
    files0 = m.sd.files(); blob0 = blob(env)
    mp = v0_map(env); map_init(env, mp)
    st["log_mapinit"] = [l for l in m.log().splitlines() if "v0:" in l][-2:]
    st["launches"] = len(confirm(env, mp, slot))
    h.phase = "mapDtor"; h.call(MAP_DTOR, mp)
    b = env.build(); st["b2_after_ctor"] = m.b2(); st["multiV0"] = m.u8("8gMultiV0E")
    st["diverted"] = h.rq(m.g("11gMultiStageE")) == b["stage"]
    if mode == "finish": st["ticks"] = env.run_to_finish(b, "5gMRunE")
    else: env.tick(b, k)
    st["mrun"] = {k2: mrun_field(env, i) for i, k2 in enumerate(("started", "gameplayStarted", "reachedEnd", "finished", "stopped"))}
    st["exits"] = list(h.exits); st["seq_next"] = h.ri(b["seq"] + 0x18); st["retry_flag"] = h.ri(env.flags) != b["flags0"]
    st["cues"] = cue_hits(env); st["cues_ok"] = cues_ok(env, slot)
    st["cue_args"] = cue_args(env); st["cue_seq"] = cue_seq(env)
    st["mrun_counts"] = mrun_counts(env)
    st["teardown"] = env.destroy(b); st["b2_after"] = m.b2()
    st["cursor"] = map_back(env, mp)
    st["v0_log"] = [l for l in (m.sdlog() + m.log()).splitlines() if "v0:" in l or "B2 barrier" in l or "exit:" in l][-8:]
    files1 = m.sd.files()
    st["sd_changed"] = sorted(k2 for k2 in set(files0) | set(files1) if files0.get(k2) != files1.get(k2) and not k2.startswith(f"{ROOT}/log/"))
    st["custom_saves"] = sorted(k2 for k2 in files1 if k2.startswith(f"{ROOT}/custom-saves"))
    st["blob_changed"] = [i for i, (x, y) in enumerate(zip(blob0, blob(env))) if x != y and not (0x560 - 0x548 <= i < 0x564 - 0x548)]
    st["v0_phase_after_map_return"] = env.phase_after_return   # 4 = Pending (H9 blocked: syncDirectory not accredited)
    st["faults"] = h.call(m.a("groove_v0_fault")); st["session_active"] = h.call(m.a("groove_v0_session_active")) & 1
    # second launch in the same boot (session Pending: syncDirectory not accredited) -> must not run custom again
    h.exits.clear(); st["second_launches"] = len(confirm(env, mp, "B" if slot == "A" else "A"))
    st["nullcalls"] = dict(m.nullcalls); st["unmapped"] = h.unmapped[:3]
    return st
def custom_retry(slot="A"):
    """Drive the native ctor after B2 with the documented retry bit set.
    Input delivery / lifetime of this bit on Horizon remains a separate gate.
    """
    env = Env("R21")
    h, m = env.h, env.m
    mp = v0_map(env)
    map_init(env, mp)
    assert len(confirm(env, mp, slot)) == 1
    h.call(MAP_DTOR, mp)
    first = env.build()
    generation = m.b2()["gen"]
    env.tick(first, 2)
    assert not mrun_field(env, 3)
    native_retry(env, first)
    assert ok_teardown(env.destroy(first))
    assert not m.b2()["active"]
    second = env.build()
    assert m.u8("8gMultiV0E") and m.b2()["gen"] == generation + 1
    assert env.run_to_finish(second, "5gMRunE") is not None
    assert ok_teardown(env.destroy(second))
    assert tuple(map_back(env, mp)[:3]) == SLOTS[slot]
    assert not any(path.startswith(f"{ROOT}/custom-saves/") for path in m.sd.files())
    assert not m.breaks and not m.nullcalls and not h.unmapped
    return {"first_generation": generation, "second_generation": m.b2()["gen"]}

# ---------------------------------------------------------------- audit (GE-152, Grok, t172u): foreign modules (Orochi/HoopDX)
FOREIGN_SITES = {0x139140: "startupBGM", 0x4D9DC0: "initSubScene/queuePreload", 0x217960: "SceneRing::hoop", 0x514D70: "SeqThread::wait",
                 0x137050: "InitGameplay (our V0 hook site)"}
def _count_orig_initgameplay(h):
    """Entries into the ORIGINAL InitGameplay body: real code continues at +4 after the relocated first instruction
    (pre-skip there so a synthetic stage never runs native code)."""
    hits = []
    def skip_body(hh, a):
        # undo the relocated prologue `stp x29, x30, [sp, #-0x30]!` (0xA9BD7BFD) before returning to the caller
        sp = hh.mu.reg_read(UC_ARM64_REG_SP)
        hh.mu.reg_write(UC_ARM64_REG_X29, hh.rq(sp)); hh.mu.reg_write(UC_ARM64_REG_LR, hh.rq(sp + 8))
        hh.mu.reg_write(UC_ARM64_REG_SP, sp + 0x30)
        hits.append((hh.phase, a[0], a[1])); return 0
    assert struct.unpack_from("<I", h.img, 0x137050)[0] == 0xA9BD7BFD
    h.pre[0x137054] = skip_body
    if not h.is_real(0x137054): h.add_real_range(0x137054, 0x137058)
    h.mu.ctl_remove_cache(G + 0x137000, G + 0x137100)
    return hits
def foreign_initgameplay(slot="A"):
    """Orochi dd58f3f's Remix 20 chart calls Stage::FUN_7100137050 (InitGameplay) by Sail import, i.e. from a foreign
    module with LR outside main. Outside a Groove session (and after a returned one) our V0 hook must be a pure
    passthrough: the original runs exactly once with the caller's arguments, no fault, no safe-stop, no SD write."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {}
    files0 = m.sd.files(); blob0 = blob(env); hits = _count_orig_initgameplay(h)
    foreign = h.alloc(0x3000)                                     # stands for Orochi's StageRemix20 object
    mp = v0_map(env); map_init(env, mp)
    h.phase = "foreign:no-session"; f0 = h.call(m.a("groove_v0_fault"))
    h.call(0x137050, foreign, 0)
    st["no_session"] = {"orig": [(p, hex(a0), a1) for p, a0, a1 in hits], "faults": h.call(m.a("groove_v0_fault")) - f0}
    hits.clear()
    assert len(confirm(env, mp, slot)) == 1; h.call(MAP_DTOR, mp)
    b = env.build(); assert env.run_to_finish(b, "5gMRunE") is not None
    st["in_session_orig"] = len(hits)
    assert ok_teardown(env.destroy(b)); map_back(env, mp); hits.clear()
    h.phase = "foreign:after-session"; f1 = h.call(m.a("groove_v0_fault"))
    h.call(0x137050, foreign, 0)
    st["after_session"] = {"orig": [(p, hex(a0), a1) for p, a0, a1 in hits], "faults": h.call(m.a("groove_v0_fault")) - f1}
    st["foreign_ptr"] = hex(foreign); st["breaks"] = len(m.breaks); st["nullcalls"] = dict(m.nullcalls)
    files1 = m.sd.files()
    st["sd_changed"] = sorted(k for k in set(files0) | set(files1) if files0.get(k) != files1.get(k) and not k.startswith(f"{ROOT}/log/"))
    st["blob_changed"] = [i for i, (x, y) in enumerate(zip(blob0, blob(env))) if x != y and not (0x560 - 0x548 <= i < 0x564 - 0x548)]
    return st
def foreign_initgameplay_in_session(slot="A"):
    """Informative: a foreign InitGameplay on ANOTHER stage while our session is in play (not reachable in the normal
    flow: one stage at a time). Records orig/faults; requires no crash/safe-stop and a clean teardown."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {}; hits = _count_orig_initgameplay(h)
    mp = v0_map(env); map_init(env, mp); assert len(confirm(env, mp, slot)) == 1; h.call(MAP_DTOR, mp)
    b = env.build(); env.tick(b, 2); hits.clear()
    h.phase = "foreign:in-session"; f0 = h.call(m.a("groove_v0_fault")); other = h.alloc(0x3000)
    h.call(0x137050, other, 0)
    st["orig"] = len(hits); st["faults"] = h.call(m.a("groove_v0_fault")) - f0; st["breaks"] = len(m.breaks)
    td = env.destroy(b); st["teardown_ok"] = ok_teardown(td); st["teardown"] = {k: td[k] for k in ("returned", "safe_stop", "stage_freed", "seq_freed", "late_access", "global_list_has_stage")}
    st["b2_after"] = m.b2(); st["v0_log"] = [l for l in (m.sdlog() + m.log()).splitlines() if "v0:" in l or "SAFE" in l or "B2" in l][-8:]
    return st
def foreign_wrappers(slot="A"):
    """Foreign passthrough wrappers (an Orochi/HoopDX trampoline that calls orig) on the four call-only sites and our
    InitGameplay site: phases in which each is reached during a Custom Remix session with one pause Retry, both B2
    teardowns and the map return. Emulator coverage only (cooperative scheduler, partial native code)."""
    env = Env("R21", v0=True); h, m = env.h, env.m; seen = collections.defaultdict(collections.Counter)
    for off in FOREIGN_SITES:
        prev = h.pre.get(off)
        def wrap(hh, a, off=off, prev=prev):
            seen[hex(off)][hh.phase.split(":")[0]] += 1
            return prev(hh, a) if prev else None
        h.pre[off] = wrap
    mp = v0_map(env); map_init(env, mp); assert len(confirm(env, mp, slot)) == 1; h.call(MAP_DTOR, mp)
    b = env.build(); env.tick(b, 2); native_retry(env, b)
    t1 = env.destroy(b); b2 = env.build(); assert env.run_to_finish(b2, "5gMRunE") is not None
    t2 = env.destroy(b2); cur = map_back(env, mp)
    return {"seen": {FOREIGN_SITES[int(k, 16)]: dict(v) for k, v in seen.items()}, "teardowns_ok": ok_teardown(t1) and ok_teardown(t2),
            "cursor": tuple(cur[:3]), "breaks": len(m.breaks), "faults": h.call(m.a("groove_v0_fault"))}

# ---------------------------------------------------------------- audit (GE-152, Grok, t175u): Orochi Recorder model
# Hook logic of angelcraft/Orochi experiment/groove-recorder-all-games a190d14 (src/groove_recorder.cpp,
# src/groove_gameplay_hooks.inc), modelled per hook instead of a bare passthrough:
#  * every hook forwards the SAME arguments to orig and returns orig's value (void hooks: nothing);
#  * record() = Contexts::snapshot (32 atomic slots, no lock) + windowToken(ptr) (hash, never dereferenced)
#    + Buffer<4096>::push: atomic_flag TRY-lock, a busy or full queue DROPS the event (never blocks, no allocation);
#  * order: wait/sfx/bgm/initSubScene/enableCues record BEFORE orig; StageFactory::create/appendThread/attach/rearm AFTER;
#  * the 84 gameplay hooks and dispatchInput open a Contexts::Scope: a Frame on the CALLER's stack linked from a
#    per-OS-thread slot, unlinked when the hook returns. A Frame still linked when its thread exits or is destroyed
#    leaves the slot pointing into a dead stack (read on the next Scope of a thread with the same TLS address).
# The writer thread (100 ms poll, file open/write/close per batch) is modelled as holding the queue lock during the
# teardown phases (pessimistic): pushes must then drop, not wait.
RECORDER_SITES = {0x488940: ("stage", "after"), 0x514D70: ("wait", "before"), 0x12BFF0: ("sfx", "before"),
                  0x139140: ("bgm", "before"), 0x4D9DC0: ("initSubScene", "before"), 0x4DAA70: ("enableCues", "before"),
                  0x5153A0: ("appendThread", "after"), 0x12DD60: ("attachWindow", "after"), 0x12E180: ("evaluateWindow", "around"),
                  0x12A690: ("dispatchInput", "scope"), 0x12DE60: ("advanceWindow", "around"), 0x12E020: ("rearmWindow", "after"),
                  0x50CBA0: ("init", "around")}
RECORDER_GAMEPLAY = [0x146120, 0x146B50, 0x147CD0, 0x1473A0, 0x14A3E0, 0x15A560, 0x15AF40, 0x15B2E0, 0x15AB00, 0x1601D0, 0x1608F0,
    0x1646F0, 0x164B70, 0x1632D0, 0x1634D0, 0x163B30, 0x1634F0, 0x1642F0, 0x178880, 0x178DC0, 0x17BFC0, 0x17C770, 0x17D0D0, 0x181C70,
    0x181210, 0x182460, 0x18D3F0, 0x1A4070, 0x1A48C0, 0x1A50B0, 0x1A89E0, 0x1A82F0, 0x1A9120, 0x1AB410, 0x1ABCB0, 0x1AF800, 0x1B1FC0,
    0x1B24D0, 0x1B54C0, 0x1B5A60, 0x1B60F0, 0x1B8DB0, 0x1B8F70, 0x1DB630, 0x1DC030, 0x1DBBC0, 0x204970, 0x205030, 0x2057D0, 0x209B80,
    0x20A170, 0x20BF90, 0x20C190, 0x217960, 0x223350, 0x222FA0, 0x226AA0, 0x2276A0, 0x22AD50, 0x22AFF0, 0x22E330, 0x22E6D0, 0x246760,
    0x246B80, 0x246FF0, 0x248B70, 0x255100, 0x254A70, 0x2556C0, 0x278FE0, 0x27DBA0, 0x27E130, 0x27E6C0, 0x27EC00, 0x2AA6F0, 0x2AA4F0,
    0x2AA2F0, 0x2A9B00, 0x2A9900, 0x2A9700, 0x23DB30, 0x23D600, 0x23D790, 0x23D920]
def foreign_recorder(slot="A"):
    env = Env("R21", v0=True); h, m, S = env.h, env.m, env.S
    rec = {"pushed": collections.Counter(), "dropped_busy": collections.Counter(), "args_changed": 0, "derefs": 0}
    busy = {"on": False}; ring = collections.deque(maxlen=None); CAP = 4096
    open_scopes = []                                  # [thread, entry_sp, lr, site]
    lr_hooked = set(); leaked = []
    def push(kind):
        ph = h.phase.split(":")[0]
        if busy["on"]: rec["dropped_busy"][ph] += 1; return
        if len(ring) >= CAP: rec["dropped_busy"]["full"] += 1; return
        ring.append((kind, ph)); rec["pushed"][(kind, ph)] += 1
    def on_ret(uc, addr, size, ud):
        sp = uc.reg_read(UC_ARM64_REG_SP)
        for i in range(len(open_scopes) - 1, -1, -1):
            t, esp, lr, site = open_scopes[i]
            if lr == addr and esp == sp and t == S.cur:
                kind = RECORDER_SITES.get(site, ("gameplay", "scope"))[0]
                del open_scopes[i]; push(kind + ":after"); return
    def hook_return(site, kind):
        lr = h.mu.reg_read(UC_ARM64_REG_LR); sp = h.mu.reg_read(UC_ARM64_REG_SP)
        open_scopes.append([S.cur, sp, lr, site])
        if lr not in lr_hooked: lr_hooked.add(lr); h.mu.hook_add(UC_HOOK_CODE, on_ret, begin=lr, end=lr)
    sites = dict(RECORDER_SITES); sites.update({o: ("gameplay", "scope") for o in RECORDER_GAMEPLAY})
    for off, (kind, when) in sites.items():
        prev = h.pre.get(off)
        def wrap(hh, a, off=off, kind=kind, when=when, prev=prev):
            before = list(a)
            if when in ("before", "around"): push(kind)
            if when in ("after", "around", "scope"): hook_return(off, kind)
            if [hh.mu.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3)] != before[:4]:
                rec["args_changed"] += 1
            return prev(hh, a) if prev else None
        h.pre[off] = wrap
    mp = v0_map(env); map_init(env, mp); assert len(confirm(env, mp, slot)) == 1; h.call(MAP_DTOR, mp)
    b = env.build(); env.tick(b, 2); native_retry(env, b)
    busy["on"] = True; t1 = env.destroy(b); busy["on"] = False
    leaked.append(("after first teardown", [(t, hex(site)) for t, _, _, site in open_scopes]))
    b2 = env.build(); fin = env.run_to_finish(b2, "5gMRunE")
    busy["on"] = True; t2 = env.destroy(b2); busy["on"] = False
    leaked.append(("after second teardown", [(t, hex(site)) for t, _, _, site in open_scopes]))
    cur = map_back(env, mp)
    reached = collections.Counter()
    for k, ph in ring: reached[k] += 1
    return {"pushed": {f"{k}@{p}": n for (k, p), n in rec["pushed"].items()}, "dropped_busy": dict(rec["dropped_busy"]),
            "args_changed": rec["args_changed"], "open_scopes_after": leaked, "finished": fin is not None,
            "teardowns_ok": ok_teardown(t1) and ok_teardown(t2), "cursor": tuple(cur[:3]), "breaks": len(m.breaks),
            "faults": h.call(m.a("groove_v0_fault")), "reached": dict(reached)}

# ---------------------------------------------------------------- audit (GE-152, Grok): pause Retry -> SAME Custom Remix
def native_retry(env, b, recognized=True):
    """Native pause Retry 0x133024: flags|=1, setNextScene(seq, *(seq+8), 0); SceneMgr picks the request (mgr+0x18)."""
    h = env.h; cur = h.ri(b["seq"] + 8)
    h.wi(env.flags, h.ri(env.flags) | 1)
    h.wi(b["seq"] + 0x18, cur if recognized else RET_SCENE); h.wq(b["seq"] + 0x20, 0); h.wi(b["mgr"] + 0x18, cur)
def v0_retry(slot, retries=1, final="finish", late=False, recognized=True, k=2):
    """Pause Retry inside a Custom Remix must reload the SAME Custom Remix (owner decision), never native REMIX_21."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {"slot": slot, "attempts": []}
    files0 = m.sd.files(); blob0 = blob(env)
    mp = v0_map(env); map_init(env, mp); st["launches"] = len(confirm(env, mp, slot)); h.call(MAP_DTOR, mp)
    b = env.build(); st["first"] = {"diverted": h.rq(m.g("11gMultiStageE")) == b["stage"], "b2": m.b2()}
    for i in range(retries):
        env.tick(b, k)
        a = {}
        if late:   # GE-151 spawn with a cancelled parent during this attempt: refused, nothing appended
            th = E.all_threads(h, b["runner"])[0]; h.wi(th + 0x250, 2)
            fn = [v for kk, v in m.sym.items() if kk == N + "8spawnR21EPvS0_PFvS0_S0_E"]
            a0 = sum(h.appends.values()); n0 = len(E.all_threads(h, b["runner"]))
            h.phase = "late"; env.S.call(MOD + fn[0], b["stage"], th, env.code["coop"])
            a["late_appended"] = sum(h.appends.values()) - a0; a["late_threads_delta"] = len(E.all_threads(h, b["runner"])) - n0
            h.wi(th + 0x250, 1)
        native_retry(env, b, recognized)
        a["gen"] = m.b2()["gen"]; a["teardown"] = env.destroy(b)
        b = env.build(); a["b2_after_ctor"] = m.b2(); a["multiV0"] = m.u8("8gMultiV0E")
        a["diverted"] = h.rq(m.g("11gMultiStageE")) == b["stage"]
        a["refused"] = ("_ZN12_GLOBAL__N_110gV0RefusedE" in m.sym) and h.rq(m.g("10gV0RefusedE")) == b["stage"]
        a["phase"] = h.call(m.a("groove_emu_v0_phase")); a["breaks"] = len(m.breaks)
        st["attempts"].append(a)
        if not recognized: break
    h.exits.clear()
    if not recognized:
        env.tick(b, 4); st["refused_exits"] = list(h.exits); st["init_gameplay_calls"] = st.get("igc", 0)
        st["final_mrun_started"] = mrun_field(env, 0)
    elif final == "finish": cue_reset(env); st["ticks"] = env.run_to_finish(b, "5gMRunE"); st["final_cues"] = cue_hits(env); st["final_cues_ok"] = cues_ok(env, slot); st["final_seq"] = cue_seq(env); st["final_counts"] = mrun_counts(env)
    else: env.tick(b, k)
    st["mrun"] = {k2: mrun_field(env, i) for i, k2 in enumerate(("started", "gameplayStarted", "reachedEnd", "finished", "stopped"))}
    st["exits"] = list(h.exits); st["seq_next"] = h.ri(b["seq"] + 0x18)
    st["teardown"] = env.destroy(b); st["b2_after"] = m.b2()
    st["cursor"] = map_back(env, mp); st["v0_phase_after_map_return"] = env.phase_after_return
    log = m.sdlog() + m.log()
    st["construct_ids"] = re.findall(r"v0: construct ok id=(\S+)", log)
    st["v0_log"] = [l for l in log.splitlines() if "v0:" in l][-12:]
    files1 = m.sd.files()
    st["sd_changed"] = sorted(k2 for k2 in set(files0) | set(files1) if files0.get(k2) != files1.get(k2) and not k2.startswith(f"{ROOT}/log/"))
    st["blob_changed"] = [i for i, (x, y) in enumerate(zip(blob0, blob(env))) if x != y and not (0x560 - 0x548 <= i < 0x564 - 0x548)]
    st["faults"] = h.call(m.a("groove_v0_fault")); st["nullcalls"] = dict(m.nullcalls); st["unmapped"] = h.unmapped[:3]
    return st
def v0_retry_after_finish(slot="A"):
    """Pause Retry processed in the same frame as the finish tick (finish confirmed, customExit already requested)."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {}
    initial_blob = blob(env); initial_files = m.sd.files()
    mp = v0_map(env); map_init(env, mp); confirm(env, mp, slot); h.call(MAP_DTOR, mp)
    b = env.build(); st["ticks"] = env.run_to_finish(b, "5gMRunE"); st["finished"] = mrun_field(env, 3)
    native_retry(env, b); st["teardown"] = env.destroy(b); nb = len(m.breaks)
    try: b2 = env.build(); st["returned"] = True
    except BudgetExhausted: st["returned"] = False; b2 = None
    st["safe_stop_at_ctor"] = len(m.breaks) > nb; st["breaks"] = [list(x) for x in m.breaks]
    st["multiV0"] = m.u8("8gMultiV0E"); st["diverted"] = bool(b2) and h.rq(m.g("11gMultiStageE")) == b2["stage"]
    st["construct_ids"] = re.findall(r"v0: construct ok id=(\S+)", m.sdlog() + m.log())
    st["v0_log"] = [l for l in (m.sdlog() + m.log()).splitlines() if "v0:" in l or "SAFE" in l][-6:]
    if st["diverted"]:
        # Abandon the new attempt before it can finish. The previous finish
        # must not survive rearming or enter H9 on behalf of the new Stage.
        assert not mrun_field(env, 3)
        assert ok_teardown(env.destroy(b2))
        assert tuple(map_back(env, mp)[:3]) == SLOTS[slot]
        after = blob(env)
        assert all(a == b for i,(a,b) in enumerate(zip(initial_blob,after)) if i not in range(0x18,0x1c))
        assert not any(op for op in m.sd.mutations if "custom-saves" in str(op))
        assert {k:v for k,v in m.sd.files().items() if not k.startswith(f"{ROOT}/log/")} == {
            k:v for k,v in initial_files.items() if not k.startswith(f"{ROOT}/log/")}
    return st
def v0_retry_finish_frame_then_finish(slot="A", repeats=1):
    """Grok audit: Retry in the finish frame `repeats` times, then let the last attempt finish and return to the map.
    Exactly one result may reach H9 (the last attempt); no GSV/SD writes during play and the native blob is intact."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {"rounds": []}
    files0 = m.sd.files(); blob0 = blob(env)
    mp = v0_map(env); map_init(env, mp); confirm(env, mp, slot); h.call(MAP_DTOR, mp)
    b = env.build()
    for _ in range(repeats):
        env.run_to_finish(b, "5gMRunE"); native_retry(env, b); ok = ok_teardown(env.destroy(b)); nb = len(m.breaks)
        try: b = env.build()
        except BudgetExhausted: b = None
        st["rounds"].append({"teardown_ok": ok, "safe_stop": len(m.breaks) > nb,
                             "diverted": bool(b) and h.rq(m.g("11gMultiStageE")) == b["stage"]})
        if not b or len(m.breaks) > nb: return st
    env.run_to_finish(b, "5gMRunE"); st["final_teardown_ok"] = ok_teardown(env.destroy(b))
    st["cursor"] = tuple(map_back(env, mp)[:3]); st["phase_after_return"] = env.phase_after_return
    st["construct_ids"] = re.findall(r"v0: construct ok id=(\S+)", m.sdlog() + m.log())
    files1 = m.sd.files()
    st["sd_changed"] = sorted(k for k in set(files0) | set(files1) if files0.get(k) != files1.get(k) and not k.startswith(f"{ROOT}/log/"))
    st["blob_changed"] = [i for i, (x, y) in enumerate(zip(blob0, blob(env))) if x != y and i not in range(0x18, 0x1c)]
    st["breaks"] = len(m.breaks); st["nullcalls"] = dict(m.nullcalls)
    return st
def v0_ctor_without_retry_bit(slot="A", stale=False):
    """A REMIX_21 ctor during an in-play custom session without the native retry bit (not a pause Retry)."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {}
    mp = v0_map(env); map_init(env, mp); confirm(env, mp, slot); h.call(MAP_DTOR, mp)
    b = env.build(); env.tick(b, 2); h.wi(env.flags, (h.ri(env.flags) & ~1) | int(stale))
    h.wi(b["seq"] + 0x18, RET_SCENE); h.wi(b["mgr"] + 0x18, h.ri(b["seq"] + 8))
    st["teardown"] = env.destroy(b); nb = len(m.breaks)
    try: b2 = env.build(); st["returned"] = True
    except BudgetExhausted: st["returned"] = False; b2 = None
    st["safe_stop_at_ctor"] = len(m.breaks) > nb
    st["refused"] = bool(b2) and ("_ZN12_GLOBAL__N_110gV0RefusedE" in m.sym) and h.rq(m.g("10gV0RefusedE")) == b2["stage"]
    st["diverted"] = bool(b2) and h.rq(m.g("11gMultiStageE")) == b2["stage"]
    st["v0_log"] = [l for l in (m.sdlog() + m.log()).splitlines() if "v0:" in l or "SAFE" in l][-6:]
    return st
def v0_aba():
    """A -> B -> A in one boot. Persistent profile: H9 Pending keeps the session (2nd launch refused).
    Volatile diagnostic profile: VolatileClosed (6) releases it without writing progress."""
    env = Env("R21", v0=True); h, m = env.h, env.m; st = {"runs": []}; files0 = m.sd.files()
    mp = v0_map(env); map_init(env, mp)
    for slot in ("A", "B", "A"):
        h.exits.clear(); n = len(confirm(env, mp, slot)); run = {"slot": slot, "launches": n}
        if n:
            h.call(MAP_DTOR, mp); b = env.build(); run["diverted"] = h.rq(m.g("11gMultiStageE")) == b["stage"]
            cue_reset(env); run["ticks"] = env.run_to_finish(b, "5gMRunE"); run["cues"] = cue_hits(env); run["cues_ok"] = cues_ok(env, slot); run["seq"] = cue_seq(env); run["counts"] = mrun_counts(env)
            run["teardown_ok"] = ok_teardown(env.destroy(b))
            map_back(env, mp); run["phase_after_return"] = env.phase_after_return
        st["runs"].append(run)
    files1 = m.sd.files()
    st["sd_changed"] = sorted(k for k in set(files0) | set(files1) if files0.get(k) != files1.get(k) and not k.startswith(f"{ROOT}/log/"))
    st["construct_ids"] = re.findall(r"v0: construct ok id=(\S+)", m.sdlog() + m.log())
    st["faults"] = h.call(m.a("groove_v0_fault")); st["breaks"] = len(m.breaks); return st
def phase3c_case(action, checkpoint=None):
    from check_remix_c_arm64 import EXPECTED
    from make_v0_custom_remix_c import PACKAGE_ID
    from phase3c_cases import observe_chart, run_chart

    env = Env("R21")
    h, m = env.h, env.m
    files0, blob0 = m.sd.files(), blob(env)
    mp = v0_map(env)
    map_init(env, mp)
    assert len(confirm(env, mp, "A")) == 1
    h.call(MAP_DTOR, mp)
    from chart_clock_trace import ChartClockTrace
    env.clock_trace = ChartClockTrace(env, UC_HOOK_CODE, G)
    CHART_TRACES.append(env.clock_trace)
    origins = observe_chart(env, UC_HOOK_CODE, UC_ARM64_REG_X1)
    stage = env.build()
    assert m.b2()["active"] and m.u8("8gMultiV0E")
    interrupted = None
    if checkpoint is not None:
        prefix = [e for e in EXPECTED if e[0] <= checkpoint]
        run_chart(env, stage, prefix, checkpoint)
        live = sum(tstate(h, t) == 1 and t in origins for t in E.all_threads(h, stage["runner"]))
        assert live, "no live chart workers at interruption"
        generation = m.b2()["gen"]
        if action == "retry":
            native_retry(env, stage)
        else:
            h.wi(env.flags, h.ri(env.flags) & ~1)
            h.wi(stage["seq"] + 0x18, RET_SCENE)
            h.wi(stage["mgr"] + 0x18, RET_SCENE)
        teardown = env.destroy(stage)
        assert ok_teardown(teardown) and env.chart == prefix, ("late chart call", env.chart)
        interrupted = {"beat": checkpoint, "live_chart_workers": live,
                       "events": env.chart.copy(), "teardown": teardown}
        if action == "retry":
            env.chart.clear()
            origins.clear()
            stage = env.build()
            assert m.b2()["gen"] == generation + 1 and m.u8("8gMultiV0E")
    if action != "quit":
        run_chart(env, stage, EXPECTED)
        assert env.chart == EXPECTED, ("unexpected chronological chart", env.chart)
        assert mrun_counts(env) == {"calls": 12, "callsSkipped": 0}
        assert h.ri(stage["seq"] + 0x18) == RET_SCENE
        assert ok_teardown(env.destroy(stage)) and env.chart == EXPECTED

    cursor = map_back(env, mp)
    assert tuple(cursor[:3]) == SLOTS["A"] and env.phase_after_return == 6
    assert not m.breaks and h.call(m.a("groove_v0_fault")) == 0
    installed = re.findall(r"v0: construct ok id=(\S+)", m.sdlog() + m.log())
    assert installed == [PACKAGE_ID] * (2 if action == "retry" else 1), installed
    log_dir = f"{ROOT}/log"
    files1 = m.sd.files()
    assert {k:v for k,v in files0.items() if not k.startswith(log_dir + "/")} == {
            k:v for k,v in files1.items() if not k.startswith(log_dir + "/")}
    from c_sd_oracle import validate
    validate(m.sd.mutations, m.sd.mkdir_results, m.sd.root)
    # The original map return may increment the native save counter, as in A/B.
    before, after = blob0, blob(env)
    assert before[:0x18] == after[:0x18] and before[0x1c:] == after[0x1c:]
    return {"interrupted": interrupted, "events": env.chart, "ids": installed,
            "mkdir_results": m.sd.mkdir_results, "save_directories_empty": True,
            "native_save_counter_changed": before[0x18:0x1c] != after[0x18:0x1c]}


if os.environ.get("B2INT_PHASE3C") == "1":
    if not (DIAG and manifest.get("ab_only") and manifest.get("emulation")):
        sys.exit("Phase 3C requires the existing volatile A/B emulation ELF")
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
    from make_v0_custom_remix_c import PACKAGE_ID
    registry = json.loads((Path(SDSRC)/ROOT/"slots.json").read_text())
    ids = {x["index"]: x["id"] for x in registry["slots"] if x["id"]}
    if ids != {0: PACKAGE_ID}:
        sys.exit("Phase 3C requires the GE-155 tree containing only C in slot A")
    case("C/finish", lambda: phase3c_case("finish"))
    for action in ("quit", "retry"):
        for beat in (11, 18, 27, 34):
            case(f"C/{action}/beat{beat}", lambda: phase3c_case(action, beat))
    for result in R:
        print(result["tag"], "|", result.get("error", "ok"))
    print("CASES:", len(R), "FAILURES:", len(F))
    if OUT:
        Path(OUT).write_text(json.dumps({"results": R, "FAILURES": F, "image_profile": "retail-87e4650a"}, indent=1, default=str))
    sys.exit(1 if F or not R else 0)

# ---------------------------------------------------------------- run
def unarmed_legacy(kind):
    # sd_tree supplies the matching legacy FORCE file. A/B-only must ignore it.
    env = Env(kind, v0=False)
    stage = env.build()
    return {"opened": env.m.b2()["active"], "breaks": len(env.m.breaks),
            "built": bool(stage["stage"]), "teardown": env.destroy(stage)}

ab_only = manifest.get("ab_only", False)
if ab_only:
    for kind in ("HT2", "R21L"):
        r = case("AB-only/native/" + kind, lambda: unarmed_legacy(kind))
        if "error" not in r:
            check(r["built"] and not r["opened"] and not r["breaks"] and ok_teardown(r["teardown"]),
                  r["tag"] + ": unarmed legacy FORCE diverted or teardown failed")

for kind in (() if ab_only else ("HT2", "R21L")):
    r = case(kind + "/finish", lambda: p_finish(kind))
    if "error" not in r:
        check(r["diverted"] and r["b2_after_ctor"]["active"] == 1, r["tag"] + ": ctor hook did not open a B2 session")
        check(r["ticks"] is not None and r["run"]["finished"] == 1, r["tag"] + ": module did not reach finish")
        check(ok_teardown(r["teardown"]), r["tag"] + ": teardown not clean " + str(r["teardown"]))
        check(r["b2_after"]["active"] == 0, r["tag"] + ": session not closed")
        check((r["tag"], 1) in [(r["tag"], e[1]) for e in r["exits"] if e[1] == 1] and r["seq_next"] == RET_SCENE, r["tag"] + ": exit is not Quit-to-return-scene " + str(r["exits"]) + " next=%d" % r["seq_next"])
        check(r["flags_after"] == 0, r["tag"] + ": retry flag set by custom exit")
        check(not any(p.startswith("teardown") or ":" in p and "b2" not in p for p, o, q in r["teardown"]["io"] if o in ("write", "create", "rename", "delete")) and all(p == "b2" for p, o, q in r["teardown"]["io"]), r["tag"] + ": I/O outside the post-barrier window " + str(set(p for p, o, q in r["teardown"]["io"])))
    for k in (2, 3):
        r = case(kind + "/abandon@%d" % k, lambda: p_abandon(kind, k))
        if "error" not in r: check(ok_teardown(r["teardown"]) and r["b2_after"]["active"] == 0 and r["diverted"], r["tag"] + ": abandon not clean")
    r = case(kind + "/retry(A->B)", lambda: p_retry(kind))
    if "error" not in r:
        check(ok_teardown(r["A"]) and ok_teardown(r["B"]) and r["B_diverted"] and r["B_b2"]["gen"] == r["gen_A"] + 1, r["tag"] + ": retry/generation")
    r = case(kind + "/fail: stuck body", lambda: p_stuck(kind))
    if "error" not in r: check((r["teardown"]["safe_stop"] or r["teardown"]["hang_intact"]) and not r["teardown"]["stage_freed"] and not r["teardown"]["seq_freed"] and r["teardown"]["io"] == [] and r["b2_after"]["passed"] == 0, r["tag"] + ": stuck body not stopped with graph intact")
    for what in ("back", "vptr", "runner", "cycle", "state", "incoherent"):
        r = case(kind + "/fail: " + what, lambda: p_identity(kind, what))
        if "error" not in r: check(r["teardown"]["safe_stop"] and not r["teardown"]["stage_freed"] and not r["teardown"]["seq_freed"] and r["threads_untouched"], r["tag"] + ": not a non-returning safe stop " + str(r["teardown"]))
    r = case(kind + "/fail: LR", lambda: p_lr(kind))
    if "error" not in r: check(r["teardown"]["safe_stop"] and not r["teardown"]["stage_freed"], r["tag"] + ": LR guard")
    r = case(kind + "/decision: foreign + no-next", lambda: p_foreign_nonext(kind))
    if "error" not in r:
        check(not r["foreign"]["safe_stop"] and r["after_foreign"]["active"] == 1 and not r["nonext"]["safe_stop"] and r["after_nonext"]["active"] == 1 and ok_teardown(r["own"]), r["tag"] + ": decision table")
    for where in ("seq", "stage", "thunk", "mgr"):
        r = case(kind + "/tripwire: " + where, lambda: p_trip(kind, where))
        if "error" not in r: check(r["safe_stop"] and not r["stage_freed"] and not r["seq_freed"] and r["trips"] == 1, r["tag"] + ": tripwire")
    r = case(kind + "/late spawn after cancel", lambda: p_late_spawn(kind))
    if "error" not in r: check(r["spawn_sym"] and r["appended"] == 0 and r["threads_delta"] == 0 and ok_teardown(r["teardown"]), r["tag"] + ": late spawn")
    r = case(kind + "/B2 not ready -> native", lambda: p_not_ready(kind))
    if "error" not in r: check(not r["diverted"] and r["b2_after_ctor"]["active"] == 0 and ok_teardown(r["teardown"]), r["tag"] + ": native fallback")
    r = case(kind + "/exit without return scene", lambda: p_no_return_scene(kind))
    if "error" not in r: check(all(e[1] != 1 for e in r["exits"]) and any(e[1] == "enablePause" for e in r["exits"]) and ok_teardown(r["teardown"]), r["tag"] + ": no invented scene")
for slot in ("A", "B"):
    for mode in ("finish", "abandon"):
        r = case("V0/%s/%s" % (slot, mode), lambda: v0_session(slot, mode))
        if "error" not in r:
            t = r["tag"]
            check(r["v0_bound"], t + ": V0 backend not bound")
            check(r["launches"] == 1 and r["diverted"] and r["multiV0"] == 1 and r["b2_after_ctor"]["active"] == 1, t + ": custom stage not constructed through Execution/H-open")
            if mode == "finish": check(r["mrun"]["finished"] == 1 and any(e[1] == 1 for e in r["exits"]) and r["seq_next"] == RET_SCENE and not r["retry_flag"], t + ": finish/exit")
            if mode == "finish": check(r["cues_ok"] and [tuple(x[:2]) + (tuple(x[2]),) for x in r["cue_seq"]] == CUE_SEQ[slot] and r["mrun_counts"] == {"calls": len(CUE_SEQ[slot]), "callsSkipped": 0}, t + ": chart cues not executed as packaged (ordered fn/slot/args) " + str((r["cue_seq"], r["mrun_counts"])))
            check(ok_teardown(r["teardown"]) and r["b2_after"]["active"] == 0, t + ": teardown")
            check(tuple(r["cursor"][:3]) == SLOTS[slot], t + ": cursor not restored " + str(r["cursor"]))
            check(r["sd_changed"] == [] and r["custom_saves"] == [], t + ": SD mutated without accredited sync " + str(r["sd_changed"]))
            check(r["blob_changed"] == [], t + ": native save blob changed")
            check(r["session_active"] == int(not DIAG) and r["second_launches"] == int(DIAG), t + ": second custom launch allowed while H9 Pending")
            check(r["v0_phase_after_map_return"] == (6 if DIAG else 4), t + ": H9 not Pending after map return")
            check(r["faults"] == 0, t + ": V0 dispatcher faults %d" % r["faults"])
# GE-154 7267490811: negative tests of the oracle itself.
def _old_oracle(slot):
    global OLD_ORACLE
    OLD_ORACLE = True   # forked child only
    return v0_session(slot, "finish")
for slot in ("A", "B"):
    r = case("Oracle/negative: pre-afdbdd4 getScenePtr model must FAIL (%s)" % slot, lambda: _old_oracle(slot))
    if "error" not in r:
        check(not r["cues_ok"] and r["cue_seq"] == [] and r["mrun_counts"]["callsSkipped"] > 0, r["tag"] + ": old oracle accepted " + str((r["cue_seq"], r["mrun_counts"])))
def _oracle_rejects():
    from types import SimpleNamespace as NS
    scenes = {9: 0x1000, 5: 0x2000}
    def fake(seq):
        calls = [(0, 0, int(fn, 16), [scenes.get(sl, 0x3000), 0] + [a & 0xffffffff for a in args]) for fn, sl, args in seq]
        return NS(h=NS(calls=calls, cue_mark=0, scenes=scenes))
    a = CUE_SEQ["A"]; out = {"exact": cue_seq_ok(fake(a), "A")}
    out["reordered"] = cue_seq_ok(fake(a[::-1]), "A")
    out["wrong_slot"] = cue_seq_ok(fake([(f, 5, g) for f, _, g in a]), "A")
    out["wrong_args"] = cue_seq_ok(fake([(a[0][0], 9, (-1, 0, 0, 0))] * 2), "A")
    out["extra_call"] = cue_seq_ok(fake(a + a[:1]), "A")
    out["other_package"] = cue_seq_ok(fake(CUE_SEQ["B"]), "A")
    return out
r = case("Oracle/negative: reordered, wrong slot, wrong args, extra call, other package", _oracle_rejects)
if "error" not in r:
    check(r["exact"] and not any(r[k] for k in ("reordered", "wrong_slot", "wrong_args", "extra_call", "other_package")), r["tag"] + ": " + str(r))
case("V0/retry/immutable-A", custom_retry)
# audit cases (GE-152): owner decision "Retry reloads the SAME Custom Remix, never native REMIX_21"
def chk_retry(r, n, final):
    t = r["tag"]
    for i, a in enumerate(r["attempts"]):
        check(a.get("breaks", 0) == 0, t + ": safe stop during retry %d" % (i + 1))
        check(ok_teardown(a["teardown"]), t + ": attempt %d teardown" % i)
        check(a["diverted"] and a["multiV0"] == 1 and not a["refused"] and a["b2_after_ctor"]["active"] == 1 and a["b2_after_ctor"]["gen"] == a["gen"] + 1,
              t + ": retry %d did not rebuild the SAME Custom Remix through Execution/B2" % (i + 1))
        if "late_appended" in a: check(a["late_appended"] == 0 and a["late_threads_delta"] == 0, t + ": late spawn appended")
    check(len(r["construct_ids"]) == n + 1 and len(set(r["construct_ids"])) == 1, t + ": constructed ids " + str(r["construct_ids"]))
    if final == "finish": check(r["mrun"]["finished"] == 1 and r["seq_next"] == RET_SCENE, t + ": final finish/exit")
    if final == "finish": check(r.get("final_cues_ok") and r.get("final_counts") == {"calls": len(CUE_SEQ[r["slot"]]), "callsSkipped": 0}, t + ": final attempt did not play the packaged chart " + str((r.get("final_seq"), r.get("final_counts"))))
    check(ok_teardown(r["teardown"]) and r["b2_after"]["active"] == 0, t + ": final teardown")
    check(r["sd_changed"] == [] and r["blob_changed"] == [], t + ": SD/blob changed")
    check(r["v0_phase_after_map_return"] == (6 if DIAG else 4), t + ": H9 not Pending after map return")
    check(r["faults"] == 0, t + ": V0 dispatcher faults %d" % r["faults"])
case("V0/retry/immutable-A (k=2, audit)", custom_retry)
case("V0/retry/immutable-B (k=2, audit)", lambda: custom_retry("B"))
for slot in ("A", "B"):
    r = case("V0/%s/retry->same (audit)" % slot, lambda: v0_retry(slot, 1, "finish"))
    if "error" not in r: chk_retry(r, 1, "finish")
r = case("V0/A/retry x3 -> finish (audit)", lambda: v0_retry("A", 3, "finish"))
if "error" not in r: chk_retry(r, 3, "finish")
r = case("V0/B/retry x2 -> abandon (audit)", lambda: v0_retry("B", 2, "abandon"))
if "error" not in r: chk_retry(r, 2, "abandon")
r = case("V0/A/retry after late spawn (audit)", lambda: v0_retry("A", 2, "finish", late=True))
if "error" not in r: chk_retry(r, 2, "finish")
for slot in ("A", "B"):
    r = case(f"V0/{slot}/retry in the finish frame (audit)", lambda: v0_retry_after_finish(slot))
    if "error" not in r:
        check(not r["safe_stop_at_ctor"] and r["diverted"] and r["multiV0"] == 1 and len(set(r["construct_ids"])) == 1 and len(r["construct_ids"]) == 2,
              r["tag"] + ": Retry after finish tick did not reload the same Custom Remix " + str({k: r[k] for k in ("safe_stop_at_ctor", "diverted", "construct_ids")}))
for slot, n in (("A", 1), ("B", 1), ("A", 3), ("B", 2)):
    r = case(f"V0/{slot}/finish-frame retry x{n} -> finish (Grok audit)", lambda: v0_retry_finish_frame_then_finish(slot, n))
    if "error" not in r:
        check(len(r["rounds"]) == n and all(x["teardown_ok"] and not x["safe_stop"] and x["diverted"] for x in r["rounds"]),
              r["tag"] + ": retry rounds " + str(r["rounds"]))
        check(r.get("final_teardown_ok") and tuple(r.get("cursor") or ()) == tuple(SLOTS[slot]) and r.get("phase_after_return") in (4, 6),
              r["tag"] + ": final teardown/map return/H9 " + str({k: r.get(k) for k in ("final_teardown_ok", "cursor", "phase_after_return")}))
        check(len(r.get("construct_ids", [])) == n + 1 and len(set(r.get("construct_ids", []))) == 1,
              r["tag"] + ": not the same Custom Remix " + str(r.get("construct_ids")))
        check(r.get("sd_changed") == [] and r.get("blob_changed") == [] and r.get("breaks") == 0 and not r.get("nullcalls"),
              r["tag"] + ": GSV/SD/blob/safe-stop " + str({k: r.get(k) for k in ("sd_changed", "blob_changed", "breaks", "nullcalls")}))
r = case("V0/A/ctor in session without retry bit (audit)", v0_ctor_without_retry_bit)
if "error" not in r:
    check(not r["diverted"] and (r["safe_stop_at_ctor"] or r["refused"]), r["tag"] + ": native REMIX_21 ran in place of the Custom Remix " + str(r))
for slot in ("A", "B"):
    r = case(f"V0/{slot}/stale retry bit with Quit request", lambda: v0_ctor_without_retry_bit(slot, stale=True))
    if "error" not in r:
        check(r["safe_stop_at_ctor"] and not r["diverted"], r["tag"] + ": mismatched scene accepted")
r = case("V0/A->B->A same boot (audit)", v0_aba)
if "error" not in r:
    vol = DIAG
    if vol: check(all(x["launches"] == 1 and x["diverted"] and x["teardown_ok"] and x["phase_after_return"] == 6 and x["cues_ok"] and x["counts"] == {"calls": 2, "callsSkipped": 0} for x in r["runs"]) and len(r["construct_ids"]) == 3, r["tag"] + ": volatile A->B->A " + str(r["runs"]))
    else: check(r["runs"][0]["phase_after_return"] == 4 and r["runs"][1]["launches"] == 0 and r["runs"][2]["launches"] == 0, r["tag"] + ": persistent profile must keep the Pending session " + str(r["runs"]))
    check(r["runs"][0].get("cues_ok") and r["runs"][0].get("counts") == {"calls": 2, "callsSkipped": 0}, r["tag"] + ": first run did not play the packaged chart " + str(r["runs"][0]))
    check(r["sd_changed"] == [] and r["faults"] == 0 and r["breaks"] == 0, r["tag"] + ": SD/faults/breaks " + str({k: r[k] for k in ("sd_changed", "faults", "breaks")}))
# foreign-module interactions (GE-152 t172u)
r = case("Foreign/InitGameplay from another module outside session (Orochi R20)", foreign_initgameplay)
if "error" not in r:
    ok = lambda x: len(x["orig"]) == 1 and x["orig"][0][1] == r["foreign_ptr"] and x["orig"][0][2] == 0 and x["faults"] == 0
    check(ok(r["no_session"]) and ok(r["after_session"]), r["tag"] + ": not a pure passthrough " + str({k: r[k] for k in ("no_session", "after_session")}))
    check(r["breaks"] == 0 and r["sd_changed"] == [] and r["blob_changed"] == [] and not r["nullcalls"], r["tag"] + ": side effects")
r = case("Foreign/InitGameplay on another stage during session (informative)", foreign_initgameplay_in_session)
if "error" not in r:
    check(r["breaks"] == 0 and r["teardown_ok"] and r["orig"] == 0 and r["faults"] == 1, r["tag"] + ": expected fail-closed (orig skipped, one fault), clean teardown " + str(r))
r = case("Foreign/passthrough wrappers on 0x139140 0x4D9DC0 0x217960 0x514D70 0x137050", foreign_wrappers)
if "error" not in r:
    check(r["teardowns_ok"] and tuple(r["cursor"]) == tuple(SLOTS["A"]) and r["breaks"] == 0 and r["faults"] == 0, r["tag"] + ": session with wrappers " + str(r))
r = case("Foreign/Orochi Recorder a190d14 hook model (try-lock queue, Scope frames, writer busy in teardown)", foreign_recorder)
if "error" not in r:
    check(r["teardowns_ok"] and r["finished"] and tuple(r["cursor"]) == tuple(SLOTS["A"]) and r["breaks"] == 0 and r["faults"] == 0
          and r["args_changed"] == 0 and all(not x[1] for x in r["open_scopes_after"]), r["tag"] + ": " + str({k: r[k] for k in ("teardowns_ok", "finished", "cursor", "breaks", "faults", "args_changed", "open_scopes_after")}))
for r in R:
    print(r["tag"], "|", "ERROR " + r["error"] if "error" in r else "ok")
    if os.environ.get("B2INT_VERBOSE"): print(json.dumps({k: v for k, v in r.items() if k != "tb"}, default=str)[:3000]); print(r.get("tb", ""))
print("CASES:", len(R), "FAILURES:", len(F)); [print(" -", f) for f in F]
if OUT: json.dump({"results": R, "FAILURES": F, "image_profile": "retail-87e4650a"}, open(OUT, "w"), indent=1, default=str)
sys.exit(1 if F else 0)
