#!/usr/bin/env python3
"""Static worst-case stack bound for the hook entries of the FINAL engine ELF (private inputs, sanitized output).

Own module: every function's frame is the SUM of all its SP decrements (sub sp / pre-indexed stores), an upper
bound even with shrink-wrapped prologues; bl edges and out-of-function b (tail calls) are followed; recursion and
dynamic SP adjustments are reported. An indirect call (blr) may reach ANY address-taken own function or an external
function (game original, SDK slot); both are accounted: own targets are folded into the bound, external ones are
reported as "SP depth at the external call" so that total = that depth + external callee depth.

With --main (the PRIVATE retail main image, never committed) the game helpers the engine calls are walked the same
way by recursive descent: PLT stubs resolve to their SDK import names (leaves: the SDK module is not in main) and
indirect calls are counted as unresolved. Output contains only offsets, sizes and public SDK symbol names.
"""
import argparse, json, struct, sys
from pathlib import Path
import capstone
from capstone.arm64 import ARM64_OP_IMM, ARM64_OP_MEM, ARM64_OP_REG, ARM64_REG_SP
from elftools.elf.elffile import ELFFile

MD = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM); MD.detail = True
from capstone import arm64_const as _A
CALLEE_SAVED = {getattr(_A, 'ARM64_REG_X%d' % k) for k in range(19, 29)} | {_A.ARM64_REG_X29, _A.ARM64_REG_W19 if hasattr(_A, 'ARM64_REG_W19') else -1}


def sp_decrement(i):
    """Bytes this instruction subtracts from SP (0 if none); None for a dynamic SP adjustment."""
    ops = i.operands
    if i.mnemonic == 'sub' and len(ops) >= 2 and ops[0].type == ARM64_OP_REG and ops[0].reg == ARM64_REG_SP:
        if len(ops) == 3 and ops[2].type == ARM64_OP_IMM:
            sh = 12 if 'lsl #12' in i.op_str else 0
            return ops[2].imm << sh if ops[2].imm >= 0 else 0
        return None
    if i.mnemonic == 'mov' and len(ops) == 2 and ops[0].type == ARM64_OP_REG and ops[0].reg == ARM64_REG_SP:
        return 0 if 'x29' in i.op_str else None      # restore from frame pointer is an epilogue
    if i.op_str.endswith(']!') and i.mnemonic.startswith(('stp', 'str')):
        m = ops[-1]
        if m.type == ARM64_OP_MEM and m.mem.base == ARM64_REG_SP and m.mem.disp < 0:
            return -m.mem.disp
    return 0


class Graph:
    def __init__(self):
        self.frame, self.calls, self.indirect, self.external, self.dynamic, self.name = {}, {}, {}, {}, set(), {}

    def depth(self, f, resolve_indirect, ext_of, stack=()):
        """(own bound, max SP depth at any external call, cycle) for function f."""
        key = (f,)
        if f in stack: return 0, 0, [self.name.get(x, hex(x)) for x in stack[stack.index(f):]]
        if key in self._memo: return self._memo[key]
        fr = self.frame[f]; best, ext, cyc = 0, 0, None
        callees = list(self.calls[f]) + (list(resolve_indirect) if self.indirect[f] else [])
        for c in callees:
            b, e, cy = self.depth(c, resolve_indirect, ext_of, stack + (f,))
            best, ext, cyc = max(best, b), max(ext, e), cyc or cy
        if self.indirect[f] or self.external[f]: ext = max(ext, 0)  # call happens at depth fr
        own = fr + best
        ext_here = fr if (self.indirect[f] or self.external[f]) else 0
        ext = max(fr + ext if ext else 0, ext_here)
        self._memo[key] = (own, ext, cyc)
        return own, ext, cyc


