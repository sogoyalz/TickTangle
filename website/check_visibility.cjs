'use strict';
global.window=global;
const assert=require('node:assert/strict');
const fs=require('node:fs');
for(const key of ['samples','engine','analysis','calendar','visibility'])require('./'+key+'.js');
const V=TTVisibility;
async function check(){
  if(process.argv[2]==='--oracle'){
    const cases=JSON.parse(fs.readFileSync(0,'utf8'));
    for(const {id,wire,workers,cost} of cases){
      const raw=id?V.fixture(id):Buffer.from(wire,'base64');
      const {groups}=V.analyze(raw,workers,cost);
      console.log(JSON.stringify({groups,wire:id?Buffer.from(raw).toString('base64'):undefined}));
    }
    return;
  }
  const primary=await V.example('ties',2,1000);
  const {groups,counts,totals}=primary;
  const byId=i=>groups.find(g=>g.last===i);
  assert.deepEqual(counts,{rawPrice:10,rawSize:11,discarded:1,returns:1,sizeOnly:1,earlier:2,changed:2,shortened:1});
  assert.deepEqual(totals.price,{eligible:3,on_time:1,censored:2,intrinsic:1,isolation_recoverable:1,per10k:10000/3});
  assert.equal(totals.stable.on_time,3);
  const a=byId(17);
  assert.deepEqual([a.price.shared,a.price.isolated,a.price.lifetime,a.price.outcome],[6000,2000,4000,'isolation_recoverable']);
  assert.deepEqual([a.stable.barrier,a.stable.shared,a.stable.outcome],[12,1000,'on_time']);
  assert.deepEqual([byId(18).price.lifetime,byId(18).size.lifetime],[26000,6000]);
  assert.equal(byId(19).size.next,25);
  assert.equal(byId(21).kind,'return');
  assert.equal(byId(21).size,undefined);
  assert.equal(byId(25).stable.barrier,24); // Earlier job 22 attained it only briefly.
  assert.equal(byId(25).price.shared,byId(25).price.lifetime);
  assert.equal(byId(25).price.outcome,'intrinsic');
  assert.equal(byId(26).price.reason,'nontrading');
  assert.equal(byId(27).kind,'discarded');
  assert.equal(byId(30).kind,'baseline');
  assert.equal(byId(31).stable.reason,'nontrading');
  const burst=await V.example('burst',2,300);
  const toRecoverable=burst.changes.filter(x=>x.rule==='size'&&x.to==='isolation_recoverable');
  assert.deepEqual(Object.fromEntries(toRecoverable.map(x=>[x.from,x.count])),
    {on_time:252,absent:50,censored:1,isolation_recoverable:581});
  assert.equal(burst.totals.size.isolation_recoverable,884);
  const f16=await V.example('f16',2,1000);
  assert.equal(f16.totals.price.per10k,null);
  assert.deepEqual(f16.groups.map(g=>[g.bidQty,g.askQty]),[[10,10],[7,10],[7,20]]);
  assert.equal(f16.totals.size.eligible,1);
  assert.equal(f16.totals.size.censored,1);
  assert.equal(f16.totals.size.per10k,0);
  for(const id of Object.keys(V.scenarios)){
    const raw=V.fixture(id);
    const plain=TT.decode(raw);
    const base=V.analyze(raw,2,300);
    assert.deepEqual(base.data,plain);
    assert.deepEqual(base.run,TT.simulate(plain,2,300));
    const jobs=base.groups.map(g=>[g.last,g.kind,...V.keys.map(k=>g[k]?.next)]);
    for(const [w,cost] of [[1,50],[2,500],[4,1000],[8,2000]]){
      const next=V.analyze(raw,w,cost);
      assert.deepEqual(next.groups.map(g=>[g.last,g.kind,...V.keys.map(k=>g[k]?.next)]),jobs);
      if(w>=4)for(const k of V.keys)assert.equal(next.totals[k].isolation_recoverable,0);
    }
    assert.throws(()=>V.analyze(raw.slice(0,-1),2,300),/Incomplete/);
  }
  const serialized=Buffer.from(JSON.stringify(primary.report));
  assert.deepEqual((await V.verify(serialized,'ties',2,1000)).report,primary.report);
  await assert.rejects(V.verify(serialized,'ties',4,1000),/differs/);
  await assert.rejects(V.verify(serialized,'f16',2,1000),/differs/);
  for(const mutate of [x=>x.groups[1].stable.barrier++,x=>x.groups[2].size.lifetime++,x=>x.counts.changed++,x=>x.groups.pop(),x=>x.changes[0].count++]){
    const bad=JSON.parse(serialized);mutate(bad);
    await assert.rejects(V.verify(Buffer.from(JSON.stringify(bad)),'ties',2,1000),/differs/);
  }
  assert.throws(()=>V.fixture('local'),/Unknown/);
  assert.throws(()=>V.analyze(primary.data.raw,2,0),/Invalid simulation/);
  if(process.argv[2]==='--json')process.stdout.write(serialized);
  else console.log('Seven generated sessions at five settings, same FIFO, ties, returns, halt, F16, malformed inputs and export checks passed.');
}
check().catch(e=>{console.error(e);process.exitCode=1});
