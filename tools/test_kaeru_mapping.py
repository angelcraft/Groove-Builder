#!/usr/bin/env python3
"""t191u / GE-151 regression tests: Ribbit Rocket (KAERU) frog/tadpole mapping, scene-entry init and
automatic switch lead in groove_rhre.py rhre2gtlm, plus GTF/engine-contract parity.

Bug reproduced: RHRE frog5 was emitted as native KAERU 0x1B8DB0(5): the native frog thread delays
(4-a)*480 ticks (= -480) and attaches to locator "ground<4-a>" (= "ground-1", missing), so the frog is
drawn unattached in the middle of the screen. frog3/frog4 were one hop too many (wrong frog type).
Stdlib only; no game data. Run: python3 tools/test_kaeru_mapping.py
"""
import json, os, re, subprocess, sys, tempfile, unittest
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import groove_rhre as gr  # noqa: E402
import gtf  # noqa: E402

TPB = 480
# Native thread model of 0x1B8DB0 / 0x1B8F70 (reports/GE-151/REMIX21_KAERU_INIT.md, retail disassembly +
# emulation trace): the frog thread waits (4-a)*480 (+240 tadpole) and one more beat, then plays
# "<K0x>_IN..." on locator "ground<4-a>"; the launch input is registered for call+5 (+0.5 tadpole).
def native_frog(a, tadpole=False):
    delay = (5 - a) * TPB + (240 if tadpole else 0)
    return dict(delay=delay, locator='ground%d' % (4 - a), hops=a + 1, input=5 * TPB + (240 if tadpole else 0))

def convert(entities, extra_args=()):
    d = tempfile.mkdtemp(prefix='t191_')
    rj = os.path.join(d, 'remix.json'); out = os.path.join(d, 'out.gtl')
    json.dump({'entities': entities}, open(rj, 'w'))
    p = subprocess.run([sys.executable, os.path.join(HERE, 'groove_rhre.py'), 'rhre2gtlm', rj, '-o', out, '--sfxdb', d] + list(extra_args),
                       capture_output=True, text=True)
    txt = open(out).read() if os.path.exists(out) else ''
    return p.returncode, txt, p.stdout + p.stderr

def xlines(txt):
    r = []
    for l in txt.splitlines():
        k = l.split()
        if k and k[0] == 'X': r.append((int(k[1]), k[2], int(k[3], 16), [int(x) for x in k[4:8] if re.fullmatch(r'-?\d+', x)]))
    return r

def wlines(txt):
    return [(int(l.split()[1]), l.split()[2]) for l in txt.splitlines() if l.startswith('W ')]

E_ = lambda dm, b: {'datamodel': dm, 'beat': b}
fails = 0
def check(name, cond, info=''):
    global fails
    print(('  OK  ' if cond else '  FALLO  ') + name + ('' if cond else '  ' + str(info)))
    if not cond: fails += 1

