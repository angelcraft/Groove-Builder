# Native SPR frame-reference pipeline — 2026-12-03

Base: editor 85fe996. Branch gemini/visual-editor only.
Research reused: PR #10 e027068/509102d, the existing Unicorn harness and
the original retail main.img. No engine branch, merge, installation or probe.

## What this implements

A game-independent draw-packet trace format, a private native capture tool,
a renderer-math comparator, and a frame-by-frame inspector. The contract is
accepted for the 24 Multi game identifiers; actual asset coverage is RING.
That is not a claim that the original scenes of all 24 games run already.

The normal Stage no longer substitutes manually drawn actors when an original
scene is unavailable. It shows a resources-pending message. The partial RING
original-sprite renderer and existing SPR inspector are retained, labeled as
diagnostic projection. Legacy drawing code remains isolated for existing
tests/compatibility, not used by the normal Stage when originals are absent.

## Native instruction execution vs unresolved raster

scripts/capture-native-spr.py uses the private retail image with mandatory
size/SHA checks. It does not regenerate or modify the image. It executes:

- original SPR relocation and animation-name lookup;
- original part T*R*S construction and mixed-slot world-composition block;
- original 0x4F5320 submission, singleton lookup and real renderer setters;
- real backend A8=0x50EAF0, including native quad/camera and UV matrix math;
- original 0x510A20 packet writes into the backend batch.

The native GPU-state installer at 0x5104B0 is an explicit stub. The trace
records that boundary. Sampling is the validated host hold-step sampler;
one original name link is selected explicitly. Intra-group submit ordering
follows the proven static 0x5001C0 reverse walk; child dispatch and live
cross-object ordering are not fabricated.

Packets retain original crop/index, local and world matrices, backend 4x4
draw/UV matrices and both color vectors. Camera, parent nodes, orientation
flag and state/color controls must be supplied with explicit provenance.
No scene camera or parent translation is guessed.

**This is a bounded draw-command reference, NOT a screenshot or complete
live-scene frame.** Actual unit-vertex/UV binding, real RING texture flag,
GPU blend/depth/alpha equations, viewport and final screen positions remain
unresolved. screenVertices is deliberately null; the schema rejects attempts
to pass invented final positions off as this producer's output. Geometric
half-extents are not evidence of final GPU winding.

## Local evidence

With the owner's original RING SPR and decoded atlas, explicit synthetic
comparison controls, and link 52:

- 6 samples (0,6,12,16,20,38) emitted 28 native backend packets.
- Two identical runs produced identical private JSON SHA-256 values.
- 39 samples (0..38 SPR units, not an asserted FPS) emitted 183 packets.
- Every local/world/draw/UV/color coefficient matched the editor comparator;
  maximum absolute difference in that run was 0.000007271766662597656.
- A separate fully synthetic SPR fixture uses a nonidentity projective
  matrix and color controls to test the full multiplication paths.
- Browser comparison checks all six frames against SHA-bound SPR/atlas.
  Loading a trace for a different atlas hash is rejected.

These controls are a reproducible mathematical experiment, not original
RING scene placement. No private trace, resource, executable or capture is
committed. The only checked-in trace fixture comes from the public synthetic
SPR generator and synthetic controls, without original game art/pose data.

## Reproduce in this local workspace

From editor/, the already prepared private files sit two levels above:

```powershell
$env:PYTHONPATH=(Resolve-Path ..\..\python-deps).Path
$times=(0..38)-join ','
python scripts/capture-native-spr.py --image ..\..\main.img --spr ..\..\original-main.spr --atlas ..\..\ring-extraction\atlas.png --context ..\..\native-trace-controls-private.json --harness-root ..\..\spre027 --animation Jump --link 52 --times $times --out ..\..\ring-jump-complete-private.json
```

Use the available Python 3 executable if python is not on PATH. The tool
requires the PR10 harness and unicorn. Output inside the repository is
rejected. For another owner's copy, supply its private paths; do not copy
resources or traces into Git. The prepared context is labeled
synthetic-controls and must not be used as evidence for original placement.
Recorded controls must come from original execution/setup, not visual fitting.

