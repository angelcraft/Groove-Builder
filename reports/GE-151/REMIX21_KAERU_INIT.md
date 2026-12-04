# t191u — Honeybee Remix 21: KAERU frogs drawn mid-screen, switch/scene init, PUTILABO/CARS/HURDLE

Branch `grok/remix21-kaeru-init`, based on `bde9874` (head of `grok/engine-b2-integration` / PR #9 with
Codex's Honeybee D work). Codex's `76055d9` could not be found (GitHub returns 422, it isn't in any local
clone or mail), so coordination was against `bde9874`. No Codex/Gemini branch was touched, nothing was merged
from main, and B2, NPDM, saves, audio and the validated NSO were not modified.

Evidence comes from the retail `main` (private, not committed; the `re_main.img` copy differs from retail and
was not used). Static disassembly was cross-checked by emulating the cue threads (frog n = 2..5, tadpole n =
2..4) with the existing `allgames` scene tracer, with KAERU built by its scene builder `0x1B6B30`.

## 1. Root cause: the RHRE→native argument is off by one

`KAERU::frog` `0x1B8DB0(scene, th, a)` reads only `w2` (= a):

| step | native behaviour (retail) |
|---|---|
| `[sp+0x14] = (4-a)*480` | the thread waits this long, then one more beat, before the first entry |
| hops | a+1 `ground<k>` entries, one per beat, k = 4-a … 3 |
| anim | `K03` for a=2, `K02` for a=3, `K01` otherwise (`"%s_IN%s%d"`) |
| attach | thread `0x1B8A30` → `0x1B7570(scene, anim, "ground<4-a>")` → `0x4F3B30` (actor) + `0x4FC5D0([scene+0x4778], locator, actor)` |
| input | `0x12F0F0` registers the launch at call+5 beats **for every a** |

Emulation trace (tick 0 = call):

```
n=2  1440 "ground%d" 2  … input 960+1440 = 2400
n=3   960 "ground%d" 1  … input 2400
n=4   480 "ground%d" 0  … input 2400
n=5     0 "ground%d" -1 … input -480+2880 = 2400      <- delay (4-5)*480 < 0, locator "ground-1"
```

`groove_rhre.py` and `gtf.py` sent RHRE `frogN` as `a = N`. For `frog5` that is a=5: the delay is negative and
the locator `ground-1` doesn't exist, so `0x4FC5D0` attaches nothing and the actor is drawn at the layout
origin, which is **mid-screen**, until the first valid hop. `frog3`/`frog4` used a valid locator but the wrong
frog (`K02`/`K01` instead of `K03`/`K02`) and one extra hop that started a beat early. Because the input
stays at call+5 for every a, the v0.3 calibration (which measured only the input tick) could not detect the
error. Native domain across the 19 remixes: frog a ∈ {2, 3, 4} (`[4,0]`×7, `[4,1]`×4, `[3,0]`×2, `[2,0]`×1;
a1 is not read), tadpole a = 3 only. **No native remix uses a = 5.**

## 2. Real lead times (pattern beat p = RHRE pattern start)

| RHRE | native | call | first visible | launch input | RHRE rocket |
|---|---|---|---|---|---|
| frog3 | 0x1B8DB0(2) | p−3 | p (ground2, K03) | p+2 | p+2 |
| frog4 | 0x1B8DB0(3) | p−2 | p (ground1, K02) | p+3 | p+3 |
| frog5 | 0x1B8DB0(4) | p−1 | p (ground0, K01) | p+4 | p+4 |
| tadpole3 | 0x1B8F70(2) | p−3.5 | p | p+2 | p+2 |
| tadpole4 | 0x1B8F70(3) | p−2.5 | p | p+3 | p+3 |
| tadpole5 | 0x1B8F70(4) | p−1.5 | p | p+4 | p+4 |

The tadpole `0x1B8F70` is the same thread body with `K04` and +240 ticks (input at call+5.5); its second
argument is not read. The only difference that can't be fixed is the native tadpole's first croak, at rocket−2
(RHRE `tadpoleCroak1` is at −1.5). The converter warns about it.

With a = N−1 the first visible frame, every hop and the launch match the RHRE pattern beat by beat. **No
RHRE cue was moved**: the call offsets (−3/−2/−1, the native call+5 lead) are the ones from before. Only the
native argument changed.

## 3. RHRE → native mapping fixes

* `tools/groove_rhre.py`: `frog3/4/5` → a = 2/3/4. `tadpole3/4/5` are now supported (→ `0x1B8F70` a = 2/3/4).
  Only `fgFrog` (decoration) stays unsupported.
* `tools/gtf.py`: same mapping for the short names. `frog2` was removed (a = 1, outside the native domain).
  `tadpole3/5` were added. The `hurdleAlt` alias became `scenery` (HURDLE `0x1B24D0`). The new
  `tools/gen_gtf_cues.py` regenerates `engine/src/gtf_cues.hpp` from that table (`--check` in the tests).
  It was byte-identical to the old header before the change.
* `tools/engine_contract.json` → `engine/src/cue_validation.hpp`: `KAERU 0x1B8DB0 (5,0,0,0)` was removed from
  the validated domain and moved to `blocked_profiles` with the reason. So were `0x1B8F70 (5,0,0,0)` and the
  new tadpole a = 2/4, which are emulated, not native. A GTLM with `X … KAERU 0x1B8DB0 5` (e.g. from a "gtl: X"
  subtitle) is now rejected by the converter, the compiler and the engine.
* `tests/emulation/b2int.py`: the B (`KAERU.frog3`) oracle is now (2,0,0,0). `OLD_FROG3` covers NSOs built
  before this change.

## 4. Scene init during minigame switches

* The styled switch K0/K1/K2 (`0x3B86F0/0x3B8770/0x3BE7D0`) → `0x4D7CE0`: waits on ctrl+0x3A5C, `0x4DA770`
  (out), `0x4DA070(stage, th, slot, 1, sub)` → `0x4D9F60`. With sub = 2 it **turns off the new scene's input**
  until the transition thread `0x4D7EA0` calls `0x12A980(scene, 1)` when it ends.
* The native REMIX_21 director always switches at least translen before the first call. Measured
  switch → first-call gaps: KAERU 1680, PUTILABO 960, CARS 1440, HURDLE 2400 ticks.
* No KAERU-specific init exists: the builder `0x1B6B30` creates the ground/wave locators, and the frog
  appears only through its cue. The mid-screen frog isn't missing init. It's the a = 5 case above.
* Fix (converter): automatic switches go at `min(first call, first visible − translen)` (never before the
  previous game's last hit). An explicit `gameChange` is kept and only gets a warning if it leaves less than
  translen. This moves only W lines, not cues.
* Open items (documented, not emulated): R21 calls `0x4DA420(stage, 2)` and `0x4DA400(stage, slot, v)`
  (slot+0x10, a render flag read in `0x4DA770`) on some switches. The engine leaves these calls out, and they
  are never called for KAERU. The cut switch `0x4D7B40` waits internally, which is why the older director
  timings weren't trusted.

## 5. PUTILABO / CARS / HURDLE

* **HURDLE: equivalent bug found.** `0x1B24D0(scene, th)` launches `0x1B21D0`, which pre-places the near/far
  FLOWER scenery. The native remixes (R03, R19, R21) call it as soon as they enter HURDLE, and the converter
  didn't emit it, so Hop & Slide started with an empty track. Now `X <switch> HURDLE 0x1B24D0 2 0 0 0 init`
  is emitted on every entry (tick 0 if HURDLE is the first game). The arguments aren't read, and the contract
  only accepts (2,0,0,0). Not yet supported: `0x1B17E0(scene, mode)` (FlowerSwing / FlowerBig, +0x3D14, via
  `0x1B1740`). Its signature doesn't fit `CueCall(scene, th, …)`, so it needs its own engine kind.
* **PUTILABO**: `0x20BF90/0x20C190` start ENTER_A on the fixed locator `target` at call+0, the SE at +5 and the
  input at +8, which matches RHRE `softGrow/hardGrow` (call −5). There's no locator bug. A `softPop` that isn't
  at grow+3 can't be reproduced, so the converter now warns about it.
* **CARS**: `0x1601D0/0x1608F0` timing and arguments match RHRE and the native domain. No locator bug.

## 6. Tests

* `tools/test_kaeru_mapping.py` (in the `unittest discover` of `run_engine_tests.py`), 51 checks: mapping and
  native timing of frog/tadpole 3/4/5, a reproduction of a = 5 → `ground-1`, contract and headers up to date,
  `gtf.py` table within the contract, HURDLE init, switch lead ≥ translen, and the softPop warning. Against
  the base `bde9874`, 22 checks **fail**. On this branch they all pass.
* `python3 tools/run_engine_tests.py`: everything passes (gtf 19 ok, b2_owner, V0 loader/native/persistence,
  ASan/UBSan).

## 7. Still needs a physical test (needs an authorized build/kit, not done)

1. frog3/4/5 enter from off-screen (no frog mid-screen) and launch on the RHRE rocket.
2. tadpole a = 2/4 (emulated only, not native: GE-154 review).
3. Hop & Slide with the FLOWER scenery after the switch.
4. The new scene's input turns on before the first input after an automatic switch.
5. The B diag/Remix C packages compiled with the new NSO now call frog3 with a = 2. The validated NSO and
   packages still use a = 3, which is a frog4 shape and still valid.
