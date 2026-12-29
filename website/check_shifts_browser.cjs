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
    page.setDefaultTimeout(10000);
    page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)});
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
    await page.route(/^https?:/,route=>{errors.push(route.request().url());return route.abort()});
    const $=s=>page.locator(s);
    const click=id=>$('#'+id).click();
    const status=part=>page.waitForFunction(t=>document.querySelector('#shiftStatus').textContent.includes(t),part);
    const verify=buffer=>$('#shiftFile').setInputFiles({name:'shifts.json',mimeType:'application/json',buffer});
    async function save(id='shiftSave'){
      const wait=page.waitForEvent('download');
      await click(id);
      return readFileSync(await (await wait).path());
    }
    let original;
    for(const file of process.argv.slice(2)){
      await page.goto(pathToFileURL(resolve(file)).href+'#calendar');
      await click('shiftRun');await status('Development only');
      const saved=await save();
      if(original)assert.deepEqual(saved,original);
      original=saved;
      if(process.env.EXPECTED)assert.deepEqual(saved,readFileSync(resolve(process.env.EXPECTED,'shifts.json')));
      const report=JSON.parse(saved);
      assert.equal(await $('[data-trial]').count(),100);
      assert.match(await $('#shiftBody').innerText(),/All shifts gave the same assignment/);
      assert.equal(await $('#shiftChoice').inputValue(),'1');
      await click('shiftPrev');
      assert.equal(await $('#shiftPrev').isDisabled(),true);
      await click('shiftNext');
      await $('#shiftTrials summary').click();
      await $('[data-trial="99"]').click();
      assert.equal(await $('#shiftNext').isDisabled(),true);
      for(const width of [320,390,550,768,1024,1366]){
        await page.setViewportSize({width,height:950});
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'width '+width);
        if(process.env.SNAPSHOTS&&[390,1366].includes(width)){
          await $('#shiftPanel').evaluate(el=>el.scrollIntoView());
          await page.screenshot({path:process.env.SNAPSHOTS+'/shifts-'+width+'.png'});
        }
      }
      await $('[data-shift-date]').first().click();
      await $('[data-cal-job]').first().click();
      assert.match(await $('#traceMethod').innerText(),/Shift 99/);
      const trace=JSON.parse(await save('saveTrace'));
      assert.equal(trace.applied.trial,99);
      assert.equal(trace.applied.shiftPin,report.lock.pin);
      await click('allRemovals');
      const rival=JSON.parse(await save('rvSave'));
      assert.equal(rival.binding.shift,report.lock.pin);
      assert.equal(rival.binding.trial,99);
      await click('rvBack');await click('backCalendar');
      await $('#shiftImpact summary').click();
      assert.match(await $('#shiftImpact').innerText(),/13.04/);
      await $('[data-aligned-date]').last().click();
      assert.equal(await $('#shiftChoice').inputValue(),'0');
      await $('#calOutcome').selectOption('Harm');
      assert.match(await $('#calPages').innerText(),/of 27/);
      await $('[data-cal-job]').first().click();
      assert.match(await $('#traceSettings').innerText(),/Harm vs CPU/);
      await click('backCalendar');
      await $('#calArm').selectOption('peak');
      assert.deepEqual(await save(),saved);
      report.summary.above=false;
      await verify(Buffer.from(JSON.stringify(report)));await status('Verification failed');
      assert.deepEqual(await save(),saved);
      await verify(saved);await status('Verified every byte');
      await click('calEdit');
      assert.equal(await $('#shiftPanel').isVisible(),false);
      await click('calSpan');
      await verify(saved);await status('Verification failed');
      assert.equal(await $('#shiftSave').isVisible(),false);
      await click('shiftRun');
      await click('calEdit');
      assert.equal(await $('#shiftPanel').isVisible(),false);
      await click('calExample');await click('shiftRun');await status('Development only');
      assert.deepEqual(await save(),saved);
      assert.deepEqual(errors,[]);
      console.log(file,'99 controls, desktop and mobile, traces, export verification, rejection and resets passed offline');
    }
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
