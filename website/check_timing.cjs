'use strict';
const assert=require('node:assert/strict');
global.window=global;
for(const file of ['samples','engine','analysis','calendar','timing'])require('./'+file+'.js');
const settings={workers:2,cost:300,h:100000,offset:0};
async function check(){
  const inputs=TTTiming.examples(),plan=await TTCalendar.prepare(inputs,2,settings,'generated');
  const calendar=await TTCalendar.evaluate(plan,inputs);
  const result=await TTTiming.analyze(calendar,inputs,'cpu','hash');
  assert.ok(result.ranges);
  if(process.argv.includes('--timings')){process.stdout.write(JSON.stringify(result));return}
  if(process.argv.includes('--csv')){process.stdout.write(TTTiming.csv(result));return}
  if(process.argv.includes('--json')){
    process.stdout.write(JSON.stringify({result,plan,streams:inputs.map(i=>Buffer.from(i.read()).toString('base64'))}));
    return;
  }
  for(const d of result.days)for(const side of ['candidate','reference']){
    assert.equal(d[side].jobs.n,12294);
    assert.equal(d[side].barriers.n,12283);
    assert.equal(d[side].barriers.groups,4);
    assert.equal(d[side].barriers.wait_ns.p99.rank,12161);
    assert.equal(d[side].barriers.wait_ns['p99.9'].reason,'sample');
    assert.equal(d[side].barriers.latency_ns.p99.value,d[side].barriers.wait_ns.p99.value+300);
  }
  assert.deepEqual(result.ranges.candidate.barriers.latency_ns.p99,[400,6570]);
  assert.equal(result.ranges.reference.jobs.latency_ns['p99.99'],null);
  for(const role of ['candidate','reference'])for(const pop of ['jobs','barriers']){
    const picked=await TTTiming.inspect(result,calendar,inputs[2],role,pop,'latency_ns','p99');
    const slot=result.days[0][role][pop].latency_ns.p99;
    assert.equal(picked.event.i,slot.ordinal);
    assert.equal(picked.clock.finish-picked.event.t,slot.value);
    assert.equal(picked.period.ahead.reduce((n,r)=>n+r.remaining,0),slot.value-300);
    assert.equal(picked.detail.placement.key,result[role]);
  }
  await assert.rejects(TTTiming.inspect(result,calendar,inputs[2],'candidate','jobs','latency_ns','p99.9'),/Unqualified/);
  const rows=Array.from({length:10000},(_,i)=>({ordinal:i+1,t:i+1})).reverse();
  const rank=(n,groups=2)=>TTTiming.ranked(rows.slice(-n),'t',groups);
  assert.equal(rank(4).p50.value,2);
  assert.equal(rank(1999).p95.value,null);
  assert.equal(rank(2000).p95.value,1900);
  assert.equal(rank(9999).p99.reason,'sample');
  assert.equal(rank(10000,1).p99.reason,'groups');
  assert.equal(rank(10000).p99.value,9900);
  assert.equal(TTTiming.ranked([],'t',0).p50.reason,'empty');
  assert.equal(TTTiming.ranked([{ordinal:2,t:7},{ordinal:1,t:7}],'t',1).p50.ordinal,1);
  const jobs=[0,1,4].map((t,i)=>({i:i+1,t,loc:1}));
  const data={jobs,versions:[{event:jobs[0],next:jobs[1]},{event:jobs[1],next:jobs[2]},{event:jobs[2]}]};
  const d=TTTiming.measure(data,TT.simulate(data,1,2));
  assert.equal(d.jobs.groups,2); // arrival exactly at preceding finish starts a new period
  assert.equal(d.barriers.groups,1);
  assert.equal(d.barriers.n,2);
  const csv=TTTiming.csv(result),lines=csv.trimEnd().split('\r\n');
  assert.equal(lines.length,181);
  assert.ok(lines.every(line=>line.split(',').length===18));
  assert.ok(lines.some(line=>line.endsWith('p99,12161,6570,3657,')));
  assert.ok(lines.some(line=>line.endsWith(',,,sample')));
  assert.throws(()=>TTTiming.csv({...result,candidate:'=1+1'}),/field/);
  assert.throws(()=>TTTiming.csv({...result,ranges:null}),/Complete/);
  const encoded=Buffer.from(JSON.stringify(result));
  assert.deepEqual(await TTTiming.verify(encoded,calendar,inputs,'cpu','hash'),result);
  await assert.rejects(TTTiming.verify(encoded,calendar,inputs,'peak','hash'),/differs/);
  const tampered=JSON.parse(encoded);
  tampered.days[0].candidate.barriers.wait_ns.p99.ordinal++;
  await assert.rejects(TTTiming.verify(Buffer.from(JSON.stringify(tampered)),calendar,inputs,'cpu','hash'),/differs/);
  await assert.rejects(TTTiming.inspect(tampered,calendar,inputs[2],'candidate','barriers','wait_ns','p99'),/Rank changed/);
  const replaced=i=>inputs.map((v,j)=>i===j?{...v,read:inputs[4].read}:v);
  for(const i of [0,3]){
    const bad=await TTTiming.analyze(calendar,replaced(i),'cpu','hash');
    assert.equal(bad.ranges,null);
    assert.equal(bad.failures.length,i===0?1:0);
    assert.equal(bad.days.filter(d=>d.status==='valid').length,i===0?0:2);
  }
  await assert.rejects(TTTiming.analyze(calendar,inputs.slice(1),'cpu','hash'),/Schedule/);
  const mixed=inputs.slice();mixed[3]=TTCalendar.examples()[3];
  const other=await TTCalendar.evaluate(await TTCalendar.prepare(mixed,2,settings,'generated'),mixed);
  const partial=await TTTiming.analyze(other,mixed,'cpu','hash');
  assert.equal(partial.days[1].candidate.jobs.wait_ns.p99.value,null);
  assert.equal(partial.ranges.candidate.jobs.wait_ns.p99,null);
  assert.ok(partial.ranges.candidate.jobs.wait_ns.p95);
  console.log('Timing ranks, censoring, exact boundaries, suppression, witnesses, changed sources and exported bytes passed.');
}
check().catch(error=>{console.error(error);process.exitCode=1});
