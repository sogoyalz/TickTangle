// Playwright check for the private hardware and portfolio views.
'use strict';
const assert=require('node:assert/strict');
const engine=require('./browser_engine.cjs');
const {resolve,join,dirname}=require('node:path');
const {existsSync,readFileSync}=require('node:fs');
const {pathToFileURL}=require('node:url');
const root=resolve(__dirname,'..');
const destination=resolve(process.argv[2]||join(root,'build/TickTangle.html'));

function report(kind){
  const path=join(dirname(destination),kind+'.json');
  if(!existsSync(path))return null;
  const {payload,sha256}=JSON.parse(readFileSync(path,'utf8'));
  assert.equal(require('node:crypto').createHash('sha256').update(payload).digest('hex'),sha256);
  const data=JSON.parse(payload);
  assert.equal(data.kind,kind);
  return data;
}

async function checkWarmup(page,data){
  const $=s=>page.locator(s);
  for(const [name,g] of Object.entries(data.warmup.cases)){
    await $('#warmCase').selectOption(name);
    for(const arm of [0,1]){
      await $('#warmArm').selectOption(String(arm));
      const selected=g.trials.filter(t=>t.arm===arm);
      const clear=Array.from({length:10},(_,i)=>selected.filter(t=>t.pair===i+1)
        .every(t=>t.workers?.every(w=>w.margin_ns>=g.epsilon_ns))).filter(Boolean).length;
      assert.equal(await $('#warmTotal').innerText(),clear+' / 10 pairs clear at both lengths');
      for(const ms of [2,4]){
        const expected=selected.filter(t=>t.pair&&t.prefix_ms===ms).map(t=>
          !t.workers?'Invalid':t.workers.some(w=>w.margin_ns< -g.epsilon_ns)?'Busy':
            t.workers.every(w=>w.margin_ns>=g.epsilon_ns)?'Clear':'Near');
        assert.deepEqual(await $('.warm-line').nth(ms===2?0:1).locator('strong').allTextContents(),expected);
      }
      await $('#warmPair').selectOption('0');
      assert.equal(await $('.warm-line [aria-pressed=true]').count(),0);
      await $('[data-warm="7"]').first().click();
      assert.equal(await $('#warmPair').inputValue(),'7');
      assert.equal(await $('.warm-line [aria-pressed=true]').count(),2);
    }
  }
  for(const width of [1280,768,390,320]){
    await page.setViewportSize({width,height:900});
    assert.equal(await $('.warm-chart').evaluate(e=>e.scrollWidth-e.clientWidth),0);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
  }
  await page.setViewportSize({width:1400,height:940});
  const download=page.waitForEvent('download');
  await $('#warmExport').click();
  const file=await download;
  assert.equal(file.suggestedFilename(),'ticktangle-warmup.csv');
  const rows=readFileSync(await file.path(),'utf8').trim().split('\n');
  assert.equal(rows.length,265);
  assert.ok(rows.slice(1).every(r=>r.startsWith(data.warmup_receipt_sha256+',')));
}

