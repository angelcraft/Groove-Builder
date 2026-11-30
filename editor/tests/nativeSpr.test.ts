import assert from 'node:assert/strict';
import test from 'node:test';
import { parseNativeSpr, sampleNativeSpr, resolveSprChild, type NativeSpr } from '../src/engine/nativeSpr.ts';

test('SPR object reference hierarchy preserves local IDs and resolution modes', () => {
  const record = {ref0:20,ref1:-1,count:1,reserved:0,mode:0};
  assert.deepEqual(resolveSprChild(record),{kind:'local-node',id:20,count:1});
  assert.deepEqual(resolveSprChild({...record,ref0:-1}),{kind:'none'});
  for (const [mode,kind] of [[0,'same-object'],[1,'named-object'],[2,'baked-object']] as const) {
    assert.deepEqual(resolveSprChild({...record,ref1:7,mode}),{kind,index:7,count:1});
  }
  assert.equal(resolveSprChild({...record,ref1:7,mode:9}).kind,'unresolved');
});

test('SPR duration boundaries chain and loop without assuming frame rate', () => {
  const graph: NativeSpr = {names:['Jump'],links:[[0,0,0]], channels:[
    {next:1,keys:[{duration:12,parts:[]}]},
    {next:2,keys:[{duration:4,parts:[]},{duration:4,parts:[]}]},
    {next:2,keys:[{duration:6,parts:[]},{duration:12,parts:[]}]},
  ]};
  assert.equal(sampleNativeSpr(graph,'Jump',11)[0].channel,0);
  assert.equal(sampleNativeSpr(graph,'Jump',12)[0].channel,1);
  assert.equal(sampleNativeSpr(graph,'Jump',20)[0].channel,2);
  assert.equal(sampleNativeSpr(graph,'Jump',38)[0].key,graph.channels[2].keys[0]);
  assert.equal(sampleNativeSpr(graph,'Jump',1e7)[0].channel,2);
  assert.throws(()=>sampleNativeSpr(graph,'Idle',0));
  assert.throws(()=>sampleNativeSpr(graph,'Jump',NaN));
  graph.channels[2].keys=[];
  assert.throws(()=>sampleNativeSpr(graph,'Jump',20),/zero-duration/);
});

test('SPR rejects truncated and relocated buffers', () => {
  assert.throws(()=>parseNativeSpr(new ArrayBuffer(20)));
  const b=new ArrayBuffer(0x110);
  new DataView(b).setUint32(0,1,true);
  assert.throws(()=>parseNativeSpr(b),/relocation/);
});
