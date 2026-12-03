import {useState} from 'react';
import type {NativeSpr} from '../engine/nativeSpr.ts';
import {parseNativeFrameTrace,compareNativeFrame,type NativeFrameTrace} from '../engine/nativeSprTrace.ts';

export function NativeFrameTraceInspector({spr,hashes}:{spr?:NativeSpr;hashes?:{spr:string;atlas:string}}){
  const [trace,setTrace]=useState<NativeFrameTrace>(),[index,setIndex]=useState(0),[error,setError]=useState('');
  let result='';
  if(trace&&spr)try{
    if(!hashes||hashes.spr!==trace.provenance.sprSha256||hashes.atlas!==trace.provenance.atlasSha256)throw Error('Trace does not match these local SPR/atlas hashes');
    const r=compareNativeFrame(trace,index,spr);
    result=`${r.packets} packets / ${r.coefficients} coefficients match; max difference ${r.maxError.toExponential(2)}`;
  }catch(e){result=String(e);}
  return <details className="my-2"><summary>Native frame trace comparison</summary>
    <p>Load a private trace from capture-native-spr.py. This compares original backend matrices; it does not invent final screen positions.</p>
    <input aria-label="Native frame trace" type="file" accept=".json" onChange={e=>{
      const file=e.target.files?.[0];e.target.value='';if(!file)return;
      if(file.size>8*1024*1024){setError('Trace exceeds 8 MiB');return;}
      void file.text().then(text=>{setTrace(parseNativeFrameTrace(text));setIndex(0);setError('');}).catch(e=>setError(String(e)));
    }}/>
    {trace&&<><p>{trace.game} / {trace.animation} / {trace.provenance.controlsKind}. GPU state stubbed; final raster unverified.</p>
      <label>Frame <select aria-label="Native trace frame" className="bg-slate-800" value={index} onChange={e=>setIndex(Number(e.target.value))}>
        {trace.frames.map((f,i)=><option key={i} value={i}>{i}: {f.time} units / link {f.linkIndex} / channel {f.channel}</option>)}
      </select></label><p role="status">{result||'Load matching original SPR and atlas first.'}</p>
      <details><summary>Original draw instructions</summary><ol>{trace.frames[index].packets.map((p,i)=><li key={i}>
        Submit {i}: rect {p.rectIndex} [{p.rect.join(', ')}];
        world [{p.worldMatrix.map(n=>n.toFixed(4)).join(', ')}]; UV matrix [{p.uvMatrix.map(n=>n.toFixed(6)).join(', ')}].
        Unresolved: {p.unresolved.join('; ')}.
      </li>)}</ol></details>
    </>}{error&&<p role="alert">{error}</p>}
  </details>;
}
