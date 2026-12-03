import {compileGtf,type Timeline} from './gtfEngine.ts';
import type {GrooveProjectPackage} from './groovePackage.ts';
import {buildCanonicalZip} from './zipSecurity.ts';

// New authoring identity; NOT one of the reserved diagnostic A/B IDs.
export const CUSTOM_REMIX_C_ID='org.groovebuilder.5c2a8f4e-9b71-4d60-a139-8e3f2046c517';
export const NATIVE_C_ID='org.groovebuilder.phase3c.4a7bccde-01ce-46ba-aa0d-4c0af9a1635f';
export const NATIVE_C_SHA256='9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de';
// Exact synthetic GTF from PR #9 4cee49f. Do not silently edit this reference.
export const CUSTOM_REMIX_C_GTF=`first RING
start 0
results exit
at 2
RING.hoop
at 5
RING.hoop 2 0
at 8
RING.hoop
at 11
RING.hoop 2 0
at 16
switch KAERU cut
at 18
KAERU.frog3
at 21
KAERU.frog3
at 24
KAERU.frog3
at 27
KAERU.frog3
at 32
switch RING cut
at 34
RING.hoop
at 37
RING.hoop 2 0
at 40
RING.hoop
at 43
RING.hoop 2 0
end 48
finish 52
`;
export const CUSTOM_REMIX_C_EDITOR_GTF='title "Custom Remix C"\n'+CUSTOM_REMIX_C_GTF;

export function customRemixCProject():GrooveProjectPackage {
  return {packageId:CUSTOM_REMIX_C_ID,packageVersion:'0.1.0',
    timeline:compileGtf(CUSTOM_REMIX_C_EDITOR_GTF,'custom-remix-c.gtf',{runtimeMode:true}),
    bpm:120,musicOffsetSec:0,musicFile:null,prologueImage:null,sprites:{}};
}

// Explicit audit surface shared with Codex Nativo. "slot" is the native
// minigame adapter slot, NOT a menu cell or authorization to install C.
export function remixCueOracle(timeline:Timeline):Array<{tick:number;op:string;game?:string;slot:number|null;fn?:number;args?:number[];style?:number;sub?:number}>{
  return timeline.events.filter(e=>e.op==='call'||e.op==='switch').map(e=>({
    tick:e.tick,op:e.op,game:e.game,slot:e.game==='RING'?9:e.game==='KAERU'?5:null,
    ...(e.op==='call'?{fn:e.fn,args:e.args}:{style:e.style,sub:e.sub}),
  }));
}

export async function exportCustomRemixC(){
  const manifest={format:'groove-package/1',profile:'runtime',id:NATIVE_C_ID,version:'1.0.0',title:'Custom Remix C',
    engine_min:'0.6.0',engine_contract:1,adapter:'multi',results:'custom',
    timeline:{format:'gtf',path:'timeline.gtf'},required_capabilities:['timeline.gtf']};
  const json=(v:unknown):string=>Array.isArray(v)?'['+v.map(json).join(', ')+']':v&&typeof v==='object'?
    '{'+Object.keys(v).sort().map(k=>JSON.stringify(k)+': '+json((v as Record<string,unknown>)[k])).join(', ')+'}':JSON.stringify(v);
  const bytes=await buildCanonicalZip([{path:'manifest.json',data:json(manifest)+'\n'},
    {path:'timeline.gtf',data:CUSTOM_REMIX_C_GTF}],{compress:false});
  // Python ZipInfo (PR9 generator) records Unix/ZIP2.0 rather than ZIP3.0.
  // Fixed native reference only; normal editor/runtime ZIP export is unchanged.
  const view=new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength);
  let central=view.getUint32(bytes.length-6,true);
  for(let i=0;i<2;i++){
    if(view.getUint32(central,true)!==0x02014b50)throw Error('Invalid C reference ZIP');
    view.setUint16(central+4,0x0314,true);
    central+=46+view.getUint16(central+28,true)+view.getUint16(central+30,true)+view.getUint16(central+32,true);
  }
  const hash=await crypto.subtle.digest('SHA-256',bytes.slice());
  const sha256=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
  if(sha256!==NATIVE_C_SHA256)throw Error('Native C reference SHA mismatch; export blocked');
  return {blob:new Blob([bytes.slice()],{type:'application/zip'}),sha256,profile:'runtime' as const,manifest};
}
