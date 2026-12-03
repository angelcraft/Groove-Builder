"""Private reproducible SPR draw packets, using the original ARM64 backend.

Not a live scene/GPU capture. Parent/camera/color/state/texture-orientation
controls must be supplied explicitly. Unknown final topology/depth/blend stays
unknown; no screen positions are invented. Never emits original asset bytes.
Requires PR10 e027068 harness, unicorn and the owner's verified main.img.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import sys


def finite(values, count, label):
    if not isinstance(values,list) or len(values)!=count or not all(type(n) in (float,int) and math.isfinite(n) for n in values):
        raise ValueError('Expected finite '+label)
    return values


def capture(image, sprite_bytes, context, animation, link_index, times, harness_root, game, atlas_sha):
    sys.path.insert(0,str(harness_root/'tests/emulation'))
    from spr_harness import Harness,G,STK,EXPECTED_SHA256,EXPECTED_SIZE,SINGLETON_OFF
    from spr_parse import SprFile,sample_clip
    from unicorn import UC_HOOK_CODE
    from unicorn import arm64_const as k
    if len(image)!=EXPECTED_SIZE or hashlib.sha256(image).hexdigest()!=EXPECTED_SHA256:
        raise ValueError('Retail main.img hash mismatch; image is never regenerated')
    if context.get('kind') not in ('synthetic-controls','recorded-controls') or not context.get('source'):
        raise ValueError('Explicit control provenance required')
    mats={name:finite(context[name],12,name) for name in ['root','local','tail']}
    for name in ['slot0','slot1','slot2']:
        mats[name]=None if context[name] is None else finite(context[name],12,name)
    camera=finite(context['projection'],16,'projection')
    color=finite(context['modulate'],4,'modulate'); add=finite(context['add'],4,'add')
    width,height=context['atlasSize']; orientation=context['textureFlag198']
    if not (type(width) is int and type(height) is int and 0<width<=4096 and 0<height<=4096 and type(orientation) is int and orientation in (0,1)):
        raise ValueError('Explicit atlas dimensions and texture orientation flag required')
    states=context['stateWords']
    if len(states)!=3 or any(type(n) is not int or not -(2**31)<=n<2**31 for n in states):raise ValueError('Invalid state words')
    parsed=SprFile(sprite_bytes);clip=parsed.clip(animation)
    selected=[p for p in clip['parts'] if p['link_index']==link_index]
    if len(selected)!=1:raise ValueError('Select a single original name link; actors are never merged')
    clip={**clip,'parts':selected}
    h=Harness(image);spr=h.load_spr(sprite_bytes);holder=h.holder(spr)
    if h.find_anim(holder,animation)!=parsed.find_anim(animation):raise ValueError('Native name lookup mismatch')
    backend=h.alloc(0x130000);textures=h.alloc(16);texture=h.alloc(0x200);target=h.alloc(0x200)
    wrapper=h.alloc(16);h.wq(wrapper+8,backend);h.wq(G+SINGLETON_OFF,wrapper)
    h.wq(backend,G+0xD57788);h.wq(backend+0x5D80,textures)
    h.wq(textures,texture);h.wq(textures+8,target)
    h.mu.mem_write(backend+0x12610,struct.pack('<i',1))
    h.mu.mem_write(backend+0x12670,b'\x01')
    h.mu.mem_write(texture+0x18,struct.pack('<i',5))
    h.mu.mem_write(texture+0x1C,struct.pack('<2f',1/width,1/height))
    h.mu.mem_write(texture+0x198,bytes([orientation]))
    h.mu.mem_write(backend+0x126A0,struct.pack('<16f',*camera))
    mgr,obj,world=h.alloc(0x3000),h.alloc(0x180),h.alloc(0x40)
    def put(addr,m):h.mu.mem_write(addr,struct.pack('<12fB',*m,0))
    put(mgr+0x2878+0x1C,mats['root']);put(obj+8+0x1C,mats['local']);put(obj+0x88+0x1C,mats['tail'])
    for i,name in enumerate(['slot0','slot1','slot2']):
        p=h.alloc(0x40) if mats[name] is not None else 0
        if p:put(p,mats[name])
        h.wq(obj+0x128+i*8,p)
    for reg,val in [('X20',mgr),('X21',world),('X24',obj),('SP',STK+0xF000)]:h.mu.reg_write(getattr(k,'UC_ARM64_REG_'+reg),val)
    h.mu.emu_start(G+0x4F7068,G+0x4F70F8,count=100000,timeout=2_000_000)
    if h.mu.reg_read(k.UC_ARM64_REG_PC)!=G+0x4F70F8:raise RuntimeError('World block exit not reached')
    world_values=list(struct.unpack('<12f',h.rd(world,48)))
    gpu_calls=[]
    def gpu_state_stub(uc,addr,size,user):
        # Explicit boundary: GPU/state installation is NOT emulated.
        gpu_calls.append([uc.reg_read(getattr(k,'UC_ARM64_REG_X%d'%i)) for i in range(1,8)])
        uc.reg_write(k.UC_ARM64_REG_PC,uc.reg_read(k.UC_ARM64_REG_LR))
    h.mu.hook_add(UC_HOOK_CODE,gpu_state_stub,begin=G+0x5104B0,end=G+0x5104B0)
    c0,c1,side=h.alloc(16),h.alloc(16),h.alloc(24)
    h.mu.mem_write(c0,struct.pack('<4f',*color));h.mu.mem_write(c1,struct.pack('<4f',*add))
    rects=parsed.rects();frames=[]
    for sample in sample_clip(clip,times):
        state=sample['parts'][0];key=state.get('key');packets=[]
        # Original 0x5001C0 reverse submit order, selected by host sampler.
        # Child-node dispatch is not fabricated; this is one explicit link.
        for part in reversed((key or {}).get('sprites',[])):
            rect=rects[part['rect_index']];x,y,w,ht=[rect[n] for n in ['x','y','w','h']]
            if x+w<0:continue
            if min(x,y)<0 or min(w,ht)<=0 or x+w>width or y+ht>height:raise ValueError('Atlas rectangle outside supplied texture')
            local,_=h.part_matrix(part['f1'],part['f2'],part['rotation_rad'],part['x'],part['y'])
            matrix=h.mul_matrix(local,world_values);p=h.alloc(0x40);put(p,matrix)
            h.mu.mem_write(backend+0x12674,struct.pack('<2i',0,0))
            h.call(0x4F5320,x0=holder,x1=part['rect_index'],x2=p,x3=c0,x4=c1,
                   x5=states[0],x6=states[1],x7=states[2],stack=(side,))
            count=struct.unpack('<i',h.rd(backend+0x12678,4))[0]
            if count!=1:raise RuntimeError('Native backend did not submit exactly one packet')
            read=lambda off,n:list(struct.unpack('<%df'%n,h.rd(backend+off,n*4)))
            packets.append({'spriteIndex':part['index'],'rectIndex':part['rect_index'],'rect':[x,y,w,ht],
                'localMatrix':local,'worldMatrix':matrix,'drawMatrix':read(0x6890,16),'uvMatrix':read(0xB390,16),
                'modulate':read(0xFE90,4),'add':read(0x11150,4),'screenVertices':None,
                'unresolved':['unit vertex/UV binding','GPU blend/depth','viewport/final pixel projection']})
        frames.append({'time':sample['t'],'channel':state['channel_index'],'linkIndex':link_index,'packets':packets})
    return {'format':'groove-native-spr-trace/1','game':game,'build':'03FF4A3B',
        'provenance':{'scope':'bounded-original-backend','controlsKind':context['kind'],'controlsSource':context['source'],
            'gpuState':'stubbed','sampler':'host hold-step; native-reader checked','submitOrder':'0x5001C0 static reverse walk; children unresolved',
            'mainSha256':EXPECTED_SHA256,'sprSha256':hashlib.sha256(sprite_bytes).hexdigest(),'atlasSha256':atlas_sha},
        'animation':animation,'atlasSize':[width,height],'context':context,'frames':frames,
        'gpuStateCalls':len(gpu_calls)}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ['image','spr','atlas','context','harness-root','out']:p.add_argument('--'+name,required=True,type=Path)
    p.add_argument('--animation',default='Jump');p.add_argument('--link',required=True,type=int)
    p.add_argument('--times',default='0,6,12,16,20,38');p.add_argument('--game',default='RING')
    a=p.parse_args();repo=Path(__file__).resolve().parents[2]
    if a.out.resolve().is_relative_to(repo):raise ValueError('Private traces must remain outside the repository')
    context=json.loads(a.context.read_text(encoding='utf-8'));atlas=a.atlas.read_bytes()
    if atlas[:8]!=b'\x89PNG\r\n\x1a\n' or list(struct.unpack('>2I',atlas[16:24]))!=context['atlasSize']:
        raise ValueError('Decoded PNG dimensions must match explicit context')
    times=[float(t) for t in a.times.split(',')]
    if not 1<=len(times)<=256 or any(not math.isfinite(t) or t<0 or t>1e7 for t in times):raise ValueError('Invalid capture times')
    doc=capture(a.image.read_bytes(),a.spr.read_bytes(),context,a.animation,a.link,times,a.harness_root,a.game,hashlib.sha256(atlas).hexdigest())
    a.out.write_text(json.dumps(doc,indent=2,allow_nan=False)+'\n',encoding='utf-8')
    print('Captured %d frames, %d original backend packets; final raster remains unresolved'%(len(doc['frames']),sum(len(f['packets']) for f in doc['frames'])))


if __name__=='__main__':main()
