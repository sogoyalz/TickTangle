'use strict';
const assert=require('node:assert/strict');
global.window=global;
for(const file of ['samples','engine','analysis','calendar'])require('./'+file+'.js');
const model=TTCalendar;
const inputs=model.examples();
const config={workers:2,cost:300,h:100000,offset:0};
const freeze=(rows=inputs,n=2,opts=config)=>model.prepare(rows,n,opts,'generated');
async function check(){
  const all=[];
  for(const [split,workers,cost] of [[1,1,300],[2,2,300],[3,4,1000],[4,8,50]]){
    const plan=await freeze(inputs,split,{...config,workers,cost});
    assert.ok(Object.isFrozen(plan.plan.lock.config.source));
    const report=await model.evaluate(plan,inputs);
    assert.ok(report.summary);
    assert.equal(report.days.length,5-split);
    assert.deepEqual(report,await model.verify(Buffer.from(JSON.stringify(report)),inputs,split,plan.plan.settings,'generated'));
    all.push(report);
  }
  const changed=JSON.parse(JSON.stringify(all[1]));
  changed.days[0].hash.cpu.rescues++;
  await assert.rejects(model.verify(Buffer.from(JSON.stringify(changed)),inputs,2,config,'generated'),/differs/);
  const alternate=inputs.map(i=>({...i}));
  [alternate[3].read,alternate[4].read]=[inputs[4].read,inputs[3].read];
  const plan=all[1].prepared;
  const different=await freeze(alternate);
  assert.deepEqual(different.plan.lock,plan.plan.lock);
  assert.notEqual(different.pin,plan.pin);
  const attempt=await model.evaluate(plan,alternate);
  assert.equal(attempt.summary,null);
  assert.deepEqual(attempt.days.map(d=>d.status),['valid','invalid','invalid']);
  const mutate=(i,field)=>inputs.map((item,index)=>i===index?{...item,...field}:item);
  for(const [index,field] of [[0,{date:'2000-02-30'}],[1,{date:inputs[0].date}],[2,{date:'1999-12-31'}],
      [1,{read:inputs[0].read}],[2,{read:inputs[1].read}],[4,{read:inputs[3].read}],[2,{read:()=>new Uint8Array(1)}]]){
    const rejected=await freeze(mutate(index,field));
    assert.equal(rejected.plan.lock,null);
    assert.equal(rejected.plan.calendar.length,5);
    assert.equal(rejected.plan.calendar[index].status,'invalid');
  }
  const translated=inputs[0].read();
  for(const e of TT.decode(translated).events){
    const view=new DataView(translated.buffer),t=e.t+1000;
    view.setUint16(e.offset+7,Math.floor(t/2**32));
    view.setUint32(e.offset+9,t%2**32);
  }
  const relabel=await freeze(mutate(3,{read:()=>translated}));
  assert.match(relabel.plan.calendar[3].reason,/workload/);
  const base=inputs[0].read(),d=TT.decode(base);
  const head=base.slice(0,d.jobs[0].offset+d.jobs[0].length+2);
  const close=base.slice(d.events.find(e=>e.detail==='Market close').offset);
  const empty=mutate(2,{read:()=>new Uint8Array([...head,...close])});
  const noExposure=await model.evaluate(await freeze(empty),empty);
  assert.equal(noExposure.summary,null);
  assert.deepEqual(noExposure.days.map(d=>d.status),['zero_exposure','valid','valid']);
  await assert.rejects(model.evaluate(plan,inputs.slice(0,4)),/Scheduled/);
  await assert.rejects(model.evaluate({...plan,pin:'0'.repeat(64)},inputs),/changed/);
  await assert.rejects(freeze(inputs,5),/training/);
  const stats=model.summarize([{eligible:10,net:1,rescues:1,harms:0,intrinsic:0,censored:0,recoverable:0},
    {eligible:1000,net:-2,rescues:0,harms:2,intrinsic:0,censored:0,recoverable:2}]);
  assert.equal(stats.equalDay,490);
  assert.equal(stats.pooled,-10000/1010);
  if(process.argv.includes('--json'))process.stdout.write(JSON.stringify(all));
  else console.log('Calendar freeze, no evaluation leakage, exposure weighting, verification and rejection tests passed');
}
check().catch(e=>{console.error(e);process.exitCode=1});
