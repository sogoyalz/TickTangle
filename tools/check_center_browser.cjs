// Offline Chromium regression check against a dashboard with completed demo runs.
const {chromium}=require('playwright');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('network');return r.abort()});
  page.setDefaultTimeout(5000);
  await page.goto(pathToFileURL(resolve(process.argv[2])).href);
  await page.locator('#book .facts').waitFor();
  assert.equal(await page.locator('.session').count(),8);
  for(const width of [320,390,768,1280]){
   await page.setViewportSize({width,height:880});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  }
  await page.getByRole('button',{name:'Synthetic'}).click();
  assert.ok(await page.locator('details').count()>=5);
  await page.locator('#sample').selectOption({index:4});
  assert.match(await page.locator('#book').innerText(),/7,322/);
  await page.locator('summary').first().click();
  await page.waitForTimeout(2300);
  assert.equal(await page.locator('details[open]').count(),1);
  await page.getByRole('button',{name:'Issues'}).click();
  assert.equal(await page.locator('summary .ok').count(),0);
  await page.getByRole('button',{name:'All'}).click();
  await page.evaluate(()=>scrollTo(0,0));
  if(process.argv[3])await page.screenshot({path:process.argv[3]});
  await page.evaluate(()=>{window.updateCenter({...state,updated:new Date().toISOString(),live:true,
    active:{id:'test',kind:'Integrity',label:'test',stage:'Checking gzip',done:4,total:10,rate:2e6,eta:8},
    rss:123456789,cpu:4})});
  assert.match(await page.locator('#activity').innerText(),/40%/);
  assert.deepEqual(errors,[]);
  console.log('Offline status, 8 sessions, selection, filters, live progress and 4 widths passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
