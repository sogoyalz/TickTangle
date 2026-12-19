'use strict';
const assert=require('node:assert/strict'),{spawn}=require('node:child_process'),{once}=require('node:events');
const engine=require('../../website/browser_engine.cjs');
let svc;
async function start(){
 svc=spawn('./Open-TickTangle.command',['--test'],{cwd:__dirname,stdio:['ignore','pipe','inherit']});
 return (await once(require('node:readline').createInterface({input:svc.stdout}),'line'))[0];
}
(async()=>{
 const b=await engine.launch({headless:true});
 try{
 let base=await start();
 const p=await b.newPage();p.setDefaultTimeout(30000);
 const errors=[];
 p.on('pageerror',e=>{console.log(e.message);errors.push(e.message)});
 await p.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());
 const click=id=>p.click('#'+id);
 const home=async()=>{await p.goto(base+'home.html');await p.waitForFunction(()=>document.querySelector('#saved').textContent.length>0)};
 const save=async name=>{
  p.once('dialog',d=>d.accept(name));await click('wsSave');
  await p.waitForFunction(()=>document.querySelector('#wsMessage').textContent==='Saved locally');
 };
 await home();
 assert.equal(await p.isChecked('#remember'),false);
 await click('remember');await p.waitForFunction(async()=> (await workspace({op:'list'})).enabled);
 await p.selectOption('#session','17');assert.match(await p.innerText('#notice'),/amended/);
 await p.selectOption('#session','09');
 await p.fill('#ticker','!');await click('jump');assert.match(await p.innerText('#problem'),/one ticker/);
 await p.fill('#ticker','tsla');await p.fill('#clockEntry','16:00');await click('jump');
 assert.match(await p.innerText('#problem'),/15:59/);
 await p.fill('#clockEntry','13:01');await p.press('#ticker','Enter');
 await p.waitForURL('**/replay.html?**');assert.ok(p.url().endsWith('day=09&symbol=TSLA&minute=211&load=1'));
 console.log('Quick launch, amended label, keyboard and input validation passed');
 await p.waitForFunction(()=>document.querySelector('#ixStatus').textContent.startsWith('Verified'));
 await click('next');await save('Replay');
 await home();await p.click('summary');
 await p.waitForFunction(()=>document.querySelector('#metrics').children.length===10);
 assert.match(await p.innerText('#metrics'),/Largest finished reader\s+[0-9.]+ MiB/);
 console.log(await p.innerText('#metrics'));
 await click('purge');await p.waitForFunction(()=>document.querySelector('#feedback').textContent==='Cache cleared');
 assert.match(await p.innerText('#metrics'),/Cached pages\s+0 \/ 12/);
 assert.equal(await p.locator('#saved article').count(),1);
 await p.goto(base+'compare.html');await click('load');
 await p.waitForFunction(()=>document.querySelector('#status').textContent.startsWith('Both'));
 await click('next');const time=await p.innerText('#clock');await save('Pair');
 await p.goto(base+'placement.html');await p.fill('#search','MSFT');await click('compact');await save('Review');
 svc.kill();await once(svc,'exit');base=await start();await home();
 assert.equal(await p.locator('#saved article').count(),3);
 assert.equal(await p.locator('#history article').count(),2);
 await p.click('summary');await p.waitForFunction(()=>document.querySelector('#metrics').children.length===10);
 assert.match(await p.innerText('#metrics'),/Reconstructed\s+0/);
 for(const width of [320,390,768,1366]){
  await p.setViewportSize({width,height:900});
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0);
 }
 await p.click('#saved a:has-text("Review")');await p.waitForFunction(()=>document.querySelector('#compact').checked);
 assert.equal(await p.inputValue('#search'),'MSFT');
 await home();await p.click('#saved a:has-text("Pair")');
 await p.waitForFunction(t=>document.querySelector('#clock').textContent===t,time);
 await home();await p.click('#saved a:has-text("Replay")');
 await p.waitForFunction(()=>document.querySelector('#ixStatus').textContent.startsWith('Verified'));
 assert.match(await p.innerText('#counter'),/^2 /);
 assert.equal(await p.inputValue('#instrument'),'TSLA');
 await home();p.once('dialog',d=>d.accept());await click('clear');
 await p.waitForFunction(()=>document.querySelector('#history').textContent==='No recent sessions');
 assert.equal(await p.locator('#saved article').count(),3);
 assert.deepEqual(errors,[]);console.log('Restart, 3 saved views, history opt-in and clearing, exact restoration and responsive layout passed');
 }finally{svc?.kill();await b.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
