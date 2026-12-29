'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
(async()=>{
  const browser=await engine.launch({headless:true});
  try{
    const page=await browser.newPage({viewport:{width:1366,height:950}});
    const errors=[];
    page.setDefaultTimeout(10000);
    page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)});
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
    await page.route(/^https?:/,route=>{errors.push(route.request().url());return route.abort()});
    const $=s=>page.locator(s);
    const click=id=>$('#'+id).click();
    const status=part=>page.waitForFunction(t=>document.querySelector('#visStatus').textContent.includes(t),part);
    const verify=buffer=>$('#visFile').setInputFiles({name:'visibility.json',mimeType:'application/json',buffer});
    async function save(id='visSave'){
      const wait=page.waitForEvent('download');
      await click(id);
      return readFileSync(await (await wait).path());
    }
    let original;
    for(const file of process.argv.slice(2)){
      await page.goto(pathToFileURL(resolve(file)).href+'#simulation');
      await $('#workers').selectOption('4');
      await $('#cost').fill('425');
      await click('run');
      const before=await $('#scores').innerText();
      await click('visOpen');
      await status('2 outcomes changed');
      assert.equal(await $('#visWire tbody tr').count(),6);
      assert.equal(await $('nav [aria-current=page]').getAttribute('data-tab'),'simulation');
      assert.deepEqual(await $('.visLane strong').allTextContents(),['Recoverable','On time','Recoverable']);
      const saved=await save();
      if(original)assert.deepEqual(original,saved);
      original=saved;
      if(process.env.EXPECTED)assert.deepEqual(saved,readFileSync(resolve(process.env.EXPECTED,'ties.json')));
      for(const width of [320,390,550,768,1024,1366]){
        await page.setViewportSize({width,height:950});
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'width '+width);
        // WebKit rounds fractional widths apart by one pixel.
        assert.equal(await page.evaluate(()=>[...document.querySelectorAll('#visBody .scroll')].filter(x=>x.clientWidth>0&&x.scrollWidth>x.clientWidth+1).length),0,'table width '+width);
        if(process.env.SNAPSHOTS&&[390,1366].includes(width)){
          await $('#visBody').evaluate(el=>el.scrollIntoView());
          await page.screenshot({path:process.env.SNAPSHOTS+'/visibility-'+width+'.png'});
        }
      }
      await $('#visWorkers').selectOption('4');
      await status('1 outcome changed');
      assert.deepEqual(await $('.visLane strong').allTextContents(),['On time','On time','On time']);
      await verify(saved);await status('Verification failed');
      await $('#visWorkers').selectOption('2');
      await status('2 outcomes changed');
      await $('[data-vis-next="18"]').first().click();
      assert.match(await $('#visDetail').innerText(),/separate deadline/);
      await $('[data-vis-next="24"]').click();
      assert.match(await $('#visDetail').innerText(),/holds from #24/);
      assert.match(await $('#visDetail').innerText(),/exactly at a deadline/);
      await $('#visFilter').selectOption('returns');
      assert.equal(await $('#visPosition').innerText(),'1 of 1');
      assert.match(await $('#visDetail').innerText(),/returned within/);
      await $('#visFilter').selectOption('discarded');
      assert.match(await $('#visDetail').innerText(),/nontrading/);
      await $('#visFilter').selectOption('changed');
      await click('visNext');
      assert.match(await $('#visDetail').innerText(),/Intrinsic/);
      await click('visPrev');
      const bad=JSON.parse(saved);bad.groups[1].stable.barrier++;
      await verify(Buffer.from(JSON.stringify(bad)));await status('Verification failed');
      assert.deepEqual(await save(),saved);
      await verify(saved);await status('Verified every byte');
      await $('#visCase').selectOption('f16');
      await status('0 outcomes changed');
      assert.equal(await $('#visBody table').first().locator('tbody tr').first().locator('td').last().innerText(),'—');
      assert.match(await $('#visDetail').innerText(),/100.00 × 7/);
      await click('visNext');
      assert.match(await $('#visDetail').innerText(),/110.00 × 20/);
      await $('#visFilter').selectOption('changed');
      assert.equal(await $('#visPosition').innerText(),'0 of 0');
      assert.ok(await $('#visNext').isDisabled());
      await verify(saved);await status('Verification failed');
      await $('#visCase').selectOption('burst');
      await status('1,223 deadlines');
      await $('#visTransitions summary').click();
      const fromCensored=$('#visTransitions tbody tr').filter({hasText:'Censored'}).filter({hasText:'Recoverable'});
      await fromCensored.locator('button').click();
      assert.equal(await $('#visPosition').innerText(),'1 of 1');
      assert.deepEqual(await $('.visLane strong').allTextContents(),['Censored','Censored','Recoverable']);
      await $('#visFilter').selectOption('shorter');
      await $('#visPager button').last().click();
      await $('[data-vis-id]').first().click();
      assert.match(await $('#visPosition').innerText(),/^17 of/);
      const burst=await save();
      await verify(burst);await status('Verified every byte');
      await $('#visCost').selectOption('500');
      await status('1,223 deadlines');
      assert.equal(JSON.parse(await save()).cost,500);
      await click('visReset');await status('2 outcomes changed');
      assert.deepEqual(await save(),saved);
      await click('visBack');
      assert.equal(await $('#workers').inputValue(),'4');
      assert.equal(await $('#cost').inputValue(),'425');
      assert.equal(await $('#scores').innerText(),before);
      assert.deepEqual(errors,[]);
      console.log(file,'visibility, F16, deadline links, tamper rejection, unchanged replay and six widths passed offline');
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
