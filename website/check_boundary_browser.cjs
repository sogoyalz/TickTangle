// Exercise the bundled timeline without a web server or network.
'use strict';
const assert = require('node:assert/strict');
const engine=require('./browser_engine.cjs');
const {readFileSync} = require('node:fs');
const {dirname, join, resolve} = require('node:path');
const {pathToFileURL} = require('node:url');
const {createHash} = require('node:crypto');

async function check(page, full, portable) {
  const $ = s => page.locator(s);
  const record = JSON.parse(readFileSync(join(dirname(full), 'boundary.json'), 'utf8'));
  const data = JSON.parse(record.payload);
  await page.goto(pathToFileURL(full).href+'#hardware');
  await $('#hwSchedule').waitFor();
  await $('a[href="#boundary"]').click();
  await $('#btTime').waitFor();
  assert.equal(await $('nav a[aria-current]').getAttribute('data-tab'), 'hardware');
  for (const width of [320,360,390,768,1280]) {
    await page.setViewportSize({width,height:850});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth), 0, 'overflow at '+width);
    if (width<=390) assert.deepEqual(await $('nav a').evaluateAll(links=>
      links.filter(a=>a.scrollWidth>a.clientWidth+1).map(a=>a.textContent)), [], 'navigation at '+width);
  }
  const numeric = s => Number(s.replace(/[^0-9-]/g,''));
  for (const key of ['edge','staggered','aligned']) {
    await $('#btWork').selectOption(key);
    for (const arm of [1,0]) {
      await $('#btMap').selectOption(String(arm));
      for (const pair of [0,10,1]) {
        await $('#btPair').selectOption(String(pair));
        const expected = data.runs.flatMap(run => run.report.cases[key].trials
          .filter(t=>t.arm===arm && t.pair===pair).sort((a,b)=>a.prefix_ms-b.prefix_ms));
        const bars = await $('.bt-bar b').allTextContents();
        assert.equal(bars.length, data.runs.length*2);
        expected.forEach((t,i)=>{
          if(t.status==='ok') assert.equal(numeric(bars[i]),t.workers.reduce((n,w)=>n+w.unfinished[1],0));
          else assert.equal(bars[i],t.status);
        });
      }
    }
  }
  const run = data.runs.length-1;
  await $('.bt-pairs [data-run="'+run+'"][data-pair="1"]').click();
  const lane = Number(await $('.bt-bar[aria-pressed="true"]').getAttribute('data-lane'));
  assert.equal(Math.floor(lane/2),run);
  const trials = data.runs.flatMap(r=>r.report.cases.aligned.trials.map((t,i)=>({t,trace:r.traces.aligned[i]}))
    .filter(({t})=>t.arm===0 && t.pair===1).sort((a,b)=>a.t.prefix_ms-b.t.prefix_ms));
  const ticks = data.runs.flatMap(r=>[-r.report.cases.aligned.epsilon_ns,r.report.cases.aligned.epsilon_ns]);
  for(const {trace} of trials) if(trace) {
    ticks.push(...trace.clocks.flat(),...data.history.aligned.slice(-trace.clocks.length).map(row=>row[2]));
  }
  for (const [button,expected] of [['Prev',Math.max(...ticks.filter(v=>v<0))],['Next',Math.min(...ticks.filter(v=>v>0))]]) {
    await $('#bt'+button).click();
    assert.equal(numeric(await $('#btTime').innerText()),expected);
    await $('#btZero').click();
    assert.equal(await $('#btTime').innerText(),'0 ns');
  }
  const valid = trials.findIndex(item=>item.trace);
  if(valid>=0){
    await $('.bt-bar').nth(valid).click();
    for (const end of ['min','max']) {
      await $('#btSlider').evaluate((el,key)=>{el.value=el[key];el.dispatchEvent(new Event('input'))},end);
      const counts = (await $('#btStats b').allTextContents()).map(numeric);
      assert.equal(counts.reduce((a,b)=>a+b),trials[valid].trace.clocks.length);
      if(end==='max')assert.equal(counts[5],trials[valid].trace.clocks.length);
    }
    await $('#btZero').click();
    await $('#btStage').selectOption('all');
    await $('#btWorker').selectOption('0');
    assert.equal(await $('#btTable tbody tr').count(),12);
    assert.ok((await $('#btTable td:nth-child(3)').allTextContents()).every(s=>s==='W0'));
    const first = await $('#btTable td').first().innerText();
    await $('#btMore').click();
    assert.notEqual(await $('#btTable td').first().innerText(),first);
    await $('#btBack').click();
    assert.equal(await $('#btTable td').first().innerText(),first);
  }
  const [download] = await Promise.all([page.waitForEvent('download'),$('#btExport').click()]);
  const lines = readFileSync(await download.path(),'utf8').trim().split('\n');
  assert.equal(lines.length,1+trials.reduce((n,x)=>n+(x.trace?.clocks.length||1),0));
  assert.ok(lines.every(line=>line.split(',').length===17));
  const before = await $('#btBars').innerText();
  const sample = Object.values(data.runs[0].traces).flat().find(Boolean);
  if(sample) sample.clocks[0][0]=sample.clocks[0][1]+1;
  else data.transfer_qualified=true;
  record.payload=JSON.stringify(data);
  record.sha256=createHash('sha256').update(record.payload).digest('hex');
  await $('#boundaryOpen').click();
  await $('#boundaryPin').fill(record.sha256);
  await $('#boundaryFile').setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(record))});
  await $('#boundaryStatus').filter({hasText:'Import rejected · Queue timeline'}).waitFor();
  assert.equal(await $('#btBars').innerText(),before);
  await page.goto(pathToFileURL(portable).href+'#boundary');
  await $('#boundaryOpen').waitFor();
  assert.equal(await $('#btTime').count(),0);
  const source=readFileSync(portable,'utf8');
  for(const r of data.runs) assert.ok(!source.includes(r.pin));
  console.log('Timeline verified across five widths,',lines.length-1,'CSV rows, malformed clocks and portable isolation.');
}

(async()=>{
  const browser=await engine.launch({headless:true});
  try {
    const page=await browser.newPage();
    page.setDefaultTimeout(7000);
    const errors=[];
    await page.route(/^https?:/,route=>{errors.push('network request');return route.abort()});
    page.on('pageerror',e=>errors.push(e.message));
    await check(page,resolve(process.argv[2]),resolve(process.argv[3]));
    assert.deepEqual(errors,[]);
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
