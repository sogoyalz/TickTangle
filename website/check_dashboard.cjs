'use strict';
const assert=require('node:assert/strict');
global.window=global;
require('./samples.js');
require('./engine.js');
require('./dashboard.js');
const sessions=TICK_SAMPLES.map(s=>TT.decode(Buffer.from(s.data,'base64')));
sessions.push(TT.decode(require('./limit_fixture.cjs')()));
for(const data of sessions){
  for(const workers of [1,2,4,8]){
    const sim=TT.simulate(data,workers,300);
    const r=TTDashboard.summarize(data,sim);
    const sum=(rows,key)=>rows.reduce((n,x)=>n+x[key],0);
    assert.equal(r.workers.reduce((a,b)=>a+b,0),data.jobs.length);
    assert.equal(sum(r.instruments,'jobs'),data.jobs.length);
    assert.equal(sum(r.instruments,'eligible'),r.eligible);
    assert.equal(sum(r.instruments,'censored')+r.eligible,data.versions.length);
    assert.equal(sum(r.bins,'jobs'),data.jobs.length);
    assert.equal(r.eligible,r.counts.on_time+r.counts.intrinsic+r.counts.isolation_recoverable);
    for(const key of ['recoverable','intrinsic']){
      const scores=sim.scores.filter(s=>s.outcome===(key==='recoverable'?'isolation_recoverable':key));
      assert.equal(sum(r.instruments,key),scores.length);
      for(const b of r.bins){
        const selected=scores.filter(s=>s.event.t>=b.start&&s.event.t<=b.end);
        assert.equal(b[key],selected.length);
        assert.equal(b.first[key],selected[0]?.event.i);
      }
    }
    for(const row of r.instruments){
      if(row.first)assert.equal(data.events[row.first-1].symbol,row.symbol);
      if(row.miss)assert.equal(data.events[row.miss-1].symbol,row.symbol);
    }
  }
}
const empty=TTDashboard.summarize({symbols:['X'],events:[{t:1}],jobs:[]},
  {cost:300,workers:1,timing:new Map(),scores:[]});
assert.equal(empty.eligible,0);
assert.equal(empty.bins.length,1);
assert.equal(empty.instruments[0].first,null);
console.log(sessions.length,'sessions at 4 worker settings, maximum-size import and empty exposure passed');