def own_graph(elf_path):
    f = ELFFile(open(elf_path, 'rb'))
    text = f.get_section_by_name('.text'); tb = text['sh_addr']; td = text.data()
    funcs = {}
    for s in f.get_section_by_name('.symtab').iter_symbols():
        if s['st_info']['type'] == 'STT_FUNC' and s['st_size'] > 0 and tb <= s['st_value'] < tb + len(td):
            funcs.setdefault(s['st_value'], (s.name, s['st_size']))
    # Functions without a sized FUNC symbol (assembly entries, outlined code): synthesize them from direct branch
    # targets, bounded by the next known start, until no new target appears.
    import bisect
    while True:
        starts = sorted(funcs); new = set()
        for a0, (n0, sz0) in funcs.items():
            for i in MD.disasm(td[a0 - tb:a0 - tb + sz0], a0):
                if i.mnemonic in ('bl', 'b') and i.operands[0].type == ARM64_OP_IMM:
                    t = i.operands[0].imm
                    if (i.mnemonic == 'bl' or not (a0 <= t < a0 + sz0)) and t not in funcs and tb <= t < tb + len(td):
                        new.add(t)
        if not new: break
        for t in new:
            k = bisect.bisect_right(starts, t) - 1
            if k >= 0 and t < starts[k] + funcs[starts[k]][1]:   # inside a sized function: split it there
                s0 = starts[k]; n0, sz0 = funcs[s0]; funcs[s0] = (n0, t - s0); funcs[t] = (n0 + '+' + hex(t - s0), s0 + sz0 - t)
            else:
                nxt = starts[k + 1] if k + 1 < len(starts) else tb + len(td)
                funcs[t] = ('sub_' + hex(t), nxt - t)
            starts = sorted(funcs)
    starts = sorted(funcs)
    g = Graph(); taken = set()
    for sec in f.iter_sections():
        if sec['sh_type'] == 'SHT_RELA':
            for r in sec.iter_relocations():
                if r['r_addend'] in funcs: taken.add(r['r_addend'])
    def owner(a):
        import bisect
        k = bisect.bisect_right(starts, a) - 1
        return starts[k] if k >= 0 and a < starts[k] + funcs[starts[k]][1] else None
    lookup = next((a for a, (n, _) in funcs.items() if n == '_ZN2hk2ro12lookupSymbolEPKc'), None)
    stores = {}   # absolute data address -> own functions whose address is stored there (code stores + relocations)
    for sec in f.iter_sections():
        if sec['sh_type'] == 'SHT_RELA':
            for r in sec.iter_relocations():
                if r['r_addend'] in funcs: stores.setdefault(r['r_offset'], set()).add(r['r_addend'])

    def constants(a, sz):
        """Registers whose every write in the function is the same adrp/adr page: constant for the whole body."""
        w = {}
        for i in MD.disasm(td[a - tb:a - tb + sz], a):
            _, written = i.regs_access()
            ops = i.operands
            if i.mnemonic in ('ldp', 'ldr') and ops and ops[-1].type == ARM64_OP_MEM and ops[-1].mem.base == ARM64_REG_SP:
                written = [r for r in written if r == ARM64_REG_SP]   # callee-saved restore in an epilogue
            for r in written:
                v = ('abs', ops[1].imm) if i.mnemonic in ('adrp', 'adr') and r == ops[0].reg else None
                w.setdefault(r, set()).add(v)
        return {r: next(iter(v)) for r, v in w.items() if len(v) == 1 and None not in v}

    def scan(a, sz, on_insn):
        """Linear scan keeping, per register, its last known origin: ('abs', v) | ('load', addr) | ('ret', callee).
        Function-wide constant page registers are known everywhere (they survive block boundaries)."""
        const = constants(a, sz)
        regs = dict(const)
        for i in MD.disasm(td[a - tb:a - tb + sz], a):
            for r, v in const.items(): regs.setdefault(r, v)
            m, ops = i.mnemonic, i.operands
            on_insn(i, regs)
            _, written = i.regs_access()
            val = None
            if m == 'adrp': val = ('abs', ops[1].imm)
            elif m == 'adr': val = ('abs', ops[1].imm)
            elif m == 'add' and len(ops) == 3 and ops[2].type == ARM64_OP_IMM and regs.get(ops[1].reg, (None,))[0] == 'abs':
                val = ('abs', regs[ops[1].reg][1] + ops[2].imm)
            elif m in ('add', 'sub') and len(ops) == 3 and regs.get(ops[1].reg, (None,))[0] in ('load', 'derived'):
                val = ('derived', regs[ops[1].reg][1])
            elif m in ('add', 'sub') and len(ops) == 3 and ops[2].type == ARM64_OP_REG and regs.get(ops[2].reg, (None,))[0] in ('load', 'derived'):
                val = ('derived', regs[ops[2].reg][1])
            elif m == 'mov' and len(ops) == 2 and ops[1].type == ARM64_OP_REG and ops[1].reg in regs:
                val = regs[ops[1].reg]
            elif m == 'ldr' and len(ops) == 2 and ops[1].type == ARM64_OP_MEM and regs.get(ops[1].mem.base, (None,))[0] == 'abs' \
                    and not i.op_str.endswith('!') and ops[1].mem.index == 0:
                val = ('load', regs[ops[1].mem.base][1] + ops[1].mem.disp)
            for r in written: regs.pop(r, None)
            if m in ('bl', 'blr'):
                regs = {k: v for k, v in regs.items() if k in CALLEE_SAVED}   # AAPCS64: x19-x28/x29 survive calls
                regs[capstone.arm64.ARM64_REG_X0] = ('ret', ops[0].imm if m == 'bl' else None)
            if val is not None and written: regs[written[0]] = val
            if m in ('ret', 'b') or m.startswith('b.') or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
                pass

    def collect(i, regs):
        m, ops = i.mnemonic, i.operands
        if m in ('str', 'stp') and ops[-1].type == ARM64_OP_MEM and regs.get(ops[-1].mem.base, (None,))[0] == 'abs':
            base = regs[ops[-1].mem.base][1] + ops[-1].mem.disp
            for k, o in enumerate(ops[:-1]):
                v = regs.get(o.reg)
                if v and v[0] == 'abs' and v[1] in funcs: stores.setdefault(base + 8*k, set()).add(v[1])
        if m == 'adr' and ops[1].imm in funcs: taken.add(ops[1].imm)
        if m == 'add' and len(ops) == 3 and ops[2].type == ARM64_OP_IMM and regs.get(ops[1].reg, (None,))[0] == 'abs':
            v = regs[ops[1].reg][1] + ops[2].imm
            if v in funcs: taken.add(v)
    for a, (n, sz) in funcs.items(): scan(a, sz, collect)

    g.sites = {}
    for a, (n, sz) in funcs.items():
        g.name[a] = n; st = {'fr': 0, 'calls': set(), 'ind': []}
        def visit(i, regs, a=a, sz=sz, st=st):
            d = sp_decrement(i)
            if d is None: g.dynamic.add(a)
            else: st['fr'] += d
            m, ops = i.mnemonic, i.operands
            if m == 'bl':
                t = ops[0].imm; assert owner(t) == t, ('bl into the middle of a function', hex(i.address), hex(t))
                st['calls'].add(t)
            elif m == 'b' and ops[0].type == ARM64_OP_IMM and not (a <= ops[0].imm < a + sz):
                t = ops[0].imm; assert owner(t) == t, ('tail branch not to a function start', hex(i.address))
                st['calls'].add(t)
            elif m == 'blr':
                v = regs.get(ops[0].reg)
                if v and v[0] == 'abs' and v[1] in funcs: kind = ('own', (v[1],))
                elif v and v[0] == 'load' and v[1] in stores: kind = ('own+external', tuple(sorted(stores[v[1]])))
                elif v and v[0] in ('load', 'derived'): kind = ('external', ())  # global slot never set to own code
                elif v and v[0] == 'ret' and v[1] == lookup: kind = ('external', ())  # SDK symbol from lookupSymbol
                else: kind = ('unresolved', ())
                st['ind'].append((i.address, m) + kind)
        scan(a, sz, visit)
        g.frame[a], g.calls[a], g.indirect[a], g.external[a] = st['fr'], st['calls'], len(st['ind']), 0
        g.sites[a] = st['ind']
    return g, funcs, taken