In Stage > Original SPR pose inspector > Native frame trace comparison,
load the private JSON. Frame selection compares the current local assets
and lists actual packet matrices/UV. There is no guessed screen-raster replay.

```powershell
$env:GE_LOCAL_SPR=(Resolve-Path ..\..\original-main.spr).Path
$env:GE_NATIVE_SPR_TRACE=(Resolve-Path ..\..\ring-native-frames-private.json).Path
node --import tsx --test tests/nativeSprTrace.test.ts tests/musicClock.test.ts tests/originalSprStage.test.ts
npm run typecheck
npm run build
npm run preview
```

Six focused cases pass with the private reference; without it the owner-only
case is explicitly skipped. General editor regression: 15/15 passed.
Browser check (playwright-core required separately):

```powershell
$env:GE_LOCAL_ATLAS=(Resolve-Path ..\..\ring-extraction\atlas.png).Path
node scripts/check-native-trace-browser.cjs
```

GE_PLAYWRIGHT_MODULE and GE_CHROME may select existing installations.
The check writes no screenshots or resource dumps.

## Preserved authoring/audio work

The earlier requested music work was kept as a tested checkpoint: playback
BPM is captured by the audio clock; changing BPM or offset rebases music,
metronome/cues and playhead at the current tick. Pause captures that tick
instead of the last animation frame. A newer import/clear invalidates older
decodes. Two focused tests cover retiming/pause/seek and decode races.

Existing import/waveform/BPM/offset and authoring music storage are reused.
No custom-audio runtime fields or resources were added. Native audio/BPM/
offset format is still under coordination in PR #9 comment 7377575341.
The fixed Custom Remix C reference was not altered.

## Next original-render evidence

Coordinate with PR10 (7377750945): recover the real unit geometry and UV
binding/shader, file-texture +0x198 value, camera/viewport, GPU state and live
parent/actor bindings. Only then add a separately scoped final-raster trace
and use it to certify a universal renderer. Do not repair feet with offsets,
flip the world without evidence, merge links 52/53, or publish private files.


## Native file-texture geometry, 2026-12-03

The existing bounded harness now executes 0x50FD70 up to GPU allocation and
0x50FE30 up to GPU allocation. All 300 batches use stride 24 bytes: XYZ float3,
UV float2, batch uint. In original buffer order the vertices are
(-1,+1,0)/(0,0), (-1,-1,0)/(0,1), (+1,+1,0)/(1,0), (+1,-1,0)/(1,1).
Indices are 0,1,2,2,1,3 plus 4*batch. File-loader call 0x50F0FC supplies w6=1;
constructor saves w6 and stores it at texture+198 (0x510D14). The existing A8
check proves flag1 gives +height/2, flag0 gives -height/2.

Stage uses this file-texture binding, then an explicitly Y-up to canvas Y-down
fit-view basis. No parent offset, pivot adjustment, or node displacement is
applied. The inspector uses the same geometry, while old identity-parent
research vectors remain unchanged under the diagnostic API mode.

Private verification: 39 existing Jump samples / 183 original backend packets,
all fit-view corners agree within 1e-4 after accounting for the capture's explicit
flag0 controls. All fit bounds contain all corners. Six Stage screenshots show
body, face and attached feet through jump/landing; screenshots remain local.
This verifies local composition, not the original live scene camera or raster.
Live actor identity, parents, projection/viewport, shader/blending and time rate
still require original-scene evidence. There is no named Idle in type_00.

Reproduce with existing check-spr-world-chain.py --image <private main.img>
--harness-root <PR10 harness checkout>. For the existing private 183-packet
trace, set GE_LOCAL_SPR, GE_NATIVE_SPR_TRACE, GE_EXPECTED_PACKETS=183, then run
node --import tsx --test tests/sprGeometry.test.ts. Without these variables the
private test is explicitly skipped; synthetic regression remains runnable.
