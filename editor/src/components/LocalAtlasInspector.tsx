import { useState } from 'react';
import type { LocalAssetRecord } from '../engine/localAssetVault.ts';

export function LocalAtlasInspector({ asset }: { asset: LocalAssetRecord }) {
  const [index, setIndex] = useState(0);
  const frames = asset.atlasFrames ?? [];
  const selected = frames[index] ? index : 0;
  const frame = frames[selected];
  if (!frame || !asset.imageDataUrl || !asset.width || !asset.height) return null;

  return (
    <details className="text-xs text-slate-300">
      <summary className="cursor-pointer">Inspect atlas frames</summary>
      <label className="mt-2 flex items-center gap-2">
        Frame
        <select
          className="bg-slate-900 rounded px-2 py-1"
          value={selected}
          onChange={(event) => setIndex(Number(event.target.value))}
        >
          {frames.map((item, i) => <option key={i} value={i}>{item.name}</option>)}
        </select>
      </label>
      <div className="mt-2 flex items-center gap-2">
        <button type="button" disabled={selected === 0} onClick={() => setIndex(selected - 1)}>
          Previous frame
        </button>
        <span aria-live="polite">{selected + 1} / {frames.length}</span>
        <button type="button" disabled={selected === frames.length - 1}
          onClick={() => setIndex(selected + 1)}>
          Next frame
        </button>
      </div>
      <svg
        className="mt-2 h-32 max-w-full bg-slate-900"
        role="img"
        aria-label={frame.name}
        viewBox={`${frame.x} ${frame.y} ${frame.w} ${frame.h}`}
      >
        <image href={asset.imageDataUrl} width={asset.width} height={asset.height} />
      </svg>
      <p className="mt-1 font-mono">{frame.x}, {frame.y} · {frame.w} × {frame.h}</p>
    </details>
  );
}
