import test from 'node:test';
import assert from 'node:assert/strict';
import {sprPoseLayers,sprAnimationBounds,sprFitView,drawSprLayer} from '../src/engine/sprGeometry.ts';
import type {NativeSpr,SprPart} from '../src/engine/nativeSpr.ts';
import {sprLayer} from '../src/engine/sprGeometry.ts';
import vectors from './fixtures/spr-864e7ba-vectors.json';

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
