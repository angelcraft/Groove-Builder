"""Offline checks against the final diagnostic and observation artifacts."""
import argparse
import hashlib
from unittest.mock import patch
import re
import struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from read_observe_result import capture
from verify_engine_artifacts import verify


def check(active, observe):
    verify(active)
    with (active/'build/GrooveHT3.nss').open('rb') as stream:
        elf=ELFFile(stream)
        loaded=b''.join(s.data() for s in elf.iter_segments() if s['p_type']=='PT_LOAD')
    paths=re.findall(rb'ht3sd:/[^\x00]*',loaded)
    assert paths and all(p.split(b'/')[:2]==[b'ht3sd:',b'groove-diag'] for p in paths)
    with (observe/'build/GrooveHT3.nss').open('rb') as stream:
        elf=ELFFile(stream)
        rx,ro,rw=[s for s in elf.iter_segments() if s['p_type']=='PT_LOAD']
        start=0x50000000
        code=rx.data()
        module_ro=ro.data()
        ro_off=ro['p_vaddr']
        mod=struct.unpack_from('<I',code,4)[0]
        _,dyn,_,_,_,_,obj=struct.unpack_from('<4s6i',module_ro,mod-ro_off)
        main,sdk,head=0x40000000,0x60000000,0x70000000
        nodes=[main+0x5000,start+mod+obj,sdk+0x5000]
        records={}
        raw=struct.pack('<4s6i',b'MOD0',0x3000-0x1100,0x4000-0x1100,0x6000-0x1100,0,0,0x5000-0x1100)
        meta=dict(mod0_offset=0x1100,mod0_sha256=hashlib.sha256(raw).hexdigest(),
                  dynamic_offset=0x3000,module_object_offset=0x5000)
        profile=dict(main=meta,sdk=meta,sdk_anchor=dict(main_got_offset=0x3400,export_offset=0x200),sdk_auto_list_offset=0x3500)
        for i,(base,dynamic) in enumerate(((main,0x3000),(start,mod+dyn),(sdk,0x3000))):
            node=bytearray(64)
            struct.pack_into('<QQ',node,0,nodes[i+1] if i<2 else head,nodes[i-1] if i else head)
            struct.pack_into('<QQ',node,32,base,base+dynamic)
            records[(nodes[i],64)]=node
            if base!=start:
                records[(base,8)]=struct.pack('<II',0,0x1100)
                records[(base+0x1100,28)]=raw
        records[(head,16)]=struct.pack('<QQ',nodes[0],nodes[-1])
        records[(main+0x3400,8)]=struct.pack('<Q',sdk+0x200)
        records[(sdk+0x3500,8)]=struct.pack('<Q',head)
        records[(start+mod,28)]=module_ro[mod-ro_off:mod-ro_off+28]
        records[(start+ro_off,32)]=module_ro[:32]
        record=start+elf.get_section_by_name('.symtab').get_symbol_by_name('groove_observation')[0]['st_value']
    for fault in ('none','different-main','different-text','torn-record','broken-list','ambiguous','out-of-range','disconnect','incomplete'):
        counters={'main':0,'record':0}
        def query(cmd):
            if cmd=='getTitleID':return '0100d9f01d474000'
            if cmd=='getBuildID':return '03ff4a3bec96bde3'
            if cmd=='getMainNsoBase':
                counters['main']+=1
                return f"{0x40000000+(0x1000 if fault=='different-main' and counters['main']==2 else 0):016x}"
            op,addr,n=cmd.split()
            addr,n=int(addr,16),int(n)
            assert op=='peekAbsolute' and 0<n<=128
            if fault=='disconnect':raise ConnectionError("synthetic disconnect")
            if fault=='incomplete':return 'aa'
            if fault=='out-of-range' and addr==head:return struct.pack('<QQ',1<<39,nodes[-1]).hex()
            if fault=='broken-list' and addr==nodes[1]:return (bytes(16)+records[(addr,n)][16:]).hex()
            if fault=='ambiguous':
                extra=start+0x2000000
                extra_node=extra+mod+obj
                if addr==nodes[1]:return (struct.pack('<Q',extra_node)+records[(addr,n)][8:]).hex()
                if addr==nodes[2]:return (records[(addr,n)][:8]+struct.pack('<Q',extra_node)+records[(addr,n)][16:]).hex()
                if addr==extra_node:
                    node=bytearray(records[(nodes[1],64)])
                    struct.pack_into('<QQ',node,0,nodes[2],nodes[1])
                    struct.pack_into('<QQ',node,32,extra,extra+mod+dyn)
                    return node.hex()
                if extra<=addr<extra_node:addr-=extra-start
            if (addr,n) in records:return records[(addr,n)].hex()
            if addr==record:
                counters['record']+=1
                status=0 if fault=='torn-record' and counters['record']==2 else 4
                return struct.pack('<5I',1,status,93,0,0).hex()
            offset=addr-start-rx['p_vaddr']
            assert 0<=offset<=len(code)-n
            chunk=code[offset:offset+n]
            return (bytes([chunk[0]^1])+chunk[1:] if fault=='different-text' and n==128 else chunk).hex()
        try:
            with patch('rtld_observation.loader_profile',return_value=profile):
                result=capture(query,observe)
        except (ValueError,ConnectionError):
            if fault=='none':raise
        else:
            assert fault=='none' and result['checked']==93
    print(f'{len(paths)} mounted paths isolated; nine observation-reader scenarios passed')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('active',type=Path);p.add_argument('observe',type=Path)
    args=p.parse_args();check(args.active,args.observe)
