// Compare every generated browser setting with the native and Python study.
'use strict';
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {join}=require('node:path');
require('./warsaw-fixture.js');
require('./warsaw.js');
const root=process.argv[2];
const sample=WARSAW_FIXTURE;
const load=(scenario,name)=>JSON.parse(readFileSync(join(root,scenario,name+'.json')));
const study=load('study','evaluation');
const plan=load('study','precommit');
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-9, a+' differs from '+b);
assert.equal(study.input_kind,'synthetic');
assert.deepEqual(sample.costs,plan.costs_ns);
assert.deepEqual(sample.ties,plan.tie_orders);
assert.deepEqual(sample.pairs,plan.pairs);
assert.deepEqual(sample.workers,plan.workers);
assert.deepEqual(TTWarsaw.training,plan.training_dates);
assert.deepEqual(TTWarsaw.dates,plan.calendar.evaluation_dates);
let cells=0;
for(const workers of sample.workers){
  const maps={...load('study','baseline').fits[workers].maps,...load('study','interference').fits[workers].maps};
  assert.deepEqual(sample.maps[workers],maps);
  for(const cost of sample.costs) for(const tie of sample.ties){
    const key=[tie,cost,workers].join('/');
    for(const [a,b] of sample.pairs) {
      const r=TTWarsaw.run({workers,tie,cost,pair:a+'/'+b});
      const method=a+'_vs_'+b;
      const summary=study.effects_per_10000[key][method];
      near(r.summary.equalDay,summary.equal_day);
      near(r.summary.pooled,summary.pooled);
      for(const day of r.days){
        assert.equal(day.status,'valid');
        const actual=study.sessions[day.day].comparisons[key];
        const ids=new Set(day.quotes.map(q=>q.symbol+'/'+q.index));
        assert.equal(ids.size,actual.total.eligible);
        for(const symbol of sample.symbols){
          const expected=actual.symbols[symbol];
          const quotes=day.quotes.filter(q=>q.symbol===symbol);
          const c=TTWarsaw.paired(quotes,a,b);
          for(const field of ['eligible','intrinsic']) assert.equal(c[field],expected[field]);
          for(const field of ['rescues','harms']) assert.equal(c[field],expected[method+'_'+field]);
          assert.equal(c.candidate,expected[a+'_recoverable']);
          assert.equal(c.reference,expected[b+'_recoverable']);
          for(const m of [a,b]){
            const total=fn=>quotes.reduce((n,q)=>n+fn(q),0);
            assert.equal(total(q=>q.finishes[m]-q.own),expected[m+'_added_delay_ns']);
            assert.equal(total(q=>q.finishes[m]-q.t),expected[m+'_latency_ns']);
            assert.equal(total(q=>Math.max(0,q.due-q.finishes[m])),expected[m+'_useful_ns']);
          }
          if(workers===1) assert.ok(quotes.every(q=>q.finishes[a]===q.finishes[b]));
          cells++;
        }
      }
    }
  }
}
assert.equal(cells,5400);
for(const scenario of ['training-copy','evaluation-copy','zero-exposure']){
  const expected=load(scenario,'evaluation');
  const r=TTWarsaw.run({scenario});
  assert.equal(r.summary,null);
  assert.deepEqual(r.days.map(d=>d.status),Object.values(expected.sessions).map(s=>s.status));
  assert.ok(r.days.every(d=>!('quotes' in d)&&!('rate' in d)));
}
for(const invalid of [{workers:3},{cost:0},{pair:'hash/hash'},{tie:'random'},{scenario:'other'}])
  assert.throws(()=>TTWarsaw.run(invalid),/Unsupported/);
console.log('72 settings × 5 dates × 5 instruments × 3 pairs matched. All three invalid calendars withheld.');
