'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {createHash}=require('node:crypto');
require('./warmup.js');
require('./boundary.js');
const {payload,sha256}=JSON.parse(readFileSync(process.argv[2],'utf8'));
assert.equal(createHash('sha256').update(payload).digest('hex'),sha256);
const data=JSON.parse(payload);
TTBoundary.validate(data);
let checked=0;
for(const key of Object.keys(data.history)){
  for(const arm of [0,1])for(let pair=0;pair<11;pair++){
    const matched=TTBoundary.matches(data,key,arm,pair);
    assert.equal(matched.length,2*data.runs.length);
    for(const {t,trace,eps} of matched){
      if(!trace){assert.notEqual(t.status,'ok');continue}
      for(const cursor of [-eps,0,eps]){
        const snap=TTBoundary.snapshot(data.history[key],t,trace,cursor);
        assert.equal(snap.all.reduce((a,b)=>a+b),t.prefix_ms*336);
        snap.lanes.forEach((v,i)=>{
          assert.equal(v.slice(0,5).reduce((a,b)=>a+b),t.workers[i].unfinished[cursor===0?1:cursor<0?2:0]);
          if(cursor===0)assert.deepEqual(v,trace.at[i]);
        });
        checked++;
      }
    }
    const lines=TTBoundary.csv(data,key,arm,pair,0).trim().split('\n');
    assert.equal(lines.length,1+matched.reduce((n,item)=>n+(item.trace?.clocks.length||1),0));
    assert.ok(lines.every(l=>l.split(',').length===17));
  }
}
const run=data.runs[0];
function reject(obj,k,replacement){
  const saved=obj[k];obj[k]=replacement;
  try{assert.throws(()=>TTBoundary.validate(data))}finally{obj[k]=saved}
}
reject(data,'transfer_qualified',true);
reject(data.history.edge[1343],2,-250000);
reject(run.streams,'aligned',run.streams.edge);
reject(run.traces.aligned,0,null===run.traces.aligned[0]?{}:null);
const sample=Object.values(run.traces).flat().find(Boolean);
if(sample){
  reject(sample.at[0],1,9999);
  reject(sample.clocks[0],0,sample.clocks[0][1]+1);
  reject(sample.clocks[0],3,Number.MAX_SAFE_INTEGER+1);
  reject(sample,'clocks',sample.clocks.slice(1));
}
reject(data,'runs',[run,run]);
TTBoundary.validate({...data,runs:[run]});
console.log('Verified',checked,'clock positions, trial summaries, pair exports and malformed timeline rejection.');
