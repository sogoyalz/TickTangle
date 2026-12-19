'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const {gzipSync}=require('node:zlib');
const valid=require('./limit_fixture.cjs')(2,100);
(async()=>{
 const browser=await engine.launch({headless:true});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('unexpected request');return r.abort()});
  const paths=process.argv.slice(2);
  for(const file of paths.length?paths:[resolve(__dirname,'index.html')]){
    await page.goto(pathToFileURL(resolve(file)).href);
    const snapshot=()=>page.evaluate(()=>['sessionName','counter','sourceLabel','ladder','ohlc'].map(id=>document.getElementById(id).textContent));
    const open=async buffer=>{
      await page.click('#import');
      await page.setInputFiles('#file',{name:'recovery.bin',mimeType:'application/octet-stream',buffer});
    };
    const closed=()=>page.locator('#modal').waitFor({state:'hidden'});
    const original=await snapshot();
    for(const [bytes,reason] of [[Buffer.alloc(0),/Empty file/],[gzipSync(valid).subarray(0,-3),/gzip/],[valid.subarray(0,-1),/Incomplete/]]){
      await open(bytes);
      await closed();
      assert.match(await page.innerText('#notice'),reason);
      assert.deepEqual(await snapshot(),original);
    }
    // Delay a real read, cancel it, and release it after a new session wins.
    await page.evaluate(()=>{
      const read=File.prototype.arrayBuffer;
      File.prototype.arrayBuffer=function(){
        File.prototype.arrayBuffer=read;
        return new Promise(resolve=>{window.resumeRead=()=>resolve(read.call(this))});
      };
    });
    await open(valid);
    await page.waitForFunction(()=>typeof resumeRead==='function');
    await page.click('#close');
    await page.click('#session');
    await page.click('[data-id="pair_test"]');
    const current=await snapshot();
    assert.notDeepEqual(current,original);
    await page.evaluate(async()=>{resumeRead();await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)))});
    assert.deepEqual(await snapshot(),current);
    await open(gzipSync(valid));
    await closed();
    assert.equal(await page.isVisible('#notice'),false);
    assert.match(await page.innerText('#counter'),/^100 \/ 100/);
    assert.deepEqual(errors,[]);
    console.log(file,'invalid files, cancellation, session preservation and successful retry passed');
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
