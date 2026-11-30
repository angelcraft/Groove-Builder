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
    script.write_text(re.sub(r"\$ProbeSha = '[0-9a-f]{64}'", "$ProbeSha = '%s'" % sha(probe), src0))
    (tmp / 'probe.nso').write_bytes(probe)
    report = tmp / 'compat_report.json'

    def make_sd(botbase=True, original=orig):
        sd = tmp / 'sd'
        if sd.exists(): shutil.rmtree(sd)
        ex = sd / 'atmosphere/contents' / TID / 'exefs'; ex.mkdir(parents=True)
        (sd / 'Nintendo').mkdir(); (sd / '.groove-mock-sd').write_bytes(b'')
        (ex / 'main.npdm').write_bytes(b'npdm'); (ex / 'subsdk4').write_bytes(original); (ex / 'subsdk5').write_bytes(b'orochi')
        (sd / 'atmosphere/exefs_patches/groove').mkdir(parents=True); (sd / 'atmosphere/exefs_patches/groove/x.ips').write_bytes(b'PATCH')
        (sd / 'groove/stages').mkdir(parents=True); (sd / 'groove/stages/a.gtl').write_bytes(b'gtl')
        (sd / 'groove-diag').mkdir(); (sd / 'groove-diag/profile.txt').write_bytes(b'groove-diag/1\n')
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

    report.write_text(json.dumps({'modules': {'subsdk4': {'sha256': 'db172f3c' + sha(orig)[8:]}}}))
    # the reviewed hash must have the reviewed prefix: craft an orig with that prefix is infeasible; patch the prefix
    script.write_text(script.read_text().replace("$OriginalPrefix = 'db172f3c'", "$OriginalPrefix = '%s'" % sha(orig)[:8]))
    report.write_text(json.dumps({'modules': {'subsdk4': {'sha256': sha(orig)}}}))
    slot = lambda sd: sd / 'atmosphere/contents' / TID / 'exefs/subsdk4'
    I = ['-Action', 'Install', '-Probe', str(tmp / 'probe.nso'), '-CompatReport', str(report)]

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
    rc, out = run('-Action', 'Install', '-Probe', str(tmp / 'bad.nso'), '-CompatReport', str(report), '-Sd', str(sd), '-ConsoleOff')
    case('wrong probe refused', rc == 2 and tree(sd) == t0)
    os.remove(sd / '.groove-mock-sd'); rc, out = run(*I, '-Sd', str(sd), '-ConsoleOff')
    case('volume check (no marker) refused', rc == 2)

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
    rc, out = run('-Action', 'Restore', '-Sd', str(sd), '-ConsoleOff'); case('foreign change in groove-diag detected, not deleted', rc == 2 and (sd / 'groove-diag/new.txt').exists() and slot(sd).read_bytes() == orig)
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
    src = PS1.read_text()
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
