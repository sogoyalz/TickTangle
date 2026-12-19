/* Fixed-width development diagnostic. No replay result reaches the fitter. */
'use strict';
globalThis.TTShifts=(()=>{
  const check=(ok,why)=>{if(!ok)throw Error(why)};
  const bytes=x=>new TextEncoder().encode(JSON.stringify(x));
  const digest=x=>TTLab.digest(bytes(x));
  const same=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  const trials=99,width=100000;
  const fail=(date,e)=>({date,status:'invalid',reason:e.message||'Unable to read source.'});

  // Track alignment independently of the overload objective. Count a bucket
  // once even when more than two symbols have jobs in it.
  function overlaps(features){
    const seen=new Set(),shared=new Set();
    for(const feature of features){
      let total=0,peak=0;
      for(const [bin,work] of feature.bins){
        if(seen.has(bin))shared.add(bin);
        seen.add(bin);total+=work;peak=Math.max(peak,work);
      }
      check(total===feature.work&&peak===feature.peak,'Rotation changed work or peak demand.');
    }
    return shared.size;
  }

  async function fit(training,lock,pause){
    const c=lock.config;
    const rebuilt=await TTLab.fit(training,c.workers,c.cost,width,0);
    check(rebuilt.pin===lock.pin&&same(c,rebuilt.config),'Training lock differs from the scheduled inputs.');
    const original=TTLab.featuresFor(training,c.cost,width,0);
    const draw=TTLab.generator(),maps=[],rows=[],unique=new Map();
    for(let trial=0;trial<=trials;trial++){
      const demand=trial?TTLab.shifted(original,width,draw):original;
      const {owners,objective,discriminated}=TTLab.greedy(demand,c.workers,width);
      const assignment=demand.map(f=>[f.symbol,owners.get(f.symbol)]);
      if(trial===0)check(same(assignment,c.maps.co_burst),'Aligned map differs.');
      if(trial===1)check(same(assignment,c.controls.at(-1).owners),'First rotation differs.');
      const key=JSON.stringify(assignment);
      if(!unique.has(key)){unique.set(key,maps.length);maps.push(assignment)}
      rows.push({trial,map:unique.get(key),sharedBuckets:overlaps(demand),objective,discriminated});
      if(trial%5===4)await pause('Fitting training shifts · '+trial+' / '+trials);
    }
    const config={training:lock.pin,seed:c.seed,rng:'PCG64-continuous',blockNs:300e9,width,offset:0,
      workers:c.workers,cost:c.cost,reference:'cpu',cpu:c.maps.cpu,maps,rows};
    return {config,pin:await digest(config)};
  }

  // Each trial has exactly the same per-date denominators. A common integer
  // scale keeps ties exact even when daily gains cancel across dates.
  function measure(days,rows){
    check(days.length&&days.every(d=>d.status==='valid'&&Number.isSafeInteger(d.eligible)&&d.eligible>0),
      'Incomplete exposure.');
    check(rows.length===trials+1&&rows.every((r,i)=>r.trial===i),'Incomplete shifts.');
    const scale=days.reduce((s,d)=>s*BigInt(d.eligible),1n);
    const weights=days.map(d=>scale/BigInt(d.eligible));
    const scores=rows.map(({map})=>days.reduce((s,d,i)=>s+BigInt(d.results[map].net)*weights[i],0n));
    const sorted=scores.slice(1).sort((a,b)=>a<b?-1:a>b?1:0);
    const rank=Math.ceil(trials*95/100),cut=sorted[rank-1];
    const per10k=x=>Number(10000n*x)/Number(scale*BigInt(days.length));
    const groups=new Map();
    for(const score of sorted)groups.set(score,(groups.get(score)||0)+1);
    return {aligned:per10k(scores[0]),p95:per10k(cut),rank,above:scores[0]>cut,
      ties:groups.get(scores[0])||0,below:sorted.filter(v=>v<scores[0]).length,
      distinct:new Set(rows.slice(1).map(r=>r.map)).size,
      sameMap:rows.slice(1).filter(r=>r.map===rows[0].map).length,
      distribution:[...groups].map(([value,count])=>({gain:per10k(value),count})),gains:scores.map(per10k)};
  }

  function summarize(days,rows){
    const full=measure(days,rows);
    // Omit a whole replay date from all arms together. Never refit or
    // promote an omission to the primary comparison.
    const omissions=days.length===1?[]:days.map((day,i)=>{
      const {aligned,p95,above}=measure(days.filter((_,j)=>i!==j),rows);
      return {date:day.date,aligned,p95,above};
    });
    return {...full,omissions};
  }

  async function read(input,entry){
    const raw=await input.read();
    check(await TTLab.digest(raw)===entry.stream,'Session changed after freeze.');
    const data=TT.decode(raw);
    check((await TTLab.identity(data)).workload===entry.workload,'Workload differs.');
    return data;
  }
  function resolve(assignment,fallback){
    const owners=new Map(assignment);
    return new Map([...fallback].map(([s,w])=>[s,owners.get(s)??w]));
  }
  function counts(pair){
    const {recoverable,rescues,harms,net}=pair;
    return {recoverable,rescues,harms,net};
  }
  async function evaluate(data,config,day,pause){
    const {workers,cost,maps,cpu}=config;
    const fallback=await TTLab.hashOwners([...data.symbols].sort(),workers);
    const replay=owners=>TT.simulate(data,workers,cost,resolve(owners,fallback));
    const base=replay(cpu),ref=TTLab.paired(base,base);
    const {eligible,intrinsic,censored,recoverable}=ref;
    const previous=day.cpu.cpu;
    check(eligible>0&&eligible===previous.eligible&&intrinsic===previous.intrinsic&&
      censored===previous.censored&&recoverable===previous.recoverable,'CPU population differs.');
    const results=[];
    for(const [i,owners] of maps.entries()){
      const p=TTLab.paired(base,replay(owners));
      check(p.eligible===eligible&&p.intrinsic===intrinsic&&p.censored===censored&&
        p.net===recoverable-p.recoverable,'Unmatched paired outcomes.');
      results.push(counts(p));
      if(i%5===4)await pause('Replaying '+day.date+' · '+(i+1)+' / '+maps.length+' assignments');
    }
    check(same(results[0],counts(day.cpu.co_burst))&&
      results[config.rows[1].map].recoverable===day.controls.at(-1),'Calendar control differs.');
    return {date:day.date,status:'valid',eligible,intrinsic,censored,cpu:recoverable,results};
  }
  async function run(report,inputs,pause=()=>{}){
    check(report?.summary,'Complete the calendar first.');
    const {plan,pin}=report.prepared,{calendar,settings}=plan;
    check(await digest(plan)===pin&&settings.h===width&&settings.offset===0&&
      settings.workers===plan.lock.config.workers&&settings.cost===plan.lock.config.cost,'Expected the fixed 100 µs calendar.');
    check(inputs.length===calendar.length&&inputs.every((x,i)=>x.date===calendar[i].date),'Scheduled dates changed.');
    const scheduled=calendar.filter(d=>d.role==='evaluation');
    check(scheduled.length===report.days.length&&scheduled.every((d,i)=>d.date===report.days[i].date),
      'Evaluation dates changed.');
    const training=[],failures=[],days=[];
    const out={schema:'viewer-shifts-v1',scope:plan.scope,calendar:pin,
      sources:calendar.map(({date,role,stream,workload})=>({date,role,stream,workload})),
      lock:null,failures,days,summary:null};
    for(const [i,entry] of calendar.entries()){
      if(entry.role!=='training')continue;
      try{training.push({date:entry.date,data:await read(inputs[i],entry)})}
      catch(e){failures.push(fail(entry.date,e))}
    }
    if(!failures.length){
      try{out.lock=await fit(training,plan.lock,pause)}
      catch(e){failures.push(fail('Training',e))}
    }
    for(const [i,entry] of scheduled.entries()){
      if(!out.lock){days.push({date:entry.date,status:'blocked',reason:'Training failed.'});continue}
      try{
        await pause('Checking '+entry.date+' against CPU…');
        const data=await read(inputs[calendar.indexOf(entry)],entry);
        days.push(await evaluate(data,out.lock.config,report.days[i],pause));
      }catch(e){days.push(fail(entry.date,e))}
    }
    if(days.every(d=>d.status==='valid'))out.summary=summarize(days,out.lock.config.rows);
    return out;
  }
  async function verify(raw,...args){
    const result=await run(...args),expected=bytes(result);
    check(raw.length===expected.length&&raw.every((x,i)=>x===expected[i]),'Shift export differs from fresh replay.');
    return result;
  }
  async function details(result,report,input,trial){
    check(result.summary&&Number.isInteger(trial)&&trial>=0&&trial<=trials,'Unknown shift.');
    const {plan,pin}=report.prepared,{config}=result.lock;
    check(result.calendar===pin&&pin===await digest(plan)&&config.training===plan.lock.pin&&
      result.lock.pin===await digest(config),'Shift lock changed.');
    const entry=plan.calendar.find(d=>d.date===input.date&&d.role==='evaluation');
    const day=result.days.find(d=>d.date===input.date);
    check(entry&&day?.status==='valid','Unknown replay date.');
    const data=await read(input,entry);
    const {workers,cost}=config;
    const hash=await TTLab.hashOwners([...data.symbols].sort(),workers);
    const index=config.rows[trial].map,owners=resolve(config.maps[index],hash);
    const base=TT.simulate(data,workers,cost,resolve(config.cpu,hash));
    const run=TT.simulate(data,workers,cost,owners),pair=TTLab.paired(base,run);
    check(pair.eligible===day.eligible&&same(counts(pair),day.results[index]),'Shift outcome changed.');
    const placement={date:input.date,key:'co_burst',reference:'cpu',trial,owners:[...owners],
      pin:config.training,calendarPin:pin,shiftPin:result.lock.pin};
    return {data,rows:TTCalendar.quoteRows(run,base),run,placement,changes:pair.changed};
  }
  return {run,verify,summarize,details};
})();