STDIO = ('sn_write', '__stdio_write', '__stdio_seek', '__stdio_close')
MUSL = ('vfprintf', 'printf_core', 'pop_arg', '__fwritex', 'fflush', 'snprintf', 'vsnprintf', 'fputs', 'fwrite')
EH = ('__gxx_personality_v0', '_ZL28demangling_terminate_handlerv')


def role_targets(g, caller, taken, roots):
    """Targets of an indirect call whose pointer origin was not resolved, by the caller's role."""
    n = g.name[caller]
    pick = lambda names: {t for t in taken if g.name[t] in names}
    has = lambda *keys: {t for t in taken if any(k in g.name[t] for k in keys)}
    if n in MUSL: return pick(STDIO), False
    # Typed interfaces (engine/src/v0_*.hpp): FileIO<V0NnFiles> holds SDK pointers from lookupSymbol only;
    # gsv::IO is implemented by FileIO; Loader::Source by v0Read/v0Probe; Backend callbacks are set in bindV0().
    if 'FileIOIN12_GLOBAL__N_19V0NnFiles' in n: return set(), True
    # main.cpp game calls through fn<>(gBase + offset) whose base register crosses blocks: cue functions
    # (mCueThread, main.cpp ~1380), switch kinds (mSwitchThread ~1403) and resolveSlots inlined in v0FactoryAdopt.
    if any(k in n for k in ('10mCueThreadILi', '13mSwitchThreadE', '14v0FactoryAdoptE', '12resolveSlotsEPv')): return set(), True
    if '6groove2v03gsv' in n or '9Execution3arm' in n or '9Execution7persist' in n or n == 'groove_v0_configure_loaded': return has('FileIOIN12_GLOBAL__N_19V0NnFiles'), False
    if '6groove2v06Loader' in n: return has('6v0ReadE', '7v0ProbeE'), False
    if n.startswith('groove_v0_') or '6groove2v09Execution' in n:
        keys = ['9v0MemReadE', '10v0MemWriteE', '13v0WriteCursorE', '16v0NewTransactionE',
                'bindV0EvEN3$_0', '18v0FactoryConstructE', '14v0FactoryAdoptE']
        if n == 'groove_v0_dispatch': keys.append('19v0MapInitEv')   # mapInitHook is only called there (v0_native.cpp:69)
        return has(*keys), True  # + game originals
    if n.startswith(('__unw', '_ZN10__cxxabiv1', '_ZSt11__terminate', '_Unwind')): return pick(EH), False
    if n == '__module_entry__': return {t for t in taken if g.name[t].startswith(('__cxx_global_var_init', '_GLOBAL__sub_I', 'hkMain'))}, False
    # Engine code: any address-taken own function that is not game-entered (roots), libc, EH or static init.
    return {t for t in taken if t not in roots and g.name[t] not in STDIO + EH
            and not g.name[t].startswith(('__cxx_global_var_init', '_GLOBAL__sub_I', '_ZN2hk4util7Storage'))}, True


