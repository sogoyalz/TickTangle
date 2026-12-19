'use strict';
global.window=global;
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {gzipSync}=require('node:zlib');
const {join}=require('node:path');
for(const file of ['samples','engine','analysis','rivals'])require('./'+file+'.js');
const R=TTRivals;
async function check(){
  const expected={Audit:[28,24,[1]],F1:[2,2,[]],F2:[9,2,[1]],F3:[7,2,[1,2]],F4:[9,9,[]],
    F5:[5,1,[1]],F6:[5,5,[]],F7:[7,4,[1]],F8:[7,6,[]],F15:[7,2,[3]]};
  for(const [id,answer] of Object.entries(expected)){
    const input=R.scenario(id),model=R.analyze(input),r=model.report;
    assert.deepEqual([r.full,r.own,r.groups.filter(x=>x.minimal).map(x=>x.mask)],answer);
    const bytes=Buffer.from(await R.record(input,model,0)),copy=await R.verify(bytes);
    assert.deepEqual(copy.model.report,r);
    const bad=JSON.parse(bytes);
    bad.report.full++;
    await assert.rejects(R.verify(Buffer.from(JSON.stringify(bad))),/differs/);
  }
  const f=R.analyze(R.scenario('F3')).report;
  assert.deepEqual(f.contributions.map(c=>[c.forward,c.reverse,c.numerator]),[[2,3,'5'],[3,2,'5']]);
  const test=(jobs,deadline=5)=>R.analyze({unit:'ns',deadline,jobs});
  for(const invalid of [[['B',1,2],['A',0,2]],[['A',0,0]],[['A',5,1]],[['A',-1,2]],
    [['A',0,1.3]],[['<b>',0,1]],[['A',1,Number.MAX_SAFE_INTEGER]],[]])assert.throws(()=>test(invalid));
  const many=Array.from({length:12},(_,i)=>['S'+i,1,2]);
  assert.throws(()=>test(many),/10 rivals/);
  assert.equal(test(many.slice(1)).report.groups.length,1024);
  assert.throws(()=>R.analyze({unit:'ns',deadline:2,jobs:Array(4000).fill(['S1',1,1]).concat(many.slice(1))},true),/million/);
  const big=test([['B',0,Number.MAX_SAFE_INTEGER-2],['C',0,1],['A',1,1]]);
  assert.equal(big.report.full,Number.MAX_SAFE_INTEGER);
  assert.equal(big.report.contributions.reduce((n,c)=>n+BigInt(c.numerator),0n),BigInt(big.report.delay)*2n);
  if(process.argv[2]==='--oracle'){
    const inputs=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
    process.stdout.write(JSON.stringify(inputs.map(i=>R.analyze(i).report)));return;
  }
  let total=0,solos=0,exported=false;
  const build=process.argv[2];
  for(const sample of TICK_SAMPLES){
    const data=TT.decode(Buffer.from(sample.data,'base64'));
    for(const workers of [1,2,4]){
      const run=TT.simulate(data,workers,300);
      const scores=new Map(run.scores.map(q=>[q.event.i,q]));
      const native=execFileSync(join(build,'replay_rows'),['300',String(workers)],{
        input:gzipSync(data.raw),encoding:'ascii',maxBuffer:32*1024*1024});
      const indexed=new Map();
      for(const line of native.split('\n')){
        const [key,...v]=line.split('\t');
        if(key==='busy'){
          const [i,w,begin,arrival,start,finish,own]=v.map(Number),q=scores.get(i);
          const period=TT.busyPeriod(data,run,q);
          const trace=R.fromTrace(data,run,q,period,null),r=trace.model.report;
          assert.deepEqual([q.worker,period.begin,q.event.t,q.start,r.full+begin,r.own+begin],[w,begin,arrival,start,finish,own]);
          indexed.set(i,{r,begin});
          for(const g of r.groups){
            const removed=new Set([...period.rivals].filter(([,s])=>g.mask&(1<<r.rivals.indexOf(s))).map(([k])=>k));
            assert.equal(g.finish+begin,period.remove(removed).finish);
          }
          if(!exported&&r.rivals.length){
            const raw=Buffer.from(await R.record(trace.input,trace.model,1,trace));
            assert.equal((await R.verify(raw,trace)).mask,1);
            await assert.rejects(R.verify(raw),/matching/);
            await assert.rejects(R.verify(raw,{...trace,binding:{...trace.binding,ordinal:0}}),/differs/);
            exported=true;
          }
          total++;
        }else if(key==='remove'){
          const [i,loc,finish,advance,rescued]=v.map(Number);
          const {r,begin}=indexed.get(i);
          const index=r.rivals.indexOf(data.events.find(e=>e.loc===loc&&e.type==='R').symbol);
          assert.ok(index>=0);
          const row=r.groups[1<<index];
          assert.deepEqual([row.finish+begin,row.advance,Number(row.rescued)],[finish,advance,rescued]);
          solos++;
        }
      }
    }
  }
  assert.ok(total&&solos&&exported);
  console.log('Ten fixtures, limits and export checks passed.',total,'native periods and',solos,'single removals matched.');
}
check().catch(e=>{console.error(e);process.exitCode=1});
