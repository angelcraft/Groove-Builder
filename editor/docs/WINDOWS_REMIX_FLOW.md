# Windows remix workflow verification

Verified on Windows with installed Chrome, Node 24 and Playwright.
The test used a fresh, isolated browser context at localhost:4173.

1. Open Stage and load the owner's local SPR and PNG in the pose inspector.
2. Open GTF / GTL, replace the source with the synthetic example below,
   and apply it to the timeline.
3. Import a generated one-second 440 Hz mono WAV.
4. Press Play, wait, verify that the transport offers Pause, then pause.
5. Download the Authoring .groove.
6. Reload the page, import the downloaded authoring project and return to GTF.
7. Verify that its title and imported music track reappear.
8. Export Runtime .groove and confirm the dialog about omitted authoring media.
9. Validate the downloaded runtime package with GE-155 at 4ef9746.

```text
title "Windows RING Check"
first RING
start 0
results exit
end 16
finish 20
hoop
rest 4
hoop
```

The complete browser flow passed with zero uncaught page errors.
Authoring contains manifest.json, timeline.gtf, timeline.gtl and
audio/test-tone.wav. Runtime contains manifest.json and timeline.gtf.
The UUID matches between the reopened authoring project and runtime export.
GE-155 accepted the runtime package. The locally loaded original SPR and
PNG appear in neither archive.

Playback was exercised in headless Chrome. Physical speaker output and
audio latency were not measured. This confirms the decode/transport
workflow, not acoustic synchronization.

## Stage integration dependency

GE-154 comment 7281821511 requests the main RING stage to share the sampler,
local storage, timeline clock and playalong input. The existing inspector
remains diagnostic. Native raster origin, hierarchy and SceneRing time
units are still awaiting PR #10 evidence requested in comment 7281714984.
No newer transform result was available during this verification.

The editor currently exposes timeline editing, music playback, playalong
judgment, authoring save/reimport and GE-155 runtime export.
Faithful original RING stage composition, actor-specific jump offsets,
hoop and bubble composition and automatic native cue timing remain pending.