# Known self-recursion bounds: musl frexp/frexpl recurse once for subnormals; the GTF expander nests one emitRange per
# loop or call level, capped by kMaxLoop + kMaxCall (engine/src/gtf.cpp:19-20, checked at :701 and :719).
BOUNDED_SELF_RECURSION = {'frexpl': 1, 'frexp': 1, '_ZN6groove7gtfpriv9emitRangeERNS_13MultiTimelineEiib': 8 + 8}


def bound(g, roots, taken):
    """Per root: own bound, max SP depth at an external call, worst path and any cycle.
    Every indirect site is resolved (own / external) or folded with its role's target set plus external."""
    memo = {}
    def callees_of(f):
        cs = set(g.calls[f]); ext = False
        for addr, mnem, kind, tg in g.sites[f]:
            if kind in ('own', 'own+external'): cs |= set(tg); ext |= kind != 'own'
            elif kind == 'external': ext = True
            else:
                t, e = role_targets(g, f, taken, roots); cs |= t; ext |= e
        return cs, ext
    def depth(f, stack):
        """-> (own bound, SP depth at deepest external call, worst own path, worst external path, cycle)"""
        if f in stack:
            lim = BOUNDED_SELF_RECURSION.get(g.name[f])
            if lim is None or stack[-1] != f:
                return 0, 0, [], [], [g.name[x] for x in stack[stack.index(f):]] + [g.name[f]]
            if stack.count(f) > lim: return 0, 0, [], [], None   # known bound reached (counted lim extra frames)
        if f in memo: return memo[f]
        fr = g.frame[f]; best, ext, path, epath, cyc = 0, 0, [], [], None
        cs, has_ext = callees_of(f)
        for c in cs:
            b, e, p, ep, cy = depth(c, stack + (f,))
            if b > best: best, path = b, p
            if e > ext: ext, epath = e, ep
            cyc = cyc or cy
        me = [(g.name[f], fr)]
        if ext: e_out, ep_out = fr + ext, me + epath
        elif has_ext: e_out, ep_out = fr, me + [('<external call>', 0)]
        else: e_out, ep_out = 0, []
        out = (fr + best, e_out, me + path, ep_out, cyc)
        if cyc is None and f not in stack: memo[f] = out
        return out
    res = {}
    for r in sorted(roots):
        own, ext, path, epath, cyc = depth(r, ())
        res[r] = {'name': g.name[r], 'own_bound': own, 'sp_at_external_call': ext, 'path': path, 'ext_path': epath, 'cycle': cyc}
    return res, []


