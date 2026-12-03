import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../dist');
const localArg=process.argv.indexOf('--assets-dir');
const localDir=process.env.GROOVE_LOCAL_SPR_DIR || (localArg>=0?process.argv[localArg+1]:undefined);
const privateRoot=localDir && path.resolve(localDir);
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json','.webmanifest':'application/manifest+json','.png':'image/png','.svg':'image/svg+xml','.spr':'application/octet-stream'};
const server=http.createServer(async(req,res)=>{
 try{
  if(!['localhost:4173','127.0.0.1:4173','[::1]:4173'].includes(req.headers.host)) {res.writeHead(403);res.end();return;}
  if(req.headers.origin && !['http://localhost:4173','http://127.0.0.1:4173'].includes(req.headers.origin)){res.writeHead(403);res.end();return;}
  if(req.method!=='GET'&&req.method!=='HEAD'){res.writeHead(405);res.end();return;}
  const url=new URL(req.url,'http://localhost:4173');
  let file;
  if(url.pathname.startsWith('/__local/')){
   const names={'/__local/ring/main.spr':'main.spr','/__local/ring/atlas.png':'atlas.png'};
   if(!privateRoot||!names[url.pathname]){res.writeHead(404);res.end();return;}
   file=path.join(privateRoot,names[url.pathname]);
  }else{
   const decoded=decodeURIComponent(url.pathname);
   file=path.resolve(root,'.'+decoded);
   if(file!==root&&!file.startsWith(root+path.sep)){res.writeHead(403);res.end();return;}
   if(!path.extname(file)||decoded.endsWith('/'))file=path.join(root,'index.html');
  }
  const data=await fs.readFile(file);
  res.writeHead(200,{'Content-Type':mime[path.extname(file)]||'application/octet-stream','Cache-Control':'no-store','Cross-Origin-Resource-Policy':'same-origin','Cross-Origin-Opener-Policy':'same-origin-allow-popups','X-Content-Type-Options':'nosniff'});
  res.end(req.method==='HEAD'?undefined:data);
 }catch{res.writeHead(404,{'Cache-Control':'no-store'});res.end('Not found');}
});
server.listen(4173,'localhost',()=>console.log('Groove Builder: http://localhost:4173 (local assets: '+Boolean(privateRoot)+')'));
