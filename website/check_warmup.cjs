'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
require('./warmup.js');
require('./replay-cost.js');
require('./probes.js');
const {payload,sha256}=JSON.parse(readFileSync(process.argv[2],'utf8'));
assert.equal(require('node:crypto').createHash('sha256').update(payload).digest('hex'),sha256);
const data=JSON.parse(payload);
TTProbes.validate(data);
const lines=TTWarmup.csv(data).trimEnd().split('\n');
assert.equal(lines.length,265);
let i=1;
for(const name of ['aligned','staggered','edge']){
  const g=data.warmup.cases[name];
  for(const trial of g.trials){
    for(const k of [0,1]){
      const fields=lines[i++].split(',');
      assert.equal(fields.length,20);
      assert.equal(fields[1],name);
      assert.equal(fields[12],String(k));
      if(!trial.workers){assert.ok(fields.slice(14).every(v=>v===''));continue}
      const w=trial.workers[k];
      assert.deepEqual(fields.slice(14).map(Number),[w.jobs,w.margin_ns,...w.unfinished,w.unissued]);
    }
  }
}
for(const mutate of [
  r=>r.transfer_qualified=true,r=>r.order='0000011111',r=>delete r.cases.edge,
  r=>r.cases.staggered.epsilon_ns=-1,r=>r.cases.aligned.trials.pop(),
  r=>r.cases.edge.trials[0].modeled_ns[1]++,r=>r.cases.edge.trials[0].workers[0].unfinished[0]=-1,
  r=>r.cases.edge.trials[0].workers[0].unissued=9999,r=>r.cases.aligned.trials[1]=r.cases.aligned.trials[0],
  r=>r.cases.aligned.trials[0].completed--,r=>r.cases.edge.trials[0].status='ring_full',
  r=>r.cases.edge.trials[0].workers[0].margin_ns=Number.MAX_SAFE_INTEGER]){
  const bad=structuredClone(data);
  mutate(bad.warmup);
  assert.throws(()=>TTProbes.validate(bad),/Warm-up check/);
  assert.throws(()=>TTWarmup.csv(bad),/Warm-up check/);
}
const failed=structuredClone(data);
Object.assign(failed.warmup.cases.aligned.trials[0],{status:'ring_full',workers:null,failed_index:2,completed:2,published:2});
assert.equal(TTWarmup.state(failed.warmup.cases.aligned.trials[0]),'Invalid');
assert.ok(TTWarmup.csv(failed).split('\n')[1].split(',').slice(14).every(v=>v===''));
const old=structuredClone(data);
delete old.warmup;
assert.throws(()=>TTProbes.validate(old));
delete old.warmup_receipt_sha256;
TTProbes.validate(old);
console.log('Checked 132 warm-up trials and 264 worker rows, invalid trials, changed clocks and missing pairs.');
