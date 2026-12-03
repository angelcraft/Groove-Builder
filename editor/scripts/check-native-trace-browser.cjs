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
  assert.deepEqual(errors,[]);console.log('Six native frames compared against private SPR/atlas; wrong texture hash rejected. No captures saved.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
