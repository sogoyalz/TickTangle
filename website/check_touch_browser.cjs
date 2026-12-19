'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');

(async()=>{
  const browser=await engine.launch({headless:true});
  try {
    const page=await browser.newPage({hasTouch:true,viewport:{width:320,height:740}});
    const errors=[];
    page.setDefaultTimeout(6000);
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(/^https?:/,r=>{errors.push('external request');return r.abort()});
    const tap=s=>page.locator(s).tap();
    const counter=()=>page.innerText('#counter');
    const files=process.argv.slice(2);
    for(const file of files.length?files:[resolve(__dirname,'index.html')]){
      await page.goto(pathToFileURL(resolve(file)).href+'#replay');
      for(const width of [320,375,390,500,501,760]){
        await page.setViewportSize({width,height:740});
        const rects=await page.locator('#transport .controls button,#speed').evaluateAll(items=>items.map(item=>{
          const {left,right,width,height}=item.getBoundingClientRect();
          return {left,right,width,height,id:item.id};
        }));
        assert.equal(rects.length,5);
        for(const [i,r] of rects.entries()){
          assert.ok(r.width>=44&&r.height>=44&&r.right<=width&&r.left>=(rects[i-1]?.right??0),JSON.stringify(r));
        }
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width);
        await tap('#reset');
        assert.match(await counter(),/^1 /);
        await tap('#next');
        assert.match(await counter(),/^2 /);
        await tap('#prev');
        assert.match(await counter(),/^1 /);
        await tap('#seek');
        assert.doesNotMatch(await counter(),/^1 /);
      }
      await tap('[data-tab="dashboard"]');
      await tap('#dbScrub');
      assert.ok(Number(await page.inputValue('#dbScrub'))>0);
      await tap('#dbJump');
      assert.equal(await page.innerText('#title'),'Market replay');
      assert.deepEqual(errors,[]);
      console.log(file,'touch controls and dashboard jump passed at phone and tablet widths');
    }
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
