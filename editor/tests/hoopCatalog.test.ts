import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {HOOP_CATALOG,sprActorLinks,preferredSprActor,hoopCatalogStatus} from '../src/engine/hoopCatalog.ts';
import {parseNativeSpr,sampleNativeSpr,type NativeSpr} from '../src/engine/nativeSpr.ts';
import {sprLayer,sprPoseLayers} from '../src/engine/sprGeometry.ts';

const main=HOOP_CATALOG.files[0];
test('0625f8f retains 28 clips, all 82 actor links and 74 groups without texture pixels',()=>{
  assert.equal(main.anim_names.length,28);assert.equal(main.clips.length,28);
  const links=main.clips.flatMap(c=>c.starts.map(s=>s.link));
  assert.equal(links.length,82);assert.equal(new Set(links).size,82);
  assert.equal(Object.keys(main.groups).length,74);
  assert.equal(HOOP_CATALOG.files[1].clips.length,0);assert.equal(HOOP_CATALOG.files[2].clips.length,0);
  for(const group of Object.values(main.groups)) for(const l of group.layers){
    if(l.dummy)continue;
    const actual=sprLayer({rect:[l.uv.x,l.uv.y,l.w,l.h],transform:[l.sx,l.sy,l.rot,l.tx,l.ty],words:[l.rect_index]},0,l.draw_index)!;
    actual.vertices.forEach((v,i)=>{
      // Catalog serializes six significant digits; large camera/mask quads
      // amplify rounded scales. Bound that propagated precision explicitly.
      const tolerance=0.00001+Math.max(Math.abs(l.tx),Math.abs(l.ty),Math.abs(l.sx*l.w),Math.abs(l.sy*l.h))*0.00002;
      assert.ok(Math.abs(v[0]-l.corners[i].x)<tolerance);
      assert.ok(Math.abs(v[1]-l.corners[i].y)<tolerance);
    });
  }
});

test('same-channel starts remain selectable independent actor links',()=>{
  const p={rect:[0,0,10,10],transform:[1,1,0,0,0],words:[0]};
  const spr:NativeSpr={names:['Jump'],links:[[0,0,0],[0,0,0]],channels:[{next:0,keys:[{duration:1,parts:[p]}]}]};
  assert.equal(sprActorLinks(spr,'Jump').length,2);
  assert.equal(preferredSprActor(spr,'Jump'),0);
  assert.deepEqual(sprPoseLayers(spr,'Jump',0).map(l=>l.linkIndex),[0,1]);
  assert.deepEqual(sprPoseLayers(spr,'Jump',0,1).map(l=>l.linkIndex),[1]);
  assert.throws(()=>sampleNativeSpr(spr,'Jump',0,99),/actor link/);
  assert.match(hoopCatalogStatus(spr),/differs/);
});

test('Jump, Hit, Touch and FlyEnd share the catalog landing sequence',()=>{
  for(const [name,start] of [['Jump',83],['Hit',84],['Touch',85],['FlyEnd',90]] as const){
    const clip=main.clips.find(c=>c.name===name)!;
    const actor=clip.starts.find(s=>s.start_channel===start)!;
    assert.deepEqual(actor.chain!.slice(-2),[81,82]);
    const landing=actor.keys!.filter(k=>k.channel===81||k.channel===82);
    const jump=main.clips[0].starts.find(s=>s.start_channel===83)!.keys!.filter(k=>k.channel===81||k.channel===82);
    assert.deepEqual(landing.map(k=>[k.channel,k.group_index,k.duration]),jump.map(k=>[k.channel,k.group_index,k.duration]));
  }
});

// Optional owner-only comparison. Numeric tests above always run without assets.
test('local original SPR matches every catalog key, actor and group',{skip:!process.env.GE_LOCAL_SPR},()=>{
  const bytes=fs.readFileSync(process.env.GE_LOCAL_SPR!);
  const spr=parseNativeSpr(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
  assert.match(hoopCatalogStatus(spr),/match/);
  for(const clip of main.clips) for(const start of clip.starts){
    const canonical=start.keys ? start : clip.starts.find(s=>s.start_channel===start.start_channel&&s.keys)!;
    for(const k of canonical.keys!){
      const sample=sampleNativeSpr(spr,clip.name,k.t,start.link)[0];
      assert.equal(sample.channel,k.channel);assert.equal(sample.key?.groupIndex,k.group_index);
      assert.equal(sample.key?.duration,k.duration);
      const group=main.groups[String(k.group_index) as keyof typeof main.groups]!;
      assert.equal(sample.key?.parts.length,group.sprite_count);
      sample.key!.parts.forEach((p,i)=>{
        assert.equal(p.words[0],group.layers[i].rect_index);
        const l=group.layers[i];assert.deepEqual(p.rect,[l.uv.x,l.uv.y,l.w,l.h]);
        p.transform.forEach((v,j)=>{
          const n=[l.sx,l.sy,l.rot,l.tx,l.ty][j];
          assert.ok(Math.abs(v-n)<0.00001+Math.abs(n)*0.000005);
        });
      });
    }
  }
});