def run_all():
    global fails
    fails = 0
    print('t191u KAERU / scene-init tests')
    # 1. pattern mapping: RHRE frogN / tadpoleN at pattern beat p -> native a = N-1, call p-(N... )
    P = 40.0
    cases = [('frog3', 0x1B8DB0, 2, -3.0, 2.0), ('frog4', 0x1B8DB0, 3, -2.0, 3.0), ('frog5', 0x1B8DB0, 4, -1.0, 4.0),
             ('tadpole3', 0x1B8F70, 2, -3.5, 2.0), ('tadpole4', 0x1B8F70, 3, -2.5, 3.0), ('tadpole5', 0x1B8F70, 4, -1.5, 4.0)]
    for n, fn, a, call, rocket in cases:
        rc, txt, log = convert([E_('ribbitRocket_' + n, P)])
        xs = [x for x in xlines(txt) if x[1] == 'KAERU']
        ok = rc == 0 and len(xs) == 1 and xs[0][2] == fn and xs[0][3][0] == a and xs[0][0] == int((P + call) * TPB)
        check('%s -> KAERU 0x%X(%d) en p%+g' % (n, fn, a, call), ok, (rc, xs, log[-300:]))
        if ok:
            m = native_frog(a, n.startswith('tadpole'))
            first_vis = xs[0][0] + m['delay']; hit = xs[0][0] + m['input']
            check('  %s: locator %s existe (ground0..2)' % (n, m['locator']), m['locator'] in ('ground0', 'ground1', 'ground2'))
            check('  %s: primer frame visible = pulso del patron' % n, first_vis == int(P * TPB), (first_vis, P * TPB))
            check('  %s: golpe = rocket del RHRE (p+%g)' % (n, rocket), hit == int((P + rocket) * TPB), (hit,))
            check('  %s: sin aviso "no soportado"' % n, 'no soportado' not in log.lower() and 'unsupported' not in log.lower(), log[-200:])

    # 2. old mapping reproduced: a = N would give locator ground-1 for frog5
    check('repro bug: a=5 -> locator ground-1 y retardo negativo', native_frog(5)['locator'] == 'ground-1' and (4 - 5) * TPB < 0)

    # 3. engine contract: 0x1B8DB0(5) and 0x1B8F70(5) blocked; tadpole 2/4 accepted; hpp regenerated
    c = json.load(open(os.path.join(ROOT, 'tools', 'engine_contract.json')))
    ca = c['cue_args']
    check('contrato: KAERU 0x1B8DB0 = {2,3,4,(4,1)} sin 5', [5, 0, 0, 0] not in ca['KAERU:0x1B8DB0'] and [2, 0, 0, 0] in ca['KAERU:0x1B8DB0'])
    check('contrato: KAERU 0x1B8F70 admite 2/3/4', all([a, 0, 0, 0] in ca['KAERU:0x1B8F70'] for a in (2, 3, 4)))
    bl = {(b['cue'], tuple(b['args'])) for b in c['blocked_profiles']}
    check('contrato: (5,0,0,0) bloqueado para rana y renacuajo', ('KAERU:0x1B8DB0', (5, 0, 0, 0)) in bl and ('KAERU:0x1B8F70', (5, 0, 0, 0)) in bl)
    hpp = open(os.path.join(ROOT, 'engine', 'src', 'cue_validation.hpp')).read()
    check('cue_validation.hpp sin {"KAERU",0x1B8DB0,{5,0,0,0}}', '{"KAERU",0x1B8DB0,{5,0,0,0}}' not in hpp)
    for tool in ('generate_engine_contract.py', 'gen_gtf_cues.py'):
        p = subprocess.run([sys.executable, os.path.join(HERE, tool), '--check'], capture_output=True, text=True)
        check('%s --check (cabecera al dia)' % tool, p.returncode == 0, p.stdout + p.stderr)

    # 4. GTF cue table: frog3/4/5 and tadpole3/4/5 use a = N-1 and all args are inside the contract
    rows = {r[0]: r for r in gtf._CUE_ROWS}
    for n, fn, a, _, _ in cases:
        r = rows.get(n)
        check('gtf.py %s = 0x%X [%d]' % (n, fn, a), r is not None and r[2] == fn and r[3][0] == a, r)
    check('gtf.py: frog2 ya no existe (seria a=1, fuera del dominio nativo)', 'frog2' not in rows)
    for r in gtf._CUE_ROWS:
        key = '%s:0x%X' % (r[1], r[2]); args = (list(r[3]) + [0, 0, 0, 0])[:4]
        if key in ca and args not in ca[key]:
            check('gtf.py %s dentro del contrato' % r[0], False, (key, args))

    # 5. HURDLE scene init emitted on entry, PUTILABO softPop check, switch lead >= translen
    ents = [E_('ribbitRocket_frog3', 8.0), E_('hopNSlide_hop', 30.0), E_('popDontDrop_softGrow', 50.0), E_('popDontDrop_softPop', 52.0)]
    rc, txt, log = convert(ents)
    xs = xlines(txt); ws = wlines(txt)
    hs = [w for w in ws if w[1] == 'HURDLE']
    init = [x for x in xs if x[1] == 'HURDLE' and x[2] == 0x1B24D0]
    check('HURDLE: 0x1B24D0(2) emitido en el tick del cambio', rc == 0 and len(hs) == 1 and len(init) == 1 and init[0][0] == hs[0][0] and init[0][3][0] == 2, (rc, hs, init, log[-300:]))
    hop = [x for x in xs if x[2] == 0x1B1FC0]
    check('HURDLE: el init va antes que el primer salto', bool(init and hop and init[0][0] <= hop[0][0]))
    translen = int(re.search(r'^translen (\d+)', txt, re.M).group(1))
    for g, first_vis in (('HURDLE', 30.0), ('PUTILABO', 50.0)):
        w = [t for t, gg in ws if gg == g]
        check('%s: cambio automatico >= translen antes del primer cue visible' % g, w and int(first_vis * TPB) - w[0] >= translen, (w, translen))
    check('PUTILABO: aviso por softPop fuera de +3', 'softPop en beat 52' in log, log[-400:])
    rc, txt, log = convert([E_('ribbitRocket_frog3', 8.0), E_('popDontDrop_softGrow', 30.0), E_('popDontDrop_softPop', 33.0)])
    check('PUTILABO: sin aviso con softPop en +3', 'softPop en beat' not in log, log[-300:])
    rc, txt, log = convert([E_('hopNSlide_hop', 10.0)])
    xs = xlines(txt)
    check('HURDLE como primer juego: init en tick 0', any(x[0] == 0 and x[2] == 0x1B24D0 for x in xs), xs)

    print('\n%d fallos' % fails)
    return fails


class KaeruMappingTest(unittest.TestCase):
    def test_t191u(self):
        self.assertEqual(run_all(), 0)


if __name__ == '__main__':
    sys.exit(1 if run_all() else 0)