# ------------------------------------------------------------------ private main image (recursive descent)
class MainImage:
    def __init__(self, path):
        self.d = open(path, 'rb').read(); d = self.d
        mod0 = struct.unpack_from('<I', d, 4)[0]; assert d[mod0:mod0+4] == b'MOD0'
        dyn = mod0 + struct.unpack_from('<i', d, mod0 + 4)[0]; tags = {}
        while True:
            t, v = struct.unpack_from('<qQ', d, dyn); dyn += 16
            if t == 0: break
            tags.setdefault(t, v)
        sym, strt, jrel, jsz = tags[6], tags[5], tags[23], tags[2]
        self.got = {}
        for k in range(jsz // 24):
            off, info, _ = struct.unpack_from('<QQq', d, jrel + 24*k)
            nm = struct.unpack_from('<I', d, sym + 24*(info >> 32))[0]
            self.got[off] = d[strt+nm:d.index(b'\0', strt+nm)].decode()
        self.exports = {}
        for k in range((strt - sym) // 24 if strt > sym else 0):
            nm, info, oth, shn, val, sz = struct.unpack_from('<IBBHQQ', d, sym + 24*k)
            if shn and val and (info & 0xf) == 2:
                self.exports[d[strt+nm:d.index(b'\0', strt+nm)].decode()] = val
        self.memo = {}

    def plt(self, a):
        ins = list(MD.disasm(self.d[a:a+16], a))
        if len(ins) == 4 and [i.mnemonic for i in ins] == ['adrp', 'ldr', 'add', 'br'] and ins[3].op_str == 'x17':
            return self.got.get(ins[0].operands[1].imm + ins[1].operands[1].mem.disp, 'plt?')
        return None

    def func(self, entry, limit=0x4000):
        """Recursive descent of one function: frame (sum of SP decrements), bl callees, SDK leaves, indirect count."""
        seen, work, fr, calls, sdk, ind, dyn = set(), [entry], 0, set(), set(), 0, False
        while work:
            a = work.pop()
            while a not in seen and len(seen) < limit:
                seen.add(a)
                i = next(MD.disasm(self.d[a:a+4], a), None)
                if i is None: break
                dd = sp_decrement(i)
                if dd is None: dyn = True
                else: fr += dd
                m, ops = i.mnemonic, i.operands
                if m == 'bl':
                    n = self.plt(ops[0].imm)
                    (sdk.add(n) if n else calls.add(ops[0].imm))
                elif m == 'blr': ind += 1
                elif m in ('ret', 'br'):
                    if m == 'br': ind += 1
                    break
                elif m == 'b' and ops[0].type == ARM64_OP_IMM:
                    n = self.plt(ops[0].imm)
                    if n: sdk.add(n); break
                    a = ops[0].imm; continue
                elif m.startswith('b.') or m in ('cbz', 'cbnz', 'tbz', 'tbnz'):
                    work.append(ops[-1].imm)
                a += 4
        return fr, calls, sdk, ind, dyn

    def walk(self, entry, stack=()):
        n = self.plt(entry)
        if n: return {'bytes': 0, 'sdk': {n}, 'indirect': 0, 'recursive': False, 'dynamic': False}
        if entry in stack: return {'bytes': 0, 'sdk': set(), 'indirect': 0, 'recursive': True, 'dynamic': False}
        if entry in self.memo: return self.memo[entry]
        fr, calls, sdk, ind, dyn = self.func(entry)
        best, s, k, rec = 0, set(sdk), ind, False
        for c in calls:
            r = self.walk(c, stack + (entry,))
            best = max(best, r['bytes']); s |= r['sdk']; k += r['indirect']; rec |= r['recursive']; dyn |= r['dynamic']
        out = {'bytes': fr + best, 'sdk': s, 'indirect': k, 'recursive': rec, 'dynamic': dyn}
        self.memo[entry] = out
        return out


GAME_HELPERS = {  # offsets the engine calls through pointers (sigs.hpp / harness); names are our own labels
    'gameNew': 0x4E02F0, 'gameFree': 0x4E04E0, 'memset(plt)': 0xA65C50, 'memcpy(plt)': 0xA65C70,
    'getScene': 0x4D9DC0, 'getScenePtr': 0x4D9EA0, 'cue RING.hoop': 0x217960, 'cue KAERU.frog3': 0x1B8DB0,
}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('build', type=Path); p.add_argument('--main', type=Path); p.add_argument('--sdk', type=Path); p.add_argument('--json', type=Path)
    a = p.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from check_ab_profile_arm64 import RealBoot
    from check_v0_arm64 import BASE
    elf = a.build/'build/GrooveHT3.nss'
    boot = RealBoot(elf); boot.call('hkMain')
    g, funcs, taken = own_graph(elf)
    roots = {t - BASE for o, t, _ in boot.installs if (t - BASE) in funcs}
    roots |= {t for t in taken if any(k in g.name[t] for k in ('mCueThread', 'mDirectorThread', 'mSwitchThread', 'mLatencyThread'))}
    roots |= {t for t in funcs if g.name[t].startswith('groove_v0_') and g.name[t].endswith('_entry') or g.name[t] == 'groove_b2_destroy_entry'}
    # Optional hooks skipped by the synthetic boot (their own guard words are not modelled) are still game-entered.
    roots |= {t for t in funcs if g.name[t].startswith('_ZN2hk4hook6detail14TrampolineFunc') and g.name[t].endswith(tuple('0123456789_ESv'))
              and 'invoke' in g.name[t]}
    assert len({o for o, t, _ in boot.installs if (t - BASE) in funcs}) == len(boot.installs) - 1  # all but the BL site
    res, targets = bound(g, roots, taken)
    worst = max(res.values(), key=lambda r: r['own_bound'])
    worst_ext = max(res.values(), key=lambda r: r['sp_at_external_call'])
    import collections
    kinds = collections.Counter(k for v in g.sites.values() for _, _, k, _ in v)
    out = {'kind': 'groove-static-stack-bound-v1', 'hook_roots': len(roots), 'indirect_sites': dict(kinds),
           'dynamic_sp_functions': sorted(g.name[x] for x in g.dynamic),
           'cycles': sorted({' -> '.join(r['cycle']) for r in res.values() if r['cycle']}),
           'worst_own': [worst['name'], worst['own_bound']], 'worst_path': worst['path'], 'worst_external_path': worst_ext['ext_path'], 'worst_sp_at_external_call': [worst_ext['name'], worst_ext['sp_at_external_call']],
           'roots': {v['name']: [v['own_bound'], v['sp_at_external_call']] for v in res.values()}}
    raw = ELFFile(open(elf, 'rb')).get_section_by_name('.rodata').data()
    import re as _re
    out['sdk_symbols_resolved_by_engine'] = sorted({m.decode() for m in _re.findall(rb'_ZN2nn[0-9A-Za-z_]+', raw)})
    if a.main:
        img = MainImage(a.main); gh = {}
        for n, off in GAME_HELPERS.items():
            r = img.walk(off)
            gh[n] = {'offset': hex(off), 'bytes_to_first_unresolved': r['bytes'], 'sdk_leaves': sorted(r['sdk']),
                     'indirect_calls_unresolved': r['indirect'], 'recursive': r['recursive'], 'dynamic_sp': r['dynamic']}
        out['game_helpers'] = gh
    if a.sdk:
        # PRIVATE decompressed sdk module image (same layout as main.img). Walk every SDK symbol the engine resolves
        # and the SDK leaves reached from the game helpers; anything the sdk itself imports stays a leaf.
        sdk = MainImage(a.sdk); want = set(out['sdk_symbols_resolved_by_engine'])
        for v in out.get('game_helpers', {}).values(): want |= set(v['sdk_leaves'])
        frames = {}
        for n in sorted(want):
            if n not in sdk.exports: frames[n] = None; continue
            r = sdk.walk(sdk.exports[n])
            frames[n] = {'bytes_to_first_unresolved': r['bytes'], 'indirect_calls_unresolved': r['indirect'],
                         'recursive': r['recursive'], 'dynamic_sp': r['dynamic'], 'imports': sorted(r['sdk'])}
        out['sdk_frames'] = frames
    txt = json.dumps(out, indent=1, sort_keys=True)
    (a.json.write_text(txt) if a.json else print(txt))
    print(f"roots {len(roots)}; worst own {worst['name'][:60]} {worst['own_bound']} B; worst SP at external call "
          f"{worst_ext['sp_at_external_call']} B; cycles {len(out['cycles'])}; dynamic-SP fns {len(g.dynamic)}", file=sys.stderr)


if __name__ == '__main__':
    main()
