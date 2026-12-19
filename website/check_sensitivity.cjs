'use strict';
const assert=require('node:assert/strict');
global.window=global;
for(const name of ['samples','engine','analysis','calendar','sensitivity'])require('./'+name+'.js');
const config={workers:2,cost:300,h:100000,offset:0};
async function calendar(rows,overrides={}){
  const plan=await TTCalendar.prepare(rows,2,{...config,...overrides},'generated');
  assert.ok(plan.plan.lock);
  return TTCalendar.evaluate(plan,rows);
}
async function check(){
  const inputs=TTSensitivity.examples(),report=await calendar(inputs);
  const result=await TTSensitivity.run(report,inputs);
  const {summary,days,lock}=result;
  assert.ok(summary);
  assert.deepEqual(lock.config.maps[2].cpu,report.prepared.plan.lock.config.maps.cpu);
  assert.ok(Object.isFrozen(lock.config.maps[4].cpu[0]));
  assert.deepEqual(Object.keys(summary.scenarios).sort(),
    ['1/300','2/100','2/1000','2/225','2/300','2/375','2/50','2/600','4/300']);
  if(process.argv.includes('--json')){
    process.stdout.write(JSON.stringify({result,streams:inputs.map(i=>Buffer.from(i.read()).toString('base64'))}));
    return;
  }
  const baseline=summary.scenarios['2/300'];
  assert.deepEqual([baseline.total.eligible,baseline.total.rescues,baseline.total.harms],[13073,579,651]);
  assert.ok(baseline.equalDay<0&&baseline.pooled<0);
  assert.deepEqual(summary.symbols.find(s=>s.symbol==='NEWX').absent,['2000-01-03','2000-01-04']);
  for(const day of days){
    const single=day.totals['1/300'];
    assert.equal(single.harms+single.rescues,0);
    for(const row of Object.values(day.primary.strata))assert.ok(row.eligible>0);
    for(const row of Object.values(day.totals)){
      assert.equal(row.hash_p-row.cpu_p,row.rescues-row.harms);
      assert.equal(row.cpu_p+row.intrinsic,row.cpu_expired);
    }
  }
  assert.ok(summary.universe.full.total.eligible<baseline.total.eligible);
  assert.ok(summary.universe.targets.total.cpu_p<summary.universe.full.total.cpu_p);
  assert.ok(summary.omissions.every(o=>o.range[1]<0));
  const trace=await TTSensitivity.details(result,inputs[2],'2/375');
  assert.equal(trace.rows.filter(r=>r.change==='Harm').length,224);
  assert.equal(trace.placement.sensitivityPin,result.lock.pin);
  await assert.rejects(TTSensitivity.details(result,inputs[0],'2/375'),/Unknown/);
  await assert.rejects(TTSensitivity.details(result,inputs[2],'4/225'),/Unknown/);
  await assert.rejects(TTSensitivity.details(result,{...inputs[2],read:inputs[3].read},'2/375'),/Changed/);
  const conflict=JSON.parse(JSON.stringify(report));
  conflict.days[1].hash.cpu.harms++;
  const invalid=await TTSensitivity.run(conflict,inputs);
  assert.equal(invalid.summary,null);
  assert.equal(invalid.days[1].invalid[0].setting,'2/300');
  assert.equal(Object.keys(invalid.days[1].totals).length,8);
  const bytes=Buffer.from(JSON.stringify(result));
  assert.deepEqual(await TTSensitivity.verify(bytes,report,inputs),result);
  const bad=JSON.parse(bytes);
  bad.summary.scenarios['2/225'].total.harms++;
  await assert.rejects(TTSensitivity.verify(Buffer.from(JSON.stringify(bad)),report,inputs),/differ/);
  const replaced=(...indexes)=>inputs.map((entry,i)=>indexes.includes(i)?{...entry,read:inputs[4].read}:entry);
  const changed=await TTSensitivity.run(report,replaced(3));
  assert.equal(changed.summary,null);
  assert.deepEqual(changed.days.map(d=>d.status),['valid','invalid','valid']);
  const failed=await TTSensitivity.run(report,replaced(0,1));
  assert.equal(failed.failures.length,2);
  assert.equal(failed.summary,null);
  assert.ok(failed.days.every(d=>d.status==='invalid'));
  await assert.rejects(TTSensitivity.run(report,inputs.slice(1)),/order/);
  await assert.rejects(TTSensitivity.run(await calendar(inputs,{cost:225}),inputs),/300 ns/);
  const short=TTCalendar.examples(),early=await TTSensitivity.run(await calendar(short),short);
  assert.equal(early.summary.periods.middle.equalDay,null);
  assert.equal(early.summary.periods.late.pooled,null);
  assert.deepEqual(early.summary.omissions[1],{width:5,valid:0,excluded:3,range:null});
  console.log('Nine settings, three periods, fallback, nested workloads, omissions, changed inputs and export verification passed.');
}
check().catch(e=>{console.error(e);process.exitCode=1});
