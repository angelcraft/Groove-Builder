import source from './data/hoop-0625f8f.json';
import type { NativeSpr } from './nativeSpr.ts';

// Public numeric research only. Drawing always samples the owner's local SPR.
export const HOOP_CATALOG = source;
export const HOOP_CATALOG_COMMIT = '0625f8f';

export function sprActorLinks(spr:NativeSpr, name:string) {
  const ordinal=spr.names.indexOf(name);
  return spr.links.flatMap(([clip,start,flags],linkIndex)=> {
    if(clip!==ordinal) return [];
    const chain:number[]=[],seen=new Set<number>();let channel=start, visible=false;
    while(channel>=0 && !seen.has(channel)) {
      seen.add(channel);chain.push(channel);
      const c=spr.channels[channel];
      if(c.keys.some(k=>k.parts.some(p=>p.rect[0]>=0))) visible=true;
      channel=c.next;
    }
    return [{linkIndex,start,flags,chain,visible}];
  });
}

export function preferredSprActor(spr:NativeSpr,name:string) {
  const actors=sprActorLinks(spr,name);
  // A preview choice, not an inferred scene actor or merged duplicate.
  return (actors.find(a=>a.visible) || actors[0])?.linkIndex;
}

export function hoopCatalogStatus(spr:NativeSpr) {
  const main=HOOP_CATALOG.files[0];
  if(spr.names.length!==main.anim_names.length || spr.names.some((n,i)=>n!==main.anim_names[i]) ||
    spr.links.length!==main.counts.links || spr.channels.length!==main.counts.channels)
    return 'Local SPR differs from catalog 0625f8f; showing local data.';
  for(const clip of main.clips) for(const start of clip.starts) {
    const link=spr.links[start.link];
    if(link[0]!==spr.names.indexOf(clip.name)||link[1]!==start.start_channel||link[2]!==start.flags)
      return 'Local SPR links differ from catalog 0625f8f; showing local data.';
  }
  return 'Catalog 0625f8f: 28 clips, 82 distinct links, 74 referenced groups. Local names and links match.';
}
