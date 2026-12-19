/* Small, offline development calendars. Only the training prefix reaches fit(). */
'use strict';
globalThis.TTCalendar=(()=>{
  const methods=Object.keys(TTLab.methods);
  const references=['hash','cpu'];
  const pin=value=>TTLab.digest(new TextEncoder().encode(JSON.stringify(value)));
  const require=(test,message)=>{if(!test) throw Error(message)};
  const sum=(items,key)=>items.reduce((value,row)=>value+row[key],0);
  const failure=error=>error instanceof Error?error.message:'Unable to read session.';
  const refuse=(row,reason)=>{row.status='invalid';row.reason=reason};
  const choices=['pair_train','calm','open','burst','pair_test'];
  function examples(){
    return choices.map((id,i)=>{
      const sample=TICK_SAMPLES.find(s=>s.id===id);
      return {id,name:sample.name,date:'2000-01-0'+(i+1),read:()=>Uint8Array.from(atob(sample.data),c=>c.charCodeAt(0))};
    });
  }
  function seal(value){
    if(value&&typeof value==='object'&&!Object.isFrozen(value)){
      Object.values(value).forEach(seal);
      Object.freeze(value);
    }
    return value;
  }
  async function prepare(inputs,split,settings,scope){
    require(['generated','local'].includes(scope),'Unknown calendar scope.');
    require(inputs.length>=2&&inputs.length<=8&&Number.isInteger(split)&&split>=1&&split<=5&&split<inputs.length,
      'Choose 2–8 sessions, including 1–5 training dates and at least one later evaluation.');
    const calendar=inputs.map(({date},i)=>({date,role:i<split?'training':'evaluation',status:'pending'}));
    const config={workers:settings.workers,cost:settings.cost,h:settings.h,offset:settings.offset};
    const plan={schema:'viewer-calendar-v1',scope,settings:config,calendar,lock:null};
    const finish=async()=>seal({plan,pin:await pin(plan)});
    for(const [i,row] of calendar.entries()){
      if(!TTLab.validDate(row.date)) refuse(row,'Supply a valid calendar date.');
      else if(i&&row.date<=calendar[i-1].date) refuse(row,'Dates must be strictly increasing.');
    }
    if(calendar.some(r=>r.status==='invalid')) return finish();
    const training=[];
    let frames=0;
    for(const [i,row] of calendar.entries()){
      try{
        const raw=await inputs[i].read();
        row.stream=await TTLab.digest(raw);
        const data=TT.decode(raw);
        row.frames=data.events.length;
        row.jobs=data.jobs.length;
        frames+=row.frames;
        require(frames<=100000,'Calendar exceeds 100,000 messages.');
        const id=await TTLab.identity(data);
        row.workload=id.workload;
        const previous=calendar.slice(0,i).find(r=>r.stream===row.stream||r.workload===row.workload);
        require(!previous,'Same stream or workload as '+previous?.date+'.');
        if(row.role==='training') training.push({date:row.date,data});
        row.status='ready';
      }catch(error){refuse(row,failure(error))}
    }
    if(calendar.every(r=>r.status==='ready')){
      plan.lock=await TTLab.fit(training,config.workers,config.cost,config.h,config.offset);
    }
    return finish();
  }
  // Preserve paired changes by symbol, without copying individual order records.
  function compact(arm){
    const {changed,owners,...totals}=arm;
    const bySymbol=new Map();
    for(const change of changed){
      if(!bySymbol.has(change.symbol)) bySymbol.set(change.symbol,{rescues:0,harms:0});
      bySymbol.get(change.symbol)[change.effect]++;
    }
    return {...totals,changes:[...bySymbol].sort(([a],[b])=>a<b?-1:a>b?1:0)};
  }
  function summarize(rows){
    require(rows.length&&rows.every(r=>r.eligible>0&&r.net===r.rescues-r.harms),'Invalid paired exposure.');
    const sums=Object.fromEntries(['eligible','censored','intrinsic','recoverable','rescues','harms','net']
      .map(key=>[key,sum(rows,key)]));
    const rates=rows.map(r=>10000*r.net/r.eligible);
    return {...sums,equalDay:rates.reduce((a,b)=>a+b,0)/rates.length,pooled:10000*sums.net/sums.eligible,
      positive:rates.filter(x=>x>0).length,negative:rates.filter(x=>x<0).length,
      lowest:Math.min(...rates),highest:Math.max(...rates)};
  }
  async function evaluate(prepared,inputs){
    const {plan}=prepared;
    require(prepared.pin===await pin(plan)&&plan.lock,'Missing or changed frozen calendar.');
    require(inputs.length===plan.calendar.length&&inputs.every((r,i)=>r.date===plan.calendar[i].date),
            'Scheduled dates changed after freeze.');
    const days=[];
    for(const [i,entry] of plan.calendar.entries()){
      if(entry.role!=='evaluation') continue;
      const row={date:entry.date};
      days.push(row);
      try{
        const raw=await inputs[i].read();
        require(await TTLab.digest(raw)===entry.stream,'Session changed after freeze.');
        const result=await TTLab.evaluate(plan.lock,TT.decode(raw),entry.date);
        require(result.source.workload===entry.workload,'Workload changed after freeze.');
        if(!result.results.hash.eligible){
          row.status='zero_exposure';row.reason='No eligible quote versions.';continue;
        }
        row.status='valid';
        row.unseen=result.unseen;
        row.controls=result.controls;
        for(const ref of references){
          const arms=ref==='hash'?result.results:result.againstCpu;
          row[ref]=Object.fromEntries(methods.map(k=>[k,compact(arms[k])]));
        }
      }catch(error){refuse(row,failure(error))}
    }
    let summary=null;
    if(days.every(r=>r.status==='valid')){
      summary={};
      for(const ref of references) summary[ref]=Object.fromEntries(methods.map(k=>[k,summarize(days.map(r=>r[ref][k]))]));
    }
    return seal({prepared,days,summary});
  }
  async function details(report,input,arm,ref){
    const {plan}=report.prepared;
    require(report.summary&&methods.includes(arm)&&references.includes(ref),'Complete run required.');
    const day=report.days.find(d=>d.date===input.date);
    const entry=plan.calendar.find(d=>d.date===input.date);
    require(day&&entry?.role==='evaluation','Unknown evaluation date.');
    const raw=await input.read();
    require(await TTLab.digest(raw)===entry.stream,'Session changed after freeze.');
    const data=TT.decode(raw),result=await TTLab.evaluate(plan.lock,data,input.date);
    const compared=(ref==='hash'?result.results:result.againstCpu)[arm];
    require(JSON.stringify(compact(compared))===JSON.stringify(day[ref][arm]),'Quote replay failed reconciliation.');
    const {workers,cost}=plan.settings;
    const replay=method=>TT.simulate(data,workers,cost,new Map(result.results[method].owners));
    const run=replay(arm),base=replay(ref);
    const placement={pin:plan.lock.pin,calendarPin:report.prepared.pin,date:input.date,
      owners:compared.owners,key:arm,reference:ref};
    return {data,rows:quoteRows(run,base),run,placement,changes:compared.changed};
  }
  function quoteRows(run,base){
    const rows=[];
    for(const [i,q] of run.scores.entries()){
      if(!q.next) continue;
      const original=base.scores[i];
      const late=q.finish>=q.next.t,wasLate=original.finish>=q.next.t;
      const change=wasLate!==late?(late?'Harm':'Rescue'):
        q.own>=q.next.t?'Intrinsic':late?'Both late':'Both on time';
      rows.push({ordinal:q.event.i,symbol:q.event.symbol,lifetime:q.next.t-q.event.t,
        candidate:q.finish-q.event.t,reference:original.finish-q.event.t,change});
    }
    return rows;
  }
  async function verify(raw,inputs,split,settings,scope){
    const prepared=await prepare(inputs,split,settings,scope);
    const result=prepared.plan.lock?await evaluate(prepared,inputs):{prepared,days:[],summary:null};
    const bytes=new TextEncoder().encode(JSON.stringify(result));
    require(raw.length===bytes.length&&raw.every((v,i)=>v===bytes[i]),'Export differs from a fresh run. Check dates, inputs and settings.');
    return result;
  }
  return {examples,prepare,evaluate,verify,summarize,details,quoteRows};
})();
