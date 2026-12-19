'use strict';
const engine=require('../../website/browser_engine.cjs');
const assert=require('node:assert/strict');
const {join}=require('node:path');
const {pathToFileURL}=require('node:url');
const {readFileSync}=require('node:fs');
const days=['08','09','10','11','12','16','17','18'];
const url=name=>pathToFileURL(join(__dirname,name)).href;
const expected=(d,s)=>readFileSync(join(__dirname,d,'activity.tsv'),'utf8').split('\n').find(x=>x.startsWith(s+'\t'))?.split('\t').slice(1).map(Number);
(async()=>{
 const browser=await engine.launch({headless:true});
 try{
  const page=await browser.newPage({acceptDownloads:true,viewport:{width:1366,height:920}});
  const errors=[];
  page.setDefaultTimeout(25000);
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.message)});
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))});
  await page.route(/^https?:/,r=>{errors.push('external request');return r.abort()});
  const click=s=>page.locator(s).click(), text=s=>page.locator(s).innerText();
  async function width(w){
    await page.setViewportSize({width:w,height:910});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,String(w));
  }
  if(process.argv[2]==='preview'){
    await page.goto(url('two-days-test.html')+'?day=08');
    assert.deepEqual(errors,[]);
    for(const w of [320,390,600,768,1024,1366])await width(w);
    await click('#leaders button:first-child');
    await page.waitForFunction(()=>document.querySelector('#search').value.length>0);
    await page.fill('#search','AAM=');
    await page.waitForFunction(()=>document.querySelector('#title').textContent.startsWith('AAM='));
    await click('#sessions [data-day="09"]');
    await page.fill('#clock','11:15');
    await page.press('#clock','Tab');
    assert.equal(await page.inputValue('#seek'),'105');
    await click('#open');
    await page.waitForURL(/day-09/);
    assert.equal(await page.inputValue('#mdSeek'),'105');
    assert.match(await text('#mdTitle'),/AAPL/);
    console.log('Two real dates passed');
  }else if(process.argv[2]){
    for(const d of process.argv.slice(2)){
      await page.goto(url('day-'+d+'.html')+'?symbol=MSFT&minute=150');
      assert.equal(await text('#title'),'Market day');
      assert.equal(await page.inputValue('#mdSeek'),'150');
      assert.match(await text('#mdTitle'),/MSFT/);
      assert.ok((await text('#market')).includes(d+' Dec 2025'));
      assert.equal((await text('#market')).includes('Amended replay only'),d==='17');
      assert.equal(await page.inputValue('#market select[aria-label="Switch trading date"]'),d);
      await width(320);await width(1366);
      for(let k=0;k<3;k++){
        const name=['AAPL','MSFT','NVDA'][k];
        await click('[data-stock="'+name+'"]');
        await page.locator('#mdClips button').nth(k).click();
        await page.waitForFunction(()=>location.hash==='#replay'||document.querySelector('#mdStatus').textContent.startsWith('Cannot'));
        assert.equal(await text('#mdStatus'),'');
        assert.equal(await page.inputValue('#instrument'),name);
        assert.ok((await text('#mdBanner')).includes('2025-12-'+d));
        assert.ok((await text('#sessionName')).includes('Dec '+d));
        await click('#reset');await click('#next');await click('#prev');
        assert.match(await text('#counter'),/^1 /);
        await click('#mdBanner button');
      }
      console.log('Three replay windows verified',d);
    }
  }else{
    await page.goto(url('index.html'));
    assert.deepEqual(errors,[]);
    assert.equal(await page.locator('#sessions button').count(),8);
    for(const w of [320,390,600,768,1024,1366])await width(w);
    assert.equal(await page.locator('#leaders button').count(),10);
    await click('#leaders button:first-child');
    await page.waitForFunction(()=>document.querySelector('#search').value.length>0);
    await page.fill('#search','CEP');
    await page.waitForFunction(()=>document.querySelector('#title').textContent.startsWith('CEP ·'));
    await click('#sessions [data-day="09"]');
    assert.match(await text('#summary'),/No listing/);
    assert.ok(await page.isDisabled('#peak'));
    await page.fill('#search','ATEST');
    await page.waitForFunction(()=>document.querySelector('#title').textContent.startsWith('ATEST ·'));
    assert.match(await text('#summary'),/^0 updates/);
    assert.ok(await page.isDisabled('#peak'));
    await click('#sessions [data-day="12"]');
    await page.fill('#search','ZZZZZZZZ');
    assert.match(await text('#status'),/No matching/);
    assert.ok(await page.isDisabled('#save'));
    for(const symbol of ['TSLA','ALL','NVDA']){
      await page.fill('#search',symbol);
      await page.waitForFunction(s=>document.querySelector('#title').textContent.startsWith(s+' ·'),symbol);
      await click('#peak');
      const row=expected('12',symbol);
      assert.equal(+await page.inputValue('#seek'),row.indexOf(Math.max(...row)));
      const download=page.waitForEvent('download');
      await click('#save');
      const csv=readFileSync(await (await download).path(),'utf8').trimEnd().split('\n');
      assert.equal(csv.length,3121);
      days.forEach((d,k)=>{
        const values=expected(d,symbol);
        for(let i=0;i<390;i++){
          const [date,flag,name,minute,value]=csv[1+390*k+i].split(',');
          assert.equal(date,'2025-12-'+d);assert.equal(name,symbol);
          assert.equal(flag,d==='17'?'amended':'regular');
          assert.equal(value,values?String(values[i]):'');
          assert.equal(minute,new Date((570+i)*60000).toISOString().slice(11,16));
        }
      });
      console.log('Comparison export verified',symbol);
    }
    await click('#sessions [data-day="17"]');
    await page.fill('#clock','11:15');
    await page.press('#clock','Tab');
    assert.equal(await page.inputValue('#seek'),'105');
    await click('#open');
    await page.waitForURL(/day-17\.html/);
    assert.equal(await page.inputValue('#mdSeek'),'105');
    assert.match(await text('#mdTitle'),/NVDA/);
    await page.selectOption('#market select[aria-label="Switch trading date"]','18');
    await page.waitForURL(/day-18\.html/);
    assert.match(await text('#mdTitle'),/NVDA/);
    await click('#market a');
    await page.waitForURL(/index\.html/);
    await page.waitForFunction(()=>document.querySelector('#title').textContent.startsWith('NVDA · 18'));
    assert.equal(await page.inputValue('#seek'),'105');
    console.log('Date navigation, search, minute handoff and return verified');
  }
  assert.deepEqual(errors,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
