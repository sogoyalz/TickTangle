'use strict';
const assert=require('node:assert/strict');
global.window=global;
for(const file of ['samples','engine','analysis'])require('./'+file+'.js');
function example(key){
  return TT.decode(Buffer.from(TICK_SAMPLES.find(s=>s.id===key).data,'base64'));
}
async function check(){
  const train=example('pair_train'),test=example('pair_test');
  const lock=await TTLab.fit(train,2,300);
  assert.ok(Object.isFrozen(lock.config.maps.cpu[0]));
  const shuffled={...train,symbols:[...train.symbols].reverse()};
  assert.deepEqual(await TTLab.fit(shuffled,2,300),lock);
  const relabeled={...train,raw:new Uint8Array([2]),jobs:train.jobs.map(j=>({...j,t:j.t+10}))};
  await assert.rejects(TTLab.evaluate(lock,relabeled),/same stream or workload/);
  await assert.rejects(TTLab.evaluate(lock,train),/same stream or workload/);
  const bad=JSON.parse(JSON.stringify(lock));
  bad.config.maps.volume[0][1]=8;
  await assert.rejects(TTLab.evaluate(bad,test),/Changed placement/);
  const dated=await TTLab.fit(train,2,300,100000,0,'2026-01-03');
  for(const date of ['2026-01-03','2025-10-01','2026-02-30',null]) await assert.rejects(TTLab.evaluate(dated,test,date),/date/);
  assert.equal((await TTLab.evaluate(dated,test,'2026-01-04')).results.hash.eligible,test.versions.filter(s=>s.next).length);
  const changed=await TTLab.evaluate(lock,{...test,symbols:[...test.symbols,'NEW']});
  assert.deepEqual(changed.unseen,['NEW']);
  for(const arm of Object.values(changed.results))
    assert.equal(new Map(arm.owners).get('NEW'),new Map(changed.results.hash.owners).get('NEW'));
  const features=TTLab.featuresFor(train,300,100000,0);
  const rotations=TTLab.shifted(features,100000);
  rotations.forEach((f,i)=>assert.deepEqual([...f.bins.values()].sort(),[...features[i].bins.values()].sort()));
  const feature=(symbol,bin)=>({symbol,work:8,bins:new Map([[bin,8]])});
  assert.equal(TTLab.greedy([feature('X',0),feature('Y',0)],1,10).objective,'36');
  assert.equal(TTLab.greedy([feature('X',0),feature('Y',1)],1,10).objective,'0');
  // Test equality, non-additivity and inherited delay with the original hand ledgers.
  for(const deadline of [4,5]){
    // Expand each 3-unit service into three unit FIFO jobs.
    const jobs=[2,2,2,3,3,3,1].map((loc,i)=>({i:i+1,loc,t:i===6?1:0,symbol:String(loc)}));
    const data={jobs,events:jobs,versions:[{event:jobs[6],next:{t:deadline}}]};
    const replay=TT.simulate(data,1,1),s=replay.scores[0];
    const period=TT.busyPeriod(data,replay,s);
    assert.equal(period.remove(new Set([2,3])).finish,2);
    for(const loc of [2,3]) assert.equal(period.without(loc).rescued,deadline===5);
    assert.equal(TTLab.summarize([s],2).near,1);
  }
  const history=[2,1,1,1].map((loc,i)=>({loc,i:i+1,t:i===3?2:0,symbol:String(loc)}));
  const data={events:history,jobs:history,versions:[{event:history.at(-1),next:{t:4}}]};
  const replay=TT.simulate(data,1,1),s=replay.scores[0],period=TT.busyPeriod(data,replay,s);
  assert.equal(period.ahead[0].remaining,0);
  assert.ok(period.without(2).rescued);
  assert.equal(TTLab.summarize([s],0).near,1);
  assert.throws(()=>TTLab.summarize([{...s,own:9}],0),/Inconsistent delay/);
  assert.throws(()=>TTLab.paired(replay,{...replay,scores:[{...s,next:{t:5}}]}),/Unmatched/);
  const output=[];
  for (const [workers,cost,width,offset] of [[1,300,100000,0],[2,300,100000,0],[4,1000,10000,5000],[8,50,1000000,500000]]) {
    const frozen=await TTLab.fit(train,workers,cost,width,offset);
    await TTLab.evaluate(frozen,example('calm'));
    const result=await TTLab.evaluate(frozen,test);
    assert.deepEqual(frozen,await TTLab.fit(train,workers,cost,width,offset));
    output.push(result);
  }
  if(process.argv.includes('--json')) process.stdout.write(JSON.stringify(output));
  else console.log('Attribution, placement, sensitivity, fallback and input separation passed');
}
check().catch(e=>{console.error(e);process.exitCode=1});
