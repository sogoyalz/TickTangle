// Exercise actual local capacity rows, then challenge the reader with contradictory exports.
'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {createHash}=require('node:crypto');
require('./replay-cost.js');
require('./warmup.js');
require('./probes.js');
const {validate,csv,assess}=TTProbes;
const {payload,sha256}=JSON.parse(readFileSync(process.argv[2],'utf8'));
assert.equal(createHash('sha256').update(payload).digest('hex'),sha256);
const data=JSON.parse(payload);
validate(data);
const lines=csv(data,sha256).trim().split('\n');
assert.equal(lines.length,17);
for(const [index,c] of data.gates.entries()){
  const row=lines[index+1].split(',');
  assert.equal(row.length,16);
  assert.deepEqual(row.slice(0,7),[sha256,c.schedule,c.launch,c.arm?'B':'A',c.null?'null':'book','66',String(c.failed_trials.length)]);
  assert.equal(row[15],'false');
  if(!c.failed_trials.length){
    for(const [n,k] of [0,16,1].entries())assert.equal(Number(row[7+n]),c.gate.median_capacity[k]);
  }
}
const fresh=()=>JSON.parse(payload);
for(const mutate of [
  d=>d.gates.pop(),d=>d.gates[1]=d.gates[0],d=>d.host.controlled=true,d=>d.elapsed_ns=60e9-1,
  d=>d.gates[0].trials=65,d=>d.gates[0].arm=false,d=>d.gates[0].reasons.push('extra'),
  d=>d.gates[0].gate.qualified=!d.gates[0].gate.qualified,d=>d.diagnostics.repeat[0].pairs.pop(),
  d=>d.gates[0].failed_trials.push({pair:0,paced:1,stride:1,status:'ok'})
]){
  const bad=fresh();mutate(bad);
  assert.throws(()=>validate(bad));assert.throws(()=>csv(bad,sha256));
}
// A missing result suppresses every estimate in that cell while retaining its failure.
const missing=fresh(), c=missing.gates[0];
c.failed_trials=[{pair:1,paced:0,stride:16,status:'ring_full'}];
c.gate={qualified:false,reason:'incomplete trial'};
c.reasons=['incomplete trial'];
validate(missing);
assert.equal(assess(c),null);
assert.deepEqual(csv(missing,sha256).split('\n')[1].split(',').slice(7,13),Array(6).fill(''));
c.failed_trials.push(c.failed_trials[0]);
assert.throws(()=>validate(missing));
// Boundary checks use exact capacity ratios and unrounded nanoseconds.
const probe={trials:66,failed_trials:[],epsilon_ns:1,reasons:[],
  gate:{qualified:true,lag_budget_ns:25000,worst_lag_ns:24999,
    median_capacity:{0:100,16:96,1:104},change_vs_off:{16:96/100-1,1:104/100-1}}};
assess(probe);
for(const mutate of [
  g=>g.median_capacity[0]=0,g=>g.median_capacity[1]=NaN,g=>g.median_capacity[16]=Infinity,
  g=>g.change_vs_off[1]=0,g=>g.worst_lag_ns=25000,g=>g.lag_budget_ns++,
  g=>{g.median_capacity[16]=94;g.change_vs_off[16]=94/100-1}
]){
  const bad=structuredClone(probe);mutate(bad.gate);assert.throws(()=>assess(bad));
}
console.log('All 16 cells and CSV rows matched. Contradictions, missing estimates and gate boundaries checked.');
