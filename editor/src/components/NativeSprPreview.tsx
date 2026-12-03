import { readSprResources, writeSprResources, readLocalServerSprResources } from '../engine/sprLocalResources.ts';
import { useEffect, useMemo, useRef, useState } from 'react';
import { parseNativeSpr, type NativeSpr } from '../engine/nativeSpr.ts';
import type { Timeline } from '../engine/gtfEngine.ts';
import { drawSprLayer, sprPoseLayers, sprAnimationBounds, sprFitView, type SprLayer } from '../engine/sprGeometry.ts';
import { sprActorLinks, preferredSprActor, hoopCatalogStatus } from '../engine/hoopCatalog.ts';
import {originalSprClock,type OriginalSprFrame} from '../stage/originalSprStage.ts';
import {NativeFrameTraceInspector} from './NativeFrameTrace.tsx';

export function NativeSprPreview({ timeline, currentTick, onStageFrame, onResourceStatus }: {timeline: Timeline; currentTick: number; onStageFrame?:(frame:OriginalSprFrame|undefined)=>void; onResourceStatus?:(status:string)=>void}) {
  const [spr, setSpr] = useState<NativeSpr>();
  const [atlas, setAtlas] = useState<HTMLImageElement>();
  const [name, setName] = useState('Jump');
  const [actor, setActor] = useState<number>();
  const actors = useMemo(()=>spr ? sprActorLinks(spr,name) : [],[spr,name]);
  const [time, setTime] = useState(0);
  const [unitsPerBeat, setUnitsPerBeat] = useState('');
  const [cueFit,setCueFit]=useState(true);
  const [useInStage,setUseInStage] = useState(true);
  const [error, setError] = useState('');
  const [layers, setLayers] = useState<SprLayer[]>([]);
  const [solo, setSolo] = useState('');
  const [outlines, setOutlines] = useState(false);
  const [alpha, setAlpha] = useState('');
  const [hashes,setHashes]=useState<{spr:string;atlas:string}>();
  const canvas = useRef<HTMLCanvasElement>(null);
  const animationGeometry = useMemo(() => {
    try { return {bounds:spr ? sprAnimationBounds(spr,name,actor,'file-texture-fit') : undefined,error:''}; }
    catch(e) { return {bounds:undefined,error:String(e)}; }
  }, [spr,name,actor]);
  const stageFrame=useMemo<OriginalSprFrame|undefined>(()=>spr&&atlas&&useInStage ?
    {spr,atlas,name:cueFit&&spr.names.includes('Jump')?'Jump':name,actor:cueFit&&spr.names.includes('Jump')?preferredSprActor(spr,'Jump'):actor,cueFit,manualTime:time,unitsPerBeat:unitsPerBeat!==''?Number(unitsPerBeat):undefined}:undefined,
    [spr,atlas,useInStage,name,actor,time,unitsPerBeat,cueFit]);
  useEffect(()=>{onStageFrame?.(stageFrame);},[stageFrame,onStageFrame]);
  const sampleTime = originalSprClock(timeline,currentTick,{manualTime:time,unitsPerBeat:unitsPerBeat!==''?Number(unitsPerBeat):undefined});

  const [resourceStatus, setResourceStatus] = useState('');
  const importVersion = useRef(0);

  async function load(files: Iterable<File> | null, persist = true) {
    if (!files) return;
    const version = ++importVersion.current;
    setError('');
    try {
      const selected = Array.from(files);
      const sprite = selected.find(f => /\.spr$/i.test(f.name));
      const png = selected.find(f => /\.png$/i.test(f.name));
      if (!sprite || !png) throw Error('Select both the original SPR and its decoded PNG atlas.');
      if (sprite.size > 16*1024*1024 || png.size > 32*1024*1024)
        throw Error('SPR or atlas exceeds the local import size limit');
      const spriteBytes=await sprite.arrayBuffer();
      const parsed = parseNativeSpr(spriteBytes);
      const url = URL.createObjectURL(png);
      const image = new Image();
      try {
        image.src = url;
        await image.decode();
        if (image.width > 4096 || image.height > 4096) throw Error('Atlas exceeds 4096 pixels');
      } finally { URL.revokeObjectURL(url); }
      if (version !== importVersion.current) return;
      if (persist) await writeSprResources({sprite, atlas: png});
      if (version !== importVersion.current) return;
      const probe = document.createElement('canvas');
      probe.width=image.width; probe.height=image.height;
      const pixels=probe.getContext('2d')!;
      pixels.drawImage(image,0,0);
      const rgba=pixels.getImageData(0,0,image.width,image.height).data;
      let clear=0, partial=0;
      for(let i=3;i<rgba.length;i+=4) { if(rgba[i]===0) clear++; else if(rgba[i]<255) partial++; }
      setAlpha(`${image.width} x ${image.height}; alpha: ${clear} transparent, ${partial} partial pixels`);
      const hash=async(b:ArrayBuffer)=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),n=>n.toString(16).padStart(2,'0')).join('');
      const [sprHash,atlasHash]=await Promise.all([hash(spriteBytes),png.arrayBuffer().then(hash)]);
      if(version!==importVersion.current)return;
      setHashes({spr:sprHash,atlas:atlasHash});
      setSpr(parsed); setAtlas(image); setSolo('');
      setName(parsed.names.includes('Jump') ? 'Jump' : parsed.names[0]);
      setActor(preferredSprActor(parsed,parsed.names.includes('Jump') ? 'Jump' : parsed.names[0]));
      setTime(0);
      setResourceStatus(persist?'Local SPR and atlas saved on this device. They reload when the editor opens.':'Original SPR and atlas loaded locally. Existing stored resources unchanged.');
    } catch (e) {
      if (version === importVersion.current) setError(String(e));
    }
  }

  useEffect(() => {
    let active = true;
    void readSprResources().catch(()=>undefined).then(async resources => {
      const stored=Boolean(resources);
      resources ??= await readLocalServerSprResources();
      if(active)onResourceStatus?.(stored?'IndexedDB: original resources found':resources?'Local folder: original resources found (IndexedDB unchanged)':'Original SPR/atlas unavailable');
      if (active && resources && importVersion.current === 0)
        void load([resources.sprite, resources.atlas], false);
    }).catch(e => { if (active) setError('Local resource storage unavailable: ' + String(e)); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0,0,640,360);
    if (!spr || !atlas) return;
    try {
      if(animationGeometry.error) throw Error(animationGeometry.error);
      const pose = sprPoseLayers(spr,name,sampleTime,actor,'file-texture-fit');
      setLayers(pose);
      const view = sprFitView(animationGeometry.bounds,640,360);
      for (const layer of pose) {
        if(solo && solo !== `${layer.linkIndex}:${layer.channel}:${layer.drawIndex}`) continue;
        drawSprLayer(ctx,atlas,layer,view);
        if(outlines) {
          ctx.beginPath();
          layer.vertices.forEach(([x,y],i)=>{
            if(i===0)ctx.moveTo(view.x+x*view.scale,view.y+y*view.scale);
            else ctx.lineTo(view.x+x*view.scale,view.y+y*view.scale);
          });
          ctx.closePath(); ctx.strokeStyle='#22d3ee';ctx.stroke();
        }
      }
      setError('');
    } catch (e) { ctx.clearRect(0,0,640,360); setError(String(e)); }
  }, [spr,atlas,name,sampleTime,solo,outlines,animationGeometry,actor]);

  return <details className="p-3 text-xs text-slate-300 bg-slate-950">
    <summary>Original SPR pose inspector</summary>
    <label><input type="checkbox" checked={cueFit} onChange={e=>setCueFit(e.target.checked)}/> Stage: Jump on hoop cues (fit to cue duration; native clock unverified)</label>
    <p className="my-2">Original quads and atlas UV; identity parents. Each link is selectable separately; its live actor binding is unresolved. Camera fits the whole animation without moving nodes. File-texture vertex/UV binding follows the native batch builder. Live scene parents and camera remain unverified.
      Timing uses original SPR units. Set units per beat only from a verified scene clock.</p>
    <input type="file" accept=".spr,.png" multiple onChange={e => {void load(e.target.files ? Array.from(e.target.files) : null); e.target.value='';}} />
    {resourceStatus && <p role="status" className="my-2">{resourceStatus}</p>}
    {spr && <button type="button" onClick={() => {
      ++importVersion.current;
      void writeSprResources().then(() => {
        setSpr(undefined); setAtlas(undefined); setResourceStatus('Local SPR resources removed.');
      }).catch(e => setError(String(e)));
    }}>Forget local SPR resources</button>}
    {spr && <div className="flex flex-wrap gap-2 my-2">
      <select className="bg-slate-800" value={name} aria-label="SPR clip" onChange={e=>{setName(e.target.value);setActor(preferredSprActor(spr,e.target.value));setSolo('');setTime(0);}}>
        {spr.names.map((n,i)=><option key={i}>{n}</option>)}
      </select>
      <label>Actor link <select aria-label="SPR actor" className="bg-slate-800" value={actor ?? ''} onChange={e=>{setActor(e.target.value==='' ? undefined : Number(e.target.value));setSolo('');}}>
        <option value="">All links (unresolved scene placement)</option>
        {actors.map(a=><option key={a.linkIndex} value={a.linkIndex}>Link {a.linkIndex} / {a.chain.join(' > ')} {a.visible ? '' : '(property only)'}</option>)}
      </select></label>
      <button type="button" onClick={()=>setTime(t=>Math.max(0,t-1))}>-1 unit</button>
      <input aria-label="SPR time" className="bg-slate-800 w-20" type="number" min="0" max="10000000"
        value={time} onChange={e=>setTime(Number(e.target.value))} />
      <button type="button" onClick={()=>setTime(t=>Math.min(1e7,t+1))}>+1 unit</button>
      <label>Units per beat <input className="bg-slate-800 w-20" type="number" min="0.001"
        value={unitsPerBeat} onChange={e=>setUnitsPerBeat(e.target.value)} /></label>
      <span>{sampleTime.toFixed(2)} SPR units</span>
    </div>}
    {spr && <div className="my-2">
      <label><input type="checkbox" checked={useInStage} onChange={e=>setUseInStage(e.target.checked)} /> Use originals in Stage (fit camera)</label>
      <p>{hoopCatalogStatus(spr)}</p>
      <p>{alpha}</p>
      <label><input type="checkbox" checked={outlines} onChange={e=>setOutlines(e.target.checked)} /> Quad outlines</label>
      <label className="ml-3">Layer <select aria-label="SPR layer" className="bg-slate-800" value={solo} onChange={e=>setSolo(e.target.value)}>
        <option value="">All layers (native submit order)</option>
        {layers.map(l=><option key={`${l.linkIndex}:${l.channel}:${l.drawIndex}`} value={`${l.linkIndex}:${l.channel}:${l.drawIndex}`}>Link {l.linkIndex}, channel {l.channel}, layer {l.drawIndex}, rect {l.rectIndex}</option>)}
      </select></label>
      <details><summary>Layer coordinates and UV</summary>
        <ol>{layers.map(l=><li key={`${l.linkIndex}:${l.channel}:${l.drawIndex}`}>
          Link {l.linkIndex}, channel {l.channel}, layer {l.drawIndex}, rect {l.rectIndex}: UV [{l.part.rect.join(', ')}];
          vertices {l.vertices.map(v=>`(${v[0].toFixed(2)}, ${v[1].toFixed(2)})`).join(' ')}
        </li>)}</ol>
      </details>
    </div>}
    <NativeFrameTraceInspector spr={spr} hashes={hashes}/>
    {error && <p role="alert">{error}</p>}
    <canvas ref={canvas} width={640} height={360} aria-label="Original SPR pose" className="w-full object-contain" style={{backgroundColor:'#475569',backgroundImage:'conic-gradient(#334155 25%, transparent 0 50%, #334155 0 75%, transparent 0)',backgroundSize:'24px 24px'}} />
  </details>;
}
