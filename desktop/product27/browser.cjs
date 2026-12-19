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
 p.setDefaultTimeout(60000);
 const errors=[];
 p.on('pageerror',e=>{errors.push(e.message);console.log(e.message)});
 await p.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());
 const click=id=>p.click('#'+id),txt=id=>p.innerText('#'+id);
 const fill=(k,v)=>p.fill('#'+k,v);
 const load=async()=>{
   await click('load');
   await p.waitForFunction(()=>!document.getElementById('load').disabled);
   assert.match(await txt('status'),/Both books verified/);
 };
 await p.goto(base+'compare.html');
 await load();
 for(const width of [320,390,768,1366]){
   await p.setViewportSize({width,height:900});
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,String(width));
 }
 const initial=await txt('books');
 await click('next');assert.notEqual(await txt('books'),initial);
 await click('prev');assert.equal(await txt('books'),initial);
 await click('play');await p.waitForTimeout(240);await click('play');
 const t=await txt('clock');
 await click('swap');assert.match(await txt('bookA'),/MSFT/);assert.equal(await txt('clock'),t);
 await click('swap');await click('start');assert.equal(await txt('books'),initial);
 await fill('symB','AAPL');await click('load');assert.match(await txt('status'),/different/);
 await p.selectOption('#dayB','17');await load();assert.match(await txt('warning'),/Amended/);
 await p.locator('#seek').press('End');
 const dl=p.waitForEvent('download');await click('save');
 const csv=require('node:fs').readFileSync(await (await dl).path(),'utf8').trim().split('\n');
 assert.equal(csv.length,21);
 for(const [i,line] of csv.slice(1).entries()){
  const [side,date,status,sym,clock,ordinal,level,bid,bq,ask,aq]=line.split(',');
  assert.equal(side,i<10?'A':'B');assert.equal(status,i<10?'regular':'amended');
  assert.equal(sym,'AAPL');assert.equal(clock+' ET',await txt('clock'));
  const cells=await p.locator('#book'+side+' tbody tr').nth(i%10).locator('td').allTextContents();
  assert.deepEqual(cells.map(x=>Number(x.replaceAll(',',''))),[+bq,+bid/10000,+ask/10000,+aq]);
 }
 console.log('Clock, step, rewind, swap, cross-day, four widths and CSV passed');
 const state=await txt('books');
 await fill('symB','ZZZZZZZZ');await click('load');
 await p.waitForFunction(()=>!document.getElementById('load').disabled);
 assert.equal(await txt('books'),state);
 await fill('symB','MSFT');await p.selectOption('#dayB','09');await p.selectOption('#dayA','09');
 await fill('symA','NVDA');await fill('time','09:30:00');await p.selectOption('#length','60');await load();
 assert.match(await txt('range'),/Limited/);
 await p.locator('#seek').press('End');
 assert.match(await txt('bookA'),/29,99/);
 await p.evaluate(()=>{document.querySelector('#load').click();document.querySelector('#cancel').click()});
 assert.match(await txt('status'),/Canceled/);
 console.log('Capped interval, invalid pair retention and cancellation passed');
 const expected=require('./expected.json');
 await fill('time','11:13:07');await p.selectOption('#length','5');
 await fill('symA','AAPL');await fill('symB','AAPL');
 for(const [left,right] of [['08','09'],['10','11'],['12','16'],['17','18']]){
  await p.selectOption('#dayA',left);await p.selectOption('#dayB',right);await load();
  await p.locator('#seek').press('End');
  for(const [side,d] of [['A',left],['B',right]]){
   const values=await p.locator('#book'+side+' tbody tr').evaluateAll(rows=>rows.map(row=>Array.from(row.cells,c=>Number(c.textContent.replaceAll(',','')))));
   assert.deepEqual(values,expected[d]);
  }
  console.log('Native depth agrees',left,right);
 }
 await p.click('a[href="index.html"]');
 await p.click('a[href="compare.html"]');
 await p.click('a[href="replay.html"]');
 assert.ok(await p.locator('#ixForm').isVisible());
 await p.click('a[href="compare.html"]');
 assert.ok(await p.locator('#pair').isVisible());
 console.log('Explorer and indexed replay round trips passed');
 assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1}).finally(()=>server.kill());
