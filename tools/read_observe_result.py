"""Read the observe-only RAM record through the pinned RTLD module list."""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
from elftools.elf.elffile import ELFFile
from verify_engine_artifacts import verify
from rtld_observation import discover


def capture(query, root):
    manifest = json.loads((root/'build-manifest.json').read_text())
    if manifest.get('observe_only') is not True or manifest.get('emulation'):
        raise ValueError("observe-only build required")
    verify(root)
    for name in ('GrooveHT3.nss','GrooveHT3.nso'):
        raw = (root/'build'/name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest['artifacts'][name]['sha256']:
            raise ValueError("artifact digest mismatch")
    with (root/'build/GrooveHT3.nss').open('rb') as stream:
        elf = ELFFile(stream)
        rx, ro, rw = [s for s in elf.iter_segments() if s['p_type']=='PT_LOAD']
        symbol, = elf.get_section_by_name('.symtab').get_symbol_by_name('groove_observation')
        offset = symbol['st_value']
        if symbol['st_size']!=20 or not rw['p_vaddr']<=offset<=rw['p_vaddr']+rw['p_memsz']-20:
            raise ValueError("invalid report bounds")
        marker=ro.data()[:32]
        marker_offset=ro['p_vaddr']
        code=rx.data()
        code_offset=rx['p_vaddr']


    def exact(command,size):
        value=query(command)
        if not re.fullmatch('[0-9a-fA-F]{%d}'%(size*2),value):
            raise ValueError("invalid reader response")
        return bytes.fromhex(value)

    def identity():
        title=exact('getTitleID',8).hex()
        build=exact('getBuildID',8).hex()
        main=int.from_bytes(exact('getMainNsoBase',8),'big')
        if title!='0100d9f01d474000' or build!='03ff4a3bec96bde3' or not main or main%4096:
            raise ValueError("process identity mismatch")
        return main

    def peek(addr,size):
        return exact(f'peekAbsolute 0x{addr:x} {size}',size)

    def fingerprint():
        for pos in range(0,len(code),128):
            chunk=code[pos:pos+128]
            if peek(base+code_offset+pos,len(chunk))!=chunk:
                raise ValueError("mapped RX differs from verified ELF")

    main=identity()
    base=discover(query,main,marker_offset,marker)
    if base==main or base+max(code_offset+len(code),offset+20)>1<<39:
        raise ValueError("module range mismatch")
    fingerprint()
    first=peek(base+offset,20)
    second=peek(base+offset,20)
    fingerprint()
    if identity()!=main or first!=second or discover(query,main,marker_offset,marker)!=base:
        raise ValueError("unstable process or record")
    version,status,checked,mismatches,first_mismatch=struct.unpack('<5I',first)
    if version!=1 or status not in (1,2,3,4) or mismatches>checked or (
        status==4 and (checked!=93 or mismatches or first_mismatch)) or (
        status==3 and (checked!=93 or not mismatches or not first_mismatch)) or (
        status in (1,2) and any((checked,mismatches,first_mismatch))):
        raise ValueError("incomplete or inconsistent record")
    return dict(version=version,status=status,checked=checked,mismatches=mismatches,
                first_mismatch=first_mismatch,elf_sha256=manifest['artifacts']['GrooveHT3.nss']['sha256'],
                nso_sha256=manifest['artifacts']['GrooveHT3.nso']['sha256'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('build',type=Path);p.add_argument('host',type=ipaddress.ip_address)
    args=p.parse_args()
    if not args.host.is_private or args.host.is_unspecified or args.host.is_multicast:
        p.error("trusted local endpoint required")
    with socket.create_connection((str(args.host),6000),timeout=4) as sock, sock.makefile('rb') as channel:
        def query(command):
            sock.sendall(command.encode('ascii')+b'\r\n')
            line=channel.readline(260)
            if not line.endswith(b'\n'):raise ValueError("incomplete reply")
            return line.rstrip(b'\r\n').decode('ascii')
        print(json.dumps(capture(query,args.build),indent=2))
