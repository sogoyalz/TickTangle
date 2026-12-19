'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {createHash}=require('node:crypto');
require('./replay-cost.js');
require('./warmup.js');
require('./probes.js');
const {payload,sha256}=JSON.parse(readFileSync(process.argv[2],'utf8'));
assert.equal(createHash('sha256').update(payload).digest('hex'),sha256);
const data=JSON.parse(payload);
TTProbes.validate(data);
const {cost,cost_receipt_sha256:pin}=data;
const lines=TTReplayCost.csv(data).trim().split('\n');
assert.equal(lines.length,73);
const columns=lines[0].split(',');
assert.equal(new Set(columns).size,columns.length);
for(const [i,t] of cost.trials.entries()){
  const row=lines[i+1].split(',');
  assert.equal(row.length,columns.length);
  assert.deepEqual(row.slice(0,2),[pin,cost.programs.current]);
  for(const [j,key] of columns.entries())if(j>=2)assert.equal(row[j],String(t[key]??''));
}
for(const r of cost.medians){
  const trials=cost.trials.filter(t=>t.jobs===r.jobs&&t.stride===r.stride&&t.null===r.null&&t.block>0);
  assert.equal(trials.length,5);
  trials.sort((a,b)=>a.wall_ns-b.wall_ns);
  assert.equal(r.wall_ns,trials[2].wall_ns);
  const expected=r.stride===16?Math.floor((r.jobs+15)/31):r.stride?r.jobs:0;
  assert.equal(r.worker_bytes,16*expected);
}
for(const alter of [
  r=>r.trials.pop(), r=>r.trials[1]=r.trials[0], r=>r.trials[0].block=6,
  r=>r.trials[0].variant='baseline', r=>r.medians[1]=r.medians[0],
  r=>r.medians[0].collect_ns++,r=>r.trials[0].run_and_join_ns=r.trials[0].drain_ns-1,
  r=>r.trials[0].wall_ns=r.trials[0].setup_ns,r=>r.trials[0].lead_ns--,
  r=>r.trials[0].peak_bytes=-1,r=>r.trials[0].probes++,
  r=>r.trials.find(t=>t.stride===16).lookup_bytes++,
  r=>r.trials.find(t=>t.stride===1).worker_bytes=0,
  r=>r.trials[0].drain_ns=true,r=>r.programs.current='',
  r=>r.scope='market',r=>r.transfer_qualified=true
]){
  const bad=structuredClone(data);
  alter(bad.cost);
  assert.throws(()=>TTProbes.validate(bad),/Replay cost/);
  assert.throws(()=>TTReplayCost.csv(bad),/Replay cost/);
}
const missing=structuredClone(data);
delete missing.cost;
assert.throws(()=>TTProbes.validate(missing));
delete missing.cost_receipt_sha256;
TTProbes.validate(missing); // Older gate-only reports remain readable.
const noRSS=structuredClone(data);
for(const r of [...noRSS.cost.trials,...noRSS.cost.medians])r.peak_bytes=null;
TTProbes.validate(noRSS);
const warmup=structuredClone(data);
warmup.cost.trials.find(t=>t.block===0).wall_ns+=1000000000;
TTProbes.validate(warmup);
console.log('Verified 72 exported trials, 12 medians, warmup exclusion, missing RSS and altered profile rejection.');
