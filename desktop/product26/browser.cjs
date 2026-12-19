'use strict';
const engine=require('../../website/browser_engine.cjs');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const readline=require('node:readline');
const server=spawn('/usr/bin/python3',['-B','server.py','--test'],{cwd:__dirname,stdio:['ignore','pipe','inherit']});
(async()=>{
 const [base]=await once(readline.createInterface({input:server.stdout}),'line');
 assert.ok(base.startsWith('http://127.0.0.1:'));
 const browser=await engine.launch({headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1366,height:950}});
  const errors=[];
  p.on('console',m=>{if(m.type()==='error')console.log(m.text().replaceAll(base,'local/').slice(0,130))});
  p.on('response',r=>console.log(r.status(),r.url().split('/').at(-1).split('?')[0]));
  p.on('requestfailed',r=>console.log('failed',r.failure()?.errorText));
  const timer=setInterval(async()=>{try{console.log(await p.evaluate(()=>['ixStatus','ixActive','ixActivity','indexed'].map(id=>document.getElementById(id)?.textContent)))}catch{}},5000);timer.unref();
  p.setDefaultTimeout(45000);
  await p.route('**/*',r=>{
   if(!r.request().url().startsWith(base)){errors.push('unexpected request');return r.abort()}
   return r.continue();
  });
  p.on('pageerror',e=>{errors.push(e.message);console.log('Error',e.message)});
  const val=s=>p.inputValue('#'+s);
  const txt=s=>p.innerText('#'+s);
  const click=s=>p.locator('#'+s).click();
  const fill=(s,v)=>p.fill('#'+s,v);
  const done=async()=>{
    await p.waitForFunction(()=>document.getElementById('ixStatus')?.textContent?.startsWith('Verified')||document.getElementById('ixStatus')?.dataset.error==='true');
    assert.match(await txt('ixStatus'),/^Verified/);
  };
  await p.goto(base+'index.html?day=09&symbol=TSLA&minute=211');
  await p.waitForFunction(()=>document.getElementById('indexed')?.innerText.includes('TSLA'));
  await click('indexed');
  await p.waitForURL(/replay.html/);
  await done();
  assert.equal(await val('instrument'),'TSLA');
  assert.equal(await val('ixTime'),'13:01:00');
  for(const width of [320,390,768,1024,1366]){
    await p.setViewportSize({width,height:950});
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,String(width));
  }
  await click('ixLoad');await done();
  assert.match(await txt('ixStatus'),/memory cache/);
  await fill('ixName','AAPL');
  await fill('ixOthers','NVDA,MSFT');
  await fill('ixTime','09:31:00');
  await p.selectOption('#ixLength','60');
  await click('ixLoad');await done();
  assert.match(await txt('counter'),/^1 \/ 30,000/);
  assert.equal(await p.locator('#instrument option').count(),3);
  const label=await txt('ixActive');
  await click('ixContinue');await done();
  assert.notEqual(await txt('ixActive'),label);
  await click('next');await click('prev');
  await p.click('[data-tab="dashboard"]');
  assert.match(await txt('dbContext'),/Filtered clip/);
  await p.click('[data-tab="replay"]');
  const saved=await txt('ixActive');
  await fill('ixOthers','AAPL');
  await click('ixLoad');
  await p.waitForFunction(()=>document.querySelector('#ixStatus').dataset.error==='true');
  assert.equal(await txt('ixActive'),saved);
  await fill('ixOthers','');await fill('ixName','TSLA');
  await p.waitForFunction(()=>!document.querySelector('#ixPeak').disabled);
  await click('ixPeak');
  assert.equal(await val('ixLength'),'60');
  await p.evaluate(()=>{document.querySelector('#ixLoad').click();document.querySelector('#ixStop').click()});
  assert.match(await txt('ixStatus'),/Canceled/);
  assert.equal(await txt('ixActive'),saved);
  console.log('Search, exact minute, continuation, step, dashboard, reject and cancel passed');
  for(const d of process.argv.slice(2)){
   await p.selectOption('#ixDay',d);
   await fill('ixTime','11:13:07');
   await p.selectOption('#ixLength','5');
   await click('ixLoad');await done();
   assert.ok((await txt('ixActive')).includes('2025-12-'+d));
   assert.equal(await p.isVisible('#ixAmended'),d==='17');
   assert.equal(await val('instrument'),'TSLA');
   console.log(d,await txt('ixStatus'));
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1}).finally(()=>server.kill());
