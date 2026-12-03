// SPR file layout and hold/step semantics from PR #10, main 03FF4A3B.
export interface SprPart {
  rect: number[]; transform: number[]; words: number[];
}
export interface SprKey { duration: number; parts: SprPart[]; groupIndex?: number; keyIndex?: number }
export interface SprChildReference {
  ref0: number; ref1: number; count: number; reserved: number; mode: number;
}
export interface SprChannel { next: number; keys: SprKey[]; children?: SprChildReference[] }
export interface NativeSpr { names: string[]; links: number[][]; channels: SprChannel[]; groups?: SprPart[][] }

export function parseNativeSpr(buffer: ArrayBuffer): NativeSpr {
  if (buffer.byteLength < 0x110 || buffer.byteLength > 16 * 1024 * 1024) throw Error('Invalid SPR size');
  const v = new DataView(buffer);
  const i = (p: number) => v.getInt32(p, true);
  const u = (p: number) => v.getUint32(p, true);
  const f = (p: number) => {
    const n = v.getFloat32(p, true);
    if (!Number.isFinite(n)) throw Error('Non-finite SPR transform or duration');
    return n;
  };
  if (u(0) & 1) throw Error('Import the original SPR file before relocation');
  const pointers = Array.from({length: 27}, (_, n) => Number(v.getBigUint64(56 + n * 8, true)));
  const table = (slot: number, count: number, stride: number) => {
    const start = pointers[slot];
    if (!Number.isSafeInteger(start) || start < 0x110 || count > 65536 ||
        start + count * stride > buffer.byteLength) throw Error('SPR table outside file bounds');
    return Array.from({length: count}, (_, n) => start + n * stride);
  };
  const rects = table(0, u(4), 16).map(p => [i(p), i(p+4), i(p+8), i(p+12)]);
  const parts = table(1, u(8), 60).map(p => {
    const rect = rects[i(p)];
    if (!rect) throw Error('Invalid SPR rectangle index');
    return {rect, transform: Array.from({length: 5}, (_, n) => f(p+4+n*4)),
      words: Array.from({length: 15}, (_, n) => i(p+n*4))};
  });
  let expanded = 0;
  const span = <T,>(items: T[], start: number, count: number): T[] => {
    expanded += count;
    if (start < 0 || count < 0 || start + count > items.length || expanded > 262144)
      throw Error('Invalid or excessive SPR reference span');
    return items.slice(start, start+count);
  };
  const groups = table(2, u(12), 8).map(p => span(parts, i(p), i(p+4)));
  const keys = table(3, u(16), 36).map((p,keyIndex) => {
    if (!groups[i(p)] || f(p+4) < 0) throw Error('Invalid SPR keyframe');
    return {duration: f(p+4), parts: groups[i(p)], groupIndex:i(p), keyIndex};
  });
  const children = table(4, u(20), 20).map(p => {
    const reference = {ref0:i(p), ref1:i(p+4), count:i(p+8), reserved:i(p+12), mode:i(p+16)};
    if (reference.count < 0 || reference.count > 65536) throw Error('Invalid SPR child instance count');
    return reference;
  });
  const channels = table(6, u(28), 112).map(p => ({
    next: i(p+20), keys: span(keys, i(p), i(p+4)),
    children: span(children, i(p+8), i(p+12)),
  }));
  if (channels.some(c => c.next < -1 || c.next >= channels.length)) throw Error('Invalid next channel');
  const names = table(21, u(44), 2).map(p => {
    const start = pointers[22] + v.getUint16(p, true);
    if (start < pointers[22] || start >= buffer.byteLength) throw Error('Invalid SPR name offset');
    let end = start;
    while (end < buffer.byteLength && end-start < 255 && v.getUint8(end)) end++;
    if (end === buffer.byteLength || end-start === 255) throw Error('Unterminated SPR name');
    return new TextDecoder('utf-8', {fatal:true}).decode(buffer.slice(start,end));
  });
  const links = table(5, u(24), 12).map(p => [u(p), u(p+4), u(p+8)]);
  if (links.some(l => l[0] >= names.length || l[1] >= channels.length)) throw Error('Invalid SPR name link');
  return {names, links, channels, groups};
}

// PR #10 b69f8a0: these are object references, not geometric sprite parents.
// Runtime name/baked tables must be supplied by the caller once resolved.
export type SprChildTarget =
  | {kind: 'none'}
  | {kind: 'local-node'; id: number; count: number}
  | {kind: 'same-object'; index: number; count: number}
  | {kind: 'named-object' | 'baked-object'; index: number; count: number}
  | {kind: 'unresolved'; reference: SprChildReference};

export function resolveSprChild(reference: SprChildReference): SprChildTarget {
  const {ref0, ref1, count, mode} = reference;
  if (ref0 < 0 && ref1 < 0) return {kind:'none'};
  if (ref0 >= 0 && ref1 < 0) return {kind:'local-node', id:ref0, count};
  if (mode === 0) return {kind:'same-object', index:ref1, count};
  if (mode === 1) return {kind:'named-object', index:ref1, count};
  if (mode === 2) return {kind:'baked-object', index:ref1, count};
  return {kind:'unresolved', reference};
}

export function sampleNativeSpr(spr: NativeSpr, name: string, time: number, selectedLink?: number) {
  if (!Number.isFinite(time) || time < 0 || time > 1e7) throw Error('Invalid SPR time');
  const ordinal = spr.names.indexOf(name);
  if (ordinal < 0) throw Error('Animation name missing from SPR');
  if(selectedLink !== undefined && (!Number.isInteger(selectedLink) || !spr.links[selectedLink] || spr.links[selectedLink][0]!==ordinal))
    throw Error('SPR actor link does not belong to selected clip');
  return spr.links.map((link,linkIndex)=>({link,linkIndex}))
    .filter(({link,linkIndex}) => link[0] === ordinal && (selectedLink===undefined || selectedLink===linkIndex))
    .map(({link,linkIndex}) => {
    let index = link[1], remaining = time;
    const visited = new Map<number, number>();
    for (let hop = 0; hop < 1024; hop++) {
      const c = spr.channels[index];
      const prior = visited.get(index);
      if (prior !== undefined) {
        const cycle = prior - remaining;
        if (cycle <= 0) throw Error('SPR zero-duration cycle');
        remaining %= cycle;
        visited.clear();
      }
      visited.set(index, remaining);
      for (const key of c.keys) {
        if (remaining < key.duration) return {channel: index, key, linkIndex};
        remaining -= key.duration;
      }
      if (c.next === -1) return {channel: index, key: c.keys.at(-1), linkIndex};
      index = c.next;
    }
    throw Error('SPR channel traversal limit');
  });
}
