import test from 'node:test';
import assert from 'node:assert/strict';
import {RhythmAudioEngine} from '../src/audio/rhythmAudio.ts';
import {TPB} from '../src/engine/cues.ts';

test('tempo and offset rebase music at the audio-clock tick; pause/seek preserve phase',()=>{
  const starts:number[][]=[];let bpm=120,offset=0;
  const ctx={currentTime:1,state:'running',createBufferSource:()=>({connect(){},disconnect(){},stop(){},start:(...v:number[])=>starts.push(v)})};
  const engine=new RhythmAudioEngine();
  Object.assign(engine as any,{ctx,musicBuffer:{duration:100},musicGain:{}});
  const callbacks={getEvents:()=>[],getMaxTick:()=>100*TPB,getBpm:()=>bpm,getMusicOffsetSec:()=>offset,
    getMetronomeOn:()=>false,getCueSfxOn:()=>false,onReachedEnd(){}};
  try{
    engine.startPlayback(0,callbacks);ctx.currentTime=3.02;
    assert.equal(engine.getPlaybackTick(),4*TPB);
    bpm=60;
    assert.equal(engine.getPlaybackTick(bpm),4*TPB,'changing UI BPM cannot reinterpret elapsed audio time');
    engine.updatePlaybackTiming(bpm,offset);assert.equal(engine.getPlaybackTick(),4*TPB);
    assert.deepEqual(starts.at(-1),[3.02,4]);
    ctx.currentTime=4.02;assert.equal(engine.getPlaybackTick(),5*TPB);
    offset=2;engine.updatePlaybackTiming(bpm,offset);assert.deepEqual(starts.at(-1),[4.02,7]);
    assert.equal(engine.pausePlayback(),5*TPB);
    ctx.currentTime=9;assert.equal(engine.getPlaybackTick(),5*TPB);
    engine.startPlayback(5*TPB,callbacks);assert.equal(starts.at(-1)![1],7);
    engine.seekPlayback(9*TPB);assert.equal(starts.at(-1)![1],11);
    ctx.currentTime+=1.02;const paused=engine.pausePlayback();
    assert.equal(paused,10*TPB);assert.equal(engine.getPlaybackTick(),paused);
    assert.throws(()=>engine.updatePlaybackTiming(NaN,0),/timing/);
  }finally{engine.stopPlayback();}
});

test('superseded decode or clearing music cannot restore an older track',async()=>{
  const pending:Array<(value:any)=>void>=[];
  const ctx={state:'running',currentTime:0,decodeAudioData:()=>new Promise(resolve=>pending.push(resolve))};
  const engine=new RhythmAudioEngine();Object.assign(engine as any,{ctx});
  const bytes=new ArrayBuffer(48),v=new DataView(bytes),u=new Uint8Array(bytes);
  for(const [offset,text] of [[0,'RIFF'],[8,'WAVE'],[12,'fmt '],[36,'data']] as const)
    [...text].forEach((ch,i)=>u[offset+i]=ch.charCodeAt(0));
  v.setUint32(4,40,true);v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
  v.setUint32(24,48000,true);v.setUint16(34,16,true);v.setUint32(40,4,true);
  const buffer=(duration:number)=>({duration,length:1000,numberOfChannels:1,getChannelData:()=>new Float32Array(1000)});
  const a=engine.loadAudioBuffer(bytes),b=engine.loadAudioBuffer(bytes);await Promise.resolve();
  pending[1](buffer(2));await b;pending[0](buffer(1));await assert.rejects(a,/superseded/);
  assert.equal(engine.musicDurationSec,2);
  const c=engine.loadAudioBuffer(bytes);await Promise.resolve();engine.clearMusic();
  pending[2](buffer(3));await assert.rejects(c,/superseded/);assert.equal(engine.musicDurationSec,0);
});