async function checkReplayCost(page,data){
  const $=s=>page.locator(s);
  const {cost}=data;
  assert.equal(cost.trials.length,72);
  const ms=v=>(v/1e6).toFixed(3)+' ms';
  for(const summary of cost.medians){
    await $('#costJobs').selectOption(String(summary.jobs));
    await $('#costNull').selectOption(String(summary.null));
    await $('#costStride').selectOption(String(summary.stride));
    assert.equal(await $('#costTime').innerText(),ms(summary.wall_ns));
    assert.equal(await $('.cost-legend strong').count(),6);
    const total=await $('.cost-bar i').evaluateAll(items=>items.reduce((s,i)=>s+parseFloat(i.style.width),0));
    assert.ok(Math.abs(total-100)<.001);
  }
  for(const trial of cost.trials.filter(t=>t.jobs===524288&&t.null===1&&t.stride===1)){
    await $('#costTrial').selectOption(String(trial.block));
    assert.equal(await $('#costTime').innerText(),ms(trial.wall_ns));
    const values=await $('.cost-legend strong').allTextContents();
    assert.deepEqual(values.slice(0,5),['setup_ns','lead_ns','run_and_join_ns','collect_ns','audit_ns'].map(k=>ms(trial[k])));
    if(!trial.block)assert.match(await $('.cost-title').innerText(),/Warmup/);
  }
  const download=page.waitForEvent('download');
  await $('#costExport').click();
  const file=await download;
  assert.equal(file.suggestedFilename(),'ticktangle-replay-cost.csv');
  const lines=readFileSync(await file.path(),'utf8').trim().split('\n');
  assert.equal(lines.length,73);
  const cols=lines.shift().split(',');
  for(const [i,line] of lines.entries()){
    const values=line.split(',');
    assert.equal(values[0],data.cost_receipt_sha256);
    assert.equal(values[cols.indexOf('wall_ns')],String(cost.trials[i].wall_ns));
  }
  // Mutating a median and refreshing the envelope must not replace the current view.
  const bad=structuredClone(data);
  bad.cost.medians[0].wall_ns++;
  const payload=JSON.stringify(bad);
  const sha256=require('node:crypto').createHash('sha256').update(payload).digest('hex');
  const old=await $('#costTime').innerText();
  await $('#hardwareOpen').click();
  await $('#hardwarePin').fill(sha256);
  await $('#hardwareFile').setInputFiles({name:'changed-cost.json',mimeType:'application/json',
    buffer:Buffer.from(JSON.stringify({payload,sha256}))});
  await page.waitForFunction(()=>document.querySelector('#hardwareStatus').textContent.includes('Summary differs'));
  assert.equal(await $('#costTime').innerText(),old);
  await $('#hardwareOpen').click();
}

async function checkCapacity(page,hardware){
  const $=s=>page.locator(s);
  for(const schedule of ['aligned','staggered']){
    await $('#hwSchedule').selectOption(schedule);
    for(const arm of [0,1]){
      await $('#hwArm').selectOption(String(arm));
      for(const consumer of [0,1]){
        await $('#hwConsumer').selectOption(String(consumer));
        const charts=$('.probe-charts > div');
        assert.equal(await charts.count(),2);
        for(const [i,launch] of ['baseline','repeat'].entries()){
          const cell=hardware.gates.find(c=>c.arm===arm&&c.null===consumer&&c.schedule===schedule&&c.launch===launch);
          const chart=charts.nth(i);
          assert.equal((await chart.locator('h3').innerText()).toLowerCase(),launch);
          if(cell.failed_trials.length){
            assert.match(await chart.innerText(),/Capacity withheld/);
            assert.equal(await chart.locator('.probe-line').count(),0);
            continue;
          }
          for(const k of [0,16,1]){
            const line=chart.locator('[data-stride="'+k+'"]');
            const expected=cell.gate.median_capacity[k];
            assert.equal(await line.locator('strong').innerText(),(expected/1e6).toFixed(2)+' M');
            const cls=k===0?'ref':Math.abs(cell.gate.change_vs_off[k])>.05?'fail':'ok';
            assert.ok((await line.getAttribute('class')).split(' ').includes(cls));
          }
        }
      }
    }
  }
  const event=page.waitForEvent('download');
  await $('#hwExport').click();
  const file=await event;
  assert.equal(file.suggestedFilename(),'ticktangle-probe-capacity.csv');
  const csv=readFileSync(await file.path(),'utf8').trim().split('\n');
  assert.equal(csv.length,17);
  for(const [i,cell] of hardware.gates.entries()){
    const row=csv[i+1].split(',');
    assert.equal(row[1],cell.schedule);
    assert.equal(row[2],cell.launch);
    assert.equal(row[9],cell.failed_trials.length?'':String(cell.gate.median_capacity[1]));
    assert.equal(row[15],'false');
  }
  // A fresh digest cannot make an incomplete census valid.
  const bad=structuredClone(hardware);
  bad.gates[0]=bad.gates[1];
  const payload=JSON.stringify(bad);
  const sha256=require('node:crypto').createHash('sha256').update(payload).digest('hex');
  await $('#hardwareOpen').click();
  await $('#hardwarePin').fill(sha256);
  await $('#hardwareFile').setInputFiles({name:'altered.json',mimeType:'application/json',
    buffer:Buffer.from(JSON.stringify({payload,sha256}))});
  await page.waitForFunction(()=>document.querySelector('#hardwareStatus').textContent.includes('duplicate comparison'));
  assert.equal(await $('.probe-charts > div').count(),2);
  assert.equal(await $('#hwArm').inputValue(),'1');
  await $('#hardwareOpen').click();
}

