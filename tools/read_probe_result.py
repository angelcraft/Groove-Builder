#!/usr/bin/env python3
"""Read the RAM-only inert probe block (GRVPRB02, 2736 bytes) from a running Groove over sys-botbase (TCP 6000).

Same read-only path as the observe-only reader (tools/read_observe_result.py): only getTitleID, getBuildID,
getMainNsoBase and bounded peekAbsolute (<= 128 bytes) are sent; no poke, no memory scan, no other command.
How the block is found:
  1. Title 0100D9F01D474000 and main build-id prefix 03ff4a3bec96bde3; main base from getMainNsoBase.
  2. The RTLD module list is walked from the pinned main/SDK metadata (tools/rtld_observation, bounded, cycle- and
     link-checked); our module is the single node whose MOD0 page starts with the module-name attribute of the
     verified ELF (first 32 bytes of RO: "GrooveHT3.nss").
  3. block = module base + st_value(groove_probe) (from the verified ELF .symtab; st_size must be 2736, inside the
     initialised RW segment). The block is read in 128-byte peeks until two consecutive full reads are identical
     (max 6 reads).
  4. The whole mapped RX must equal the verified ELF AFTER Hakkun's install of `installed` sites
     (tools/probe_rx_model.py): the 38 static trampoline backups hold [original w0, B site+4] for installed sites
     and zero otherwise; every other RX byte is the ELF. The hooked main words are read back too: B to the own
     entry at each installed trampoline site with the original w1 after it, BL to entry 37 at the call site.
  5. The block is read again (must be identical), then identity, module discovery and RX are checked again.
The stable bytes are saved to --out, their SHA-256 printed, and tools/decode_stack_probe.py applied.
Suspend the game (HOME) before reading so the counters are quiescent; sys-botbase must already be running.
Exit: decoder exit code (0 PASS-MEASURED, 1 STOP, 3 INCONCLUSIVE, 2 malformed block); 4 = capture rejected.
"""
import argparse
import hashlib
import ipaddress
import json
from pathlib import Path
import re
import socket
import struct
import sys
import time
from elftools.elf.elffile import ELFFile
from verify_engine_artifacts import verify
from rtld_observation import discover
import decode_stack_probe as dec
import probe_rx_model as rxm

CHUNK = 128


