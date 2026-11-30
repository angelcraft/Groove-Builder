# SPR composition — 864e7ba integration (Windows, 2026-11-30)

Branch: gemini/visual-editor / PR #7, based on ffe02f0 (contains 10bbbec).
Research: PR #10, 864e7ba and PR #7 comment 7285673667.

## Implemented

The inspector projects the centred quads and unchanged atlas UV rectangles
from the original SPR through the shared native T*R*S matrix. It preserves
the group list order and removes duplicate links to identical channel/key pairs.
The camera fits the union of every reachable key and loop in a named animation,
so the camera stays fixed during stepping. This changes only the diagnostic
viewport; it does not change any sprite or parent node transform.

Layer isolation, quad outlines, numeric vertices/UV, atlas alpha counts and
a checkerboard are available under Stage & Intro > Original SPR pose inspector.
The SPR/PNG pair still persists locally in IndexedDB. Original pixels are neither
bundled nor exported. Stage's main game renderer is not certified by this change.

## Local observations (private original files)

- Atlas: RGBA 3360 x 816. Transparency survives PNG decode and canvas drawing.
- Rect 37: UV (2175,393,278,298); alpha range 0..255; 31,153 alpha-zero pixels;
  nonzero-alpha bbox inside the crop: (1,62) to (277,297), exclusive right/bottom.
  It is an opaque white body with transparent padding, not an absent sprite.
- Group 55: rects 47,38,37,46 in file order. Rect 38 is occluded by the later
  body under the current identity-parent, source-over diagnostic projection.
- All quads at t=0,6,12,16,20,38 fit the previous fixed canvas mapping too.
  Clipping is not the cause of the observed separation.
- New whole-animation bounds: x -162.08599055..162.08599055,
  y -25.53522538..351.99998474 (unmodified SPR coordinates).
- Chrome visual inspection still shows separated feet and a blank body.
  **A correct complete Jump character is NOT established.**
- main.img SHA-256 remains
  87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722;
  it was reused, not regenerated. Original SPR relocation/name/accessors pass.

## Reproduce

From editor/:

```powershell
node --import tsx --test tests/nativeSpr.test.ts tests/sprMatrix.test.ts tests/sprGeometry.test.ts
npm run typecheck
npm run build
npm run preview
```

Ten tests include all 59 layer vectors across the twelve public PR #10 poses,
UV correspondence, duplicate links, a rotated synthetic part, whole-chain
canvas bounds and drawImage source/destination mapping. Numeric fixtures come
only from the public sanitized research report; no texture pixels are included.
These validate the identity-parent oracle, not the live scene's final winding.

Use the owner's local SPR and decoded PNG. Select Jump, step 0,6,12,16,20,38,
enable Quad outlines and isolate channel 83 / layer 2 / rect 37. Reload to verify
local persistence. Never upload those inputs or captures.

For PR #10's harness at 864e7ba, with lz4/unicorn installed and GE_MAIN_IMG pointing
to the existing private image:

```powershell
python tests/emulation/test_spr_harness.py
python tests/emulation/spr_harness.py $env:GE_MAIN_IMG --spr C:\private\main.spr --times 0,6,12,16,20,38 -o C:\private\jump.json
```

Native harness: 15/15 passed. Editor types and production/PWA build passed.
General editor suite: 15/15 passed, including differential parity with the
Python parser fetched from ff2adc2. The newly exported runtime package was
accepted by the pinned GE-155 4ef9746 validator; its ZIP contains only
manifest.json and timeline.gtf. Authoring contains the synthetic test WAV,
not the local SPR/atlas.
The full pinned GE-155 corpus also passed in TS and Python: 3 valid,
113 invalid with matching error codes, four runtime exports accepted and
the authoring profile correctly rejected for installation.
Headless Chrome loaded original assets, isolated the body, stepped six samples,
checked canvas transparency and restored the saved pair after reload.
The create/music playback/save/reopen/authoring+runtime export UI flow also passed.
This is browser playback-state validation, not a physical speaker measurement.

Offline reload did NOT pass in this Chrome environment. Fetching /sw.js from
Chrome returned an AdGuard content-script worker (v3.3.1), whereas a direct
Node HTTP fetch returned the generated Workbox worker. Chrome's only cache
was adguard-sw-cache-state, and offline reload failed with net::ERR_FAILED.
No browser/filter settings were changed. The production PWA builds, but offline
operation on this Windows configuration is not certified by this test.

## Required native evidence

Requested in PR #10 comment 7285906169: intercept the downstream vfunc 0xA8,
pair the actual emitted vertices and UV, and trace camera/projection, effective
layer depth/order/blending and parent matrices/pointers for the same live Jump
actor. The current math harness uses identity parents. No dummy (0,150) parent,
global Y flip, reversed list, invented FPS or private resource publication was used.
