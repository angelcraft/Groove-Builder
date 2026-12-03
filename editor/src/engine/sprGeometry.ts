import { sampleNativeSpr, type NativeSpr, type SprPart } from './nativeSpr.ts';
import { SPR_IDENTITY, sprPartMatrix, sprWorldVertices } from './sprMatrix.ts';

export interface SprLayer {
  linkIndex: number;
  channel: number; drawIndex: number; rectIndex: number; part: SprPart;
  vertices: number[][]; uv: number[][];
}
export interface SprBounds { minX: number; minY: number; maxX: number; maxY: number }

export type SprProjection = 'diagnostic' | 'file-texture-fit';

export function sprLayer(part: SprPart, channel: number, drawIndex: number, linkIndex=-1, projection:SprProjection='diagnostic'): SprLayer | undefined {
  const [x,y,w,h] = part.rect;
  if (x === -43 && y === 6 && w === 37 && h === 37) return;
  if (x < 0 || y < 0 || w <= 0 || h <= 0) throw Error('Unresolved SPR atlas rectangle');
  // 864e7ba: centred half extents and UV box unchanged. No parent displacement.
  const matrix=sprPartMatrix(part.transform);
  // Original 0x50FD70 binds UV(0,0) to unit(-1,+1). File loader
  // 0x50F0FC passes texture+198=1, so A8 scales local Y by +h/2.
  // Convert the resulting Y-up world to a Y-down *fit view*. This is not
  // the live RING camera and does not alter any node/pivot/translation.
  const vertices=projection==='file-texture-fit'
    ? [[-w/2,h/2],[w/2,h/2],[w/2,-h/2],[-w/2,-h/2]].map(([u,v])=>[
        matrix[0]*u+matrix[3]*v+matrix[9],
        -(matrix[1]*u+matrix[4]*v+matrix[10]),
        matrix[2]*u+matrix[5]*v+matrix[11]])
    : sprWorldVertices(part.rect,matrix,SPR_IDENTITY);
  return {channel, drawIndex, linkIndex, rectIndex:part.words[0], part,
    vertices,
    uv:[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]};
}

export function sprPoseLayers(spr: NativeSpr, name: string, time: number, selectedLink?:number, projection:SprProjection='diagnostic') {
  const layers: SprLayer[] = [];
  for (const state of sampleNativeSpr(spr,name,time,selectedLink)) {
    if (!state.key) continue;
    // e027068: 0x5001C0 submits count-1 down to zero, after children.
    for(let i=state.key.parts.length-1;i>=0;i--) {
      const l=sprLayer(state.key.parts[i],state.channel,i,state.linkIndex,projection); if(l) layers.push(l);
    }
  }
  return layers;
}

export function sprBounds(layers: SprLayer[]): SprBounds | undefined {
  if (!layers.length) return;
  const bounds={minX:Infinity,minY:Infinity,maxX:-Infinity,maxY:-Infinity};
  for(const layer of layers) for(const [x,y] of layer.vertices) {
    bounds.minX=Math.min(bounds.minX,x); bounds.minY=Math.min(bounds.minY,y);
    bounds.maxX=Math.max(bounds.maxX,x); bounds.maxY=Math.max(bounds.maxY,y);
  }
  return bounds;
}

// Stable camera across the entire named chain, including its final loop.
export function sprAnimationBounds(spr: NativeSpr, name: string, selectedLink?:number, projection:SprProjection='diagnostic') {
  const ordinal=spr.names.indexOf(name), seen=new Set<number>(), layers:SprLayer[]=[];
  for (const {link,index} of spr.links.map((link,index)=>({link,index})).filter(({link,index})=>link[0]===ordinal && (selectedLink===undefined || index===selectedLink))) {
    let channel=link[1];
    while(channel>=0 && !seen.has(channel)) {
      seen.add(channel);
      const c=spr.channels[channel];
      for(const key of c.keys) key.parts.forEach((p,i)=>{const l=sprLayer(p,channel,i,index,projection);if(l)layers.push(l);});
      channel=c.next;
    }
  }
  return sprBounds(layers);
}

export function sprFitView(bounds:SprBounds | undefined, width:number, height:number, padding=24) {
  if(width<=padding*2 || height<=padding*2 || padding<0) throw Error('Invalid SPR viewport');
  if(!bounds) return {scale:1,x:width/2,y:height/2};
  const {minX,minY,maxX,maxY}=bounds;
  if(![minX,minY,maxX,maxY].every(Number.isFinite) || maxX<minX || maxY<minY)
    throw Error('Invalid SPR bounds');
  const scale=Math.min((width-2*padding)/Math.max(1,maxX-minX),(height-2*padding)/Math.max(1,maxY-minY));
  return {scale,x:width/2-(minX+maxX)*scale/2,y:height/2-(minY+maxY)*scale/2};
}

export function drawSprLayer(ctx:CanvasRenderingContext2D, atlas:HTMLImageElement, layer:SprLayer,
  view:ReturnType<typeof sprFitView>) {
  const [x,y,w,h]=layer.part.rect;
  if(x+w>atlas.width || y+h>atlas.height) throw Error('SPR UV outside atlas bounds');
  const [a,b,,d]=layer.vertices, s=view.scale;
  // Map the source UV rectangle onto its original affine quad. This is a
  // diagnostic identity-parent projection, not a claim about live vfunc winding.
  ctx.save();
  ctx.setTransform((b[0]-a[0])/w*s,(b[1]-a[1])/w*s,
    (d[0]-a[0])/h*s,(d[1]-a[1])/h*s,view.x+a[0]*s,view.y+a[1]*s);
  ctx.drawImage(atlas,x,y,w,h,0,0,w,h);
  ctx.restore();
}
