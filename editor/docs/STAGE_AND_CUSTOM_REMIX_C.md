# Stage SPR and Custom Remix C — 2026-12-03

Editor branch only: gemini/visual-editor / Draft PR #7. Base 6df67d9.
Research inputs: PR #10 0625f8f, e027068 and handoff 509102d.
C reference: PR #9 4cee49f47fe3eb5151b9b6d2b7a33229e1a6193b.
Instructions: PR #7 comment 7376961529.

## Result and visual limits

The main Stage canvas now renders the owner's local SPR and PNG for RING.
The inspector remains available, including all 28 clips, 82 separate links,
74 catalog groups, layer isolation, UV, vertices and alpha diagnostics.
Links 52/53 remain distinct. The default preview picks link 52 explicitly;
it does not assert which native actor it represents.

The official group walker submits count-1 down to zero. Group 55 is now
46,37,38,47, preserving original file indices for diagnosis. Local visual
inspection confirms rect38's face appears over rect37's body. Feet still
appear detached above the body under the diagnostic projection. **Complete
Jump fidelity is NOT established.** No screenshots or original pixels are
included in this report or Git.

Mixed world slots are corrected:
W=root; W=P128*W; W=W*P130; W=W*local; W=W*P138; W=object88*W.
NULL slots are skipped. Eight combinations of nonidentity synthetic inputs
execute the original bounded 0x4F7068..0x4F70F8 block and match the editor.
This does not infer actual RING parent matrices.

The backend was traced through singleton 0x10D6968, ctor 0x50D640,
vtable 0xD57788 and A8=0x50EAF0. A bounded native math check confirms that
texture+0x198 changes local Y scale from -h/2 to +h/2; UV normalization is
unchanged. Actual RING flag, unit-quad vertex/UV binding, camera, depth/blend
and cross-object placement remain open. No speculative Y flip, parent
displacement, or GPU-depth assumption is applied. Source-over is provisional.
mgr+0x2858/+0x2868 are color vec4s, not camera matrices.

Jump/Hit/Touch/FlyEnd are checked against the shared 81→82 landing sequence.
RING Stage uses the selected original clip and link. KAERU keeps its existing
preview. Seeking/re-entering RING resets its cue clock; outgoing RING freezes
at its switch boundary. The original clock uses manual SPR units or explicit
user-calibrated units/beat, never an assumed 60 FPS. Cue audition does not
certify native actor dispatch or music-to-SPR timing.

## Custom Remix C and identity

Codex Nativo's 4cee49f chart is the source of truth:
RING at beats 2/5/8/11, KAERU at 18/21/24/27, RING at 34/37/40/43;
cuts at 16/32, end 48, finish 52, results exit. RING masks alternate -1/2,
KAERU uses frog3. Oracle preserves ticks (TPB480), functions, four arguments,
style/sub and adapter slots 9→5→9. Adapter slots are not menu coordinates.

Two explicit paths:
- **Load Custom Remix C (synthetic draft):** editable copy with its own ID
  org.groovebuilder.5c2a8f4e-9b71-4d60-a139-8e3f2046c517, version 0.1.0.
  Ordinary authoring/runtime exports include edits and preserve identity.
- **Download native C reference (fixed):** immutable reference independent
  of edits, native ID org.groovebuilder.phase3c.4a7bccde-01ce-46ba-aa0d-4c0af9a1635f,
  version 1.0.0. ZIP bytes match make_v0_custom_remix_c.py exactly:
  9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de.
  SHA mismatch blocks this reference download.

Both runtime paths contain only manifest.json and timeline.gtf. Local
SPR/atlas are held outside the remix package. The reference reproduces
Python's sorted JSON, stored ZIP entries and Unix/ZIP2.0 metadata; normal
export logic is unchanged. An edit is never silently labeled as the approved
reference SHA. Generic GE-155 acceptance does not authorize diagnostic install.

Coordination in PR #9: 7377043850, 7377237064 (superseded draft) and 7377295697
(aligned reference). Nativo's T10/concurrency/readiness/SP and dedicated
GE-155 ID+content approval remain pending per 7377128618. No physical
installation, no developer allow-id on an SD, no new probe, no merge.

## Reproducible checks

From editor/ (npm dependencies installed):

```powershell
npm run typecheck
npm run build
node --import tsx --test tests/nativeSpr.test.ts tests/sprMatrix.test.ts tests/sprGeometry.test.ts tests/hoopCatalog.test.ts tests/customRemixC.test.ts tests/originalSprStage.test.ts
node --import tsx scripts/export-custom-remix-c.mjs ..\..\custom-remix-c-reference
npm run preview
```

Add GE_LOCAL_SPR pointing to the private original main.spr to enable the
owner-only full catalog parity case. Without it this one test is explicitly
skipped; synthetic numeric tests require no proprietary files.
There are 19 focused cases with originals, plus 15 general editor cases.
The general differential suite uses the authoritative ff2adc2 Python parser.

PR #10 e027068 harness: 20/20 passed with the existing correct retail main.img.
Image SHA is 87e4650afe8ec3c35c462a6ef3d20f3f818808c788815b6c456cc48853a5f722;
it was not regenerated. Handoff 509102d's setup pin omits the catalog required
by one test: use a complete PR10 checkout including reports/GE-SPR/HOOP_SANITIZED.json.
Do not rerun flatten or omit hash checks to work around that.

For the additional bounded math checks (unicorn; PR10 harness available):

```powershell
python scripts/check-spr-world-chain.py --image $env:GE_MAIN_IMG --harness-root C:\private\spr-research
```

Eight slot cases plus two synthetic texture-orientation branches passed.
The script does not boot a live scene, draw pixels, or infer real parents.

GE-155 is now pinned to 27fa78a7e9b1708c8d39ce152cbf233f91785006:
29 Python/module/corpus files matched Git blob SHAs in the local snapshot.
3 valid/113 invalid corpus entries passed in TS/Python with matching errors;
four normal runtime exports passed. The fixed C reference also passes the
generic Python validator with 14 events. No installer transaction was needed.

Browser regression (playwright-core installed separately; Chrome on Windows):

```powershell
$env:GE_LOCAL_SPR='C:\private\main.spr'
$env:GE_LOCAL_ATLAS='C:\private\atlas.png'
$env:GB_CLEAN_BUILD='1'
node scripts/check-hoop-browser.cjs
```

GE_CHROME may override Chrome's executable; GE_PLAYWRIGHT_MODULE may point
to an existing playwright-core installation. The script tests 28 clips and
82 links at three times, original pixels reaching main Stage, reference
download SHA, authoring save/reimport, 12 cues/two switches, and local restore.
It never saves captures or dumps resources.

The independent browser context initially serves exact dist files to isolate
the build from AdGuard rewriting; those routes are removed before disabling
network. Offline navigation is required to come from the service worker,
and IndexedDB originals restore. This passed. It does not change or certify
the owner's globally filtered profile. Music playback-state/save/reopen
has been checked in Windows; physical speaker output is not measured.

## Continue

Close the unit-quad/camera/texture flag and real parent/actor bindings with
Grokki before claiming native-equivalent Jump. Then wire proven scene roles
for hoops, bubbles and backgrounds without guessed placement. Keep authoring
and multigame export usable while that research continues. Never publish
the owner's SPR, TEX, main.img, decoded atlas, screenshots, logs or credentials.