def capture(query, root, reads=6):
    manifest = json.loads((root/'build-manifest.json').read_text())
    if manifest.get('inert_probe') is not True or manifest.get('emulation') or manifest.get('ab_only'):
        raise ValueError("inert-probe build required")
    verify(root)
    for name in ('GrooveHT3.nss', 'GrooveHT3.nso'):
        raw = (root/'build'/name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest['artifacts'][name]['sha256']:
            raise ValueError("artifact digest mismatch")
    with (root/'build/GrooveHT3.nss').open('rb') as stream:
        elf = ELFFile(stream)
        rx, ro, rw = [s for s in elf.iter_segments() if s['p_type'] == 'PT_LOAD']
        symbol, = elf.get_section_by_name('.symtab').get_symbol_by_name('groove_probe')
        offset = symbol['st_value']
        if symbol['st_size'] != dec.SIZE or not rw['p_vaddr'] <= offset <= rw['p_vaddr'] + rw['p_filesz'] - dec.SIZE:
            raise ValueError("invalid probe block bounds")
        initial = rw.data()[offset - rw['p_vaddr']:offset - rw['p_vaddr'] + dec.SIZE]
        backup_offset, entries, words = rxm.from_elf(elf, Path(__file__).resolve().parents[1]/'engine/src/sigs.hpp', dec.ORDER)
        marker = ro.data()[:32]
        marker_offset = ro['p_vaddr']
        code = rx.data()
        code_offset = rx['p_vaddr']
    if initial[:8] != dec.MAGIC or initial[2720:] != dec.TAIL:
        raise ValueError("ELF does not carry the GRVPRB02 block")

    def exact(command, size):
        value = query(command)
        if not re.fullmatch('[0-9a-fA-F]{%d}' % (size*2), value):
            raise ValueError("invalid reader response")
        return bytes.fromhex(value)

    def identity():
        title = exact('getTitleID', 8).hex()
        build = exact('getBuildID', 8).hex()
        main = int.from_bytes(exact('getMainNsoBase', 8), 'big')
        if title != '0100d9f01d474000' or build != '03ff4a3bec96bde3' or not 0x10000 <= main < 1 << 39 or main % 4096:
            raise ValueError("process identity mismatch")
        return main

    def peek(addr, size):
        return exact(f'peekAbsolute 0x{addr:x} {size}', size)

    def region(addr, size):
        return b''.join(peek(addr+pos, min(CHUNK, size-pos)) for pos in range(0, size, CHUNK))

    def fingerprint(expected_rx, hooked):
        if region(base+code_offset, len(code)) != expected_rx:
            raise ValueError("mapped RX differs from the verified ELF + modelled Hakkun backups")
        for addr, word in sorted(hooked.items()):
            if struct.unpack('<I', peek(addr, 4))[0] != word:
                raise ValueError("hooked main word at main+%#x differs from the model" % (addr - main))

    main = identity()
    base = discover(query, main, marker_offset, marker)
    if base == main or base+max(code_offset+len(code), offset+dec.SIZE) > 1 << 39:
        raise ValueError("module range mismatch")
    previous, stable = None, None
    for _ in range(reads):
        current = region(base+offset, dec.SIZE)
        if current == previous:
            stable = current
            break
        previous = current
    if stable is None:
        raise ValueError("block kept changing: suspend the game (HOME) and read again")
    # static parts must still equal the verified ELF image (only installed/status/records change at run time)
    if stable[:20] != initial[:20] or stable[28:224] != initial[28:224] or stable[2720:] != initial[2720:]:
        raise ValueError("block header/offsets/tail differ from the verified ELF")
    installed, status = struct.unpack_from('<II', stable, 20)
    if installed > len(dec.ORDER):
        raise ValueError("installed out of range")
    expected_rx, hooked = rxm.expected(code, code_offset, backup_offset, entries, words, installed, main, base, status)
    fingerprint(expected_rx, hooked)
    if region(base+offset, dec.SIZE) != stable:
        raise ValueError("block changed after the stable read: suspend the game (HOME) and read again")
    fingerprint(expected_rx, hooked)
    if identity() != main or discover(query, main, marker_offset, marker) != base:
        raise ValueError("unstable process or module")
    return stable, dict(module_base=hex(base), block_address=hex(base+offset), block_offset=hex(offset),
                        installed=installed, rx_backups_checked=sum(1 for i in range(installed) if i != rxm.PERFECT),
                        main_words_checked=len(hooked),
                        elf_sha256=manifest['artifacts']['GrooveHT3.nss']['sha256'],
                        nso_sha256=manifest['artifacts']['GrooveHT3.nso']['sha256'])


def connect_query(host, deadline):
    def remaining():
        left = deadline-time.monotonic()
        if left <= 0: raise TimeoutError("total capture deadline expired")
        return min(left, 4)
    sock = socket.create_connection((str(host), 6000), timeout=remaining())

    def query(command):
        if command not in ('getTitleID', 'getBuildID', 'getMainNsoBase') and not re.fullmatch(
                r'peekAbsolute 0x[0-9a-f]+ (?:[1-9]|[1-9][0-9]|1[01][0-9]|12[0-8])', command):
            raise ValueError("unsupported read command")
        sock.settimeout(remaining())
        sock.sendall(command.encode('ascii')+b'\r\n')
        line = bytearray()
        while len(line) < 260:
            sock.settimeout(remaining())
            part = sock.recv(260-len(line))
            if not part: raise ConnectionError("reader disconnected")
            line.extend(part)
            if b'\n' in line:
                if line.count(b'\n') != 1 or line[-1] != 10: raise ValueError("unexpected extra reply")
                return line.rstrip(b'\r\n').decode('ascii')
        raise ValueError("oversized reader response")
    return sock, query


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('build', type=Path); p.add_argument('host', type=ipaddress.ip_address)
    p.add_argument('--out', type=Path, required=True, help='local .bin to create (must not exist)')
    p.add_argument('--json', type=Path)
    args = p.parse_args()
    if not args.host.is_private or args.host.is_unspecified or args.host.is_multicast or args.host.is_loopback:
        p.error("trusted local endpoint required")
    if args.out.exists(): p.error("--out already exists")
    try:
        sock, query = connect_query(args.host, time.monotonic()+240)
        with sock:
            blob, where = capture(query, args.build)
    except (ValueError, OSError) as exc:
        sys.exit(print(f"Capture rejected: {exc}") or 4)
    with open(args.out, 'xb') as f: f.write(blob)
    print('saved %s (%d bytes) sha256=%s' % (args.out, len(blob), hashlib.sha256(blob).hexdigest()))
    print(json.dumps(where, indent=1))
    try:
        r = dec.decode(blob)
    except ValueError as exc:
        sys.exit(print('REJECTED (malformed block): %s' % exc) or 2)
    print(dec.report(r))
    if args.json: args.json.write_text(json.dumps(dict(capture=where, sha256=hashlib.sha256(blob).hexdigest(), **r), indent=1))
    sys.exit(dec.EXIT[r['overall']])
