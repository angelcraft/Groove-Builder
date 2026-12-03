import test from 'node:test';
import assert from 'node:assert/strict';
import {renderStageFrame} from '../src/stage/stageRenderer.ts';
import {customRemixCProject} from '../src/engine/customRemixC.ts';
import {TPB} from '../src/engine/cues.ts';
import type {NativeSpr} from '../src/engine/nativeSpr.ts';
import {cueFitSprClock} from '../src/stage/originalSprStage.ts';

test('default cue-fit Stage advances original keys on hoop cues without a manual inspector clock',()=>{
  const spr:NativeSpr={names:['Jump'],links:[[0,0,0]],channels:[{next:0,keys:[
    {duration:2,parts:[]},{duration:6,parts:[]},
  ]}]};
  const frame={spr,atlas:{} as HTMLImageElement,name:'Jump',actor:0,manualTime:99,cueFit:true};
  const timeline=customRemixCProject().timeline;
  assert.equal(cueFitSprClock(timeline,TPB,frame),0);
  assert.equal(cueFitSprClock(timeline,2*TPB,frame),0);
  assert.equal(cueFitSprClock(timeline,3*TPB,frame),2);
  assert.equal(cueFitSprClock(timeline,4*TPB,frame),4);
  assert.equal(cueFitSprClock(timeline,5*TPB,frame),0);
  assert.equal(cueFitSprClock(timeline,32*TPB,frame),0);
  assert.equal(cueFitSprClock(timeline,3*TPB,{...frame,cueFit:false}),99);
  assert.equal(cueFitSprClock(timeline,3*TPB,{...frame,unitsPerBeat:12}),12);
});

test('main Stage uses original image quads in RING, changes game and returns without leaked actors',()=>{
  const draws:any[][]=[],text:string[]=[];
  const ctx=new Proxy({canvas:{width:640,height:360},drawImage:(...a:any[])=>draws.push(a),
    fillText:(s:string)=>text.push(s),measureText:()=>({width:40}),
    createLinearGradient:()=>({addColorStop(){}}),createRadialGradient:()=>({addColorStop(){}})},
    {get:(target,key)=>key in target?(target as any)[key]:(()=>{})}) as unknown as CanvasRenderingContext2D;
  const spr:NativeSpr={names:['Jump'],links:[[0,0,0]],channels:[{next:0,keys:[{duration:1,parts:[
    {rect:[0,0,10,10],transform:[1,1,0,0,0],words:[0]},
  ]}]}]};
  const atlas={width:10,height:10} as HTMLImageElement;
  const timeline=customRemixCProject().timeline;
  for(const [beat,isRing] of [[15,true],[16,false],[31,false],[32,true]] as const){
    draws.length=0;text.length=0;
    renderStageFrame(ctx,640,360,{timeline,currentTick:beat*TPB,previewPrologue:false,
      sprites:{},spriteImageCache:new Map(),originalsOnly:true,originalSpr:{spr,atlas,name:'Jump',actor:0,manualTime:0}});
    assert.equal(draws.some(d=>d[0]===atlas),isRing,`beat ${beat}`);
    assert.equal(text.some(t=>t.startsWith('Original SPR:')),isRing);
    if(!isRing)assert(text.some(t=>t.includes('original scene resources pending')));
  }
});
