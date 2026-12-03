const {chromium}=require(process.env.GE_PLAYWRIGHT_MODULE||'playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 if(!process.env.GE_LOCAL_SPR||!process.env.GE_LOCAL_ATLAS||!process.env.GE_NATIVE_SPR_TRACE)throw Error('Provide private SPR, atlas and trace paths');
 const browser=await chromium.launch({executablePath:process.env.GE_CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 try{
  const page=await browser.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://localhost:4173');await page.getByRole('button',{name:'Stage & Intro',exact:true}).click();
  await page.locator('input[accept=".spr,.png"]').setInputFiles([process.env.GE_LOCAL_SPR,process.env.GE_LOCAL_ATLAS]);
  await page.locator('summary').filter({hasText:'Original SPR pose inspector'}).click();
  await page.locator('summary').filter({hasText:'Native frame trace comparison'}).click();
  await page.getByLabel('Native frame trace',{exact:true}).setInputFiles(process.env.GE_NATIVE_SPR_TRACE);
  const trace=page.locator('details').filter({has:page.locator('summary').filter({hasText:'Native frame trace comparison'})}).last();
  for(let i=0;i<6;i++){
    await page.getByLabel('Native trace frame',{exact:true}).selectOption(String(i));
    await page.waitForFunction(()=>[...document.querySelectorAll('[role="status"]')].some(e=>e.textContent.includes('coefficients match')));
    assert.match(await trace.getByRole('status').textContent(),/coefficients match/);
  }
  const fs=require('node:fs');const invalid=JSON.parse(fs.readFileSync(process.env.GE_NATIVE_SPR_TRACE,'utf8'));
  invalid.provenance.atlasSha256='0'.repeat(64);
  await page.getByLabel('Native frame trace',{exact:true}).setInputFiles({name:'wrong-binding.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(invalid))});
  await page.waitForFunction(()=>[...document.querySelectorAll('[role="status"]')].some(e=>e.textContent.includes('does not match')));
  // Exercise the real timeline Stage with the inspector closed and originals
  // restored from IndexedDB, preserving an unrelated storage sentinel.
  await page.evaluate(()=>localStorage.setItem('ge-stage-preservation-test','keep'));
  await page.reload();
  await page.locator('input[accept=".gtf,.gtl,.rhref,.rhre3,.json,.groove,.zip,audio/*"]').setInputFiles({
    name:'stage-check.gtf',mimeType:'text/plain',buffer:Buffer.from('first RING\nbgm 139\nstart 0\nend 16\nfinish 20\nat 12\nRING.hoop\n')});
  await page.getByRole('button',{name:'Timeline',exact:true}).click();
  await page.getByRole('button',{name:/Hoop Trundling/}).first().click();
  await page.getByRole('status').filter({hasText:'IndexedDB: original resources found'}).first().waitFor();
  const canvases=page.getByLabel('Remix Stage',{exact:true});
  const visible=await canvases.evaluateAll(cs=>cs.findIndex(c=>c.getBoundingClientRect().width>0));
  const stage=canvases.nth(visible);
  const before=await stage.evaluate(c=>c.toDataURL());
  await page.getByRole('button',{name:'Add Cue',exact:true}).first().click();
  await page.waitForTimeout(600);
  assert.ok(before!==await stage.evaluate(c=>c.toDataURL()),'Cue insertion must animate main Stage');
  assert.equal(await page.evaluate(()=>localStorage.getItem('ge-stage-preservation-test')),'keep');
  assert.deepEqual(errors,[]);console.log('Native trace/hash checks and closed-inspector Stage cue animation pass; local resources and sentinel preserved. No captures saved.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
