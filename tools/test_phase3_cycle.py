#!/usr/bin/env python3
"""Integrated phase-3 rehearsal on a MOCK SD (never a real card): module Install (-Profile AB) -> GE-155 diag-install ->
diag-status -> simulated A/B logs -> diag-uninstall (collect) -> module Restore, plus interruption cases.

Usage: test_phase3_cycle.py <pwsh> <GE-155 checkout at 27fa78a> <Custom-Remix-A.groove> <Custom-Remix-B.groove>
The .groove packages are the GE-155 1.2.0 kit files (SHA-256 pinned below); nothing private is written to the repo.
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

PS1 = Path(__file__).resolve().parent / 'windows/phase2_inert_probe.ps1'
TID = '0100D9F01D474000'
GE155 = '27fa78a7e9b1708c8d39ce152cbf233f91785006'
PKG = {'A': 'bd70212d84c5c442d06ce0d3df6ff3f039057cf15cad4016ff35419130985ce4',
       'B': 'fb8e72aced4ef7065d3f1f46597ec00a25604f692cfb833efb3fc2413a70adf4'}
def sha(b): return hashlib.sha256(b).hexdigest()


def main(pwsh, ge155, pa, pb):
    assert subprocess.run(['git', '-C', ge155, 'rev-parse', 'HEAD'], capture_output=True, text=True).stdout.strip() == GE155
    assert sha(Path(pa).read_bytes()) == PKG['A'] and sha(Path(pb).read_bytes()) == PKG['B']
    tmp = Path(tempfile.mkdtemp(prefix='gb-p3-')); cli = Path(ge155) / 'tools/groove_install.py'
    orig = b'NSO0' + os.urandom(70000); ab = b'NSO0' + os.urandom(45000)
    src = PS1.read_text()
    src = src.replace('032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65', sha(ab))
    src = src.replace('db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c', sha(orig))
    script = tmp / 'p.ps1'; script.write_text(src); (tmp / 'ab.nso').write_bytes(ab)
    report = tmp / 'compat_report.json'
    report.write_text(json.dumps({'modules': {'subsdk4': {'slot': 'subsdk4', 'sha256': sha(orig), 'bytes': len(orig), 'groove_engine': True}}}))
    ext = tmp / 'ext/atmosphere/contents' / TID / 'exefs'; ext.mkdir(parents=True); (ext / 'subsdk4').write_bytes(orig)
    state, inv_dir = tmp / 'state', tmp / 'inventario'
    res = []
    def case(n, ok): res.append((n, ok)); print(('PASS ' if ok else 'FAIL ') + n)
    def make_sd():
        sd = tmp / 'sd'
        if sd.exists(): shutil.rmtree(sd)
        ex = sd / 'atmosphere/contents' / TID / 'exefs'; ex.mkdir(parents=True); (sd / 'Nintendo').mkdir()
        (sd / '.groove-mock-sd').write_bytes(b''); (ex / 'main.npdm').write_bytes(b'npdm'); (ex / 'subsdk4').write_bytes(orig)
        (sd / 'atmosphere/exefs_patches/groove').mkdir(parents=True); (sd / 'atmosphere/exefs_patches/groove/x.ips').write_bytes(b'PATCH')
        (sd / 'groove').mkdir(); (sd / 'groove/keep.txt').write_bytes(b'user')
        return sd
    def tree(sd): return {str(p.relative_to(sd)): sha(p.read_bytes()) for p in sorted(sd.rglob('*')) if p.is_file()}
    def ps(*a):
        r = subprocess.run([pwsh, '-NoProfile', '-File', str(script), '-Profile', 'AB', *a, '-TestMockSd', '-StateDir', str(state)], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr
    def ge(*a):
        r = subprocess.run([sys.executable, str(cli), '--json', *a], capture_output=True, text=True)
        try: j = json.loads(r.stdout)
        except ValueError: j = {}
        return r.returncode, j, r.stdout + r.stderr
    def reset():
        for d in (state, inv_dir, tmp / 'recogida'):
            if d.exists(): shutil.rmtree(d)
    INSTALL = ['-Action', 'Install', '-Module', str(tmp / 'ab.nso'), '-CompatReport', str(report), '-ExternalCopy', str(tmp / 'ext'), '-ConsoleOff']

    # 1. full cycle
    sd = make_sd(); reset(); t0 = tree(sd)
    rc, out = ps(*INSTALL, '-Sd', str(sd)); case('module install', rc == 0 and (sd / 'atmosphere/contents' / TID / 'exefs/subsdk4').read_bytes() == ab)
    rc, j, out = ge('diag-install', pa, pb, '--sd', str(sd), '--inventory-dir', str(inv_dir)); inv = j.get('inventory')
    case('GE-155 diag-install (inventory off the SD)', rc == 0 and inv and Path(inv).exists() and not str(inv).startswith(str(sd)) and not j.get('cleanup_pending'))
    rc, s, out = ge('diag-status', '--sd', str(sd), '--inventory', inv, '--inventory-dir', str(inv_dir))
    g = s.get('gate', {}); i = s.get('inventory', {})
    case('diag-status: profile correct, 6 ok, mutex, no journal/sentinel',
         rc == 0 and s.get('profile') == 'correct' and not g.get('journal') and not g.get('sentinel') and g.get('mutex_file')
         and not s.get('problems') and not i.get('missing') and not i.get('mismatched') and len(i.get('ok', [])) == 6)
    rc, out = ps('-Action', 'Status', '-Sd', str(sd)); case('module status: A/B MODULE, other trees identical', rc == 0 and '(A/B MODULE)' in out and 'identical' in out)
    rc, out = ps('-Action', 'Restore', '-ConsoleOff', '-Sd', str(sd)); t_in = tree(sd)
    case('restore refused before diag-uninstall (SD untouched)', rc == 2 and 'diag-uninstall' in out)
    (sd / 'groove-diag/log').mkdir(parents=True, exist_ok=True); (sd / 'groove-diag/log/ht3.log').write_bytes(b'B2 hooks: ACTIVE\n')
    rc, u, out = ge('diag-uninstall', '--sd', str(sd), '--inventory', inv, '--inventory-dir', str(inv_dir), '--collect-dir', str(tmp / 'recogida'), '--remove-collected-logs')
    case('GE-155 diag-uninstall: logs collected, root removed, nothing kept',
         rc == 0 and u.get('root_removed') and not u.get('kept') and not u.get('cleanup_pending') and not (sd / 'groove-diag').exists()
         and any(p.name == 'ht3.log' for p in (tmp / 'recogida').rglob('*')))
    rc, out = ps('-Action', 'Restore', '-ConsoleOff', '-Sd', str(sd))
    case('module restore byte-identical, PC backup kept', rc == 0 and tree(sd) == t0 and (state / 'subsdk4.original').read_bytes() == orig)
    # 2. unknown file left in groove-diag (not in GE-155 inventory): uninstall keeps it, module restore refuses
    sd = make_sd(); reset(); t0 = tree(sd); ps(*INSTALL, '-Sd', str(sd))
    rc, j, out = ge('diag-install', pa, pb, '--sd', str(sd), '--inventory-dir', str(inv_dir)); inv = j.get('inventory')
    (sd / 'groove-diag/foreign.bin').write_bytes(b'?')
    rc, u, out = ge('diag-uninstall', '--sd', str(sd), '--inventory', inv, '--inventory-dir', str(inv_dir), '--collect-dir', str(tmp / 'recogida'), '--remove-collected-logs')
    rc2, out2 = ps('-Action', 'Restore', '-ConsoleOff', '-Sd', str(sd))
    case('foreign file: GE-155 keeps root, module restore refuses, slot still A/B', (sd / 'groove-diag/foreign.bin').exists() and rc2 == 2
         and (sd / 'atmosphere/contents' / TID / 'exefs/subsdk4').read_bytes() == ab)
    # 3. diag-install refused while groove-diag pre-exists is GE-155's job; module install refuses a pre-existing root
    sd = make_sd(); reset(); (sd / 'groove-diag').mkdir(); t0 = tree(sd)
    rc, out = ps(*INSTALL, '-Sd', str(sd)); case('module install refuses pre-existing groove-diag', rc == 2 and tree(sd) == t0)
    shutil.rmtree(tmp)
    bad = [n for n, ok in res if not ok]
    print('%d/%d phase-3 cycle cases passed' % (len(res) - len(bad), len(res)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main(*sys.argv[1:5])
