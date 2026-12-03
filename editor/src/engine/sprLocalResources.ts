export interface SprResources { sprite: File; atlas: File }

async function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('groove_spr_resources', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('resources');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function readSprResources(): Promise<SprResources | undefined> {
  const db = await database();
  try {
    return await new Promise((resolve, reject) => {
      const transaction = db.transaction('resources', 'readonly');
      const request = transaction.objectStore('resources').get('ring');
      transaction.oncomplete = () => resolve(request.result);
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error ?? Error('Local SPR read aborted'));
    });
  } finally { db.close(); }
}

export async function writeSprResources(resources?: SprResources): Promise<void> {
  const db = await database();
  try {
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction('resources', 'readwrite');
      const store = transaction.objectStore('resources');
      if (resources) store.put(resources, 'ring');
      else store.delete('ring');
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error);
      transaction.onabort = () => reject(transaction.error ?? Error('Local SPR write aborted'));
    });
  } finally { db.close(); }
}

// Only the explicitly configured loopback server exposes these two files.
// Never overwrites an existing IndexedDB resource pair.
export async function readLocalServerSprResources():Promise<SprResources|undefined>{
  if(!['localhost','127.0.0.1','[::1]'].includes(location.hostname))return;
  const responses=await Promise.all(['/__local/ring/main.spr','/__local/ring/atlas.png'].map(url=>fetch(url,{cache:'no-store'})));
  if(responses.some(r=>!r.ok))return;
  const [sprite,atlas]=await Promise.all(responses.map(r=>r.blob()));
  // An old SPA fallback can return HTML with status 200. Do not persist it.
  if(sprite.type.includes('text/html')||!atlas.type.startsWith('image/png'))return;
  return {sprite:new File([sprite],'main.spr'),atlas:new File([atlas],'atlas.png',{type:'image/png'})};
}
