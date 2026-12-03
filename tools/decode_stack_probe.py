#!/usr/bin/env python3
"""Decode the RAM-only inert probe block GRVPRB02 (2736 bytes, read by tools/read_probe_result.py) and apply the
GE-154 phase-2 rule. Exit: 0 PASS-MEASURED, 1 STOP, 3 INCONCLUSIVE, 2 malformed (rejected, nothing decided).

Block layout (little endian): header 64 B | 40 x u32 offsets (39 A/B sites in A/B order, then 0) | 39 x 64 B records
| 16 B tail "GRVPRB02-END\\0\\0\\0\\0".
Header: magic "GRVPRB02", u32 version=2, blockBytes=2736, sites=39, installed, status, recordBytes=64, offsetsAt=64,
recordsAt=224, tailAt=2720, 5 x u32 reserved=0. Record: u64 count, invalid, n64k, minFree64k, n1m, minFree1m,
nOther, minFreeOther (minFree = bytes between the entry SP and the ThreadType stack base; ~0 = no sample).

Rule per site, using ONLY the minimum free bytes of valid samples, per stack class (64 KiB, 1 MiB, other):
  N = A/B handler need of the site's group = max(own static bound, SP at first external call + widest SDK estimate)
  STOP if any class has minFree < N + 8192.
  INCONCLUSIVE if the site was not visited, or has invalid samples (no ThreadType / SP out of bounds).
  PASS only if visited, 0 invalid and every sampled class has minFree >= N + 8192.
Overall: malformed -> rejected; STOP if any site STOP or hkMain stopped at a gate (status 1..10); INCONCLUSIVE if
hkMain did not finish (0, 0x11), the snapshot is inconsistent (count != invalid + n64k + n1m + nOther), or any site
is INCONCLUSIVE; otherwise PASS-MEASURED. PASS-MEASURED is a measurement of the paths actually played, not a bound
and NOT an automatic GO for phase 3: it needs review.
Usage: decode_stack_probe.py probe.bin [--json out.json]
"""
import argparse, json, re, struct, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAGIC, VERSION, SIZE, SITES = b'GRVPRB02', 2, 2736, 39
TAIL = b'GRVPRB02-END\0\0\0\0'
ORDER = [0x2AB5F0, 0x2ABA50, 0x2ABEB0, 0x2AC310, 0x2AC750, 0x4291A0, 0x4291D0, 0x429200, 0x429230, 0x429260,
         0x420C40, 0x420C70, 0x420CA0, 0x420CD0, 0x420D00, 0x509640, 0x5096F0, 0x4207F0, 0x420720, 0x4202C0,
         0x1CE200, 0x1D2CC0, 0x1CBCA0, 0x1CD4E0, 0x1CC420, 0x3F70, 0x1D3130, 0x48B0, 0x4A30, 0x4A70,
         0x4890, 0x4860, 0x137050, 0x1D39D0, 0x1D38A0, 0x3D60, 0x2064A0, 0x206A54, 0x1CD9A0]
SDK_WIDE = 15024
NEED = {  # group -> (own bound, SP at first external call); reports/AUDIT/PR9_afdbdd4_STACK.json + _SDK_STACK.json
    'b2_tripwire': (21744, 320), 'h_b2': (12592, 1760), 'r21': (21744, 320), 'v0': (22688, 3872)}
SAFETY = 8192
NONE = 2 ** 64 - 1
CLASSES = (('64K', 0x10000), ('1M', 0x100000), ('other', None))
STATUS = {0: 'hkMain not run', 0x11: 'hkMain did not finish', 1: 'no main module', 2: 'build id', 3: 'kSigs',
          4: 'B2 sigs', 5: 'B2 install', 6: 'Multi sigs', 7: 'Multi install', 8: 'V0 sigs',
          9: 'perfect BL range/target', 10: 'V0 install', 0x100: 'all 39 installed'}
# installed count reachable for each status (sites install in order; groups 0-16, 17-19, 20-38)
INSTALLED = {0: (0,), 0x11: tuple(range(40)), 1: (0,), 2: (0,), 3: (0,), 4: (0,), 5: tuple(range(17)), 6: (17,),
             7: (17, 18, 19), 8: (20,), 9: (20,), 10: tuple(range(20, 39)), 0x100: (39,)}


def names():
    out = {}
    try:
        for m in re.finditer(r'\{"(\w+)", (0x[0-9A-Fa-f]+), 0x\w+, 0x\w+, true\}', (ROOT / 'engine/src/sigs.hpp').read_text()):
            out.setdefault(int(m.group(2), 16), m.group(1))
    except OSError:
        pass
    return out


def group(i):
    return 'b2_tripwire' if i < 16 else 'h_b2' if i == 16 else 'r21' if i < 20 else 'v0'


def need(i):
    own, ext = NEED[group(i)]
    return max(own, ext + SDK_WIDE)


