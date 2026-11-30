# Original SPR pose inspector

The Stage preview includes a local SPR and PNG loader. Files stay in memory.
Select Jump and advance in original SPR time units. The sampler follows
the 27-pointer directory, named links, channels, keyframes, groups and parts
documented by PR #10 at 608ddc8. Keyframes hold their group for their stored
duration. Channels stop, chain or loop according to their next-channel index.
The dummy rectangle is retained in the parsed graph and omitted from rasterization.
Other negative rectangles produce an explicit error.

On the owner's RING file the browser sampler follows visible Jump channels
83, 81 and 82 at times 0, 12 and 20. At 38 it returns to the first key of
channel 82. The duplicate name links resolve to the same channel and key,
so the inspector renders that pose once.

The canvas uses raw part translation, rotation and scale fields, with an
experimental centered raster origin. Exact pivot placement, orientation,
remaining sprite words and runtime child composition need native tracing.
This inspector is a pose reconstruction under those assumptions.

The optional units-per-beat field synchronizes the inspector to the latest
RING.hoop cue and timeline seeking. It is empty initially because the
SceneRing dt conversion has not been established. Calibration is explicit.
It does not implement the five actors' individual jump offsets or bubble masks.

## Local validation

Typecheck, production build, and two synthetic sampler tests passed on Windows.
PR #10's Python host tests passed eight cases, with the native case skipped.
The local retail NSO matches the handoff SHA-256 starting 494c35e7.
Flattening with the pinned tool produces a different image hash starting
87e4650a, so the expected-image native harness could not run.
The discrepancy is reported in PR #10 comment 7281405353.

Original SPR, TEX, PNG, executable, image and reports remain outside the checkout.
Do not copy them to public or src/assets.
