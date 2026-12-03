# Retail SPR native verification

Verified locally on Windows using PR #10 at b69f8a0 and its corrected
flatten tool and Unicorn harness.

- Input retail NSO matches SHA-256 494c35e74dae893615980134f8be7673779f8d4b9eb9601e0f1b130d5ee1870e.
- All decompressed segments match their NSO header hashes and pinned retail hashes.
- Flat image is 20,971,520 bytes with SHA-256 87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722.
- Harness passed 9 tests, including its native test.
- The original local RING SPR passed relocation, Jump lookup and native accessor checks.
- Browser sampler channels and raw part transforms match the PR10 host samples
  at six times, including the 83 to 81 to 82 chain. The samples themselves
  are calculated by the host sampler, not full native raster traces.

The parser now preserves rec20 object references per channel.
Resolution distinguishes local-node IDs, same-object indices, named-object
lookup indices and baked-object indices. Unknown modes stay unresolved.
Synthetic tests cover those modes, chain boundaries, loops and bad input.

These object references do not establish sprite matrix parents or pivots.
The raw part words remain available for future verified geometry handling.
Stage raster centering remains experimental. Native sprite origin, matrix
order and parent composition are requested in PR10 comment 7281714984,
with this verification follow-up also posted there.

SceneRing delivers one SPR unit per invocation. No relationship between
invocations, vsync and BPM has been measured. The editor retains manual
unit stepping and explicit units-per-beat calibration.

The flat image and original SPR/PNG remain outside the editor checkout.
The native verification JSON stays private. Only code and this summary
are published.
