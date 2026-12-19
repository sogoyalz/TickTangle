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
  page.setDefaultTimeout(6000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('external request');return r.abort()});
  const click=s=>page.locator(s).click();
  const open=()=>page.tap('#navigateReplay');
  const submit=async value=>{
    await page.fill('#positionInput',value);
    await page.press('#positionInput','Enter');
  };
  const number=async n=>assert.equal((await page.innerText('#counter')).split(' ')[0],String(n));
  for(const file of process.argv.slice(2)){
    await page.goto(pathToFileURL(resolve(file)).href+'#replay');
    await page.keyboard.press('g');
    await submit('#2');
    await number(2);
    await open();
    await click('#pinPosition');
    assert.ok(await page.isDisabled('#pinPosition'));
    assert.ok(await page.evaluate(()=>document.querySelector('#modal').scrollWidth<=document.querySelector('#modal').clientWidth));
    await click('#close');
    await click('#import');
    await page.setInputFiles('#file',{name:'ties.bin',mimeType:'application/octet-stream',buffer:require('./limit_fixture.cjs')(2,100)});
    await page.locator('#modal').waitFor({state:'hidden'});
    await open();
    assert.equal(await page.innerText('#pinCount'),'0 / 12');
    for(const bad of ['0','101','-1','1e1','24:00:00','00:00:00.0000000001','23:59:59']){
      await submit(bad);
      assert.match(await page.innerText('#positionError'),/Use a message/);
      await number(100);
    }
    await submit('2');
    await number(2);
    await open();
    await click('#pinPosition');
    await submit('00:00:00.000000001');
    await number(5);
    await page.selectOption('#instrument','T2');
    await open();
    await click('#pins button:first-child');
    await number(2);
    assert.equal(await page.inputValue('#instrument'),'T1');
    await open();
    await click('#pins button:last-child');
    assert.equal(await page.innerText('#pinCount'),'0 / 12');
    await submit('00:00:00');
    await number(1);
    assert.deepEqual(errors,[]);
    console.log(file,'exact seeks, tied timestamps, invalid input, session clearing and bookmark restore passed');
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
