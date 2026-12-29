const engine=require('./browser_engine.cjs');
const assert=require('node:assert/strict');
const url=require('node:url').pathToFileURL(require('node:path').resolve(__dirname,'../build/showcase/index.html')).href;
(async()=>{
 const browser=await engine.launch({headless:true});
 try{
  const page=await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{errors.push('network');return r.abort()});
  for(const width of [375,1280]){
   await page.emulateMedia({reducedMotion:width===375?'reduce':'no-preference'});
   await page.setViewportSize({width,height:800});
   await page.goto(url);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert.equal(await page.getAttribute('.source','href'),'https://github.com/sogoyalz/TickTangle');
   assert.equal(await page.getAttribute('footer span a','href'),'https://github.com/sogoyalz');
   assert(await page.isVisible('#engine .flow'));
   assert(await page.locator('.preview img').evaluate(img=>img.naturalWidth>0));
   await page.click('a[href="#faq"]');
   const questions=page.locator('#faq details');
   assert.equal(await questions.count(),7);
   for(const question of await questions.all()){
    const summary=question.locator('summary');
    await summary.click();
    await summary.click();
    assert.equal(await question.locator('p').isVisible(),await question.evaluate(q=>q.open));
   }
   for(const [n,label] of [[4,'Late by 2 ns'],[2,'Expired at deadline'],[0,'On time'],[8,'Late by 6 ns']]){
    await page.fill('#delay',String(n));
    assert((await page.textContent('#result')).includes(label));
   }
  }
  // Unfilled panels change size when scripts run, so they stay hidden until then.
  const plain=await browser.newContext({javaScriptEnabled:false});
  const early=await plain.newPage();
  await early.goto(url.replace('index.html','workspace.html'));
  assert.equal(await early.isVisible('#transport'),false,'empty panels are visible before the first render');
  const message=await early.locator('noscript p').boundingBox();
  assert(message&&message.y<200,'missing message for visitors without JavaScript');
  await plain.close();
  for(const id of ['replay','dashboard','interference','placement']){
   await page.goto(url);
   await page.locator('a[href="workspace.html#'+id+'"]').first().click();
   await page.waitForSelector('#'+id);
   // The hash must select a panel without scrolling the title and controls away.
   await page.waitForLoadState('load');
   await page.waitForTimeout(400);
   assert.equal(await page.evaluate(()=>scrollY),0,id+' opened below the page header');
   if(id==='replay'){
    assert.deepEqual(await page.locator('nav a[data-tab]').evaluateAll(links=>links.map(a=>a.dataset.tab)),
     ['dashboard','replay','feed','simulation','interference','placement','warsaw']);
    await page.click('#session');
    await page.click('[data-id="burst"]');
    await page.click('#play');
    await page.click('.brand');
    await page.waitForSelector('#tour');
    await page.click('#tour a[href$="#dashboard"]');
    await page.waitForSelector('#dashboard');
    assert.equal(await page.textContent('#sessionName'),'Queue burst');
    await page.goto(url+'?sample=unknown');
    assert.equal(await page.getAttribute('.preview','href'),'workspace.html#replay');
   }
  }
  assert.deepEqual(errors,[]);
  console.log('Showcase passed',engine.name());
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
