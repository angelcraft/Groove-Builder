import test from 'node:test';
import assert from 'node:assert/strict';
import {customRemixCProject,exportCustomRemixC,remixCueOracle,CUSTOM_REMIX_C_ID,NATIVE_C_ID,NATIVE_C_SHA256} from '../src/engine/customRemixC.ts';
import {importGroovePackage,exportGroovePackage} from '../src/engine/groovePackage.ts';
import {activeGameAtTick,timelinesEqual} from '../src/engine/gtfEngine.ts';
import {TPB} from '../src/engine/cues.ts';
import {originalSprClock} from '../src/stage/originalSprStage.ts';

test('Custom Remix C has 12 exact cues and two separated scene switches',()=>{
  const p=customRemixCProject(),o=remixCueOracle(p.timeline),calls=o.filter(e=>e.op==='call');
  assert.equal(p.timeline.results,0);assert.equal(calls.length,12);
  assert.deepEqual(o.filter(e=>e.op==='switch').map(e=>[e.tick,e.game,e.slot]),[[16*TPB,'KAERU',5],[32*TPB,'RING',9]]);
  assert.deepEqual(calls.map(e=>e.tick/TPB),[2,5,8,11,18,21,24,27,34,37,40,43]);
  assert.deepEqual(calls.map(e=>e.slot),[9,9,9,9,5,5,5,5,9,9,9,9]);
  assert.deepEqual(calls.map(e=>e.fn),[...Array(4).fill(0x217960),...Array(4).fill(0x1b8db0),...Array(4).fill(0x217960)]);
  assert.deepEqual(calls.map(e=>e.args),[[-1,0,0,0],[2,0,0,0],[-1,0,0,0],[2,0,0,0],
    ...Array(4).fill([3,0,0,0]),[-1,0,0,0],[2,0,0,0],[-1,0,0,0],[2,0,0,0]]);
  assert(!calls.some(c=>o.some(s=>s.op==='switch'&&s.tick===c.tick)));
  assert.deepEqual(p.timeline.match,[-1,9,4]);
  for(const [b,g] of [[15,'RING'],[16,'KAERU'],[31,'KAERU'],[32,'RING']] as const)
    assert.equal(activeGameAtTick(p.timeline,b*TPB).game,g);
  assert.equal(activeGameAtTick(p.timeline,16*TPB).transitionProgress,1);
  const wipe={...p.timeline,events:p.timeline.events.map(e=>e.op==='switch'?{...e,style:0}:e)};
  assert.equal(activeGameAtTick(wipe,16*TPB).transitionProgress,0);
});

test('C authoring/runtime exports are deterministic and preserve oracle, identity and match',async()=>{
  const p=customRemixCProject(),a=await exportCustomRemixC(),b=await exportCustomRemixC();
  assert.equal(a.sha256,b.sha256);assert.equal(a.sha256,NATIVE_C_SHA256);
  const rt=await importGroovePackage(await a.blob.arrayBuffer());
  assert.equal(rt.packageId,NATIVE_C_ID);
  assert.equal(p.packageId,CUSTOM_REMIX_C_ID);assert.notEqual(p.packageId,NATIVE_C_ID);
  assert.deepEqual(remixCueOracle(rt.timeline),remixCueOracle(p.timeline));
  const editor=await exportGroovePackage({...p,profile:'editor'});
  const reopened=await importGroovePackage(await editor.blob.arrayBuffer());
  assert.deepEqual(remixCueOracle(reopened.timeline),remixCueOracle(p.timeline));
  assert.deepEqual(reopened.timeline.match,p.timeline.match);
  const own=await exportGroovePackage({...reopened,profile:'runtime',runtimeFormat:'gtf'});
  const ownAgain=await exportGroovePackage({...reopened,profile:'runtime',runtimeFormat:'gtf'});
  assert.equal(own.sha256,ownAgain.sha256);assert.notEqual(own.manifest.id,NATIVE_C_ID);
  const ownRt=await importGroovePackage(await own.blob.arrayBuffer());
  assert.deepEqual(remixCueOracle(ownRt.timeline),remixCueOracle(p.timeline));
  assert(!p.musicFile);assert.deepEqual(p.sprites,{});
});

test('original SPR clock freezes outgoing RING and resets on re-entry and seek',()=>{
  const tl=customRemixCProject().timeline,clock={manualTime:7,unitsPerBeat:12};
  assert.equal(originalSprClock(tl,14*TPB,clock),36);
  assert.equal(originalSprClock(tl,20*TPB,clock),60);
  assert.equal(originalSprClock(tl,32*TPB,clock),0);
  assert.equal(originalSprClock(tl,35*TPB,clock),12);
  assert.equal(originalSprClock(tl,3*TPB,clock),12);
  assert.equal(originalSprClock(tl,34*TPB,{manualTime:7}),7);
});
