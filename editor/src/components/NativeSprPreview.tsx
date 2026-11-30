import { sprPartMatrix } from '../engine/sprMatrix.ts';
import { readSprResources, writeSprResources } from '../engine/sprLocalResources.ts';
import { useEffect, useRef, useState } from 'react';
import { parseNativeSpr, sampleNativeSpr, type NativeSpr } from '../engine/nativeSpr.ts';
import type { Timeline } from '../engine/gtfEngine.ts';
import { TPB } from '../engine/cues.ts';

export function NativeSprPreview({ timeline, currentTick }: {timeline: Timeline; currentTick: number}) {
  const [spr, setSpr] = useState<NativeSpr>();
  const [atlas, setAtlas] = useState<HTMLImageElement>();
  const [name, setName] = useState('Jump');
  const [time, setTime] = useState(0);
  const [unitsPerBeat, setUnitsPerBeat] = useState('');
  const [error, setError] = useState('');
  const canvas = useRef<HTMLCanvasElement>(null);
  const cue = timeline.events.filter(e => e.op === 'call' && e.game === 'RING' && e.fn === 0x217960 && e.tick <= currentTick).at(-1);
  const synchronized = unitsPerBeat !== '' && Number(unitsPerBeat) > 0 && cue;
  const sampleTime = synchronized ? (currentTick - cue.tick) / TPB * Number(unitsPerBeat) : time;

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
      const parsed = parseNativeSpr(await sprite.arrayBuffer());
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
      setSpr(parsed); setAtlas(image);
      setName(parsed.names.includes('Jump') ? 'Jump' : parsed.names[0]);
      setTime(0);
      setResourceStatus('Local SPR and atlas saved on this device. They reload when the editor opens.');
    } catch (e) {
      if (version === importVersion.current) setError(String(e));
    }
  }

  useEffect(() => {
    let active = true;
    void readSprResources().then(resources => {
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
      const states = sampleNativeSpr(spr, name, sampleTime);
      const seen = new Set<string>();
      for (const state of states) {
        if (!state.key) continue;
        // Duplicate name links can address the identical channel.
        const id = state.channel + ':' + spr.channels[state.channel].keys.indexOf(state.key);
        if (seen.has(id)) continue;
        seen.add(id);
        for (const part of state.key.parts) {
          const [x,y,w,h] = part.rect;
          if (x === -43 && y === 6 && w === 37 && h === 37) continue;
          if (x < 0 || y < 0 || w <= 0 || h <= 0 || x+w > atlas.width || y+h > atlas.height)
            throw Error('Unresolved or out-of-bounds atlas rectangle');
          const matrix = sprPartMatrix(part.transform);
          ctx.save();
          ctx.translate(320, 180);
          ctx.scale(.5, .5);
          ctx.transform(matrix[0], matrix[1], matrix[3], matrix[4], matrix[9], matrix[10]);
          ctx.drawImage(atlas,x,y,w,h,-w/2,-h/2,w,h);
          ctx.restore();
        }
      }
      setError('');
    } catch (e) { ctx.clearRect(0,0,640,360); setError(String(e)); }
  }, [spr,atlas,name,sampleTime]);

  return <details className="p-3 text-xs text-slate-300 bg-slate-950">
    <summary>Original SPR pose inspector</summary>
    <p className="my-2">Load a local SPR and decoded PNG atlas. Native local TRS and centered pivot verified; world hierarchy and projection pending.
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
      <select className="bg-slate-800" value={name} onChange={e=>setName(e.target.value)}>
        {spr.names.map((n,i)=><option key={i}>{n}</option>)}
      </select>
      <button type="button" onClick={()=>setTime(t=>Math.max(0,t-1))}>−1 unit</button>
      <input aria-label="SPR time" className="bg-slate-800 w-20" type="number" min="0" max="10000000"
        value={time} onChange={e=>setTime(Number(e.target.value))} />
      <button type="button" onClick={()=>setTime(t=>Math.min(1e7,t+1))}>+1 unit</button>
      <label>Units per beat <input className="bg-slate-800 w-20" type="number" min="0.001"
        value={unitsPerBeat} onChange={e=>setUnitsPerBeat(e.target.value)} /></label>
      <span>{sampleTime.toFixed(2)} SPR units</span>
    </div>}
    {error && <p role="alert">{error}</p>}
    <canvas ref={canvas} width={640} height={360} className="w-full max-h-80 object-contain" />
  </details>;
}
