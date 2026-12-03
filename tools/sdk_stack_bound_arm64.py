import sys,struct,collections
import os; sys.path.insert(0,os.path.dirname(os.path.abspath(__file__))); sys.setrecursionlimit(100000)
import stack_bound_arm64 as S
from capstone.arm64 import *
import argparse
ap=argparse.ArgumentParser(description='Heuristic SDK stack bounds (private sdk.img input; outputs offsets, sizes, public names only)')
ap.add_argument('sdk'); ap.add_argument('--json')
A=ap.parse_args()
img=S.MainImage(A.sdk); d=img.d
TEXT_END=0x65e000
# relocations -> pointer table
mod0=struct.unpack_from('<I',d,4)[0]; dyn=mod0+struct.unpack_from('<i',d,mod0+4)[0]; tags={}
while True:
    t,v=struct.unpack_from('<qQ',d,dyn); dyn+=16
    if t==0: break
    tags.setdefault(t,v)
ptr={}
for k in range(tags[8]//24):
    off,info,add=struct.unpack_from('<QQq',d,tags[7]+24*k)
    if info&0xffffffff==1027: ptr[off]=add
# also absolute GLOB_DAT/ABS64 to exports (type 1025/257)
for k in range(tags[8]//24):
    off,info,add=struct.unpack_from('<QQq',d,tags[7]+24*k)
    if info&0xffffffff in (257,1025):
        symi=info>>32; nm,inf,oth,shn,val,sz=struct.unpack_from('<IBBHQQ',d,tags[6]+24*symi)
        if shn and val: ptr[off]=val+add
istext=lambda v: 0<v<TEXT_END
slots=collections.defaultdict(set)
offs=sorted(o for o,v in ptr.items())
runs=0
i=0
while i<len(offs):
    o=offs[i]
    if istext(ptr[o]) and not (o-8 in ptr and istext(ptr[o-8])):
        runs+=1; j=0
        while o+8*j in ptr and istext(ptr[o+8*j]):
            slots[8*j].add(ptr[o+8*j]); j+=1
    i+=1
MD=S.MD
def ins_at(a): return next(MD.disasm(d[a:a+4],a),None)
def vtarget(a, reg):
    """backward straight-line scan from blr at a: reg <- ldr [base,#off]; base <- ldr [x,#k]  => slot off"""
    off=None; base=None
    for b in range(a-4, a-4*12, -4):
        i=ins_at(b)
        if i is None: return None
        _,w=i.regs_access()
        if off is None:
            if reg in w:
                if i.mnemonic=='ldr' and len(i.operands)==2 and i.operands[1].type==ARM64_OP_MEM and i.operands[1].mem.index==0:
                    off=i.operands[1].mem.disp; base=i.operands[1].mem.base
                    if base==reg and False: pass
                    continue
                return None
        else:
            if base in w:
                if i.mnemonic=='ldr' and len(i.operands)==2 and i.operands[1].type==ARM64_OP_MEM: return off
                return None
            if i.mnemonic in ('ret','b','br') : return None
    return None
FUNC={}
def func(entry, limit=0x6000):
    if entry in FUNC: return FUNC[entry]
    seen,work,fr,calls,unres,dyn,leaves=set(),[entry],0,set(),0,False,set()
    while work:
        a=work.pop()
        while a not in seen and len(seen)<limit:
            seen.add(a); i=ins_at(a)
            if i is None: break
            dd=S.sp_decrement(i)
            if dd is None: dyn=True
            else: fr+=dd
            m,ops=i.mnemonic,i.operands
            def tgt(t):
                n=img.plt(t)
                if n is None: return ('f',t)
                if n in img.exports: return ('f',img.exports[n])
                return ('leaf',n)
            if m=='bl':
                k,v=tgt(ops[0].imm); (calls.add(v) if k=='f' else leaves.add(v))
            elif m=='blr':
                off=vtarget(a, ops[0].reg)
                if off is not None and off in slots: calls|=slots[off]
                else: unres+=1
            elif m in ('ret',): break
            elif m=='br':
                n=None
                if i.op_str=='x17': pass
                break
            elif m=='b' and ops[0].type==ARM64_OP_IMM:
                n=img.plt(ops[0].imm)
                if n:
                    if n in img.exports: calls.add(img.exports[n])
                    else: leaves.add(n)
                    break
                a=ops[0].imm; continue
            elif m.startswith('b.') or m in ('cbz','cbnz','tbz','tbnz'): work.append(ops[-1].imm)
            a+=4
    FUNC[entry]=(fr,calls,unres,dyn,leaves); return FUNC[entry]
roots={n:img.exports[n] for n in ['_ZN2nn2fs10CreateFileEPKcl','_ZN2nn2fs10DeleteFileEPKc','_ZN2nn2fs10RenameFileEPKcS2_','_ZN2nn2fs11GetFileSizeEPlNS0_10FileHandleE','_ZN2nn2fs11MountSdCardEPKc','_ZN2nn2fs12GetEntryTypeEPNS0_18DirectoryEntryTypeEPKc','_ZN2nn2fs15CreateDirectoryEPKc','_ZN2nn2fs8OpenFileEPNS0_10FileHandleEPKci','_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm','_ZN2nn2fs9CloseFileENS0_10FileHandleE','_ZN2nn2fs9FlushFileENS0_10FileHandleE','_ZN2nn2fs9WriteFileENS0_10FileHandleElPKvmRKNS0_11WriteOptionE','_ZN2nn2os13GetSystemTickEv','_ZN2nn2os16GetCurrentThreadEv','_ZN2nn2os11GetTlsValueENS0_7TlsSlotE','_ZN2nn2os20InitializeLightEventEPNS0_14LightEventTypeEbNS0_14EventClearModeE','memcpy','memset']}
CUT=('Abort','OnAssertionFailure','AssertionFailure','4diag6detail','6detail9LogImpl','_ZN2nn4diag','UnexpectedDefaultImpl','AccessLog','LogErrorMessage','LogResultErrorMessage','DumpUnclosedAccessorList')
def cut(f): n=names.get(f,''); return any(k in n for k in CUT)
names={v:k for k,v in img.exports.items()}
_func=func
def func(f):
    fr,calls,unres,dyn,leaves=_func(f)
    return fr,{c for c in calls if not cut(c)},unres,dyn,leaves
import re as _re
def ns(name):
    m=_re.match(r'_ZN?K?(?:\d+)?', name)
    parts=_re.findall(r'(\d+)', '')
    # parse first two nested names
    s=name
    if s.startswith('_ZNK'): s=s[4:]
    elif s.startswith('_ZN'): s=s[3:]
    else: return None
    out=[]
    for _ in range(2):
        m=_re.match(r'(\d+)',s)
        if not m: break
        n=int(m.group(1)); s=s[len(m.group(1)):]; out.append(s[:n]); s=s[n:]
    return '::'.join(out) if out else None
# vtable families
fam=collections.defaultdict(lambda: collections.defaultdict(set))  # ns -> slot -> targets
for o in offs:
    if istext(ptr[o]) and not (o-8 in ptr and istext(ptr[o-8])):
        j=0; ents=[]
        while o+8*j in ptr and istext(ptr[o+8*j]): ents.append(ptr[o+8*j]); j+=1
        keys=collections.Counter(ns(names[e]) for e in ents if e in names and ns(names[e]))
        k=keys.most_common(1)[0][0] if keys else None
        for jj,e in enumerate(ents): fam[k][8*jj].add(e)
ALLOW_EXTRA=('nn::sf','nn::os','nn::lmem','nn::mem','nn::util')
def vt_targets(caller, off, strict):
    k=ns(names.get(caller,'')) if caller in names else None
    keys={k} | set(ALLOW_EXTRA) if k else set(ALLOW_EXTRA)
    if not strict: keys.add(None)
    out=set()
    for kk in keys:
        out|=fam.get(kk,{}).get(off,set())
    return out
# function-level graph with owner tracking: func() merges tail branches, so caller = entry
FUNC2={}
def func2(entry, mode):
    key=(entry,mode)
    if key in FUNC2: return FUNC2[key]
    seen,work,fr,calls,unres=set(),[entry],0,set(),0
    while work:
        a=work.pop()
        while a not in seen and len(seen)<0x6000:
            seen.add(a); i=ins_at(a)
            if i is None: break
            dd=S.sp_decrement(i); fr+= dd or 0
            m,ops=i.mnemonic,i.operands
            if m=='bl':
                t=ops[0].imm; n=img.plt(t)
                if n is None: calls.add(t)
                elif n in img.exports: calls.add(img.exports[n])
            elif m=='blr':
                off=vtarget(a, ops[0].reg)
                if mode=='direct' or off is None: unres+=1
                else: calls|=vt_targets(entry, off, mode=='ns')
            elif m in ('ret','br'): break
            elif m=='b' and ops[0].type==ARM64_OP_IMM:
                n=img.plt(ops[0].imm)
                if n:
                    if n in img.exports: calls.add(img.exports[n])
                    break
                a=ops[0].imm; continue
            elif m.startswith('b.') or m in ('cbz','cbnz','tbz','tbnz'): work.append(ops[-1].imm)
            a+=4
    calls={c for c in calls if not cut(c)}
    FUNC2[key]=(fr,calls,unres); return FUNC2[key]

def analyze(mode):
    G=lambda f: func2(f,mode)[1]
    reach=set(); st=list(roots.values())
    while st:
        f=st.pop()
        if f in reach: continue
        reach.add(f); st.extend(G(f))
    idx={};low={};on=set();stk=[];comp_of={};comps=[];c=[0]
    for r in sorted(reach):
        if r in idx: continue
        it=[(r,iter(sorted(G(r))))]; idx[r]=low[r]=c[0];c[0]+=1;stk.append(r);on.add(r)
        while it:
            v,ch=it[-1]
            for w in ch:
                if w not in idx:
                    idx[w]=low[w]=c[0];c[0]+=1;stk.append(w);on.add(w);it.append((w,iter(sorted(G(w)))));break
                elif w in on: low[v]=min(low[v],idx[w])
            else:
                it.pop()
                if it: low[it[-1][0]]=min(low[it[-1][0]],low[v])
                if low[v]==idx[v]:
                    comp=[]
                    while True:
                        w=stk.pop();on.discard(w);comp.append(w);comp_of[w]=len(comps)
                        if w==v:break
                    comps.append(comp)
    # comps are in reverse topological order (callees first)
    best={}; rec={}; unr={}; path={}
    for ci,comp in enumerate(comps):
        cyc = len(comp)>1 or comp[0] in G(comp[0])
        fr=max(func2(f,mode)[0] for f in comp)
        b=0;r=cyc;u=sum(func2(f,mode)[2] for f in comp);p=None
        for f in comp:
            for w in G(f):
                cj=comp_of[w]
                if cj==ci: continue
                if best[cj]>b: b=best[cj]; p=cj
                r=r or rec[cj]; u+=unr[cj]
        best[ci]=fr+b; rec[ci]=r; unr[ci]=u; path[ci]=p
    out={}
    for n,v in roots.items():
        ci=comp_of[v]; ch=[]; x=ci
        while x is not None and len(ch)<40:
            ch.append((names.get(comps[x][0],hex(comps[x][0]))[:60], max(func2(f,mode)[0] for f in comps[x]), len(comps[x]))); x=path[x]
        out[n]=(best[ci],rec[ci],unr[ci],ch)
    nrec=[len(cm) for cm in comps if len(cm)>1 or cm[0] in G(cm[0])]
    return out,len(reach),sorted(nrec)[-6:]
import json
res={}
for mode in ('direct','ns','nsx'):
    out,nr,rc=analyze(mode)
    print('== mode',mode,'reach',nr,'recursive scc sizes',rc)
    for n,(b,r,u,ch) in out.items():
        print('  %-44s %6d B recursive=%s unresolved=%d'%(n[:44],b,r,u))
    res[mode]={n:dict(bound=b,recursive=r,unresolved=u,path=ch) for n,(b,r,u,ch) in out.items()}
# thread-start chain: kernel entry stub (svcCreateThread entry adr in CreateThread wrapper) and ThreadManager invoke
ts={}
for nm in ('_ZN2nn2os6detail26ThreadManagerImplByHorizon12CreateThreadEPNS0_10ThreadTypeEPFvS4_Ei','_ZN2nn2os6detail13ThreadManager12CreateThreadEPNS0_10ThreadTypeEPFvPvES5_S5_mii'):
    ts[nm]=hex(img.exports[nm])
res['thread_start']=dict(exports=ts,
  kernel_entry=dict(offset='0x1528b0',frame=func2(0x1528b0,'direct')[0]),
  thread_invoke=dict(offset='0x14b8f0',frame=func2(0x14b8f0,'direct')[0]),
  stack_top_reserved=0x20)
res['cut_patterns']=list(CUT); res['family_extra']=list(ALLOW_EXTRA)
res['note']='Heuristic: recursion SCCs counted once (max frame), blr unresolved counted as leaf; modes: direct=vcalls as leaves, ns=same-namespace vtable families + extras, nsx=ns + unnamed families'
if A.json: json.dump(res,open(A.json,'w'),indent=1)
print(json.dumps(res['thread_start']))
