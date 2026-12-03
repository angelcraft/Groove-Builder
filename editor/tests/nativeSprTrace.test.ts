import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import fixture from './fixtures/native-frame-synthetic.json';
import {parseNativeFrameTrace,compareNativeFrame} from '../src/engine/nativeSprTrace.ts';
import {parseNativeSpr,type NativeSpr} from '../src/engine/nativeSpr.ts';
import {GAMES} from '../src/engine/cues.ts';
const spr:NativeSpr={names:['Jump'],links:[[0,0,0]],channels:[{next:0,keys:[
  {duration:6,parts:[{rect:[-43,6,37,37],transform:[1,1,0,0,0],words:[0]}]},
  {duration:6,parts:[{rect:[10,10,20,20],transform:[1,1,0,-12.5,3],words:[1]}]},
]}]};
test('editor draw matrices match real ARM64 backend with synthetic SPR/nonidentity camera',()=>{
  const trace=parseNativeFrameTrace(JSON.stringify(fixture));
  trace.frames.forEach((f,i)=>assert.equal(compareNativeFrame(trace,i,spr).finalRasterVerified,false));
  assert.equal(compareNativeFrame(trace,1,spr).packets,1);
  const bad=structuredClone(trace);bad.frames[1].packets[0].drawMatrix[12]+=1;
  assert.throws(()=>compareNativeFrame(bad,1,spr),/mismatch/);
});
test('trace protocol accepts all 24 game IDs but rejects unproven vertices and invalid controls',()=>{
  for(const game of GAMES)assert.equal(parseNativeFrameTrace(JSON.stringify({...fixture,game})).game,game);
  const bad:any=structuredClone(fixture);bad.frames[1].packets[0].screenVertices=[[0,0]];
  assert.throws(()=>parseNativeFrameTrace(JSON.stringify(bad)),/Unproven/);
  bad.frames[1].packets[0].screenVertices=null;bad.context.projection=[1];
  assert.throws(()=>parseNativeFrameTrace(JSON.stringify(bad)),/controls/);
});
test('private RING packet capture matches original local SPR',{skip:!process.env.GE_NATIVE_SPR_TRACE||!process.env.GE_LOCAL_SPR},()=>{
  const bytes=fs.readFileSync(process.env.GE_LOCAL_SPR!);
  const original=parseNativeSpr(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  const trace=parseNativeFrameTrace(fs.readFileSync(process.env.GE_NATIVE_SPR_TRACE!,'utf-8'));
  let packets=0;trace.frames.forEach((f,i)=>{packets+=compareNativeFrame(trace,i,original).packets;});
  assert.equal(packets,28);
});
