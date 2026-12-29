// Optional Playwright end-to-end check. No listening server or network access required.
'use strict';
const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const {join,resolve}=require('node:path');
const {pathToFileURL}=require('node:url');
const {readFileSync}=require('node:fs');
const {gzipSync}=require('node:zlib');
const root=resolve(__dirname,'..');
(async()=>{
  const browser=await engine.launch({headless:true});
  const errors=[];
  try {
    const page=await browser.newPage({viewport:{width:1366,height:910},acceptDownloads:true});
    page.setDefaultTimeout(10000);
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,200))});
    await page.route(/^https?:/,r=>{errors.push('External request');return r.abort()});
    const $=sel=>page.locator(sel);
    const text=sel=>$(sel).innerText();
    const click=sel=>$(sel).click();
    async function snap(name){
      if (process.env.SNAPSHOTS) await page.screenshot({path:join(root,'build','web-check',name+'.png')});
    }
    const paths=process.argv.slice(2);
    for (const file of paths.length?paths:[join(root,'website/index.html'),join(root,'build/TickTangle.html')]) {
      await page.goto(pathToFileURL(resolve(file)).href);
      assert.deepEqual(errors,[]);
      await snap('replay');
      assert.match(await text('#counter'),/5,310 \/ 7,322/);
      assert.equal(await $('.ask').count(),8);
      assert.equal(await $('.bid').count(),8);
      await click('#next');
      assert.match(await text('#counter'),/^5,311/);
      await click('#prev');
      await click('#play');await page.waitForTimeout(350);await click('#play');
      assert.notEqual(await text('#now'),'09:31:40.000');
      await click('#reset');assert.match(await text('#counter'),/^1 /);
      await click('#seek');
      assert.match(await text('#now'),/^09:31:/);
      await $('select#instrument').selectOption('MSFT');
      assert.match(await text('#price'),/^\$4/);
      await click('[data-sec="5"]');await click('#style');await click('#expand');
      assert.equal(await $('.chart.full').count(),1);
      await page.keyboard.press('Escape');
      await click('[data-view="bids"]');
      assert.equal(await $('.ask').count(),0);
      await click('[data-view="both"]');
      assert.ok(await page.evaluate(()=>[...document.querySelectorAll('.level[data-price],#navigateReplay')]
        .every(row=>row.getBoundingClientRect().height>=24)),'small target');
      // Text on the main button needs 4.5:1 contrast.
      assert.ok(await $('#play').evaluate(button=>{
        const light=getComputedStyle(button).backgroundColor.match(/\d+/g).slice(0,3).map(n=>n/255)
          .map(n=>n<=0.04045?n/12.92:((n+0.055)/1.055)**2.4);
        return 1.05/(light[0]*0.2126+light[1]*0.7152+light[2]*0.0722+0.05)>=4.5;
      }),'button contrast');
      await $('.bid').first().focus();
      await page.keyboard.press('Space');
      assert.match(await text('#modalTitle'),/Bid/);
      assert.equal(await $('#play').getAttribute('aria-label'),'Play');
      await page.keyboard.press('Escape');
      await $('.bid').first().click();
      await $('.orders button').first().click();
      assert.equal(await text('#title'),'Feed inspector');
      assert.ok((await $('#query').inputValue()).startsWith('#'));
      await $('#ledger tbody tr').first().click();
      assert.match(await text('dialog'),/Wire bytes/);
      await click('#jump');
      assert.equal(await text('#title'),'Market replay');
      await click('#session');await click('[data-id="burst"]');
      assert.match(await text('#counter'),/8,234/);
      await click('#trades');await click('#inspectAll');
      assert.equal(await $('#kind').inputValue(),'trades');
      await $('#kind').selectOption('');
      await click('[data-tab="feed"]');
      await snap('feed');
      await $('#kind').selectOption('C');await $('#feedSymbol').selectOption('NVDA');
      assert.match(await text('#ledger'),/Priced execution/);
      await click('[data-tab="simulation"]');
      assert.match(await text('#stats'),/581/);
      await snap('simulation');
      await click('[data-workers="4"]');assert.equal(await $('#workers').inputValue(),'4');
      assert.equal(await $('.metric strong').nth(2).innerText(),'0');
      await $('#workers').selectOption('2');await $('#cost').fill('375');await click('#run');
      assert.match(await text('.simSetup p'),/375 ns/);
      await $('#outcome').selectOption('isolation_recoverable');
      await $('#scores tbody tr').first().click();
      assert.match(await text('dialog'),/Shared latency/);
      assert.match(await text('#impact'),/rescues the quote/);
      assert.ok(await $('.queue button').count());
      await snap('queue');
      await click('#jump');
      await click('[data-tab="interference"]');
      await $('#traceView #worst').click();
      await snap('interference');
      const saveJSON=async selector=>{
        const pending=page.waitForEvent('download');
        await click(selector);
        return JSON.parse(readFileSync(await (await pending).path()));
      };
      const evidence=await saveJSON('#saveTrace');
      assert.equal(evidence.score.finish-evidence.score.own,evidence.score.delay);
      assert.ok(evidence.result.rescued);
      await click('[data-remove]');
      assert.match(await text('#effect'),/Still late/);
      await $('#later:not(:disabled),#earlier:not(:disabled)').first().click();
      await $('#traceType').selectOption('all');
      await click('[data-tab="placement"]');
      await click('#example');
      await $('#methods').waitFor();
      assert.equal(await $('[data-method]').count(),7);
      await snap('placement');
      const report=await saveJSON('#savePlacement');
      assert.equal(report.training,'pair_train');
      assert.equal(report.session,'pair_test');
      assert.equal(report.lock.pin.length,64);
      assert.equal(report.results.co_burst.net,1795);
      const verify=async record=>{
        const chooser=page.waitForEvent('filechooser');
        await click('#verifyPlacement');
        await (await chooser).setFiles({name:'results.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(record))});
      };
      await verify({...report,training:'pair_other'});
      await page.waitForFunction(()=>document.querySelector('#fitStatus').textContent.includes('differs'));
      assert.equal(await $('#methods').count(),0);
      await verify(report);
      await page.waitForFunction(()=>document.querySelector('#fitStatus').textContent.startsWith('Verified'));
      await $('#reference').selectOption('cpu');
      assert.equal(report.againstCpu.co_burst.harms,27);
      await click('#changes');
      await $('#effectFilter').selectOption('harms');
      assert.equal(await $('[data-change]:visible').count(),27);
      await $('[data-change]:visible').first().click();
      assert.match(await text('#traceSettings'),/Harm vs CPU/);
      await click('[data-tab="placement"]');
      await $('#reference').selectOption('hash');
      await click('[data-method="cpu"]');
      await click('#changes');
      await $('[data-change]').first().click();
      assert.match(await text('#traceMethod'),/CPU/);
      await click('[data-tab="placement"]');
      await $('#labWorkers').selectOption('4');
      assert.equal(await $('#methods').count(),0);
      await click('#fit');
      await $('#methods').waitFor();
      await click('#profileMap');
      assert.match(await text('#traceSettings'),/4 workers/);
      await click('#viewBook');
      await click('#session');await click('[data-id="calm"]');
      const downloads={};
      for(const name of ['saveDepth','saveScores','saveData']) {
        await click('#export');
        const download=page.waitForEvent('download');
        await click('#'+name);
        downloads[name]=readFileSync(await (await download).path());
      }
      assert.match(downloads.saveDepth.toString(),/^ordinal,time_ns/);
      assert.equal(JSON.parse(downloads.saveScores).quotes.length,1676);
      for (const bad of [true,false]) {
        await click('#import');
        const chooser=page.waitForEvent('filechooser');
        await click('#choose');
        const raw=downloads.saveData;
        await (await chooser).setFiles({name:'session.gz',mimeType:'application/gzip',buffer:gzipSync(bad?raw.subarray(0,-1):raw)});
        await $('#modal').waitFor({state:'hidden'});
        assert.equal(await $('#notice').isVisible(),bad);
        assert.equal(await text('#sourceLabel'),bad?'Synthetic':'Local file');
      }
      assert.match(await text('#counter'),/^3,893 \/ 3,893/);
      await click('[data-tab="placement"]');
      await $('#trainFile').setInputFiles({name:'renamed.bin',mimeType:'application/octet-stream',buffer:downloads.saveData});
      await $('#trainDate').fill('2026-01-02');await $('#testDate').fill('2026-01-01');await click('#fit');
      assert.match(await text('#fitStatus'),/earlier/);
      await $('#testDate').fill('2026-01-03');await click('#fit');
      await page.waitForFunction(()=>document.querySelector('#fitStatus').textContent.includes('same stream'));
      assert.equal(await $('#methods').count(),0);
      const failure=await saveJSON('#fitStatus button');
      assert.equal(failure.status,'invalid');
      await click('#session');await click('[data-id="pair_test"]');
      await click('#example');await $('#methods').waitFor();
      await click('#help');await click('#close');
      for(const width of [320,390,768,1024,1366]) {
        await page.setViewportSize({width,height:860});
        for (const tab of ['placement','interference','feed','simulation','replay']) {
          await click('[data-tab="'+tab+'"]');
          if(width===390 && ['placement','interference'].includes(tab)) await snap(tab+'-phone');
          const excess=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
          assert.equal(excess,0,tab+' width '+width);
          assert.equal(await page.evaluate(()=>[...document.querySelectorAll('.scroll')].filter(box=>
            box.scrollWidth>box.clientWidth+1&&box.tabIndex<0&&!box.querySelector('button,a,input,select,[tabindex]')).length),0,tab+' table keyboard access');
        }
      }
      assert.deepEqual(errors,[]);
      const session=require('./limit_fixture.cjs');
      const excess=Buffer.alloc(3*1024*1024+1);
      const imports=[
        [gzipSync(session()),null],
        [session(1024,50001),/50,000 messages/],
        [session(1025,5000),/1,024 instruments/],
        [excess,/File exceeds 3 MiB/],
        [gzipSync(excess),/Inflated stream exceeds 3 MiB/]
      ];
      for(const [buffer,reason] of imports) {
        await click('#import');
        await $('#file').setInputFiles({name:'boundary.bin',mimeType:'application/octet-stream',buffer});
        await $('#modal').waitFor({state:'hidden'});
        if(reason) assert.match(await text('#notice'),reason);
        else assert.equal(await $('#notice').isVisible(),false);
        assert.equal(await $('#instrument option').count(),1024);
        assert.match(await text('#counter'),/^50,000 \/ 50,000/);
      }
      await $('#instrument').selectOption('T1024');
      assert.equal(await $('.bid').count(),1);
      assert.equal(await $('.ask').count(),1);
      assert.deepEqual(errors,[]);
      console.log(file,'playback, depth, feed, FIFO, export, malformed and valid imports, five widths passed');
    }
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
