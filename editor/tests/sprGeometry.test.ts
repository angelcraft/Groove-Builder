import test from 'node:test';
import assert from 'node:assert/strict';
import {sprPoseLayers,sprAnimationBounds,sprFitView,drawSprLayer} from '../src/engine/sprGeometry.ts';
import type {NativeSpr,SprPart} from '../src/engine/nativeSpr.ts';
import {sprLayer} from '../src/engine/sprGeometry.ts';
import vectors from './fixtures/spr-864e7ba-vectors.json';
import fs from 'node:fs';
import {parseNativeSpr} from '../src/engine/nativeSpr.ts';
import {parseNativeFrameTrace} from '../src/engine/nativeSprTrace.ts';

test('all public 864e7ba Jump vertices and UV match the native identity-parent oracle',()=>{
  for(const frame of vectors) for(const expected of frame.layers) {
    const layer=sprLayer(part(expected.rect,expected.transform,expected.rectIndex),0,0)!;
    assert.deepEqual(layer.uv,expected.uv);
    layer.vertices.forEach((v,i)=>{
      assert.ok(Math.abs(v[0]-expected.corners[i][0])<1e-9,`t=${frame.t} rect=${expected.rectIndex} x`);
      assert.ok(Math.abs(v[1]-expected.corners[i][1])<1e-9,`t=${frame.t} rect=${expected.rectIndex} y`);
    });
  }
});

const part=(rect:number[],transform:number[],id:number):SprPart=>({rect,transform,words:[id]});

test('file texture top UV follows positive local Y before the fit-view basis change',()=>{
  const layer=sprLayer(part([0,0,20,40],[1,1,Math.PI/2,100,200],1),0,0,0,'file-texture-fit')!;
  const expected=[[80,-190],[80,-210],[120,-210],[120,-190]];
  layer.vertices.forEach((v,i)=>v.slice(0,2).forEach((n,j)=>assert.ok(Math.abs(n-expected[i][j])<1e-9)));
  assert.deepEqual(layer.uv,[[0,0],[20,0],[20,40],[0,40]]);
});

test('private original Jump fit geometry matches captured native backend packets',
  {skip:!process.env.GE_NATIVE_SPR_TRACE||!process.env.GE_LOCAL_SPR},()=>{
  const bytes=fs.readFileSync(process.env.GE_LOCAL_SPR!);
  const original=parseNativeSpr(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  const trace=parseNativeFrameTrace(fs.readFileSync(process.env.GE_NATIVE_SPR_TRACE!,'utf8'));
  // This comparison deliberately requires the existing identity controls. It
  // does not reinterpret arbitrary/live world transforms as identity parents.
  assert.equal(trace.provenance.controlsKind,'synthetic-controls');
  assert.deepEqual(trace.context.projection,[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]);
  const bounds=sprAnimationBounds(original,trace.animation,trace.frames[0].linkIndex,'file-texture-fit');
  const view=sprFitView(bounds,640,360,40);
  let packets=0;
  for(const f of trace.frames){
    const layers=sprPoseLayers(original,trace.animation,f.time,f.linkIndex,'file-texture-fit');
    assert.equal(layers.length,f.packets.length);
    layers.forEach((l,i)=>{
      const p=f.packets[i],m=p.drawMatrix;
      assert.equal(l.rectIndex,p.rectIndex);
      [[-1,1],[1,1],[1,-1],[-1,-1]].forEach(([x,y],j)=>{
        // Existing capture has flag=0; recover the file branch by changing
        // unit Y, exactly as the two native flag branches prove.
        const v=trace.context.textureFlag198 ? y : -y;
        const expected=[m[0]*x+m[4]*v+m[12],-(m[1]*x+m[5]*v+m[13])];
        expected.forEach((n,k)=>assert.ok(Math.abs(n-l.vertices[j][k])<0.0001));
        const [px,py]=l.vertices[j];
        assert.ok(view.x+px*view.scale>=39.999&&view.x+px*view.scale<=600.001);
        assert.ok(view.y+py*view.scale>=39.999&&view.y+py*view.scale<=320.001);
      });packets++;
    });
  }
  assert.equal(packets,Number(process.env.GE_EXPECTED_PACKETS??28));
});
const graph:NativeSpr={names:['Jump'],links:[[0,0,0],[0,0,0]],channels:[
  {next:1,keys:[{duration:12,parts:[
    part([-43,6,37,37],[1,1,0,0,150],0),
    part([10,20,20,40],[1,1,Math.PI/2,-50,190],1),
    part([40,20,30,60],[2,1,0,10,250],2),
  ]}]},
  {next:1,keys:[{duration:18,parts:[part([0,0,10,10],[1,1,0,900,-400],3)]}]},
]};

test('file order, distinct actor links, dummy exclusion and unflipped UV are preserved',()=>{
  assert.equal(sprPoseLayers(graph,'Jump',0).length,4);
  assert.deepEqual(sprPoseLayers(graph,'Jump',0).map(l=>l.linkIndex),[0,0,1,1]);
  const pose=sprPoseLayers(graph,'Jump',0,0);
  assert.deepEqual(pose.map(l=>l.rectIndex),[2,1]);
  assert.deepEqual(pose[1].uv,[[10,20],[30,20],[30,60],[10,60]]);
  assert.ok(Math.abs(pose[1].vertices[0][0]+30)<1e-9);
  assert.ok(Math.abs(pose[1].vertices[0][1]-180)<1e-9);
  assert.throws(()=>sprPoseLayers(graph,'Jump',0,2),/actor link/);
});

test('whole chain camera keeps rotated parts and loop inside canvas without changing vertices',()=>{
  const before=JSON.stringify(graph), bounds=sprAnimationBounds(graph,'Jump');
  const view=sprFitView(bounds,640,360);
  for(const t of [0,12,30,1e7]) for(const l of sprPoseLayers(graph,'Jump',t)) for(const [x,y] of l.vertices){
    assert.ok(view.x+x*view.scale>=23.999 && view.x+x*view.scale<=616.001);
    assert.ok(view.y+y*view.scale>=23.999 && view.y+y*view.scale<=336.001);
  }
  assert.equal(JSON.stringify(graph),before);
  assert.throws(()=>sprFitView(bounds,10,10));
});

test('renderer maps cropped source onto original affine vertices without clearing alpha',()=>{
  const calls:any[]=[];
  const ctx={save(){},restore(){},setTransform(...v:number[]){calls.push(v)},drawImage(...v:any[]){calls.push(v)}};
  const atlas={width:100,height:100}, layer=sprPoseLayers(graph,'Jump',0)[1];
  drawSprLayer(ctx as any,atlas as any,layer,{scale:1,x:0,y:0});
  const m=calls[0]; assert.ok(Math.abs(m[0])<1e-9); assert.equal(m[1],1);
  assert.equal(m[2],-1);assert.ok(Math.abs(m[3])<1e-9);
  assert.deepEqual(calls[1].slice(1),[10,20,20,40,0,0,20,40]);
  assert.throws(()=>drawSprLayer(ctx as any,{width:5,height:5} as any,layer,{scale:1,x:0,y:0}),/outside/);
});
