/* Single-worker FIFO interventions. Times are integer ticks in the stated unit. */
'use strict';
globalThis.TTRivals=(()=>{
  const fixtures = {
    Audit:{title:'4 ns of cross-symbol delay',unit:'ns',deadline:26,jobs:[['A',4,4],['A',10,4],['B',20,4],['A',20,4]]},
    F1:{title:'A worker starts idle',unit:'µs',deadline:6,jobs:[['A',1,1]]},
    F2:{title:'A rival occupies the worker',unit:'µs',deadline:6,jobs:[['B',0,8],['A',1,1]]},
    F3:{title:'Either removal rescues the same quote',unit:'µs',deadline:5,jobs:[['B',0,3],['C',0,3],['A',1,1]]},
    F4:{title:'Own-symbol work causes expiration',unit:'µs',deadline:6,jobs:[['A',0,8],['A',1,1]]},
    F5:{title:'Wire order and deadline equality',unit:'µs',deadline:5,jobs:[['B',0,4],['A',0,1]]},
    F6:{title:'The rival finishes before arrival',unit:'µs',deadline:6,jobs:[['B',0,3],['A',4,1]]},
    F7:{title:'Delay carries through earlier work',unit:'µs',deadline:6,jobs:[['B',0,4],['A',1,2],['A',3,1]]},
    F8:{title:'Isolation finishes exactly at expiry',unit:'µs',deadline:6,jobs:[['B',0,2],['A',1,5]]},
    F15:{title:'Both removals are needed',unit:'µs',deadline:4,jobs:[['B',0,3],['C',0,3],['A',1,1]]}
  };
  const check=(ok,message)=>{if(!ok)throw Error(message)};
  const bounded=n=>Number.isSafeInteger(n)&&n>=0;
  const limit=10;
  function scenario(id){
    check(Object.hasOwn(fixtures,id),'Unknown example.');
    const {unit,deadline,jobs}=fixtures[id];
    return {unit,deadline,jobs:jobs.map(row=>[...row])};
  }
  function validate(input,trace){
    const {unit,jobs,deadline}=input;
    check(unit==='ns'||(!trace&&unit==='µs'),'Choose ns or µs.');
    check(Array.isArray(jobs)&&jobs.length&&jobs.length<=(trace?50000:24),'Use 1–24 jobs in the editor.');
    let previous=0;
    for(const [i,row] of jobs.entries()){
      check(Array.isArray(row)&&row.length===3,'Invalid job row.');
      const [symbol,t,cost]=row;
      check(typeof symbol==='string'&&(trace?/^[ -~]{1,8}$/:/^[A-Z][A-Z0-9.]{0,7}$/).test(symbol),'Job '+(i+1)+' needs a symbol of 1–8 characters.');
      check(bounded(t)&&t>=previous,'Job '+(i+1)+' needs a nonnegative integer arrival in feed order.');
      check(bounded(cost)&&cost>0,'Job '+(i+1)+' needs a positive integer service time.');
      previous=t;
    }
    check(bounded(deadline)&&deadline>previous,'The deadline must be an integer after the target arrival.');
  }
  // Masks identify removed rivals. Keep all target-symbol jobs in every replay.
  function analyze(input,trace=false){
    validate(input,trace);
    const {jobs,deadline}=input,target=jobs.at(-1)[0];
    const rivals=[...new Set(jobs.map(j=>j[0]).filter(s=>s!==target))].sort();
    const n=rivals.length;
    check(n<=limit,'Exact comparison allows up to 10 rivals. No jobs were dropped.');
    const count=2**n,all=count-1;
    check(jobs.length*count<=4000000,'Exact comparison exceeds four million job visits. No jobs were dropped.');
    const bit=new Map(rivals.map((s,i)=>[s,1<<i]));
    const flags=jobs.map(([s])=>bit.get(s)||0);
    function replay(mask,rows){
      let finish=0;
      for(let i=0;i<jobs.length;i++){
        if(mask&flags[i])continue;
        const [symbol,t,cost]=jobs[i],start=Math.max(t,finish);
        finish=start+cost;
        if(rows)rows.push({i,symbol,t,cost,start,finish});
      }
      check(bounded(finish),'The FIFO clock exceeds the exact integer range.');
      return finish;
    }
    const full=replay(0),own=replay(all),delay=full-own;
    const groups=[],sizes=[0];
    for(let mask=0;mask<count;mask++){
      const finish=replay(mask);
      if(mask)sizes[mask]=sizes[mask>>1]+(mask&1);
      const rescued=full>=deadline&&finish<deadline;
      let minimal=rescued;
      for(let b=1;b<count;b*=2)if(mask&b){
        const parent=groups[mask^b];
        check(parent.finish>=finish,'Removing work delayed the target.');
        if(parent.rescued)minimal=false;
      }
      groups.push({mask,finish,advance:full-finish,rescued,minimal});
    }
    // Average the marginal increase in finish over all rival add-back orders.
    // A predecessor set of size j occurs in j! * (n-j-1)! permutations.
    const factorial=[1n];
    for(let i=1;i<=n;i++)factorial.push(factorial[i-1]*BigInt(i));
    function order(indices){
      let mask=all;
      const increments=[];
      for(const i of indices){
        const next=mask^(1<<i);
        increments[i]=groups[next].finish-groups[mask].finish;
        mask=next;
      }
      check(increments.reduce((a,b)=>a+b,0)===delay,'Ordered increments do not reconcile.');
      return increments;
    }
    const indices=rivals.map((_,i)=>i),forward=order(indices),reverse=order([...indices].reverse());
    let total=0n;
    const contributions=rivals.map((symbol,i)=>{
      const b=1<<i;
      let numerator=0n;
      for(let mask=0;mask<count;mask++)if(mask&b){
        const j=n-sizes[mask];
        numerator+=BigInt(groups[mask^b].finish-groups[mask].finish)*factorial[j]*factorial[n-1-j];
      }
      total+=numerator;
      return {symbol,forward:forward[i],reverse:reverse[i],numerator:String(numerator)};
    });
    check(total===BigInt(delay)*factorial[n],'Average increments do not reconcile.');
    const report={target,rivals,full,own,delay,classification:full<deadline?'On time':own>=deadline?'Intrinsic':'Recoverable',
      permutations:String(factorial[n]),contributions,groups};
    function rows(mask){
      check(bounded(mask)&&mask<count,'Unknown removal set.');
      const result=[];replay(mask,result);return result;
    }
    return {report,rows};
  }
  function fromTrace(data,run,score,period,placement){
    check(score?.next&&score.finish>=score.own,'An eligible quote is required.');
    const start=period.begin;
    const jobs=period.ahead.map(({e,job})=>[e.symbol,e.t-start,job.finish-job.start]);
    jobs.push([score.event.symbol,score.event.t-start,score.finish-score.start]);
    const input={unit:'ns',deadline:score.next.t-start,jobs};
    const model=analyze(input,true),r=model.report;
    check(r.full+start===score.finish&&r.own+start===score.own,'Busy period disagrees with replay.');
    const locs=new Map([...period.rivals].map(([loc,symbol])=>[symbol,loc]));
    for(const [i,symbol] of r.rivals.entries()){
      const solo=period.without(locs.get(symbol)),row=r.groups[1<<i];
      check(solo.finish===row.finish+start&&solo.rescued===row.rescued,'Single removal differs from replay.');
    }
    const binding={ordinal:score.event.i,successor:score.next.i,worker:score.worker,workers:run.workers,cost:run.cost,
      begin:start,method:placement?.key??'locate_modulo',training:placement?.pin??null,
      calendar:placement?.calendarPin??null,sensitivity:placement?.sensitivityPin??null,
      ...(placement?.shiftPin?{shift:placement.shiftPin,trial:placement.trial}:{}),
      owners:placement?.owners??null};
    return {input,model,binding,raw:data.raw};
  }
  function snapshot(input,model,mask,binding=null){
    check(bounded(mask)&&mask<model.report.groups.length,'Unknown removal set.');
    return {schema:'viewer-rivals-v1',scope:binding?'replay':'exercise',binding,
      input:{unit:input.unit,deadline:input.deadline,jobs:input.jobs},mask,report:model.report};
  }
  async function record(input,model,mask,trace){
    const binding=trace?{...trace.binding,stream:await TTLab.digest(trace.raw)}:null;
    return JSON.stringify(snapshot(input,model,mask,binding));
  }
  async function verify(bytes,trace){
    check(bytes.length<=8*1024*1024,'File exceeds 8 MiB.');
    const parsed=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
    check(parsed?.schema==='viewer-rivals-v1','Unknown comparison format.');
    check(parsed.scope===(trace?'replay':'exercise'),'Open the matching replay quote or exercise first.');
    const input=trace?.input??parsed.input,model=analyze(input,!!trace);
    const canonical=new TextEncoder().encode(await record(input,model,parsed.mask,trace));
    check(bytes.length===canonical.length&&bytes.every((v,i)=>v===canonical[i]),'Comparison differs from a fresh replay.');
    return {input,model,mask:parsed.mask};
  }
  return {fixtures,scenario,analyze,fromTrace,record,verify};
})();
