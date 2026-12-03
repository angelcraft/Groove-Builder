import {GAMES,type GameId} from './cues.ts';
import {sampleNativeSpr,type NativeSpr} from './nativeSpr.ts';
import {sprMultiply,sprPartMatrix,sprWorldMatrix} from './sprMatrix.ts';

export interface NativeDrawPacket {
  spriteIndex:number;rectIndex:number;rect:number[];localMatrix:number[];worldMatrix:number[];
  drawMatrix:number[];uvMatrix:number[];modulate:number[];add:number[];
  screenVertices:null;unresolved:string[];
}
export interface NativeFrameTrace {
  format:'groove-native-spr-trace/1';game:GameId;build:string;animation:string;atlasSize:number[];
  provenance:{scope:'bounded-original-backend';controlsKind:string;controlsSource:string;gpuState:'stubbed';
    mainSha256:string;sprSha256:string;atlasSha256:string};
  context:{root:number[];slot0:number[]|null;slot1:number[]|null;local:number[];slot2:number[]|null;tail:number[];
    projection:number[];modulate:number[];add:number[];textureFlag198:number};
  frames:{time:number;channel:number;linkIndex:number;packets:NativeDrawPacket[]}[];
}
const vec=(v:unknown,n:number):v is number[]=>Array.isArray(v)&&v.length===n&&v.every(Number.isFinite);
export function parseNativeFrameTrace(text:string):NativeFrameTrace {
  if(text.length>8*1024*1024)throw Error('Frame trace exceeds 8 MiB');
  const d=JSON.parse(text);
  if(d?.format!=='groove-native-spr-trace/1'||!GAMES.includes(d.game)||d.build!=='03FF4A3B'||typeof d.animation!=='string')throw Error('Invalid native trace header');
  const p=d.provenance,c=d.context;
  if(p?.scope!=='bounded-original-backend'||p.gpuState!=='stubbed'||!['synthetic-controls','recorded-controls'].includes(p.controlsKind)||typeof p.controlsSource!=='string'||
     ![p.mainSha256,p.sprSha256,p.atlasSha256].every(s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s)))throw Error('Missing trace provenance');
  if(!c||!['root','local','tail'].every(k=>vec(c[k],12))||!['slot0','slot1','slot2'].every(k=>c[k]===null||vec(c[k],12))||!vec(c.projection,16)||!vec(c.modulate,4)||!vec(c.add,4)||![0,1].includes(c.textureFlag198))throw Error('Invalid explicit trace controls');
  if(!vec(d.atlasSize,2)||!d.atlasSize.every((n:number)=>Number.isInteger(n)&&n>0&&n<=4096)||!Array.isArray(d.frames)||!d.frames.length||d.frames.length>256)throw Error('Invalid frame bounds');
  let count=0;
  for(const f of d.frames){
    if(!Number.isFinite(f.time)||f.time<0||f.time>1e7||!Number.isInteger(f.channel)||f.channel<0||!Number.isInteger(f.linkIndex)||f.linkIndex<0||!Array.isArray(f.packets))throw Error('Invalid native frame');
    count+=f.packets.length;if(count>65536)throw Error('Too many draw packets');
    for(const q of f.packets){
      if(!Number.isInteger(q.spriteIndex)||q.spriteIndex<0||!Number.isInteger(q.rectIndex)||q.rectIndex<0||!vec(q.rect,4)||!vec(q.localMatrix,12)||!vec(q.worldMatrix,12)||!vec(q.drawMatrix,16)||!vec(q.uvMatrix,16)||!vec(q.modulate,4)||!vec(q.add,4))throw Error('Invalid draw packet');
      const [x,y,w,h]=q.rect;if(x<0||y<0||w<=0||h<=0||x+w>d.atlasSize[0]||y+h>d.atlasSize[1])throw Error('Packet UV outside atlas');
      // This schema cannot assert final raster data that its bounded producer
      // never captured. A future complete GPU trace needs a new explicit scope.
      if(q.screenVertices!==null||!Array.isArray(q.unresolved)||q.unresolved.some((s:unknown)=>typeof s!=='string'))throw Error('Unproven final vertices in bounded trace');
    }
  }
  return d;
}
function mul4(a:number[],b:number[]){
  const r=new Array<number>(16).fill(0);
  for(let col=0;col<4;col++)for(let row=0;row<4;row++)for(let k=0;k<4;k++)r[col*4+row]+=a[k*4+row]*b[col*4+k];
  return r;
}
function affine4(m:readonly number[]){return [m[0],m[1],m[2],0,m[3],m[4],m[5],0,m[6],m[7],m[8],0,m[9],m[10],m[11],1];}

export function compareNativeFrame(trace:NativeFrameTrace,index:number,spr:NativeSpr){
  const f=trace.frames[index];if(!f)throw Error('Frame not found');
  const sample=sampleNativeSpr(spr,trace.animation,f.time,f.linkIndex)[0];
  if(sample.channel!==f.channel)throw Error('Native channel differs from SPR sampler');
  const parts=[...(sample.key?.parts??[])].reverse().filter(p=>p.rect[0]+p.rect[2]>=0);
  if(parts.length!==f.packets.length)throw Error('Native submit count differs');
  const c=trace.context;
  const world=sprWorldMatrix({managerRoot:c.root,object128:c.slot0,object130:c.slot1,localObject:c.local,object138:c.slot2,object88:c.tail});
  let maxError=0,coefficients=0;
  const check=(actual:number[],expected:readonly number[],label:string)=>actual.forEach((v,i)=>{
    const error=Math.abs(v-expected[i]);maxError=Math.max(maxError,error);coefficients++;
    if(error>0.0002+Math.abs(expected[i])*0.000002)throw Error(`Native ${label} mismatch: packet ${coefficients}, coefficient ${i}`);
  });
  parts.forEach((p,i)=>{
    const packet=f.packets[i];if(packet.rectIndex!==p.words[0]||packet.rect.some((n,k)=>n!==p.rect[k]))throw Error('Native atlas crop/order differs');
    const local=sprPartMatrix(p.transform),m=sprMultiply(local,world),[x,y,w,h]=p.rect;
    const scale=[w/2,0,0,0,0,(c.textureFlag198?h/2:-h/2),0,0,0,0,1,0,0,0,0,1];
    check(packet.localMatrix,local,'local matrix');check(packet.worldMatrix,m,'world matrix');
    check(packet.drawMatrix,mul4(c.projection,mul4(affine4(m),scale)),'draw matrix');
    const [aw,ah]=trace.atlasSize;
    check(packet.uvMatrix,[w/aw,0,0,0,0,h/ah,0,0,0,0,1,0,x/aw,y/ah,0,1],'UV matrix');
    check(packet.modulate,c.modulate,'modulate');check(packet.add,c.add,'add');
  });
  return {packets:parts.length,coefficients,maxError,finalRasterVerified:false as const};
}
