# SPR matrices from PR10 f60e5f5

The editor uses the confirmed native local T*R*S coefficients and centered
atlas pivot. Native multiply(A,B) returns B*A. The new matrix module also
accepts the explicit managerRoot, object128, object130, localObject,
object138, object88 chain and computes world quad vertices.

Synthetic tests verify noncommuting translation/rotation, scaled child
translation, centered quad vertices and nonfinite input rejection.
The inspector now uses the same local matrix implementation.

The world-chain API requires matrices supplied by a runtime trace.
It does not infer parents from rec20 or fill missing runtime transforms.
Current inspector rendering still lacks that trace and projection.
The original local Jump group55 was rasterized privately for inspection.
It still shows separated limb shapes and a blank body under local TRS.
A correct complete character has not been visually verified.

PR10 reports native TRS checks, not full world-quad/raster verification.
The requested follow-up is PR10 comment 7285028826, covering world matrices,
actor/link selection, painter order and UV orientation. No Y flip or
painter-order reversal has been introduced.

The current Linux environment has local atlas/SPR but does not have the
Windows private main.img. It was not regenerated. The Windows verification
of retail SHA 87e4650a and native 9/9 remains recorded in SPR_NATIVE_VALIDATION.md.
SceneRing step, vsync and BPM conversion remain distinct unverified clocks.
