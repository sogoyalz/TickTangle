// Run against the evidence bundle built from synthetic inputs by the local runner.
'use strict';
const assert = require('node:assert/strict');
const engine=require('./browser_engine.cjs');
const {existsSync,readFileSync} = require('node:fs');
const {resolve,join} = require('node:path');
const {pathToFileURL} = require('node:url');
const root = resolve(__dirname,'..');
const output = resolve(process.argv[2] || join(root,'build/phase67'));
const bundle = resolve(process.argv[3] || join(root,'build/TickTangle.html'));
const source = kind => JSON.parse(readFileSync(join(output,kind+'.json'),'utf-8'));

async function test() {
  const browser = await engine.launch({headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1400,height:960}});
    const errors = [];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('console',message=>{if(message.type()==='error') errors.push(message.text())});
    await page.route(/^https?:/,route=>{errors.push('Unexpected external request');return route.abort()});
    const $ = selector => page.locator(selector);
    const click = selector => $(selector).click();
    const text = selector => $(selector).innerText();
    await page.goto(pathToFileURL(bundle).href+'#native');
    await $('#evSchedule').waitFor();
    assert.match(await text('#native'),/Probe overhead & producer lag/);
    assert.match(await text('#native'),/Trial ledger/);
    const nativeReport=JSON.parse(source('native').payload);
    assert.equal(await $('#native .ev-status').first().innerText(),nativeReport.schedules[0].status);
    await $('#evSchedule').selectOption('staggered');
    assert.equal(await $('#native .ev-status').first().innerText(),nativeReport.schedules[1].status);
    await $('#evPace').selectOption('0');
    await $('#evProbes').selectOption('16');
    const actualRows = await $('#native table').last().locator('tbody tr').count();
    const filtered = nativeReport.schedules[1].trials.filter(t=>!t.paced&&t.stride===16);
    assert.equal(actualRows,filtered.length);
    await page.evaluate(()=>window.scrollTo(0,0));
    if(process.env.SNAPSHOTS) await page.screenshot({path:join(output,'native-view.png')});
    await click('[data-tab="study"]');
    assert.match(await text('#study'),/10,782 eligible quotes/);
    assert.match(await text('#study'),/Primary criteria\s+Unmet/);
    assert.equal(await $('.ev-chart > div').count(),3);
    await $('#evSetting').selectOption('1/300');
    assert.match(await $('#study .labMetrics > div').first().innerText(),/0.00/);
    await $('#evDay').selectOption('2025-12-18');
    await $('#evBlock').selectOption('15');
    assert.match(await text('#study'),/Omit-one-block range/);
    await $('#evSymbols').selectOption('date');
    assert.match(await text('#study'),/Timing distributions/);
    await $('#evSetting').selectOption('2/300');
    await page.evaluate(()=>window.scrollTo(0,0));
    if(process.env.SNAPSHOTS) await page.screenshot({path:join(output,'study-view.png')});
    for(const width of [320,390,768,1024,1400]){
      await page.setViewportSize({width,height:850});
      for(const kind of ['native','study','replay']){
        await click('[data-tab="'+kind+'"]');
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
      }
    }

    await page.goto(pathToFileURL(join(root,'website/index.html')).href+'#study');
    assert.match(await text('#study'),/Load a locally generated evidence file/);
    async function upload(envelope,pin){
      if(!await $('#studyImport').isVisible()) await click('#studyOpen');
      await $('#studyPin').fill(pin);
      const chooser = page.waitForEvent('filechooser');
      await click('#studyChoose');
      await (await chooser).setFiles({name:'evidence.json',mimeType:'application/json',
        buffer:Buffer.from(JSON.stringify(envelope))});
    }
    const valid=source('study');
    await upload(valid,valid.sha256);
    await $('#evSetting').waitFor();
    await upload({...valid,payload:valid.payload+' '},valid.sha256);
    await page.waitForFunction(()=>document.querySelector('#studyStatus').textContent.includes('rejected'));
    assert.match(await text('#study'),/10,782 eligible quotes/);
    await upload(source('native'),source('native').sha256);
    await page.waitForFunction(()=>document.querySelector('#studyStatus').textContent.includes('different workspace'));
    const missingPath=join(output,'missing.json');
    let incomplete;
    if(existsSync(missingPath)){
      incomplete=JSON.parse(readFileSync(missingPath,'utf-8'));
    } else {
      // In-memory UI fixture only. Remove every score and force a failed day in each setting.
      const fixture=JSON.parse(valid.payload);
      fixture.verified=false;
      for(const key of Object.keys(fixture.report)){
        const days=Object.fromEntries(fixture.dates.map(day=>[day,{
          status:'infrastructure_failure', reason:'Browser test fixture · infrastructure failure'
        }]));
        fixture.report[key]={summary:null,days};
      }
      const payload=JSON.stringify(fixture);
      incomplete={payload,sha256:require('node:crypto').createHash('sha256').update(payload).digest('hex')};
    }
    await upload(incomplete,incomplete.sha256);
    await page.waitForFunction(()=>document.querySelector('#study').innerText.includes('estimate is withheld'));
    assert.equal(await $('.ev-chart').count(),0);
    assert.match(await text('#study'),/infrastructure failure/);
    assert.deepEqual(errors,[]);
    console.log('Embedded and imported reports, tamper rejection, five widths and zero external requests passed.');
  } finally {
    await browser.close();
  }
}

test().catch(error=>{console.error(error);process.exitCode=1});
