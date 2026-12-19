'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const {readFileSync}=require('node:fs');
(async()=>{
 const browser=await engine.launch({headless:true});
 try {
  const page=await browser.newPage({acceptDownloads:true});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('external request');return r.abort()});
  const click=s=>page.locator(s).click();
  const tab=s=>click('[data-tab="'+s+'"]');
  const text=s=>page.locator(s).innerText();
  const paths=process.argv.slice(2);
  for(const file of paths.length?paths:[resolve(__dirname,'index.html')]){
    await page.goto(pathToFileURL(resolve(file)).href+'#dashboard');
    assert.deepEqual(errors,[]);
    assert.equal(await text('#title'),'Session dashboard');
    for(const width of [320,390,550,768,1024,1366,1600]){
      await page.setViewportSize({width,height:910});
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,String(width));
      assert.ok(await page.locator('#dbPlot').isVisible());
      if(width<=960){
        assert.ok(await page.locator('#dbScrub').isVisible());
        assert.ok(await page.locator('#dbRows').evaluate(el=>el.scrollWidth<=el.clientWidth));
        await page.locator('#dbScrub').press('End');
        assert.equal(await page.locator('#dbPlot button').last().getAttribute('aria-pressed'),'true');
        await page.locator('#dbScrub').press('Home');
      }
      if(process.env.SNAPSHOTS && [390,1366].includes(width))await page.screenshot({path:resolve(process.env.SNAPSHOTS,'dashboard-'+width+'.png'),fullPage:true});
    }
    const dl=page.waitForEvent('download');
    await click('#dbSave');
    const report=JSON.parse(readFileSync(await (await dl).path(),'utf8'));
    assert.equal(report.events,7322);
    assert.equal(report.counts.isolation_recoverable,356);
    assert.equal(report.counts.intrinsic,383);
    assert.equal(await page.locator('#dbPlot button').count(),report.bins.length);
    await page.selectOption('#dbMode','recoverable');
    const idx=report.bins.findIndex(b=>b.recoverable>0);
    await page.locator('#dbPlot button').nth(idx).click();
    await click('#dbJump');
    assert.equal(await text('#title'),'Market replay');
    assert.equal(Number((await text('#counter')).split(' ')[0].replaceAll(',','')),report.bins[idx].first.recoverable);
    await tab('dashboard');
    assert.equal(await page.inputValue('#dbScrub'),String(idx));
    await click('#dbOutcomes [data-outcome=intrinsic]');
    assert.equal(await page.inputValue('#outcome'),'intrinsic');
    await page.selectOption('#workers','4');
    await page.fill('#cost','500');
    await click('#run');
    await tab('dashboard');
    assert.match(await text('#dbContext'),/4 workers .*500 ns/);
    assert.equal(await page.locator('#dbWorkers div').count(),4);
    await page.fill('#dbSearch','NO-SYMBOL');
    assert.match(await text('#dbRows'),/No matching/);
    await page.fill('#dbSearch',report.instruments.find(r=>r.jobs).symbol);
    await page.selectOption('#dbSort','delay');
    await page.locator('#dbRows button').first().click();
    assert.equal(await text('#title'),'Market replay');
    await tab('dashboard');
    await click('#session');
    await click('[data-id="pair_test"]');
    assert.equal(await page.inputValue('#dbSearch'),'');
    assert.match(await text('#dbContext'),/2 workers .*300 ns/);
    const bar=page.locator('#dbPlot [aria-pressed=true]');
    await bar.press('Home');
    assert.equal(await page.locator('#dbPlot button').first().getAttribute('aria-pressed'),'true');
    assert.deepEqual(errors,[]);
    await click('#import');
    await page.locator('#file').setInputFiles({name:'large.bin',mimeType:'application/octet-stream',buffer:require('./limit_fixture.cjs')()});
    await page.locator('#modal').waitFor({state:'hidden'});
    await tab('dashboard');
    assert.match(await text('#dbCount'),/1,024/);
    await click('#dbPager button:last-child');
    assert.match(await text('#dbPager'),/17–32/);
    await page.locator('#dbRows button').first().click();
    await tab('dashboard');
    assert.match(await text('#dbPager'),/17–32/);
    await page.fill('#dbSearch','T1024');
    assert.equal(await page.locator('#dbRows button').count(),1);
    await click('#dbRows button');
    assert.equal(await page.inputValue('#instrument'),'T1024');
    assert.deepEqual(errors,[]);
    console.log(file,'dashboard checks passed');
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
