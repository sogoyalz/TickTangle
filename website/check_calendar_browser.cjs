'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const {gzipSync}=require('node:zlib');
global.window=global;
require('./samples.js');
(async()=>{
  const browser=await engine.launch({headless:true});
  try{
    const errors=[];
    const page=await browser.newPage({viewport:{width:1366,height:930}});
    page.setDefaultTimeout(12000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',e=>{if(e.type()==='error')errors.push(e.text())});
    await page.route(/^https?:/,r=>{errors.push(r.request().url());return r.abort()});
    const $=s=>page.locator(s);
    const click=id=>$('#'+id).click();
    const status=part=>page.waitForFunction(t=>document.querySelector('#calStatus').textContent.includes(t),part);
    async function saved(){
      const download=page.waitForEvent('download');
      await click('calSave');
      return readFileSync(await (await download).path());
    }
    async function verify(buffer){
      await $('#calReport').setInputFiles({name:'record.json',mimeType:'application/json',buffer});
    }
    const raw=id=>Buffer.from(TICK_SAMPLES.find(s=>s.id===id).data,'base64');
    const local=(date,id)=>({name:date+'.gz',mimeType:'application/gzip',buffer:gzipSync(raw(id))});
    for(const file of process.argv.slice(2)){
      await page.goto(pathToFileURL(resolve(file)).href+'#placement');
      await click('calMulti');
      await status('ns per job');
      assert.equal(await $('#calRows .cal-row').count(),5);
      assert.equal(await $('[data-cal-arm]').count(),7);
      const original=await saved();
      const report=JSON.parse(original);
      assert.equal(report.summary.hash.co_burst.eligible,13073);
      assert.equal(report.summary.hash.co_burst.rescues,2840);
      await $('[data-cal-day]').first().click();
      await $('#calOutcome').selectOption('Rescue');
      assert.match(await $('#calPages').innerText(),/407/);
      await click('calNext');
      assert.match(await $('#calPages').innerText(),/^13/);
      const target=await $('[data-cal-job]').first().getAttribute('data-cal-job');
      await $('[data-cal-job]').first().click();
      await $('#backCalendar').waitFor();
      assert.match(await $('#traceSettings').innerText(),/Rescue vs Stable hash/);
      assert.ok((await $('#traceView').innerText()).includes('#'+Number(target).toLocaleString('en-US')));
      const traceFile=page.waitForEvent('download');
      await click('saveTrace');
      const trace=JSON.parse(readFileSync(await (await traceFile).path()));
      assert.equal(trace.applied.calendarPin,report.prepared.pin);
      assert.equal(trace.applied.date,'2000-01-03');
      assert.equal(trace.score.event.i,Number(target));
      await click('backCalendar');
      assert.deepEqual(await saved(),original);
      await $('#calRef').selectOption('cpu');
      await $('[data-cal-arm=cpu]').click();
      assert.deepEqual(await $('#calResults .labMetrics strong').allTextContents(),['0.00','0.00','0','0']);
      assert.deepEqual(await saved(),original);
      await verify(original);await status('Verified');
      report.days[0].cpu.hash.net++;
      await verify(Buffer.from(JSON.stringify(report)));await status('Verification failed');
      assert.deepEqual(await saved(),original);
      await click('calEdit');
      assert.equal(await $('#calResults').innerText(),'');
      await $('#calFiles').setInputFiles([local('2026-01-03','burst'),local('2026-01-01','calm'),local('2026-01-02','open')]);
      await click('calFreeze');await status('withheld');
      assert.equal(JSON.parse(await saved()).summary,null);
      await click('calEdit');await click('calOrder');
      await click('calFreeze');await status('Frozen.');
      assert.equal(await $('#calCost').isDisabled(),true);
      assert.equal(await $('#calSave').isDisabled(),true);
      await click('calRun');await status('ns per job');
      const localRun=JSON.parse(await saved());
      assert.equal(localRun.prepared.plan.scope,'local');
      assert.equal(localRun.days[0].date,'2026-01-03');
      assert.equal(localRun.days[0].hash.cpu.eligible,4325);
      await click('sweepRun');
      await page.waitForFunction(()=>document.querySelector('#sweepStatus').textContent.includes('Nine settings'));
      assert.equal(await $('#sweepResults [data-sweep]').count(),9);
      await $('#calFiles').setInputFiles([local('2026-01-01','pair_test'),local('2026-01-02','pair_test')]);
      await click('calFreeze');await status('withheld');
      assert.match(await $('#calRows').innerText(),/Same stream or workload/);
      assert.equal(await $('#calCompare').isVisible(),false);
      await click('calExample');await status('ns per job');
      const history=page.waitForEvent('download');
      await click('calHistory');
      const attempts=JSON.parse(readFileSync(await (await history).path())).attempts;
      assert.equal(attempts.length,2);
      assert.equal(attempts[1].dates[1].status,'invalid');
      assert.ok(!JSON.stringify(attempts).includes('.gz'));
      for(const width of [320,390,550,768,1024,1366]){
        await page.setViewportSize({width,height:900});
        await page.evaluate(()=>window.scrollTo(0,0));
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'width '+width);
        if(process.env.SNAPSHOTS&&[390,1366].includes(width))
          await page.screenshot({path:process.env.SNAPSHOTS+'/calendar-'+width+'.png'});
      }
      const checkStatus=part=>page.waitForFunction(t=>document.querySelector('#sweepStatus').textContent.includes(t),part);
      const checks=async()=>{
        const file=page.waitForEvent('download');
        await click('sweepSave');
        return readFileSync(await (await file).path());
      };
      await click('calSpan');await status('ns per job');
      assert.match(await $('#calScope').innerText(),/idle gaps/);
      await click('sweepRun');await checkStatus('Nine settings');
      const fresh=await checks(),sensitivity=JSON.parse(fresh);
      assert.equal(sensitivity.summary.scenarios['2/300'].total.net,-72);
      assert.equal(await $('#sweepResults [data-sweep]').count(),27);
      const verifySweep=buffer=>$('#sweepFile').setInputFiles({name:'checks.json',mimeType:'application/json',buffer});
      await verifySweep(fresh);await checkStatus('Verified every byte');
      sensitivity.days[1].primary.total.hash_p++;
      await verifySweep(Buffer.from(JSON.stringify(sensitivity)));await checkStatus('Verification failed');
      assert.deepEqual(await checks(),fresh);
      await verifySweep(fresh);await checkStatus('Verified every byte');
      await $('#sweepResults summary').first().click();
      await $('[data-sweep="2/375"]').first().click();
      await $('#calOutcome').selectOption('Harm');
      assert.match(await $('#calPages').innerText(),/224/);
      await $('[data-cal-job]').first().click();
      await $('#backCalendar').waitFor();
      assert.match(await $('#traceSettings').innerText(),/375 ns.*Harm vs Stable hash/);
      const harmDownload=page.waitForEvent('download');
      await click('saveTrace');
      const harm=JSON.parse(readFileSync(await (await harmDownload).path()));
      assert.equal(harm.applied.sensitivityPin,sensitivity.lock.pin);
      assert.equal(harm.applied.setting,'2/375');
      assert.equal(harm.sample,'periods-open');
      assert.equal(harm.cost,375);
      await click('backCalendar');
      assert.deepEqual(await checks(),fresh);
      for(const group of await $('#sweepResults details').all()){
        if(await group.getAttribute('open')===null)await group.locator('summary').click();
      }
      assert.equal(await $('#sweepResults details[open]').count(),4);
      for(const width of [320,390,550,768,1024,1366]){
        await page.setViewportSize({width,height:900});
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'sensitivity width '+width);
        if(process.env.SNAPSHOTS&&[390,1366].includes(width)){
          await $('#sweepPanel').evaluate(el=>el.scrollIntoView());
          await page.screenshot({path:process.env.SNAPSHOTS+'/sensitivity-'+width+'.png'});
        }
      }
      await click('calEdit');
      assert.equal(await $('#sweepPanel').isVisible(),false);
      assert.equal(await $('#sweepResults').innerText(),'');
      await $('#calWorkers').selectOption('4');
      await click('calFreeze');await status('Frozen.');
      await click('calRun');await status('ns per job');
      assert.equal(await $('#sweepRun').isVisible(),false);
      assert.match(await $('#sweepHint').innerText(),/two workers/);
      await click('calExample');await status('ns per job');
      await click('sweepRun');await checkStatus('Nine settings');
      await verifySweep(fresh);await checkStatus('Verification failed');
      assert.equal(JSON.parse(await checks()).summary.periods.middle.equalDay,null);
      console.log(file,'sensitivity, altered and wrong-session exports, traced 375 ns harm and six layouts passed offline');
      await click('calSingle');
      await $('#fit').waitFor();
      assert.deepEqual(errors,[]);
      console.log(file,'calendar fits, generated and local inputs, saved verification, withheld runs and six widths passed offline');
    }
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