def decode(blob):
    """Raise ValueError on any malformed block; otherwise return the verdict dict."""
    if len(blob) != SIZE: raise ValueError('size %d != %d' % (len(blob), SIZE))
    magic, version, nbytes, sites, installed, status, rb, oa, ra, ta = struct.unpack_from('<8s9I', blob, 0)
    reserved = struct.unpack_from('<5I', blob, 44)
    if magic != MAGIC: raise ValueError('bad magic %r' % magic)
    if (version, nbytes, sites, rb, oa, ra, ta) != (VERSION, SIZE, SITES, 64, 64, 224, 2720):
        raise ValueError('layout fields differ')
    if any(reserved): raise ValueError('reserved header words not zero')
    if blob[2720:] != TAIL: raise ValueError('bad tail marker')
    offs = list(struct.unpack_from('<40I', blob, 64))
    if offs[:39] != ORDER or offs[39]: raise ValueError('site offsets/order differ from the A/B order')
    if status not in STATUS: raise ValueError('unknown status %#x' % status)
    if installed not in INSTALLED[status]: raise ValueError('installed=%d impossible for status %#x' % (installed, status))
    nm = names(); rows = []; inconsistent = []
    for i in range(SITES):
        c, inv, n64, m64, n1, m1, no, mo = struct.unpack_from('<8Q', blob, 224 + 64 * i)
        if c and i >= installed: raise ValueError('samples on site %d that was never installed' % i)
        cls = {}
        for (name, cap), n, mf in zip(CLASSES, (n64, n1, no), (m64, m1, mo)):
            if (n == 0) != (mf == NONE): raise ValueError('site %d class %s: count/minFree mismatch' % (i, name))
            if n and cap is not None and mf >= cap: raise ValueError('site %d class %s: minFree >= stack size' % (i, name))
            if n and cap is None and mf >= 1 << 32: raise ValueError('site %d class other: implausible minFree' % i)
            if n: cls[name] = {'n': n, 'min_free': mf}
        if c != inv + n64 + n1 + no: inconsistent.append(i)
        N = need(i); thr = N + SAFETY
        low = {k: v['min_free'] for k, v in cls.items() if v['min_free'] < thr}
        if low: verdict = 'STOP'
        elif c == 0: verdict = 'UNVISITED'
        elif inv: verdict = 'INCONCLUSIVE'
        elif i in inconsistent: verdict = 'INCONCLUSIVE'
        else: verdict = 'PASS'
        rows.append({'i': i, 'offset': hex(offs[i]), 'name': nm.get(offs[i], '?'), 'group': group(i), 'count': c,
                     'invalid': inv, 'classes': cls, 'need_ab': N, 'threshold': thr, 'below': low, 'verdict': verdict})
    reasons = []
    stop = [r['i'] for r in rows if r['verdict'] == 'STOP']
    if stop: reasons.append('minFree below N+8192 at sites %s' % stop)
    if status not in (0, 0x11, 0x100): reasons.append('hkMain stopped at gate: %s' % STATUS[status])
    overall = 'STOP' if reasons else None
    unvisited = [r['i'] for r in rows if r['verdict'] == 'UNVISITED']
    invalid = [r['i'] for r in rows if r['invalid']]
    if overall is None:
        if status in (0, 0x11): reasons.append(STATUS[status])
        if inconsistent: reasons.append('inconsistent snapshot at sites %s (read again with the game suspended)' % inconsistent)
        if unvisited: reasons.append('%d sites not visited' % len(unvisited))
        if invalid: reasons.append('invalid samples at sites %s' % invalid)
        overall = 'INCONCLUSIVE' if reasons else 'PASS-MEASURED'
    hdr = {'magic': magic.decode(), 'version': version, 'installed': installed, 'status': status,
           'status_text': STATUS[status]}
    cov = {g: '%d/%d' % (sum(1 for r in rows if r['group'] == g and r['count']), sum(1 for r in rows if r['group'] == g))
           for g in NEED}
    return {'header': hdr, 'sites': rows, 'visited': SITES - len(unvisited), 'coverage': cov, 'unvisited': unvisited,
            'inconsistent': inconsistent, 'overall': overall, 'reasons': reasons,
            'note': 'measurement of played paths only; not an automatic phase-3 GO'}


EXIT = {'PASS-MEASURED': 0, 'STOP': 1, 'INCONCLUSIVE': 3}


def report(r):
    h = r['header']
    lines = ['status=%#x (%s) installed=%d visited=%d/39 coverage=%s' % (
        h['status'], h['status_text'], h['installed'], r['visited'], r['coverage'])]
    lines.append('%-3s %-9s %-15s %-11s %9s %7s %-28s %7s  %s' % ('i', 'offset', 'name', 'group', 'count', 'invalid',
                                                               'minFree per class', 'N+8K', 'verdict'))
    for s in r['sites']:
        cls = ' '.join('%s:%d' % (k, v['min_free']) for k, v in s['classes'].items()) or '-'
        lines.append('%-3d %-9s %-15s %-11s %9d %7d %-28s %7d  %s' % (s['i'], s['offset'], s['name'], s['group'],
                     s['count'], s['invalid'], cls, s['threshold'], s['verdict']))
    lines.append('overall: %s%s' % (r['overall'], (' - ' + '; '.join(r['reasons'])) if r['reasons'] else ''))
    lines.append('note: ' + r['note'])
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('file', type=Path); ap.add_argument('--json', type=Path)
    a = ap.parse_args()
    try:
        r = decode(a.file.read_bytes())
    except ValueError as e:
        print('REJECTED (malformed block): %s' % e); sys.exit(2)
    print(report(r))
    if a.json: a.json.write_text(json.dumps(r, indent=1))
    sys.exit(EXIT[r['overall']])


if __name__ == '__main__':
    main()