async function main(){
  const browser=await engine.launch({headless:true});
  try {
    const page=await browser.newPage({viewport:{width:1400,height:940}});
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    page.on('console',message=>{if(message.type()==='error')errors.push(message.text())});
    await page.route(/^https?:/,route=>{errors.push('Unexpected HTTP request');return route.abort()});
    const $=selector=>page.locator(selector);
    const content=selector=>$(selector).innerText();
    await page.goto(pathToFileURL(destination).href+'#hardware');
    if(process.argv.includes('--portable')){
      assert.match(await content('#hardware'),/Load a locally generated/);
      await page.goto(pathToFileURL(destination).href+'#portfolio');
    }else{
      await $('#hwSchedule').waitFor();
      const hardware=report('hardware');
      if(hardware){
        assert.equal(hardware.transfer_qualified,false);
        if(hardware.warmup)await checkWarmup(page,hardware);
        if(hardware.cost)await checkReplayCost(page,hardware);
        await checkCapacity(page,hardware);
        assert.equal(hardware.gates.length,16);
        const failed=hardware.gates.filter(cell=>cell.reasons.length>0).length;
        const metric=$('#hardware .labMetrics > div').filter({hasText:'Failed gate cells'});
        assert.equal(await metric.locator('strong').innerText(),failed+' / 16');
      }else{
        assert.match(await content('#hardware'),/16 \/ 16/);
      }
      assert.match(await content('#hardware'),/Withheld/);
      await $('#hwSchedule').selectOption('staggered');
      await $('#hwLaunch').selectOption('baseline');
      assert.match(await content('#hardware'),/baseline/);
      assert.match(await content('#hardware'),/Finish residuals/);
      await $('[data-tab=portfolio]').click();
    }
    await $('#portfolio').getByText('Matching outputs').waitFor();
    assert.match(await content('#portfolio'),/103/);
    const portfolio=report('portfolio');
    if(portfolio){
      assert.equal(portfolio.release_authorized,false);
      assert.ok(portfolio.builds.length>=2);
      const rows=$('#portfolio .panel').filter({hasText:'Clean build comparison'}).locator('tbody tr');
      assert.equal(await rows.count(),portfolio.builds.length);
      for(const [index,build] of portfolio.builds.entries()){
        const cells=await rows.nth(index).locator('td').allTextContents();
        assert.deepEqual(cells,[build.system,build.compiler,build.python,String(build.ctest),
          String(build.python_tests),build.review_sha256]);
      }
    }
    if(process.argv.includes('--cross-platform')){
      const comparison=$('#portfolio .panel').filter({hasText:'Clean build comparison'});
      assert.equal(await comparison.locator('tbody tr').count(),3);
      assert.match(await comparison.innerText(),/Linux/);
      assert.match(await comparison.innerText(),/macOS/);
      assert.match(await comparison.innerText(),/AppleClang/);
      assert.match(await comparison.innerText(),/GNU/);
    }
    assert.match(await content('#portfolio'),/28/);
    assert.match(await content('#portfolio'),/28 ns/);
    await $('[data-handoff-rival=B]').check();
    assert.match(await content('#portfolio'),/24 ns/);
    await $('#handoffExample').selectOption('F15');
    const example=$('#portfolio .panel').filter({has:$('#handoffExample')});
    await $('[data-handoff-rival=B]').check();
    assert.match(await example.innerText(),/Recoverable/);
    await $('[data-handoff-rival=C]').check();
    assert.match(await example.innerText(),/On time/);
    await $('#handoffExample').selectOption('F4');
    assert.match(await example.innerText(),/Intrinsic/);
    for(const width of [320,390,768,1024,1400]){
      await page.setViewportSize({width,height:850});
      for(const tab of ['hardware','portfolio','study','replay']){
        await $('[data-tab='+tab+']').click();
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,tab+' width '+width);
      }
    }
    assert.deepEqual(errors,[]);
    console.log('Handoff views, queue examples and five offline layouts passed.');
  }finally{await browser.close()}
}

main().catch(error=>{console.error(error);process.exitCode=1});
