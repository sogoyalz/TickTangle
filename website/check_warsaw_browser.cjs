'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
(async()=>{
  const browser=await engine.launch({headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1366,height:950}});
    const errors=[];
    page.setDefaultTimeout(5500);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',e=>{if(e.type()==='error')errors.push(e.text())});
    await page.route(/^https?:/,r=>{errors.push(r.request().url());return r.abort()});
    const $=s=>page.locator(s);
    const summary=()=>$('#warsaw .labMetrics strong').allTextContents();
    async function download(){
      const pending=page.waitForEvent('download');
      await $('#wsSave').click();
      return JSON.parse(readFileSync(await (await pending).path()));
    }
    for(const file of process.argv.slice(2)){
      await page.goto(pathToFileURL(resolve(file)).href+'#warsaw');
      await $('#wsPair').waitFor();
      assert.deepEqual(await summary(),['+61.35','-218.18','25','31']);
      assert.equal(await $('[data-ws-cost]').count(),12);
      if(process.env.SNAPSHOTS) await page.screenshot({path:process.env.SNAPSHOTS+'/desktop.png'});
      await $('#wsChange').selectOption('Harm');
      assert.equal(await $('#warsaw table').nth(2).locator('tbody tr').count(),25);
      await $('#wsSymbol').selectOption('PZU');
      const saved=await download();
      assert.equal(saved.summary.eligible,275);
      assert.equal(saved.days[4].quotes.length,95);
      await $('[data-ws-day="2017-02-06"]').click();
      assert.equal(await $('#wsDate').inputValue(),'2017-02-06');
      await $('#wsPair').selectOption('cpu/hash');
      assert.deepEqual(await summary(),['+262.86','+545.45','23','8']);
      await $('#wsWorkers').selectOption('1');
      assert.deepEqual(await summary(),['0.00','0.00','0','0']);
      await $('#wsWorkers').selectOption('4');
      await $('#wsTie').selectOption('symbol_descending');
      await $('[data-ws-cost="1024000"]').click();
      assert.equal(await $('#wsCost').inputValue(),'1024000');
      for(const scenario of ['training-copy','evaluation-copy','zero-exposure']){
        await $('#wsScenario').selectOption(scenario);
        assert.match(await $('#warsaw').innerText(),/Effects withheld/);
        assert.equal(await $('#warsaw .labMetrics').count(),0);
        const result=await download();
        assert.equal(result.summary,null);
        assert.equal(result.days.length,5);
        assert.equal(result.days.filter(d=>d.status==='valid').length,4);
        assert.ok(result.days.every(d=>!d.quotes));
      }
      const verify=async record=>{
        await $('#wsFile').setInputFiles({name:'replay.json',mimeType:'application/json',
          buffer:Buffer.from(JSON.stringify(record))});
      };
      await verify(saved);
      await page.waitForFunction(()=>document.getElementById('wsStatus').textContent.includes('Verified'));
      assert.deepEqual(await summary(),['+61.35','-218.18','25','31']);
      saved.days[0].quotes[0].finishes.hash++;
      await verify(saved);
      await page.waitForFunction(()=>document.getElementById('wsStatus').textContent.includes('failed'));
      assert.deepEqual(await summary(),['+61.35','-218.18','25','31']);
      await $('#wsReset').click();
      for(const width of [320,390,550,768,1024,1366,1500]){
        await page.setViewportSize({width,height:860});
        await $('[data-tab=replay]').click();
        await $('[data-tab=warsaw]').click();
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'width '+width);
        if(width===390&&process.env.SNAPSHOTS) await page.screenshot({path:process.env.SNAPSHOTS+'/phone.png'});
      }
      assert.deepEqual(await summary(),['+61.35','-218.18','25','31']);
      assert.deepEqual(errors,[]);
      console.log(file,'calendar gates, quote drilldown, sensitivity, exports and seven widths passed offline');
    }
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
