#!/usr/bin/env python3
"""Decode ht3sd:/groove-diag/log/stack_probe.bin (inert probe, GE-154 phase 2) and apply the A/B go/stop rule.

For every site: D = deepest sampled stack in use at hook entry (top - SP), the thread stack size of that sample, and
the A/B handler need N for the site's group (static own bound, or SP at the first external call + the widest SDK
estimate, whichever is larger; reports/AUDIT/PR9_afdbdd4_STACK.json and PR9_afdbdd4_SDK_STACK.json).
GO for a site only if it was sampled with a valid ThreadType and D + N + 8 KiB <= stack size. A sample is not a bound:
GO means "no evidence against", not "proven".
Usage: decode_stack_probe.py stack_probe.bin [--json out.json]
"""
import argparse, json, re, struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SDK_WIDE = 15024
NEED = {  # group -> (own bound, SP at first external call)
    'b2_tripwire': (21744, 320), 'h_b2': (12592, 1760), 'r21': (21744, 320), 'v0': (22688, 3872)}
SAFETY = 8192


def names():
    out = {}
    for m in re.finditer(r'\{"(\w+)", (0x[0-9A-Fa-f]+), 0x\w+, 0x\w+, true\}', (ROOT / 'engine/src/sigs.hpp').read_text()):
        out.setdefault(int(m.group(2), 16), m.group(1))
    return out


def group(i):
    return 'b2_tripwire' if i < 16 else 'h_b2' if i == 16 else 'r21' if i < 20 else 'v0'


def decode(blob):
    h = struct.unpack_from('<8s4I4Q2IQ', blob, 0)
    if h[0] != b'GRVPRB01' or h[1] != 1 or h[2] != 39: raise ValueError('not a GRVPRB01 v1 file')
    hdr = dict(zip(('magic', 'version', 'sites', 'installed', 'status', 'flushes', 'fsDepthFirst', 'fsDepthMax',
                    'lastFlushFree', 'lastMode', 'paintOverflow', 'cntfrq'), h))
    hdr['magic'] = hdr['magic'].decode()
    offs = struct.unpack_from('<39I', blob, 80)
    nm = names(); rows = []
    for i in range(39):
        c, oor, mx, mn, mask, qmx, qmn, msz = struct.unpack_from('<8Q', blob, 240 + 64 * i)
        own, ext = NEED[group(i)]
        need = max(own, ext + max(SDK_WIDE, hdr['fsDepthMax']))
        valid = c > oor and mx > 0
        verdict = 'NOT SAMPLED' if c == 0 else ('GO' if valid and mx + need + SAFETY <= msz else
                                                 'NO VALID SAMPLE' if not valid else 'STOP')
        rows.append({'i': i, 'offset': hex(offs[i]), 'name': nm.get(offs[i], '?'), 'group': group(i), 'count': c,
                     'out_of_range': oor, 'D_max': mx, 'stack_size': msz, 'min_free': None if mn == 2**64 - 1 else mn,
                     'stack_classes': [k for b, k in ((1, '64K'), (2, '1M'), (4, 'other'), (8, 'qm')) if mask & b],
                     'qm_D_max': qmx, 'need_ab': need, 'verdict': verdict})
    return hdr, rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file', type=Path); ap.add_argument('--json', type=Path)
    a = ap.parse_args()
    hdr, rows = decode(a.file.read_bytes())
    print('status=%#x installed=%d flushes=%d fsDepthFirst=%d fsDepthMax=%d mode=%d paintOverflow=%d' % (
        hdr['status'], hdr['installed'], hdr['flushes'], hdr['fsDepthFirst'], hdr['fsDepthMax'], hdr['lastMode'],
        hdr['paintOverflow']))
    print('%-3s %-9s %-15s %-11s %8s %5s %8s %8s %8s  %s' % ('i', 'offset', 'name', 'group', 'count', 'oor', 'D_max',
                                                         'stack', 'need', 'verdict'))
    for r in rows:
        print('%-3d %-9s %-15s %-11s %8d %5d %8d %8d %8d  %s' % (r['i'], r['offset'], r['name'], r['group'], r['count'],
              r['out_of_range'], r['D_max'], r['stack_size'], r['need_ab'], r['verdict']))
    stop = [r for r in rows if r['verdict'] == 'STOP']
    overall = 'STOP' if stop or hdr['status'] != 0x100 or hdr['paintOverflow'] else 'GO (sampled sites)'
    print('overall:', overall)
    if a.json: a.json.write_text(json.dumps({'header': hdr, 'sites': rows, 'overall': overall}, indent=1))


if __name__ == '__main__':
    main()
