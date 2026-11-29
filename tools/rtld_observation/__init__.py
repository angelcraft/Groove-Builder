"""Bounded RTLD traversal adapted from angelcraft/RhythmHeavenGroove-Android
8d420cb3b22c5ba94ea1dbd0c443cf1d4377737f, research/tools/discover_hoop_switch.py.
MIT license reproduced alongside this file. No memory scans or write commands.
"""
import hashlib
import json
import re
import struct
from pathlib import Path

MAX_MODULES=13
TITLE='0100d9f01d474000'
MAIN_BUILD_PREFIX='03ff4a3bec96bde3'

def loader_profile():
    return json.loads(Path(__file__).with_name('profile.json').read_text())

def discover(query,expected_main,marker_offset,marker):
    profile=loader_profile()
    def exact(command,size):
        response=query(command).strip().lower()
        if not re.fullmatch('[0-9a-f]{'+str(2*size)+'}',response):raise ValueError('Incomplete read-only reader response')
        return bytes.fromhex(response)
    def address(value,alignment=8):
        if type(value) is not int or not 0x10000<=value<2**47 or value%alignment:
            raise ValueError('Null/unaligned/out-of-range loader pointer')
        return value
    def peek(ptr,size):
        address(ptr,1)
        if not 1<=size<=128 or ptr+size>=2**47:raise ValueError('Invalid bounded loader read')
        return exact(f'peekAbsolute 0x{ptr:x} {size}',size)
    def scalar(ptr):return struct.unpack('<Q',peek(ptr,8))[0]
    def relative(value):
        if type(value) is not int or not 0<value<64*1024*1024:raise ValueError('Invalid loader profile offset')
        return value
    def process():
        if exact('getTitleID',8).hex()!=TITLE:raise ValueError('Wrong application Title ID')
        if exact('getBuildID',8).hex()!=MAIN_BUILD_PREFIX:raise ValueError('Unsupported game build prefix')
        return address(int.from_bytes(exact('getMainNsoBase',8),'big'),4096)
    main_base=process()
    if main_base!=expected_main:raise ValueError('Main base changed since supplied observation')
    records={}
    def record(ptr,size):
        raw=peek(ptr,size)
        if (ptr,size) in records and records[ptr,size]!=raw:raise ValueError('Loader list changed during discovery')
        records[ptr,size]=raw
        return raw
    def header(base):
        address(base,4096)
        mod=struct.unpack_from('<I',peek(base,8),4)[0]
        if not 0<mod<64*1024*1024 or mod%4:raise ValueError('Invalid module MOD0 offset')
        raw=peek(base+mod,28)
        magic,dynamic,bss,end,_,_,obj=struct.unpack('<4s6i',raw)
        if magic!=b'MOD0' or not 0<mod+dynamic<64*1024*1024 or not 0<=mod+bss<=mod+obj<mod+end<=128*1024*1024:
            raise ValueError('Unsupported runtime MOD0/module object')
        return dict(mod0_offset=mod,mod0_sha256=hashlib.sha256(raw).hexdigest(),
                    dynamic_offset=mod+dynamic,module_object_offset=mod+obj)
    def pinned(base,key):
        actual=header(base)
        if actual!=profile[key]:raise ValueError('Pinned '+key+' module metadata mismatch')
        return actual
    main_header=pinned(main_base,'main')
    root=main_base+main_header['module_object_offset']
    node=record(root,64)
    # Both documented AArch64 layouts are accepted ONLY when base AND dynamic
    # match the independently checked main header. Never pick one by firmware.
    layouts=[off for off in (0x20,0x28) if struct.unpack_from('<QQ',node,off)==
             (main_base,main_base+main_header['dynamic_offset'])]
    if len(layouts)!=1:raise ValueError('Unsupported/ambiguous RTLD module layout')
    base_field=layouts[0]
    anchor=profile['sdk_anchor']
    sdk_base=scalar(main_base+relative(anchor['main_got_offset']))-relative(anchor['export_offset'])
    address(sdk_base,4096);sdk_header=pinned(sdk_base,'sdk')
    sdk_node=record(sdk_base+sdk_header['module_object_offset'],64)
    if struct.unpack_from('<QQ',sdk_node,base_field)!=(sdk_base,sdk_base+sdk_header['dynamic_offset']):
        raise ValueError('SDK loader object does not match original metadata')
    global_slot=sdk_base+relative(profile['sdk_auto_list_offset'])
    head=address(scalar(global_slot));links=record(head,16)
    first,last=struct.unpack('<QQ',links);address(first);address(last)
    current=first;previous=head;rows=[];seen=set();matches=[]
    while current!=head:
        if len(rows)>=MAX_MODULES or current in seen:raise ValueError('Loader module bound/cycle exceeded')
        address(current);seen.add(current);raw=record(current,64)
        following,back=struct.unpack_from('<QQ',raw)
        address(following)
        if back!=previous:raise ValueError('Broken reciprocal loader links')
        base,dynamic=struct.unpack_from('<QQ',raw,base_field)
        info=header(base)
        if base+info['module_object_offset']!=current or base+info['dynamic_offset']!=dynamic:
            raise ValueError('Loader node does not match module MOD0')
        if any(r['base']==hex(base) for r in rows):raise ValueError('Duplicate module base')
        row=dict(base=hex(base),loader_node=hex(current),identified_as_engine=False)
        # This is the mapped page containing MOD0, not an arbitrary guessed RO
        # address. Only compatible own-module layouts need a 32-byte name read.
        if info['mod0_offset']&~4095==marker_offset:
            name=peek(base+marker_offset,32)
            if name==marker:
                if name[:8]!=struct.pack('<II',0,13) or name[8:22]!=b'GrooveHT3.nss\0':
                    raise ValueError('Own marker is not a valid module-name attribute')
                row['identified_as_engine']=True;matches.append(base)
        rows.append(row);previous=current;current=following
    if previous!=last or root not in seen or sdk_base+sdk_header['module_object_offset'] not in seen:
        raise ValueError('Incomplete loader list: main/SDK/tail missing')
    for (ptr,size),raw in records.items():
        if peek(ptr,size)!=raw:raise ValueError('Loader list changed during discovery')
    if scalar(global_slot)!=head or process()!=main_base:raise ValueError('Process/loader root changed during discovery')
    if len(matches)!=1:raise ValueError('Missing or ambiguous GrooveHT3 module')
    return matches[0]
