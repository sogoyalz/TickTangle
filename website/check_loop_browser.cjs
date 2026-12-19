'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
(async()=>{
 const browser=await engine.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:320,height:800},hasTouch:true});
  const errors=[];
  page.setDefaultTimeout(7000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('external request');return r.abort()});
  const tap=s=>page.tap(s);
  const number=async n=>assert.equal((await page.innerText('#counter')).split(' ')[0],String(n));
  const files=process.argv.slice(2);
  for(const file of files.length?files:[resolve(__dirname,'index.html')]){
    await page.goto(pathToFileURL(resolve(file)).href+'#replay');
    await tap('#import');
    await page.setInputFiles('#file',{name:'ties.bin',mimeType:'application/octet-stream',buffer:require('./limit_fixture.cjs')(2,100)});
    await page.locator('#modal').waitFor({state:'hidden'});
    await tap('#navigateReplay');
    await page.fill('#positionInput','2');
    await page.press('#positionInput','Enter');
    await tap('#navigateReplay');
    await tap('#pinPosition');
    await tap('#configureLoop');
    for(const bad of ['1','2','3e0','101']){
      await page.fill('#loopLast',bad);
      await tap('#loopForm button[type=submit]');
      assert.match(await page.innerText('#loopError'),/increasing/);
      await number(2);
    }
    await page.fill('#loopFirst','1');
    await page.selectOption('[data-pick=loopFirst]','2');
    await page.fill('#loopLast','4');
    await page.evaluate(()=>{
      window.seen=[];
      const counter=document.querySelector('#counter');
      new MutationObserver(()=>window.seen.push(parseInt(counter.textContent,10))).observe(counter,{childList:true});
    });
    await tap('#loopForm button[type=submit]');
    await page.waitForFunction(()=>window.seen.length>=5);
    await tap('#play');
    const steps=await page.evaluate(()=>window.seen);
    steps.forEach((n,i)=>assert.equal(n,2+i%3));
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),320);
    await tap('#reset');await number(2);
    await tap('#prev');await number(4);
    await tap('#next');await number(2);
    await tap('[data-tab=feed]');
    await tap('#prev');await number(4);
    await tap('#clearLoop');
    await tap('#next');await number(5);
    await page.keyboard.press('l');
    await tap('[data-current=loopFirst]');
    await page.fill('#loopLast','100');
    await tap('#loopForm button[type=submit]');
    await tap('#reset');await number(5);
    await tap('#prev');await number(100);
    await tap('#next');await number(5);
    await tap('#navigateReplay');
    await page.fill('#positionInput','1');
    await page.press('#positionInput','Enter');
    await number(1);
    assert.ok(await page.isHidden('#loopBar'));
    assert.deepEqual(errors,[]);
    console.log(file,'loop endpoints, tied timestamps, feed, invalid input, bookmarks and exit passed');
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
