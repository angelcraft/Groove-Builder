#!/usr/bin/env python3
"""Mock-SD test of tools/windows/phase2_inert_probe.ps1 (needs pwsh; uses -TestMockSd, never a real card)."""
import hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

PS1 = Path(__file__).resolve().parent / 'windows/phase2_inert_probe.ps1'
TID = '0100D9F01D474000'


def sha(b): return hashlib.sha256(b).hexdigest()


def main(pwsh):
    tmp = Path(tempfile.mkdtemp(prefix='gb-mock-'))
    probe = b'NSO0' + os.urandom(40000); orig = b'NSO0' + os.urandom(70000)
    script = tmp / 'phase2_inert_probe.ps1'
    import re
    src0 = PS1.read_text(); assert re.search(r"\$ProbeSha = '[0-9a-f]{64}'", src0), 'probe SHA not pinned'
    ab = b'NSO0' + os.urandom(45000)
    assert "$AbSha = '032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65'" in src0, 'A/B SHA not pinned'
    script.write_text(re.sub(r"\$ProbeSha = '[0-9a-f]{64}'", "$ProbeSha = '%s'" % sha(probe), src0)
                      .replace('032d94c61c4a642472ba57bb700b8c1f104cbe013c674acdf23438e70f470a65', sha(ab)))
    (tmp / 'probe.nso').write_bytes(probe); (tmp / 'ab.nso').write_bytes(ab)
    report = tmp / 'compat_report.json'

    def make_sd(botbase=True, original=orig, diag=True):
        sd = tmp / 'sd'
        if sd.exists(): shutil.rmtree(sd)
        ex = sd / 'atmosphere/contents' / TID / 'exefs'; ex.mkdir(parents=True)
        (sd / 'Nintendo').mkdir(); (sd / '.groove-mock-sd').write_bytes(b'')
        (ex / 'main.npdm').write_bytes(b'npdm'); (ex / 'subsdk4').write_bytes(original); (ex / 'subsdk5').write_bytes(b'orochi')
        (sd / 'atmosphere/exefs_patches/groove').mkdir(parents=True); (sd / 'atmosphere/exefs_patches/groove/x.ips').write_bytes(b'PATCH')
        (sd / 'groove/stages').mkdir(parents=True); (sd / 'groove/stages/a.gtl').write_bytes(b'gtl')
        if diag: (sd / 'groove-diag').mkdir(); (sd / 'groove-diag/profile.txt').write_bytes(b'groove-diag/1\n')
        if botbase:
            b = sd / 'atmosphere/contents/430000000000000B'; (b / 'flags').mkdir(parents=True)
            (b / 'exefs.nsp').write_bytes(b'PFS0'); (b / 'flags/boot2.flag').write_bytes(b'')
        return sd

    def tree(sd):
        return {str(p.relative_to(sd)): sha(p.read_bytes()) for p in sorted(sd.rglob('*')) if p.is_file()}

    state = tmp / 'state'

    def run(*a):
        r = subprocess.run([pwsh, '-NoProfile', '-File', str(script), *a, '-TestMockSd', '-StateDir', str(state)],
                           capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr

    def reset():
        if state.exists(): shutil.rmtree(state)

    results = []

    def case(name, ok): results.append((name, ok)); print(('PASS ' if ok else 'FAIL ') + name)

    # the script pins the full reviewed SHA; the test copy pins the synthetic original instead
    assert "$OriginalSha = 'db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c'" in src0
    script.write_text(script.read_text().replace('db172f3cf0deeab7fc14aaa4fd8a4ff9ad423232bba37618d0e94cbceac5dd5c', sha(orig)))
    def write_report(h=None, n=None):
        report.write_text(json.dumps({'modules': {'subsdk4': {'slot': 'subsdk4', 'sha256': h or sha(orig),
                                                              'bytes': n or len(orig), 'groove_engine': True}}}))
    write_report()
    ext = tmp / 'external-copy'
    (ext / 'atmosphere/contents' / TID / 'exefs').mkdir(parents=True)
    (ext / 'atmosphere/contents' / TID / 'exefs/subsdk4').write_bytes(orig)
    slot = lambda sd: sd / 'atmosphere/contents' / TID / 'exefs/subsdk4'
    I = ['-Action', 'Install', '-Probe', str(tmp / 'probe.nso'), '-CompatReport', str(report), '-ExternalCopy', str(ext)]

    sd = make_sd(); reset(); t0 = tree(sd)
    rc, out = run(*I, '-Sd', str(sd)); case('install refuses without -ConsoleOff', rc == 2 and tree(sd) == t0)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff')
    t1 = tree(sd)
    changed = {k for k in set(t0) | set(t1) if t0.get(k) != t1.get(k)}
    case('install replaces only exefs/subsdk4', rc == 0 and changed == {'atmosphere/contents/%s/exefs/subsdk4' % TID}
         and slot(sd).read_bytes() == probe and (state / 'subsdk4.original').read_bytes() == orig)
    case('state recorded before/after', json.loads((state / 'state.json').read_text(encoding='utf-8-sig'))['phase'] == 'installed')
    rc, out = run('-Action', 'Status', '-Sd', str(sd)); case('status shows PROBE + identical trees', rc == 0 and '(PROBE)' in out and 'identical' in out)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); case('second install refused', rc == 2 and tree(sd) == t1)
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff')
    case('restore byte-identical', rc == 0 and tree(sd) == t0 and not (state / 'state.json').exists())

    sd = make_sd(original=b'NSO0other'); reset(); t0 = tree(sd)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); case('unknown original refused, SD untouched', rc == 2 and tree(sd) == t0 and not state.exists() or rc == 2 and tree(sd) == t0)
    sd = make_sd(botbase=False); reset(); t0 = tree(sd)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); case('missing sys-botbase refused', rc == 2 and tree(sd) == t0)
    (tmp / 'bad.nso').write_bytes(probe + b'x'); sd = make_sd(); reset(); t0 = tree(sd)
    rc, out = run('-Action', 'Install', '-Probe', str(tmp / 'bad.nso'), '-CompatReport', str(report), '-ExternalCopy', str(ext), '-Sd', str(sd), '-ConsoleOff')
    case('wrong probe refused', rc == 2 and tree(sd) == t0)
    os.remove(sd / '.groove-mock-sd'); rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff')
    case('volume check (no marker) refused', rc == 2)
    # compat report must be the real reviewed one; external copy required and verified
    sd = make_sd(); reset(); t0 = tree(sd)
    write_report(h='0' * 64); rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); case('compat report with other SHA refused', rc == 2 and tree(sd) == t0)
    write_report(n=len(orig) + 1); rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); case('compat report size mismatch refused', rc == 2 and tree(sd) == t0)
    write_report(); reset()
    rc, out = run('-Action', 'Install', '-Probe', str(tmp / 'probe.nso'), '-CompatReport', str(report), '-Sd', str(sd), '-ConsoleOff')
    case('install without -ExternalCopy refused', rc == 2 and tree(sd) == t0)
    (ext / 'atmosphere/contents' / TID / 'exefs/subsdk4').write_bytes(b'x'); reset(); rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff')
    (ext / 'atmosphere/contents' / TID / 'exefs/subsdk4').write_bytes(orig)
    case('external copy without verified subsdk4 refused', rc == 2 and tree(sd) == t0)
    # restore on another card (volume id differs) refused before touching anything
    sd = make_sd(); reset(); t0 = tree(sd); run(*I, '-Sd', str(sd), '-ConsoleOff'); t1 = tree(sd)
    (sd / '.groove-mock-sd').write_bytes(b'other card')
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('restore on a different volume refused', rc == 2 and slot(sd).read_bytes() == probe)

    # interrupted install: state 'installing', partial probe in the slot
    sd = make_sd(); reset(); t0 = tree(sd)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff')
    st = json.loads((state / 'state.json').read_text(encoding='utf-8-sig')); st['phase'] = 'installing'
    (state / 'state.json').write_text(json.dumps(st)); slot(sd).write_bytes(probe[:12345])
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('partial copy without -Probe: refuse, untouched', rc == 2 and slot(sd).read_bytes() == probe[:12345])
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff', '-Probe', str(tmp / 'probe.nso'))
    case('partial copy rolled back with -Probe', rc == 0 and tree(sd) == t0)
    # slot replaced by something unknown
    sd = make_sd(); reset(); t0 = tree(sd); run(*I, '-Sd', str(sd), '-ConsoleOff'); slot(sd).write_bytes(b'NSO0unknown')
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('unknown slot content: refuse, untouched', rc == 2 and slot(sd).read_bytes() == b'NSO0unknown')
    # another tree changed while installed
    sd = make_sd(); reset(); t0 = tree(sd); run(*I, '-Sd', str(sd), '-ConsoleOff'); (sd / 'groove-diag/new.txt').write_bytes(b'x')
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('foreign change detected BEFORE restore, nothing touched', rc == 2 and (sd / 'groove-diag/new.txt').exists() and slot(sd).read_bytes() == probe and 'BEFORE' in out)
    # missing slot on restore (deleted before copy): restore recreates it
    sd = make_sd(); reset(); t0 = tree(sd); run(*I, '-Sd', str(sd), '-ConsoleOff'); slot(sd).unlink()
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('absent slot restored from backup', rc == 0 and tree(sd) == t0)
    # install whose replacement fails (exefs not writable): original stays, state removed, backup kept
    sd = make_sd(); reset(); t0 = tree(sd); ex = slot(sd).parent; os.chmod(ex, 0o555)
    rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff'); os.chmod(ex, 0o755)
    case('failed replacement rolls back to original', rc == 2 and tree(sd) == t0 and 'rolled back' in out
         and not (state / 'state.json').exists() and (state / 'subsdk4.original').read_bytes() == orig)
    # Collect plumbing with a fake collector
    kit = tmp / 'kit'; (kit / 'build').mkdir(parents=True); (kit / 'build/GrooveHT3.nso').write_bytes(probe); (kit / 'tools').mkdir()
    fake = tmp / 'fakepy'; fake.write_text('#!/bin/sh\n# args: script kit ip --out bin --json json\nprintf GRVPRB02 > "$5"; exit 3\n'); fake.chmod(0o755)
    reset(); rc, out = run('-Action', 'Collect', '-Kit', str(kit), '-Python', str(fake), '-Ip', '192.168.1.20')
    case('collect passes exit code and saves bin', rc == 3 and 'INCONCLUSIVE' in out and any(state.glob('probe_*.bin')))
    # ---- phase 3: -Profile AB (A/B module; groove-diag owned by GE-155)
    A = ['-Profile', 'AB', '-Action', 'Install', '-Module', str(tmp / 'ab.nso'), '-CompatReport', str(report), '-ExternalCopy', str(ext)]
    R = ['-Profile', 'AB', '-Action', 'Restore', '-ConsoleOff']
    sd = make_sd(); reset(); t0 = tree(sd)
    rc, out = run(*A, '-Sd', str(sd), '-ConsoleOff'); case('AB: groove-diag present at install refused, SD untouched', rc == 2 and tree(sd) == t0 and 'groove-diag' in out)
    sd = make_sd(diag=False, botbase=False); reset(); t0 = tree(sd)
    rc, out = run('-Profile', 'AB', '-Action', 'Install', '-Module', str(tmp / 'probe.nso'), '-CompatReport', str(report), '-ExternalCopy', str(ext), '-Sd', str(sd), '-ConsoleOff')
    case('AB: probe NSO refused as A/B module', rc == 2 and tree(sd) == t0)
    rc, out = run(*A, '-Sd', str(sd), '-ConsoleOff'); t1 = tree(sd)
    changed = {k for k in set(t0) | set(t1) if t0.get(k) != t1.get(k)}
    st = json.loads((state / 'state.json').read_text(encoding='utf-8-sig'))
    case('AB: install (no sys-botbase needed) replaces only subsdk4, original backed up',
         rc == 0 and changed == {'atmosphere/contents/%s/exefs/subsdk4' % TID} and slot(sd).read_bytes() == ab
         and (state / 'subsdk4.original').read_bytes() == orig and st['profile'] == 'AB' and st['probe_sha256'] == sha(ab))
    rc, out = run('-Profile', 'AB', '-Action', 'Status', '-Sd', str(sd)); case('AB: status shows A/B MODULE', rc == 0 and '(A/B MODULE)' in out)
    rc, out = run('-Profile', 'AB', '-Action', 'Collect', '-Kit', str(kit), '-Python', str(fake), '-Ip', '192.168.1.20'); case('AB: collect refused', rc == 2)
    # GE-155 diag-install creates groove-diag; the game writes logs
    (sd / 'groove-diag/log').mkdir(parents=True); (sd / 'groove-diag/log/ht3.log').write_bytes(b'log'); t2 = tree(sd)
    rc, out = run(*R, '-Sd', str(sd)); case('AB: restore refused while groove-diag present, nothing changed', rc == 2 and tree(sd) == t2 and 'diag-uninstall' in out)
    rc, out = run('-Action', 'Restore', '-ConsoleOff', '-Sd', str(sd)); case('AB: restore with the wrong profile refused', rc == 2 and tree(sd) == t2)
    shutil.rmtree(sd / 'groove-diag')  # GE-155 diag-uninstall
    (sd / 'groove/stages/a.gtl').write_bytes(b'changed'); t3 = tree(sd)
    rc, out = run(*R, '-Sd', str(sd)); case('AB: inventory change refused before restore', rc == 2 and tree(sd) == t3 and 'BEFORE' in out)
    (sd / 'groove/stages/a.gtl').write_bytes(b'gtl')
    rc, out = run(*R, '-Sd', str(sd)); case('AB: restore byte-identical after diag-uninstall', rc == 0 and tree(sd) == t0 and (state / 'subsdk4.original').exists())
    sd = make_sd(diag=False); reset(); t0 = tree(sd); run(*A, '-Sd', str(sd), '-ConsoleOff')
    st = json.loads((state / 'state.json').read_text(encoding='utf-8-sig')); st['phase'] = 'installing'
    (state / 'state.json').write_text(json.dumps(st)); slot(sd).write_bytes(ab[:9999])
    rc, out = run(*R, '-Sd', str(sd)); case('AB: partial copy without -Module refused, untouched', rc == 2 and slot(sd).read_bytes() == ab[:9999])
    rc, out = run(*R, '-Module', str(tmp / 'ab.nso'), '-Sd', str(sd)); case('AB: partial copy rolled back with -Module', rc == 0 and tree(sd) == t0)
    src = PS1.read_text()
    case('AB: separate default state folder (phase-2 backup kept)', "'phase3-ab'" in src and "'phase2-ram'" in src)
    case('full reviewed original SHA pinned (no prefix match)', 'OriginalPrefix' not in src and "-like" not in src)
    lines = src.splitlines()
    case('no recursive delete; directories only created under -StateDir',
         not any('Remove-Item' in l and 'Recurse' in l for l in lines) and
         all('$StateDir' in l for l in lines if 'New-Item' in l or 'CreateDirectory' in l) and
         all('$State' in l for l in lines if 'Remove-Item' in l))
    shutil.rmtree(tmp)
    bad = [n for n, ok in results if not ok]
    print('%d/%d mock-SD cases passed' % (len(results) - len(bad), len(results)))
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'pwsh')
