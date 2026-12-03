import type {NativeSpr} from '../engine/nativeSpr.ts';
import {sprAnimationBounds,sprFitView,sprPoseLayers,drawSprLayer} from '../engine/sprGeometry.ts';
import {findCueDef,TPB,type GameId} from '../engine/cues.ts';
import type {Timeline} from '../engine/gtfEngine.ts';

export interface OriginalSprFrame {
  spr:NativeSpr; atlas:HTMLImageElement; name:string; actor?:number;
  manualTime:number; unitsPerBeat?:number; cueFit?:boolean;
}

// Re-entry starts a new scene epoch. Never reuse a cue from an earlier RING
// section, and freeze an outgoing RING section at its switch boundary.
export function originalSprClock(timeline:Timeline,tick:number,frame:Pick<OriginalSprFrame,'manualTime'|'unitsPerBeat'>){
  if(!frame.unitsPerBeat || !Number.isFinite(frame.unitsPerBeat) || frame.unitsPerBeat<=0)return frame.manualTime;
  let game:GameId=timeline.first??'RING', start=0, end=tick;
  const sections:{game:GameId;start:number;end:number}[]=[];
  for(const e of [...timeline.events].sort((a,b)=>a.tick-b.tick)){
    if(e.tick>tick)break;
    if(e.op==='switch'&&e.game){sections.push({game,start,end:e.tick});game=e.game;start=e.tick;}
  }
  sections.push({game,start,end});
  const ring=sections.filter(s=>s.game==='RING').at(-1);
  if(!ring)return 0;
  const cue=timeline.events.filter(e=>e.op==='call'&&e.game==='RING'&&e.fn===0x217960&&e.tick>=ring.start&&e.tick<=(ring.end===tick?tick:ring.end-1)).sort((a,b)=>a.tick-b.tick).at(-1);
  return cue ? Math.max(0,(ring.end-cue.tick)/TPB*frame.unitsPerBeat) : 0;
}

// Authoring preview only: preserve every SPR key duration, scaling one first
// traversal to the existing four-beat hoop cue. This is not a native FPS claim.
export function cueFitSprClock(timeline:Timeline,tick:number,frame:OriginalSprFrame){
  if(!frame.cueFit||frame.unitsPerBeat)return originalSprClock(timeline,tick,frame);
  const link=frame.actor===undefined?undefined:frame.spr.links[frame.actor];
  if(!link)return 0;
  let length=0,channel=link[1];const seen=new Set<number>();
  while(channel>=0&&!seen.has(channel)){
    seen.add(channel);const c=frame.spr.channels[channel];
    length+=c.keys.reduce((n,k)=>n+k.duration,0);channel=c.next;
  }
  const duration=findCueDef('RING',0x217960,[-1,0,0,0],null)?.durationBeats ?? 4;
  return originalSprClock(timeline,tick,{manualTime:0,unitsPerBeat:length/duration});
}

export function renderOriginalSprStage(ctx:CanvasRenderingContext2D,w:number,h:number,timeline:Timeline,tick:number,frame:OriginalSprFrame){
  ctx.save();
  try{
    ctx.fillStyle='#334155';ctx.fillRect(0,0,w,h);
    const time=cueFitSprClock(timeline,tick,frame);
    const layers=sprPoseLayers(frame.spr,frame.name,time,frame.actor,'file-texture-fit');
    const view=sprFitView(sprAnimationBounds(frame.spr,frame.name,frame.actor,'file-texture-fit'),w,h,40);
    for(const layer of layers)drawSprLayer(ctx,frame.atlas,layer,view);
    ctx.fillStyle='#f8fafc';ctx.font='11px sans-serif';ctx.textAlign='left';
    ctx.fillText(`Original SPR: ${frame.name} / link ${frame.actor ?? 'all'} / ${time.toFixed(2)} units`,12,h-24);
    ctx.fillText(frame.cueFit?'Original graphics / cue-fit preview (native clock pending)':'Original graphics / manual SPR units',12,h-9);
  }finally{ctx.restore();}
}
