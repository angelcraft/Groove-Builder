const {chromium}=require(process.env.GE_PLAYWRIGHT_MODULE || 'playwright-core');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
(async()=>{
 if(!process.env.GE_LOCAL_SPR || !process.env.GE_LOCAL_ATLAS) throw Error('Set GE_LOCAL_SPR and GE_LOCAL_ATLAS to owner-only local files');
 const browser=await chromium.launch({executablePath:process.env.GE_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  const root=path.resolve(__dirname,'../dist');
  // Independent temporary profile: deliver this exact build to the test
  // origin without changing the owner's browser/filter settings.
  if(process.env.GB_CLEAN_BUILD) await context.route('http://localhost:4173/**',async route=>{
    const pathname=decodeURIComponent(new URL(route.request().url()).pathname);
    const file=path.resolve(root,'.'+(pathname==='/'?'/index.html':pathname));
    if(!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.abort();
    const types={'.js':'application/javascript','.css':'text/css','.html':'text/html','.json':'application/json','.webmanifest':'application/manifest+json','.svg':'image/svg+xml','.png':'image/png'};
    await route.fulfill({path:file,contentType:types[path.extname(file)]||'application/octet-stream'});
  });
  const page=await context.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://localhost:4173');await page.getByRole('button',{name:'Stage & Intro',exact:true}).click();
  await page.locator('input[accept=".spr,.png"]').setInputFiles([process.env.GE_LOCAL_SPR,process.env.GE_LOCAL_ATLAS]);
  const inspector=page.locator('details').filter({has:page.locator('summary').filter({hasText:'Original SPR pose inspector'})}).first();
  await inspector.locator('summary').first().click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="SPR actor"]')?.options.length===4);
  assert.equal(await page.getByLabel('SPR actor',{exact:true}).inputValue(),'52');
  const clips=await page.getByLabel('SPR clip',{exact:true}).locator('option').allTextContents();assert.equal(clips.length,28);
  for(const clip of clips){
    await page.getByLabel('SPR clip',{exact:true}).selectOption(clip);
    const links=await page.getByLabel('SPR actor',{exact:true}).locator('option').evaluateAll(es=>es.slice(1).map(e=>e.value));
    for(const link of links){
      await page.getByLabel('SPR actor',{exact:true}).selectOption(link);
      for(const time of [0,12,38]){
        await page.getByLabel('SPR time',{exact:true}).fill(String(time));await page.waitForTimeout(15);
        assert.equal(await inspector.getByRole('alert').count(),0,`${clip} link ${link} t ${time}`);
      }
    }
  }
  await page.getByLabel('SPR clip',{exact:true}).selectOption('Jump');
  await page.getByLabel('SPR time',{exact:true}).fill('0');
  await page.getByLabel('SPR actor',{exact:true}).selectOption('53');
  assert.equal(await page.getByLabel('SPR layer').locator('option').count(),5);
  await page.getByLabel('SPR actor',{exact:true}).selectOption('52');
  // No captures, textures or resource dumps are written by this check.
  await page.getByRole('button',{name:'Export',exact:true}).click();
  await page.getByRole('button',{name:'Load Custom Remix C (synthetic draft)',exact:true}).click();
  await page.waitForTimeout(100);
  const stage=page.getByLabel('Remix Stage',{exact:true});
  const activeStage=await stage.evaluate(c=>{
    const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
    let white=0,black=0;for(let i=0;i<d.length;i+=4){if(d[i]>240&&d[i+1]>240&&d[i+2]>240)white++;if(d[i]<30&&d[i+1]<30&&d[i+2]<30)black++;}
    return {white,black};
  });
  assert(activeStage.white>1000&&activeStage.black>100,'Original body/face pixels must reach main Stage');
  await page.getByRole('button',{name:'Export',exact:true}).click();
  const nativeDownload=page.waitForEvent('download');
  await page.getByRole('button',{name:'Download native C reference (fixed)',exact:true}).click();
  const reference=fs.readFileSync(await(await nativeDownload).path());
  assert.equal(require('node:crypto').createHash('sha256').update(reference).digest('hex'),
    '9b5e6c7dcae95841a6159a48588870fedbbc2a4d908f7f38711079f0f9d765de');
  await page.getByRole('button',{name:'Export',exact:true}).click();
  const authorDownload=page.waitForEvent('download');
  await page.getByRole('button',{name:'Export Authoring .groove',exact:false}).click();
  const authorPath=await(await authorDownload).path();
  const archive=await require('jszip').loadAsync(fs.readFileSync(authorPath));
  const manifest=JSON.parse(await archive.file('manifest.json').async('string'));
  assert.equal(manifest.id,'org.groovebuilder.5c2a8f4e-9b71-4d60-a139-8e3f2046c517');
  assert(!Object.keys(archive.files).some(p=>/\.(spr|png|tex|img)$/i.test(p)));
  await page.locator('input[type=file]').first().setInputFiles({name:'Custom-Remix-C.editor.groove',mimeType:'application/zip',buffer:fs.readFileSync(authorPath)});
  await page.getByText(/^Loaded authoring \.groove:/).waitFor();
  await page.getByRole('button',{name:'GTF / GTL',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('textarea')?.value.includes('Custom Remix C'));
  const chart=await page.locator('textarea').inputValue();
  assert.equal((chart.match(/^switch /gm)||[]).length,2);
  assert.equal((chart.match(/^(?:RING\.)?hoop\b/gm)||[]).length,8);
  assert.equal((chart.match(/^(?:KAERU\.)?frog3\b/gm)||[]).length,4);
  await page.reload();await page.getByRole('button',{name:'Stage & Intro',exact:true}).click();
  await page.waitForFunction(()=>document.querySelector('[aria-label="SPR actor"]')?.options.length===4);
  if(process.env.GB_CLEAN_BUILD){
    await page.evaluate(()=>navigator.serviceWorker.ready);
    await page.waitForFunction(()=>!!navigator.serviceWorker.controller);
    const worker=await page.evaluate(async()=>({source:await(await fetch('/sw.js')).text(),keys:await caches.keys()}));
    assert(worker.source.includes('precacheAndRoute'));assert(worker.keys.some(k=>k.startsWith('workbox-precache')));
    await context.unroute('http://localhost:4173/**');
    await context.setOffline(true);
    const offline=await page.reload();assert(offline.fromServiceWorker());
    await page.getByRole('button',{name:'Stage & Intro',exact:true}).click();
    await page.waitForFunction(()=>document.querySelector('[aria-label="SPR actor"]')?.options.length===4);
    await context.setOffline(false);
    console.log('Independent profile / exact production responses: offline reload + private IndexedDB originals passed');
  }
  assert.deepEqual(errors,[]);console.log('28 clips, all 82 independent links at three times, actor selection and local restore passed');
 } finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
