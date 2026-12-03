"""Expected observe-only result with the owner's Orochi Recorder (subsdk1) installed BEFORE the observer.

Executes the linked observer hkMain (same pinned harness as check_observe_arm64.py) against a synthetic main whose
93 signature words are the retail values, then applies the Recorder's Hakkun trampolines (one B imm26 on the first
word, second word untouched) at the six signed functions it hooks (offsets from the source review of Orochi
a190d14, reports/GE-151/OROCHI_RECORDER_REVIEW.md; the owner's session headers report all six installed).
Prints the exact tuple the phase-1b reader must accept as "expected", so a status 3 is not mistaken for corruption
and an unexpected mismatch is not hidden. No game bytes: signature words come from engine/src/sigs.hpp."""
import re, struct, sys
from pathlib import Path
from check_observe_arm64 import Module, GAME
# (offset, signature name, Recorder hook) – intersection of the 93 observer signatures with Recorder a190d14 sites
RECORDER_SIGNED = [(0x514D70, "wait", "waitHook"), (0x139140, "playBgm", "bgmHook"), (0x5153A0, "appendThread", "appendThreadHook"),
                   (0x217960, "hoop", "gameplayHook54"), (0x4D9DC0, "queuePreload", "subSceneHook"), (0x4DAA70, "getScene", "cuesHook")]

def b_to(src, dst): return 0x14000000 | (((dst - src) >> 2) & 0x3FFFFFF)

def run(elf):
    m = Module(elf)
    report = m.symbols['groove_observation']; count = m.symbols['_ZN2hk2roL11sNumModulesE']
    main = m.symbols['_ZN2hk2roL8sModulesE'] + 96; bid = GAME + 0x1000000
    rows = re.findall(r'\{"([^"]+)", (0x\w+), (0x\w+), (0x\w+), (?:true|false)\}', (Path(__file__).resolve().parents[1] / 'engine/src/sigs.hpp').read_text())
    order = [int(o, 16) for _, o, _, _ in rows]
    assert len(rows) == 93
    assert {o for o, _, _ in RECORDER_SIGNED} <= set(order)
    m.i(count, 2); m.put(main + 8, struct.pack('<2Q', GAME, 0xa67000)); m.put(main + 88, struct.pack('<Q', bid))
    m.put(bid, bytes.fromhex('03ff4a3bec96bde3a2e37ce3aa4caa0cae8935a8'))
    def boot(patched):
        for _, o, a, b in rows: m.put(GAME + int(o, 16), struct.pack('<2I', int(a, 16), int(b, 16)))
        for o in patched: m.put(GAME + o, struct.pack('<I', b_to(GAME + o, GAME + o + 0x4000000 - 4)))   # +64 MiB, inside B range
        m.put(report, bytes(20)); m.call('hkMain'); return struct.unpack('<5I', m.read(report, 20))
    allsix = [o for o, _, _ in RECORDER_SIGNED]
    first = min(allsix, key=order.index)
    res = {"observer_first": boot([]), "recorder_first_full": boot(allsix),
           "recorder_first_detected4": boot([0x514D70, 0x139140, 0x217960, 0x4D9DC0])}
    assert res["observer_first"] == (1, 4, 93, 0, 0)
    assert res["recorder_first_full"] == (1, 3, 93, 6, first) and first == 0x514D70
    assert res["recorder_first_detected4"] == (1, 3, 93, 4, 0x514D70)
    for k, v in res.items(): print(f"{k}: version={v[0]} status={v[1]} checked={v[2]} mismatches={v[3]} first_mismatch={v[4]:#x}")
    print("expected with Recorder a190d14 (full install per headers): status 4 (observer first) or status 3, mismatches 6, first_mismatch 0x514d70 (Recorder first); anything else is unexpected")

if __name__ == '__main__':
    run(Path(sys.argv[1]))
