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
    page.setDefaultTimeout(15000);
    page.on('pageerror',err=>errors.push(err.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
    await page.route(/^https?:/,route=>{errors.push(route.request().url());return route.abort()});
    const $=s=>page.locator(s);
    const click=id=>$('#'+id).click();
    const status=part=>page.waitForFunction(t=>document.querySelector('#timingStatus').textContent.includes(t),part);
    const verify=buffer=>$('#timingFile').setInputFiles({name:'timings.json',mimeType:'application/json',buffer});
    async function save(id){
      const wait=page.waitForEvent('download');
      await click(id);
      return readFileSync(await (await wait).path());
    }
    let original;
    for(const file of process.argv.slice(2)){
      await page.goto(pathToFileURL(resolve(file)).href+'#calendar');
      await click('calTimed');
      await status('Modeled times');
      assert.equal(await $('#timingRank').inputValue(),'p99');
      assert.equal(await $('[data-rank]').count(),6);
      const saved=await save('timingSave');
      const csv=await save('timingCSV');
      assert.equal(csv.toString().trimEnd().split('\r\n').length,181);
      if(process.env.EXPECTED){
        assert.deepEqual(saved,readFileSync(resolve(process.env.EXPECTED,'timings.json')));
        assert.deepEqual(csv,readFileSync(resolve(process.env.EXPECTED,'timings.csv')));
      }
      if(original)assert.deepEqual(saved,original);
      original=saved;
      const result=JSON.parse(saved);
      assert.equal(result.days[0].candidate.barriers.latency_ns.p99.value,6570);
      await $('[data-rank="0"]').click();
      await $('#rankProfile').waitFor();
      assert.match(await $('#rankReceipt').innerText(),/Rank 12,161 of 12,283/);
      assert.match(await $('#rankReceipt').innerText(),/Same message/);
      assert.equal(await $('#rankReceipt table').first().locator('tbody tr').count(),2);
      for(const width of [320,390,550,768,1024,1366]){
        await page.setViewportSize({width,height:950});
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'width '+width);
        if(process.env.SNAPSHOTS&&[390,1366].includes(width)){
          await $('#timingPanel').evaluate(el=>el.scrollIntoView());
          await page.screenshot({path:process.env.SNAPSHOTS+'/timing-'+width+'.png'});
        }
      }
      await click('rankProfile');
      await $('#backCalendar').waitFor();
      assert.match(await $('#traceSettings').innerText(),/p99 latency/);
      const trace=JSON.parse(await save('saveTrace'));
      assert.equal(trace.applied.rank.ordinal,3657);
      assert.equal(trace.applied.rank.value,6570);
      assert.equal(trace.score.event.i,trace.applied.rank.ordinal);
      assert.equal(trace.applied.calendarPin,result.calendar);
      await click('later');
      assert.doesNotMatch(await $('#traceSettings').innerText(),/p99 latency/);
      const moved=JSON.parse(await save('saveTrace'));
      assert.notEqual(moved.score.event.i,3657);
      assert.ok(!moved.applied.rank,'A different quote must not inherit the rank of the selected quote');
      await click('backCalendar');
      await $('[data-rank="1"]').click();
      await click('rankProfile');
      const reference=JSON.parse(await save('saveTrace'));
      assert.equal(reference.applied.key,'hash');
      assert.equal(reference.applied.rank.ordinal,7761);
      assert.equal(reference.score.event.i,7761);
      await click('backCalendar');
      await $('#timingRank').selectOption('p99.9');
      assert.equal(await $('[data-rank]').count(),0);
      assert.match(await $('#rankContent').innerText(),/12 beyond rank/);
      await $('#timingRank').selectOption('p95');
      await $('#timingPop').selectOption('jobs');
      await $('#timingMetric').selectOption('delay_ns');
      assert.match(await $('#rankContent').innerText(),/12,294/);
      await $('[data-rank="2"]').click();
      await page.waitForFunction(()=>document.querySelector('#rankReceipt').textContent.includes('extra delay'));
      assert.deepEqual(await save('timingSave'),saved);
      result.days[0].candidate.jobs.wait_ns.p50.value++;
      await verify(Buffer.from(JSON.stringify(result)));await status('Verification failed');
      assert.deepEqual(await save('timingSave'),saved);
      await verify(saved);await status('Verified every byte');
      await $('#calArm').selectOption('peak');
      assert.equal(await $('#timingSave').isVisible(),false);
      await verify(saved);await status('Verification failed');
      await click('timingRun');await status('Modeled times');
      assert.equal(JSON.parse(await save('timingSave')).candidate,'peak');
      await click('calEdit');
      assert.equal(await $('#timingPanel').isVisible(),false);
      await click('calExample');
      await click('timingRun');await status('Modeled times');
      assert.equal(await $('#timingRank').inputValue(),'p95');
      assert.deepEqual(errors,[]);
      console.log(file,'rank selection, both traces, qualification, tamper rejection, reset and six widths passed offline');
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
